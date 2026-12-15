#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Geographic raster reader using rasterio.

Supported file types that Qt cannot render natively (GEO_EXTENSIONS):
  · GeoTIFF  (.tif / .tiff)  — multi-band, 16-bit, 32-bit float, etc.
  · Arc/Info ASCII Grid (.asc)
  · ERDAS Imagine (.img), JPEG 2000 (.jp2)

All formats are normalised to an 8-bit RGBA array for display
(:func:`read_display_rgba`); ``gui.qimage_utils.load_as_qimage`` wraps it in a
QImage.  This module does not need Qt.

Band mapping heuristics
-----------------------
  4-band  → RGBA  (bands 1,2,3,4)
  3-band  → RGB   (bands 1,2,3)
  2-band  → Greyscale from band 1  (band 2 is often alpha/uncertainty layers)
  1-band  → Greyscale

Values are stretched per-band to [0, 255] using the 2nd–98th percentile.
NoData pixels (if metadata provides a nodata value) are set transparent.
"""

import logging
import os
from typing import Optional

import numpy as np

# rasterio is required; ImportError propagates to caller
import rasterio

try:
    from osgeo import gdal as _gdal

    _gdal.PushErrorHandler("CPLQuietErrorHandler")
except Exception:
    pass

from libs.constants import GEO_EXTENSIONS  # noqa: E402  (re-exported)
from libs.image_files import read_world_file  # noqa: E402

logger = logging.getLogger(__name__)


def is_geo_file(path: str) -> bool:
    """Return True if *path* should be opened with the geo reader."""
    _, ext = os.path.splitext(path)
    return ext.lower() in GEO_EXTENSIONS


def read_display_rgba(path: str) -> Optional[np.ndarray]:
    """Read a geographic raster as a display-ready ``uint8`` (H, W, 4) RGBA array.

    Returns *None* (and logs a warning) when the file cannot be read.
    """
    try:
        with rasterio.open(path) as ds:
            return _dataset_to_rgba(ds)
    except Exception as exc:
        logger.warning("Cannot open %r: %s", path, exc)
        return None


# ---------------------------------------------------------------------------
# Geo-metadata probe (no pixel data read)
# ---------------------------------------------------------------------------

def get_geo_info(path: str) -> dict:
    """Probe *path* for geospatial metadata without reading pixel data.

    Returns a dict with keys:
      has_geo      – bool
      pixel_width  – float | None   (ground units per pixel, X axis)
      pixel_height – float | None   (ground units per pixel, Y axis, positive)
      crs          – str  | None    (e.g. "EPSG:32634")
      units        – str  | None    (e.g. "m", "°")
      source       – "rasterio" | "world_file" | None
    """
    result = dict(
        has_geo=False, pixel_width=None, pixel_height=None, crs=None, units=None, source=None
    )

    # ── Pass 1: rasterio ──────────────────────────────────────────────
    try:
        with rasterio.open(path) as ds:
            tf = ds.transform
            # Default identity-like transform (1,0,0 / 0,1,0) means no geo info.
            # A real affine has non-trivial scale or non-zero origin.
            non_trivial = tf.a != 1.0 or abs(tf.e) != 1.0 or tf.c != 0.0 or tf.f != 0.0
            if ds.crs is not None or non_trivial:
                result["has_geo"] = True
                result["pixel_width"] = abs(float(tf.a))
                result["pixel_height"] = abs(float(tf.e))
                result["source"] = "rasterio"
                if ds.crs is not None:
                    epsg = ds.crs.to_epsg()
                    if epsg:
                        result["crs"] = f"EPSG:{epsg}"
                    else:
                        auth = ds.crs.to_authority()
                        result["crs"] = f"{auth[0]}:{auth[1]}" if auth else ds.crs.to_string()[:50]
                    if ds.crs.is_geographic:
                        result["units"] = "°"
                    else:
                        lu = getattr(ds.crs, "linear_units", None) or ""
                        result["units"] = (
                            "m" if lu.lower() in ("metre", "meter", "m") else lu or "m"
                        )
                return result
    except Exception as exc:
        logger.debug("rasterio cannot read geo metadata of %s: %s", path, exc)

    # ── Pass 2: world file ────────────────────────────────────────────
    wf = read_world_file(path)
    if wf is not None:
        result["has_geo"] = True
        result["pixel_width"] = abs(wf[0])
        result["pixel_height"] = abs(wf[3])
        result["source"] = "world_file"
        return result

    return result


# ---------------------------------------------------------------------------
# Image loading
# ---------------------------------------------------------------------------


def _pct_stretch(
    band: np.ndarray,
    nodata_mask: Optional[np.ndarray],
    is_uint8: bool = False,
) -> np.ndarray:
    """Percentile stretch a single 2-D band to uint8."""
    valid = band[~nodata_mask] if nodata_mask is not None else band.ravel()
    valid = valid[np.isfinite(valid)]
    if valid.size == 0:
        return np.zeros(band.shape, dtype=np.uint8)
    lo, hi = np.percentile(valid, [2, 98])
    if hi == lo:
        # Uniform band (e.g. a fully white/grey ortho): keep the true value
        # instead of stretching it to black.
        if is_uint8:
            return np.nan_to_num(band, nan=0.0).clip(0, 255).astype(np.uint8)
        return np.zeros(band.shape, dtype=np.uint8)
    stretched = (band - lo) / (hi - lo)
    stretched = np.clip(stretched, 0.0, 1.0)
    np.nan_to_num(stretched, copy=False, nan=0.0)
    return (stretched * 255).astype(np.uint8)


def _dataset_to_rgba(ds) -> np.ndarray:
    """Convert an open rasterio dataset to a contiguous uint8 RGBA array."""
    n_bands = ds.count
    h, w = ds.height, ds.width
    nodata = ds.nodata

    # Choose which bands to read
    if n_bands >= 4:
        read_bands = (1, 2, 3, 4)
        mode = "RGBA"
    elif n_bands == 3:
        read_bands = (1, 2, 3)
        mode = "RGB"
    else:
        read_bands = (1,)
        mode = "L"

    # Read data as float32 for uniform processing
    is_uint8 = all(np.dtype(dt) == np.uint8 for dt in ds.dtypes)
    data = ds.read(read_bands).astype(np.float32)  # shape: (C, H, W)

    # Build nodata mask per pixel (True = nodata / invalid)
    if nodata is not None:
        # A pixel is nodata if ANY band equals nodata
        nd_mask = np.any(data == nodata, axis=0)  # (H, W)
        # Replace nodata with NaN so they are excluded from percentile calc
        for i in range(data.shape[0]):
            data[i][nd_mask] = np.nan
    else:
        nd_mask = None

    # Stretch each band independently
    stretched = np.stack(
        [_pct_stretch(data[i], nd_mask, is_uint8) for i in range(data.shape[0])],
        axis=-1,
    )  # (H, W, C)

    # Build RGBA array
    if mode == "RGBA":
        rgba = stretched  # already 4-channel
    elif mode == "RGB":
        alpha = np.full((h, w, 1), 255, dtype=np.uint8)
        rgba = np.concatenate([stretched, alpha], axis=-1)
    else:  # greyscale
        grey = stretched[..., 0:1]
        alpha = np.full((h, w, 1), 255, dtype=np.uint8)
        rgba = np.concatenate([grey, grey, grey, alpha], axis=-1)

    # Apply nodata transparency
    if nd_mask is not None:
        rgba[nd_mask, 3] = 0

    return np.ascontiguousarray(rgba)


