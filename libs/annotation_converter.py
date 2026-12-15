#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""
Batch annotation format converter.

Supported conversions
---------------------
  OBB  → segmentation  :  each 4-corner OBB is written as a 4-point polygon
                           in YOLO segmentation format (.seg.txt).
  seg  → OBB           :  each polygon is converted to its minimum enclosing
                           rotated rectangle (OpenCV minAreaRect) and written
                           in YOLO OBB format (.txt).

Entry points
------------
  convert_directory(src_dir, dst_dir, mode, classes,
                    img_dir=None, progress_cb=None) -> (ok, errors)

    src_dir    – directory that contains annotation files
    dst_dir    – output directory (created if absent)
    mode       – "obb2seg" | "seg2obb"
    classes    – list[str]   ordered class list
    img_dir    – optional path to image files; when given, each stem's
                 image is looked up to get the correct (h, w) per file.
                 Falls back to a large square (10 000 × 10 000) if the
                 image cannot be found.
    progress_cb – optional callable(done: int, total: int)

Returns a tuple (ok_count, error_list).
"""

import codecs
import os

import numpy as np

from libs.constants import DEFAULT_ENCODING, TXT_EXT
from libs.image_files import ImageIndexes, get_image_size
from libs.segmentation_io import SEG_TXT_EXT
from libs.yolo_coords import norm_to_pixel, pixel_to_norm, read_label_lines

ENCODE_METHOD = DEFAULT_ENCODING

_FALLBACK_SIZE = (10000, 10000)  # (h, w) used when no image is found


# ---------------------------------------------------------------------------
# Per-file image-size helper
# ---------------------------------------------------------------------------


def _image_size_for_stem(img_dir, stem, indexes):
    """Return (height, width) of the image *stem*.<ext> under *img_dir*
    (subdirectories included).

    Falls back to
    ``_FALLBACK_SIZE`` when the image cannot be found or opened.
    """
    path = indexes[img_dir].find_stem(stem) if img_dir else None
    size = get_image_size(path) if path else None
    if size:
        width, height = size
        return height, width
    return _FALLBACK_SIZE


# Shared YOLO coordinate convention (pixel edge / image size)
_norm_to_px = norm_to_pixel
_px_to_norm = pixel_to_norm


def _read_classes(annotation_dir):
    """Try to read classes.txt next to annotation files."""
    path = os.path.join(annotation_dir, "classes.txt")
    try:
        with open(path, "r") as f:
            return [ln.strip() for ln in f if ln.strip()]
    except FileNotFoundError:
        return []


def _write_classes(dst_dir, classes):
    path = os.path.join(dst_dir, "classes.txt")
    with codecs.open(path, "w", encoding=ENCODE_METHOD) as f:
        for c in classes:
            f.write(c + "\n")


def _is_label_file(fname, ext):
    """True when *fname* is a genuine annotation file of extension *ext*.

    Needed because ``.seg.txt`` also ends with plain ``\".txt\"`` — without
    this check, filtering for OBB (\".txt\") files would also pick up every
    segmentation file.
    """
    if fname == "classes.txt" or not fname.endswith(ext):
        return False
    if ext == TXT_EXT and fname.endswith(SEG_TXT_EXT):
        return False
    return True


def _label_stem(fname, ext):
    """Strip the annotation extension to get the raster stem."""
    return fname[: -len(ext)]


# ---------------------------------------------------------------------------
# Per-file converters
# ---------------------------------------------------------------------------


def _obb_file_to_seg(src_path, dst_path, classes):
    """Convert one YOLO-OBB .txt file to YOLO-segmentation .seg.txt.

    No image size is needed: both formats use the same normalised coordinates
    (0–1).  The 4 OBB corner points are simply written as a 4-vertex polygon.
    """
    lines_out = []
    # coords: x1 y1 x2 y2 x3 y3 x4 y4 (normalised) → written as a 4-vertex polygon
    for cls_idx, coords in read_label_lines(src_path, len(classes), obb=True):
        coord_str = " ".join(f"{v:.6f}" for v in coords)
        lines_out.append(f"{cls_idx} {coord_str}\n")

    with codecs.open(dst_path, "w", encoding=ENCODE_METHOD) as f:
        f.writelines(lines_out)


def _seg_file_to_obb(src_path, dst_path, img_h, img_w, classes):
    """Convert one YOLO-segmentation .seg.txt file to YOLO-OBB .txt.

    Uses cv2.minAreaRect to find the minimum enclosing rotated rectangle
    of each polygon.  Falls back to a pure-numpy convex-hull + rotating
    calipers implementation when OpenCV is unavailable.

    Why image size is required
    --------------------------
    ``minAreaRect`` minimises *area* in the coordinate system it is given.
    Both the input polygon and the output OBB use *normalised* coordinates
    (0–1), but normalised space is only geometrically correct (i.e. x and y
    distances have the same physical scale) for *square* images.  For a
    non-square image (e.g. 2 000 × 400 px) the polygon is distorted in
    normalised space and ``minAreaRect`` would find the wrong orientation.
    We therefore scale to proportional pixel coordinates first, compute the
    rectangle there, then normalise back.  Only the aspect ratio (w/h)
    matters — not the absolute pixel dimensions.
    """
    lines_out = []
    for cls_idx, coords in read_label_lines(src_path, len(classes), obb=False):
        # Convert normalised → pixel for minAreaRect
        pts_px = np.array(
            [
                [_norm_to_px(coords[i], img_w), _norm_to_px(coords[i + 1], img_h)]
                for i in range(0, len(coords), 2)
            ],
            dtype=np.float32,
        )
        corners_px = _min_area_rect_corners(pts_px)  # 4×2 array, pixel coords
        # Normalise back
        coords_norm = []
        for cx, cy in corners_px:
            coords_norm.append(_px_to_norm(cx, img_w))
            coords_norm.append(_px_to_norm(cy, img_h))
        coord_str = " ".join(f"{v:.6f}" for v in coords_norm)
        lines_out.append(f"{cls_idx} {coord_str}\n")

    with codecs.open(dst_path, "w", encoding=ENCODE_METHOD) as f:
        f.writelines(lines_out)


# ---------------------------------------------------------------------------
# minAreaRect — try cv2 first, pure-numpy fallback
# ---------------------------------------------------------------------------


def _min_area_rect_corners(pts: np.ndarray) -> np.ndarray:
    """Return the 4 corners (pixel coords, float32 4×2) of the minimum
    enclosing rotated rectangle of *pts*.

    Uses cv2.minAreaRect when OpenCV is importable, otherwise falls back
    to a pure-NumPy rotating-calipers approach.
    """
    try:
        import cv2

        rect = cv2.minAreaRect(pts)
        box = cv2.boxPoints(rect)  # shape (4,2), dtype float32
        return box.astype(np.float32)
    except ImportError:
        pass

    # --- Pure-NumPy fallback ---
    return _min_area_rect_numpy(pts)


def _min_area_rect_numpy(pts: np.ndarray) -> np.ndarray:
    """Minimum enclosing rotated rectangle via rotating calipers on the
    convex hull.  Returns 4 corners as float32 array of shape (4, 2)."""

    hull = _convex_hull(pts)
    n = len(hull)
    if n == 1:
        p = hull[0]
        return np.array([p, p, p, p], dtype=np.float32)
    if n == 2:
        p, q = hull[0], hull[1]
        return np.array([p, q, q, p], dtype=np.float32)

    min_area = float("inf")
    best = None

    for i in range(n):
        # Edge direction
        edge = hull[(i + 1) % n] - hull[i]
        angle = np.arctan2(edge[1], edge[0])
        cos_a, sin_a = np.cos(-angle), np.sin(-angle)
        rot = np.array([[cos_a, -sin_a], [sin_a, cos_a]])
        rotated = hull @ rot.T
        min_x, min_y = rotated.min(axis=0)
        max_x, max_y = rotated.max(axis=0)
        area = (max_x - min_x) * (max_y - min_y)
        if area < min_area:
            min_area = area
            # Back-rotate the bounding rectangle corners
            corners_rot = np.array(
                [[min_x, min_y], [max_x, min_y], [max_x, max_y], [min_x, max_y]],
                dtype=np.float32,
            )
            rot_inv = rot.T
            best = corners_rot @ rot_inv.T

    return best.astype(np.float32)


def _convex_hull(pts: np.ndarray) -> np.ndarray:
    """Andrew's monotone chain convex hull.  Returns hull vertices CCW."""
    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]
    pts = np.unique(pts, axis=0)
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]
    return np.array(hull, dtype=np.float32)


