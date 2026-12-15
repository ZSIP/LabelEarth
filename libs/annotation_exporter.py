#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Annotation results exporter for labelEarth.

Reads all annotation files from ``project.labels_dir`` and exports them in
the requested format directly to ``output_dir`` (annotations are
channel-agnostic, so a single copy is written — no per-channel
subdirectories).

Supported output formats
------------------------
  obb      – YOLO OBB  (.txt)              normalised coordinates
  polygon  – YOLO segmentation (.seg.txt)  normalised coordinates
  raster   – PNG class-index mask         background = 0,
                                            pixel = class_index + 1
             (uint8 for up to 255 classes, uint16 above; same rule as the
             tile export, see libs.yolo_coords.class_mask_dtype)

Coordinate normalisation is size-agnostic, so OBB / polygon files are
identical for all target resolutions.  Raster masks are rendered at the
requested ``target_resolution`` (ground units per pixel; 0 = native
resolution of each image).

When the project label_type is "obb" and obb→polygon conversion is needed
the 4 OBB corners are written as a 4-vertex polygon (no geometric change).
When obb→raster is needed the same 4-vertex polygon is filled.
When the project label_type is "segmentation" and polygon→obb conversion
is needed, cv2.minAreaRect (or a pure-NumPy fallback) is used.

Entry point
-----------
    ok_count, errors = export_annotations(
        project,
        output_dir        = "/path/to/out",
        target_resolution = 0.5,        # ground units / px; 0 = native
        fmt               = "raster",   # "obb" | "polygon" | "raster"
        progress_cb       = lambda done, total, name: ...,
    )
