#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Histogram utilities for labelEarth.

Public API
----------
compute_histogram(qimage) -> np.ndarray  shape (256,)
    Computes a luminance/gray histogram from a QImage.
    Works for RGB, RGBA, and grayscale formats.

apply_levels(qpixmap, lo, hi, mid) -> QPixmap
    Remaps pixel values of the given QPixmap:
      - lo, hi  : input black/white points (0–255)
      - mid     : midtone / gamma factor (0.05 – 9.99, neutral = 1.0)
    Returns a NEW QPixmap; the original is not modified.
    If lo == 0 and hi == 255 and mid == 1.0, returns the original unchanged.
"""

import numpy as np
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtCore import Qt


def compute_histogram(qimage: QImage, max_pixels: int = 8_000_000) -> np.ndarray:
    """Return a 256-element float array: per-bin pixel count.

    For very large images, downsample before histogramming to keep UI updates
    responsive while preserving the overall intensity distribution.
    """
    fmt = qimage.format()
    if fmt not in (QImage.Format_RGB32, QImage.Format_ARGB32, QImage.Format_ARGB32_Premultiplied):
        qimage = qimage.convertToFormat(QImage.Format_ARGB32)

    w, h = qimage.width(), qimage.height()
    if w == 0 or h == 0:
        return np.zeros(256, dtype=np.float32)

    total_pixels = w * h
    if total_pixels > max_pixels:
        scale = max(1, int(np.sqrt(total_pixels / max_pixels)))
        sw, sh = max(1, w // scale), max(1, h // scale)
        qimage = qimage.scaled(sw, sh, Qt.KeepAspectRatio, Qt.FastTransformation)
        w, h = qimage.width(), qimage.height()

    ptr = qimage.constBits()  # memoryview of h * bytesPerLine() bytes
    arr = np.frombuffer(ptr, dtype=np.uint8, count=h * qimage.bytesPerLine())
    arr = arr.reshape((h, qimage.bytesPerLine()))
    arr = arr[:, : w * 4].reshape((h, w, 4))

    r = arr[:, :, 2].astype(np.float32)
    g = arr[:, :, 1].astype(np.float32)
    b = arr[:, :, 0].astype(np.float32)

    luma = (0.299 * r + 0.587 * g + 0.114 * b).astype(np.uint8)
    hist, _ = np.histogram(luma.ravel(), bins=256, range=(0, 256))
    return hist.astype(np.float32)


def apply_levels(qpixmap: QPixmap, lo: int, hi: int, mid: float) -> QPixmap:
    """Return a new QPixmap with levels applied.  Original is unchanged."""
    if lo == 0 and hi == 255 and abs(mid - 1.0) < 1e-6:
        return qpixmap  # nothing to do

    qimage = qpixmap.toImage().convertToFormat(QImage.Format_ARGB32)
    w, h = qimage.width(), qimage.height()

    ptr = qimage.constBits()  # memoryview of h * bytesPerLine() bytes
    arr = np.frombuffer(ptr, dtype=np.uint8, count=h * qimage.bytesPerLine())
    arr = arr.copy().reshape((h, qimage.bytesPerLine()))
    # Work only on the pixel columns (ignore stride padding)
    pixels = arr[:, : w * 4].reshape((h, w, 4))

    channels = [0, 1, 2]  # B, G, R (not alpha)
    lo_f = float(lo)
    hi_f = float(max(hi, lo + 1))
    gamma = float(max(mid, 0.05))

    lut = np.arange(256, dtype=np.float32)
    # Input stretch: map [lo..hi] -> [0..1]
    lut = (lut - lo_f) / (hi_f - lo_f)
    lut = np.clip(lut, 0.0, 1.0)
    # Gamma
    lut = np.power(lut, 1.0 / gamma)
    # Back to [0..255]
    lut = np.clip(lut * 255.0, 0, 255).astype(np.uint8)

    for c in channels:
        pixels[:, :, c] = lut[pixels[:, :, c]]

    arr[:, : w * 4] = pixels.reshape((h, w * 4))

    data = arr.tobytes()
    out_image = QImage(data, w, h, qimage.bytesPerLine(), QImage.Format_ARGB32)
    return QPixmap.fromImage(out_image)  # copies the pixels while data is alive