# ---------------------------------------------------------------------------
# Public batch conversion
# ---------------------------------------------------------------------------


def convert_directory(
    src_dir, dst_dir, mode, classes, img_dir=None, progress_cb=None, should_cancel=None
):
    """Convert all annotation files in *src_dir* and write to *dst_dir*.

    Parameters
    ----------
    src_dir      : str
    dst_dir      : str
    mode         : "obb2seg" | "seg2obb"
    classes      : list[str]
    img_dir      : str | None  — directory with corresponding image files.
                   When provided, each file's actual (h, w) is looked up
                   from the matching image.  Falls back to ``_FALLBACK_SIZE``
                   when the image is not found.
    progress_cb  : callable(done, total) | None
    should_cancel: callable returning True to abort | None

    Returns
    -------
    (ok_count: int, errors: list[str])
    """
    if mode not in ("obb2seg", "seg2obb"):
        raise ValueError(f"Unknown mode: {mode!r}")

    # Resolve classes: prefer argument, fall back to classes.txt in src_dir
    if not classes:
        classes = _read_classes(src_dir)

    os.makedirs(dst_dir, exist_ok=True)

    # Collect source files
    if mode == "obb2seg":
        src_ext = TXT_EXT  # ".txt"
        dst_ext = SEG_TXT_EXT  # ".seg.txt"
    else:
        src_ext = SEG_TXT_EXT
        dst_ext = TXT_EXT

    src_files = [f for f in os.listdir(src_dir) if _is_label_file(f, src_ext)]
    total = len(src_files)
    ok = 0
    errors = []
    indexes = ImageIndexes()  # img_dir is walked once, when first needed

    for idx, fname in enumerate(sorted(src_files)):
        if should_cancel and should_cancel():
            errors.append("Conversion cancelled by user.")
            break
        src_path = os.path.join(src_dir, fname)
        stem = fname[: -len(src_ext)]
        dst_path = os.path.join(dst_dir, stem + dst_ext)
        try:
            if mode == "obb2seg":
                # obb→seg: both formats use normalised coords — no image size needed;
                # the 4 OBB corner points are written verbatim as seg polygon vertices.
                _obb_file_to_seg(src_path, dst_path, classes)
            else:
                # seg→obb: minAreaRect must run in proportional (aspect-ratio-correct)
                # coordinates — look up the actual image size for every file.
                img_h, img_w = _image_size_for_stem(img_dir, stem, indexes)
                _seg_file_to_obb(src_path, dst_path, img_h, img_w, classes)
            ok += 1
        except Exception as exc:
            errors.append(f"{fname}: {exc}")
        if progress_cb:
            progress_cb(idx + 1, total)

    _write_classes(dst_dir, classes)
    return ok, errors