"""

import codecs
import os
from typing import Callable, List, Optional, Tuple

import numpy as np

from libs.constants import DEFAULT_ENCODING, TXT_EXT
from libs.image_exporter import _write_world_file
from libs.image_files import ImageIndexes, get_image_size
from libs.project import stem_key
from libs.yolo_coords import (
    fill_polygons,
    new_class_mask,
    norm_to_pixel,
    pixel_to_norm,
    read_label_lines,
)
from libs.segmentation_io import SEG_TXT_EXT

ENCODE_METHOD = DEFAULT_ENCODING

# Each raw annotation: (class_index: int, points: list[(x_norm, y_norm)])
_Ann = Tuple[int, List[Tuple[float, float]]]


# ---------------------------------------------------------------------------
# Helpers: image size probe
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Spatial-resolution helpers (used for per-image raster sizing)
# ---------------------------------------------------------------------------


def _get_channel_image_path(ch_path: str, stem: str, indexes: ImageIndexes) -> Optional[str]:
    """Return the path to *stem*+<ext> under *ch_path* (subdirectories included), or None."""
    return indexes[ch_path].find_stem(stem)


def _get_image_native_res_and_transform(path: str):
    """Return ``(native_res, transform, has_geo)`` for *path* via rasterio.

    ``has_geo`` is True when the affine transform carries a real spatial
    origin (as opposed to a plain 1-pixel-per-unit identity transform).
    Returns ``(None, None, False)`` if rasterio is not installed or the file
    cannot be opened.
    """
    try:
        import rasterio

        with rasterio.open(path) as ds:
            transform = ds.transform
            has_geo = transform.c != 0.0 or transform.f != 0.0
            return float(ds.res[0]), transform, has_geo
    except Exception:
        return None, None, False


def _raster_output_geo(
    channels,
    stem: str,
    target_resolution: float,
    indexes: Optional[ImageIndexes] = None,
) -> Tuple[int, int, Optional[object]]:
    """Compute output raster pixel dimensions and geotransform for *stem*.

    Searches every channel directory for an image file matching *stem*, reads
    its native pixel size (and affine transform) from GeoTIFF metadata, then
    scales::

        out_w = round(src_w * native_res / target_res)

    Falls back to the source image dimensions (1:1 mapping) when spatial
    metadata is unavailable, and to 1024×1024 when no image file is found.

    Returns ``(out_w, out_h, transform)`` where ``transform`` is an
    ``affine.Affine`` scaled to the output size, or ``None`` when the source
    image carries no real spatial reference (so no world file can be written).
    """
    if indexes is None:
        indexes = ImageIndexes()
    for ch in channels:
        img_path = _get_channel_image_path(ch.path, stem, indexes)
        if img_path is None:
            continue
        src_size = get_image_size(img_path)
        if src_size is None:
            continue
        src_w, src_h = src_size
        if target_resolution <= 0:
            return src_w, src_h, None
        native, src_transform, has_geo = _get_image_native_res_and_transform(img_path)
        if native is None or native <= 0:
            # No spatial metadata — output at source dimensions
            return src_w, src_h, None
        out_w = max(1, round(src_w * native / target_resolution))
        out_h = max(1, round(src_h * native / target_resolution))
        transform = None
        if has_geo and src_transform is not None:
            transform = src_transform * src_transform.scale(src_w / out_w, src_h / out_h)
        return out_w, out_h, transform
    # No image found at all
    return 1024, 1024, None


# ---------------------------------------------------------------------------
# Low-level normalised-coordinate parsers (no QImage needed)
# ---------------------------------------------------------------------------


# Shared YOLO coordinate convention (pixel edge / image size)
_px = norm_to_pixel
_norm = pixel_to_norm


def _read_classes(directory: str) -> List[str]:
    path = os.path.join(directory, "classes.txt")
    try:
        with open(path, "r") as f:
            return [ln.strip() for ln in f if ln.strip()]
    except FileNotFoundError:
        return []


def _read_obb_raw(path: str, classes: List[str]) -> List[_Ann]:
    """Parse a YOLO OBB .txt file → list of (class_idx, [4 (x,y) norm pts])."""
    return _read_raw(path, classes, obb=True)


def _read_seg_raw(path: str, classes: List[str]) -> List[_Ann]:
    """Parse a YOLO seg .seg.txt file → list of (class_idx, [(x,y) norm ...])."""
    return _read_raw(path, classes, obb=False)


def _read_raw(path: str, classes: List[str], obb: bool) -> List[_Ann]:
    """Label rows as (class_idx, [(x, y) norm …]); a missing file gives no rows."""
    try:
        rows = read_label_lines(path, len(classes), obb=obb)
    except FileNotFoundError:
        return []
    return [(cls_idx, list(zip(coords[0::2], coords[1::2]))) for cls_idx, coords in rows]


# ---------------------------------------------------------------------------
# Format converters (normalised coords in → normalised coords out)
# ---------------------------------------------------------------------------


def _obb_ann_to_poly(ann: _Ann) -> _Ann:
    """OBB 4-pt annotation → polygon 4-pt annotation (identity, same points)."""
    return ann  # 4-corner OBB is already a polygon


def _poly_ann_to_obb(ann: _Ann) -> Optional[_Ann]:
    """Polygon annotation → OBB via minAreaRect.  Returns None on failure."""
    cls_idx, pts = ann
    if len(pts) < 3:
        return None
    # Work in a temporary pixel space (we just need a shape, not exact pixels)
    dummy_size = 10000
    px_pts = np.array([[_px(x, dummy_size), _px(y, dummy_size)] for x, y in pts], dtype=np.float32)
    try:
        import cv2

        rect = cv2.minAreaRect(px_pts)
        box = cv2.boxPoints(rect).astype(np.float32)
    except ImportError:
        # Pure-NumPy fallback (reuse from annotation_converter)
        try:
            from libs.annotation_converter import _min_area_rect_corners

            box = _min_area_rect_corners(px_pts)
        except Exception:
            return None
    except Exception:
        return None

    norm_pts = [(_norm(float(p[0]), dummy_size), _norm(float(p[1]), dummy_size)) for p in box]
    return (cls_idx, norm_pts)


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------


def _write_classes(dst_dir: str, classes: List[str]):
    path = os.path.join(dst_dir, "classes.txt")
    with codecs.open(path, "w", encoding=ENCODE_METHOD) as f:
        for c in classes:
            f.write(c + "\n")


def _write_obb(annotations: List[_Ann], path: str):
    """Write YOLO OBB .txt file from normalised-coord annotations."""
    with codecs.open(path, "w", encoding=ENCODE_METHOD) as f:
        for cls_idx, pts in annotations:
            if len(pts) < 4:
                continue
            coords = " ".join(f"{v:.6f}" for p in pts[:4] for v in p)
            f.write(f"{cls_idx} {coords}\n")


def _write_seg(annotations: List[_Ann], path: str):
    """Write YOLO segmentation .seg.txt file from normalised-coord annotations."""
    with codecs.open(path, "w", encoding=ENCODE_METHOD) as f:
        for cls_idx, pts in annotations:
            if len(pts) < 3:
                continue
            coords = " ".join(f"{v:.6f}" for p in pts for v in p)
            f.write(f"{cls_idx} {coords}\n")


def _write_raster(annotations: List[_Ann], width: int, height: int, n_classes: int, path: str):
    """Render a PNG class-index mask (dtype from :func:`new_class_mask`).

    Background = 0.  Pixel value = class_index + 1 (so background is
    unambiguously separate from any class).  Later annotations painted on top
    of earlier ones (last wins).
    """
    try:
        import cv2
    except ImportError:
        raise RuntimeError("OpenCV (cv2) is required for raster mask export.")

    mask = new_class_mask(height, width, n_classes)
    fill_polygons(mask, [(pts, cls_idx + 1) for cls_idx, pts in annotations])

    cv2.imwrite(path, mask)


# ---------------------------------------------------------------------------
# Main public entry point
# ---------------------------------------------------------------------------


def export_annotations(
    project,
    output_dir: str,
    target_resolution: float = 0.0,
    fmt: str = "raster",  # "obb" | "polygon" | "raster"
    create_world_file: bool = True,  # raster mask only: write a .pgw sidecar
    include_rejected: bool = False,  # when False (default), skip images marked as "rejected"
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> Tuple[int, List[str]]:
    """Export all annotations for *project* to *output_dir*.

    Parameters
    ----------
    project              : libs.project.Project
    output_dir           : str  — output directory; the annotation files
                                   and classes.txt are written here directly
    target_resolution    : float — raster masks only: output pixel size in ground
                                   units per pixel (0 = native resolution of the
                                   image). The output pixel dimensions are derived
                                   by scaling the source image size by the ratio
                                   of native pixel size to this value. OBB and
                                   polygon outputs are scale-invariant.
    fmt                  : "obb" | "polygon" | "raster"
    create_world_file    : bool — when True and fmt == "raster", write a
                                   .pgw world file alongside each mask PNG
                                   (only if source imagery is georeferenced)
    include_rejected     : bool — when False (default), annotation files whose
                                   source image is marked as "rejected" are
                                   skipped; when True, all images are exported
    progress_cb          : callable(done, total, name) | None
    should_cancel        : callable returning True to abort | None

    Returns
    -------
    (ok_count, error_list)
    """
    if fmt not in ("obb", "polygon", "raster"):
        raise ValueError(f"Unknown fmt: {fmt!r}")

    labels_dir = project.labels_dir
    label_type = project.label_type  # "obb" or "segmentation"
    classes = list(project.classes)
    channels = project.channels

    if not labels_dir or not os.path.isdir(labels_dir):
        raise FileNotFoundError(f"Labels directory not found: {labels_dir!r}")
    if not channels:
        raise ValueError("Project has no channels.")
    if not classes:
        raise ValueError("Project has no classes defined.")

    # ------------------------------------------------------------------
    # Collect annotation stems
    # ------------------------------------------------------------------
    if label_type == "obb":
        src_ext = TXT_EXT  # ".txt"
        reader_fn = _read_obb_raw
    else:
        src_ext = SEG_TXT_EXT  # ".seg.txt"
        reader_fn = _read_seg_raw

    candidates = sorted(
        f for f in os.listdir(labels_dir) if f.endswith(src_ext) and f != "classes.txt"
    )
    if not candidates:
        return 0, [f"No annotation files (*{src_ext}) found in {labels_dir}"]

    # --- filter out rejected images (unless explicitly included) ------------
    if not include_rejected:
        # stem_key strips the whole src_ext (".seg.txt", not just ".txt")
        _rejected_stems = project.rejected_stems()
        if _rejected_stems:
            candidates = [c for c in candidates if stem_key(c, src_ext) not in _rejected_stems]
        if not candidates:
            return 0, ["All annotation files belong to rejected images — nothing to export."]

    total = len(candidates)
    ok = 0
    indexes = ImageIndexes()  # channel directories, walked once when first needed
    errors: List[str] = []

    # ------------------------------------------------------------------
    # Prepare output subdirs
    # ------------------------------------------------------------------
    if fmt == "obb":
        out_ext = TXT_EXT
    elif fmt == "polygon":
        out_ext = SEG_TXT_EXT
    else:
        out_ext = ".png"

    os.makedirs(output_dir, exist_ok=True)
    _write_classes(output_dir, classes)

    # ------------------------------------------------------------------
    # Process each annotation file
    # ------------------------------------------------------------------
    for idx, fname in enumerate(candidates):
        if should_cancel and should_cancel():
            errors.append("Export cancelled by user.")
            break
        stem = fname[: -len(src_ext)]
        src_path = os.path.join(labels_dir, fname)

        if progress_cb:
            progress_cb(idx, total, fname)

        try:
            # Parse
            raw_anns = reader_fn(src_path, classes)

            # Convert to target format
            if fmt == "obb":
                if label_type == "obb":
                    out_anns = raw_anns
                else:
                    # polygon → obb
                    out_anns = [a for a in (_poly_ann_to_obb(a) for a in raw_anns) if a is not None]
            elif fmt == "polygon":
                if label_type == "segmentation":
                    out_anns = raw_anns
                else:
                    # obb → polygon (trivial: 4 pts already)
                    out_anns = [_obb_ann_to_poly(a) for a in raw_anns]
            else:
                # raster — store raw (both OBB 4-pt and seg multi-pt are polygons)
                out_anns = raw_anns

            # Write once to the output base directory (identical for every
            # channel — annotations are channel-agnostic, so no per-channel
            # subdirectories/duplication is needed).
            out_path = os.path.join(output_dir, stem + out_ext)
            if fmt == "obb":
                _write_obb(out_anns, out_path)
            elif fmt == "polygon":
                _write_seg(out_anns, out_path)
            else:
                out_w, out_h, out_transform = _raster_output_geo(
                    channels, stem, target_resolution, indexes
                )
                _write_raster(out_anns, out_w, out_h, len(classes), out_path)
                if create_world_file and out_transform is not None:
                    _write_world_file(out_path, out_transform)

            ok += 1

        except Exception as exc:
            errors.append(f"{fname}: {exc}")

    if progress_cb:
        progress_cb(total, total, "Done")

    return ok, errors
