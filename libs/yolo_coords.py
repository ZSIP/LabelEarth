# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Coordinate conventions shared by all YOLO label readers, writers and exporters.

labelEarth uses the standard YOLO convention: normalised coordinates are
pixel-*edge* coordinates divided by the image size, so ``0.0`` is the left/top
edge of the first pixel and ``1.0`` the right/bottom edge of the last one::

    norm  = pixel / size          pixel in [0, size]
    pixel = norm  * size

This is the same convention used by the drawing canvas (shapes may touch the
far image edge at ``x == width``), by the GIS converters (vector → YOLO and
YOLO → vector) and by Ultralytics YOLO, so labels round-trip between the GUI,
the converters and external tools without drift.

Masks are rasterised with :func:`fill_polygons`, which fills the pixels whose
centres lie inside a polygon, into an array created by :func:`new_class_mask`.
Label files are parsed by :func:`read_label_lines`.
"""

import logging
from typing import List, Optional, Tuple

logger = logging.getLogger(__name__)


def _clamp01(v: float) -> float:
    return 0.0 if v <= 0.0 else 1.0 if v >= 1.0 else v


def pixel_to_norm(pixel: float, size: int) -> float:
    """Pixel-edge coordinate → normalised [0, 1] (clamped)."""
    if size <= 0:
        return 0.0
    return _clamp01(float(pixel) / size)


def norm_to_pixel(norm: float, size: int) -> float:
    """Normalised [0, 1] → pixel-edge coordinate in [0, size] (clamped)."""
    return _clamp01(float(norm)) * size


def class_mask_dtype(n_classes: int):
    """NumPy dtype of a class-index mask for *n_classes* classes.

    Mask values are ``class index + 1`` with ``0`` as background, so up to 255
    classes fit into ``uint8``; more classes need ``uint16``. Annotation and
    tile export both use this rule, so their masks have the same type.
    """
    import numpy as np

    if n_classes > 65535:
        raise ValueError(f"Class-index masks support at most 65535 classes, got {n_classes}")
    return np.uint8 if n_classes <= 255 else np.uint16


def new_class_mask(height: int, width: int, n_classes: int):
    """All-background class-index mask of shape ``(height, width)``."""
    import numpy as np

    return np.zeros((height, width), dtype=class_mask_dtype(n_classes))


def fill_polygons(mask, polygons):
    """Burn polygons given in normalised coordinates into *mask* in place.

    *polygons* is an iterable of ``(norm_points, value)``; later polygons are
    painted over earlier ones.  A pixel is filled when its centre lies inside
    the polygon (GDAL rasterisation rule), so a polygon covering ``[a, b]`` in
    pixel-edge coordinates fills exactly ``b - a`` pixels and masks align with
    the image pixels they were drawn on.
    """
    from affine import Affine
    from rasterio.features import rasterize

    h, w = mask.shape[:2]
    shapes = []
    for norm_points, value in polygons:
        ring = [(norm_to_pixel(x, w), norm_to_pixel(y, h)) for x, y in norm_points]
        if len(ring) < 3:
            continue
        ring.append(ring[0])
        shapes.append(({"type": "Polygon", "coordinates": [ring]}, int(value)))
    if shapes:
        rasterize(shapes, out=mask, transform=Affine.identity())


def image_shape(image) -> list:
    """Return ``[height, width, channels]`` for *image*.

    *image* may be a ``QImage`` (as passed by the GUI) or, for headless use,
    a sequence ``(height, width[, channels])``.
    """
    if image is None:
        raise ValueError(
            "Image size is required to convert normalised YOLO coordinates: pass a "
            "QImage or a (height, width[, channels]) tuple as `image`."
        )
    if hasattr(image, "height") and callable(image.height):
        return [image.height(), image.width(), 1 if image.isGrayscale() else 3]
    dims = list(image)
    if len(dims) < 2:
        raise ValueError(f"Expected (height, width[, channels]), got {image!r}")
    return [int(dims[0]), int(dims[1]), int(dims[2]) if len(dims) > 2 else 3]


def read_label_lines(
    path: str, n_classes: Optional[int], obb: bool
) -> List[Tuple[int, List[float]]]:
    """Parse a YOLO label file into ``(class_index, [x1, y1, x2, y2, …])`` rows.

    *obb* selects the format: YOLO OBB (class + 8 coordinates; extra values
    are ignored, a ``YOLO_OBB`` header line is allowed) or YOLO segmentation
    (class + at least 3 coordinate pairs).  Lines with too few or non-numeric
    values, or with a class index outside ``0 … n_classes - 1``, are skipped;
    their number is logged as one warning per file.  ``n_classes=None``
    accepts any non-negative class index.

    Raises ``OSError`` (including ``FileNotFoundError``) if the file cannot be read.
    """
    rows: List[Tuple[int, List[float]]] = []
    skipped = 0
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            vals = raw.split()
            if not vals or (obb and vals == ["YOLO_OBB"]):
                continue
            if obb:
                ok = len(vals) >= 9
                vals = vals[:9]
            else:
                ok = len(vals) >= 7 and (len(vals) - 1) % 2 == 0
            try:
                cls_idx = int(vals[0])
                coords = [float(v) for v in vals[1:]]
            except ValueError:
                ok = False
            if ok and (cls_idx < 0 or (n_classes is not None and cls_idx >= n_classes)):
                ok = False
            if not ok:
                skipped += 1
                continue
            rows.append((cls_idx, coords))
    if skipped:
        logger.warning("Skipped %d invalid label line(s) in %s", skipped, path)
    return rows