def ensure_label_format(labels_dir, target_type, classes, img_dir=None, progress_cb=None):
    """Fill in missing *target_type* annotation files in *labels_dir*.

    Used when (re)opening a project whose label directory may already
    contain labels of the other format: a raster's label is left untouched
    if a file matching *target_type* already exists for it; otherwise it is
    generated — alongside the original, which is never modified or removed —
    by converting whichever format is present.

    Parameters
    ----------
    labels_dir   : str
    target_type  : "obb" | "segmentation"
    classes      : list[str]
    img_dir      : str | None — see ``convert_directory``.
    progress_cb  : callable(done, total) | None

    Returns
    -------
    (converted_count: int, errors: list[str])
    """
    if target_type not in ("obb", "segmentation"):
        raise ValueError(f"Unknown target_type: {target_type!r}")
    if not os.path.isdir(labels_dir):
        return 0, []

    if not classes:
        classes = _read_classes(labels_dir)

    all_files = os.listdir(labels_dir)
    obb_stems = {_label_stem(f, TXT_EXT) for f in all_files if _is_label_file(f, TXT_EXT)}
    seg_stems = {_label_stem(f, SEG_TXT_EXT) for f in all_files if _is_label_file(f, SEG_TXT_EXT)}

    missing_stems = sorted(seg_stems - obb_stems if target_type == "obb" else obb_stems - seg_stems)
    total = len(missing_stems)
    ok = 0
    errors = []
    indexes = ImageIndexes()  # img_dir is walked once, when first needed

    for idx, stem in enumerate(missing_stems):
        try:
            if target_type == "obb":
                src_path = os.path.join(labels_dir, stem + SEG_TXT_EXT)
                dst_path = os.path.join(labels_dir, stem + TXT_EXT)
                img_h, img_w = _image_size_for_stem(img_dir, stem, indexes)
                _seg_file_to_obb(src_path, dst_path, img_h, img_w, classes)
            else:
                src_path = os.path.join(labels_dir, stem + TXT_EXT)
                dst_path = os.path.join(labels_dir, stem + SEG_TXT_EXT)
                _obb_file_to_seg(src_path, dst_path, classes)
            ok += 1
        except Exception as exc:
            errors.append(f"{stem}: {exc}")
        if progress_cb:
            progress_cb(idx + 1, total)

    if ok:
        _write_classes(labels_dir, classes)
    return ok, errors
