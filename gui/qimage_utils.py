"""Conversions between QImage and numpy arrays."""

from typing import Optional

import numpy as np
from PySide6.QtGui import QImage

from libs.geo_reader import read_display_rgba


def rgba_to_qimage(rgba: np.ndarray) -> QImage:
    """Copy a uint8 (H, W, 4) RGBA array into a new QImage."""
    rgba = np.ascontiguousarray(rgba, dtype=np.uint8)
    h, w = rgba.shape[:2]
    qi = QImage(rgba.data, w, h, w * 4, QImage.Format_RGBA8888)
    # QImage shares the buffer — copy before the array goes out of scope
    return qi.copy()


def load_as_qimage(path: str) -> Optional[QImage]:
    """Open a geographic raster as a QImage, or *None* on failure."""
    rgba = read_display_rgba(path)
    return None if rgba is None else rgba_to_qimage(rgba)


def qimage_to_rgb_numpy(qimage: QImage) -> Optional[np.ndarray]:
    """Convert a QImage to a numpy uint8 (H, W, 3) RGB array.

    Returns None if the image is null.
    """
    if qimage is None or qimage.isNull():
        return None
    img = qimage.convertToFormat(QImage.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()  # memoryview of sizeInBytes() bytes
    # Qt pads each scanline to a 4-byte boundary, so bytesPerLine() may be
    # larger than w * 3.  Reshape using bytesPerLine() and then strip padding.
    bpl = img.bytesPerLine()
    arr = np.array(ptr, dtype=np.uint8).reshape(h, bpl)
    return arr[:, : w * 3].reshape(h, w, 3).copy()
