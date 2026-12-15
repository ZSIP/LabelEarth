#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Image export logic for labelEarth.

Supported export modes
-----------------------
1. PNG / JPG — one output file per source file, per channel, all resampled to a
   chosen target resolution.
2. NPY       — same as above but written as numpy float32 arrays (.npy).
3. GeoTIFF   — multi-band GeoTIFF (all channels as bands) for each tile.
               Requires georeferencing on the main channel.

All resampling is done via rasterio (Lanczos for visual channels, bilinear
for elevation/float data).
"""

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Callable, List, Optional

from libs.constants import WORLD_FILE_EXTENSIONS
from libs.image_files import ImageIndexes
from libs.project import stem_key

# ---------------------------------------------------------------------------
# Public API — called from the export dialog
# ---------------------------------------------------------------------------


def export_channels(
    project,  # libs.project.Project
    fmt: str,  # "png" | "jpg" | "npy" | "geotiff"
    output_dirs: dict,  # channel_name → output directory  (png/jpg/npy)
    output_dir_geotiff: str,  # single dir for GeoTIFF mode
    target_channel: str,  # channel name whose resolution is the target
    target_resolution: float,  # manual override in ground units/px (>0) or 0 → auto
    target_crs: str = "",  # CRS string e.g. "EPSG:2180"; empty → from main channel
    create_world_file: bool = True,  # PNG/JPG only: write a .pgw/.jgw sidecar
    include_rejected: bool = False,  # when False (default), skip images marked as "rejected"
    selected_channels: Optional[List[str]] = None,  # channel names to export; None/empty → all
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
):
    """Run the export.

    *progress_cb* is called as ``progress_cb(done, total, message)``.
    *should_cancel* is called periodically; if it returns True, export is aborted.

    Raises ``ExportError`` on a hard failure (wraps the original exception
    message so the caller can show it to the user).
    """

    if not project or not project.channels:
        raise ExportError("No project or channels to export.")

    channels = project.channels
    main_ch = channels[0]

    # --- resolve which channels actually participate in the export ----------
    # (main_ch above stays the full project's main channel — used as the
    # reference for tile listing / CRS / transform regardless of selection)
    if selected_channels:
        export_channels_list = [c for c in channels if c.name in selected_channels]
    else:
        export_channels_list = list(channels)
    if not export_channels_list:
        raise ExportError("No channels selected for export.")

    # --- collect all tile names from the main channel --------------------------
    # One walk per channel directory (subdirectories included); the indexes are
    # complete before the worker threads start, so they are only read there.
    indexes = ImageIndexes()
    for ch in channels:
        indexes[ch.path]
    tile_names = indexes[main_ch.path].names
    if not tile_names:
        raise ExportError(f"No images found in main channel directory:\n{main_ch.path}")

    # --- filter out rejected tiles (unless explicitly included) -------------
    if not include_rejected:
        _rejected_stems = project.rejected_stems()
        if _rejected_stems:
            tile_names = [t for t in tile_names if stem_key(t) not in _rejected_stems]
        if not tile_names:
            raise ExportError("All images are marked as rejected — nothing to export.")

    total = len(tile_names)

    # --- resolve target transform for each channel ----------------------------
    # Read a sample from the target channel to get its native resolution.
    target_ch = next((c for c in channels if c.name == target_channel), main_ch)
    sample_path = indexes[target_ch.path].find(tile_names[0])
    if sample_path is None:
        raise ExportError(f"Cannot find a sample file for target channel '{target_channel}'.")

    if target_resolution > 0:
        res = target_resolution
    else:
        res = _native_resolution(sample_path)
        if res is None:
            raise ExportError(
                f"Cannot determine resolution for channel '{target_channel}'.\n"
                "Set the target resolution manually."
            )

    # ---- build flat task list ------------------------------------------------
    tasks = []  # (fn, args, kwargs, display_name)
    if fmt == "geotiff":
        for tile_name in tile_names:
            tasks.append(
                (
                    _export_tile_geotiff,
                    (main_ch, export_channels_list, tile_name, output_dir_geotiff, res),
                    {"target_crs": target_crs, "indexes": indexes},
                    tile_name,
                )
            )
    else:
        for tile_name in tile_names:
            for ch in export_channels_list:
                out_dir = output_dirs.get(ch.name, "")
                if not out_dir:
                    continue
                src_path = indexes[ch.path].find(tile_name)
                if src_path is None:
                    continue
                if fmt in ("png", "jpg"):
                    tasks.append(
                        (
                            _export_tile_image,
                            (src_path, out_dir, tile_name, fmt, res),
                            {"create_world_file": create_world_file},
                            f"{ch.name}/{tile_name}",
                        )
                    )
                elif fmt == "npy":
                    tasks.append(
                        (
                            _export_tile_npy,
                            (src_path, out_dir, tile_name, res),
                            {},
                            f"{ch.name}/{tile_name}",
                        )
                    )

    total = len(tasks)
    done_count = 0
    lock = Lock()
    errors = []

    n_workers = min(os.cpu_count() or 4, 8)

    with ThreadPoolExecutor(max_workers=n_workers) as executor:
        future_to_name = {
            executor.submit(fn, *args, **kwargs): name for fn, args, kwargs, name in tasks
        }
        for future in as_completed(future_to_name):
            if should_cancel and should_cancel():
                executor.shutdown(wait=False, cancel_futures=True)
                raise ExportError("Export cancelled by user.")
            name = future_to_name[future]
            with lock:
                done_count += 1
                current = done_count
            if progress_cb:
                progress_cb(current, total, name)
            try:
                future.result()
            except ExportError as e:
                errors.append(str(e))
            except Exception as e:
                errors.append(f"{name}: {e}")

    if errors:
        summary = "\n".join(errors[:10])
        if len(errors) > 10:
            summary += f"\n… and {len(errors) - 10} more error(s)"
        raise ExportError(f"{len(errors)} file(s) failed:\n{summary}")

    if progress_cb:
        progress_cb(total, total, "Done")


# ---------------------------------------------------------------------------
# Per-tile export helpers
# ---------------------------------------------------------------------------


def _export_tile_image(
    src_path: str,
    out_dir: str,
    tile_name: str,
    fmt: str,
    res: float,
    create_world_file: bool = True,
):
    """Resample *src_path* to *res* and save as PNG or JPG.
    If the source has geo coordinates and *create_world_file* is True, a world
    file is written alongside."""
    import rasterio
    from rasterio.enums import Resampling

    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(tile_name)[0]
    ext = ".png" if fmt == "png" else ".jpg"
    out_path = os.path.join(out_dir, stem + ext)

    with rasterio.open(src_path) as src:
        native_res = abs(src.transform.a) or res
        scale = native_res / res
        new_w = max(1, round(src.width * scale))
        new_h = max(1, round(src.height * scale))

        data = src.read(
            out_shape=(src.count, new_h, new_w),
            resampling=Resampling.lanczos,
        )
        nodata = src.nodata
        new_transform = src.transform * src.transform.scale(src.width / new_w, src.height / new_h)
        # Treat as georeferenced when origin is non-zero (real world coordinates)
        has_geo = src.transform.c != 0.0 or src.transform.f != 0.0

    _write_image(out_path, data, fmt, nodata)

    if has_geo and create_world_file:
        _write_world_file(out_path, new_transform)


def _export_tile_npy(src_path: str, out_dir: str, tile_name: str, res: float):
    """Resample *src_path* to *res* and save as .npy (float32, shape C×H×W)."""
    import rasterio
    from rasterio.enums import Resampling
    import numpy as np

    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(tile_name)[0]
    out_path = os.path.join(out_dir, stem + ".npy")

    with rasterio.open(src_path) as src:
        native_res = abs(src.transform.a)
        scale = native_res / res
        new_w = max(1, round(src.width * scale))
        new_h = max(1, round(src.height * scale))

        data = src.read(
            out_shape=(src.count, new_h, new_w),
            resampling=Resampling.bilinear,
        ).astype(np.float32)

    np.save(out_path, data)


def _export_tile_geotiff(
    main_ch,
    band_channels,
    tile_name: str,
    out_dir: str,
    res: float,
    target_crs: str = "",
    indexes: Optional[ImageIndexes] = None,
):
    """Write a multi-band GeoTIFF for one tile from *band_channels*.

    *main_ch* (the project's primary channel) always supplies the CRS and
    geo-transform reference, independent of which channels are selected as
    output bands. All bands are resampled to *res*.  The spatial reference is
    taken from *target_crs* if supplied, otherwise from the main channel file.
    *indexes* finds the tile's file in each channel directory.
    """
    if indexes is None:
        indexes = ImageIndexes()
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_origin
    import numpy as np

    os.makedirs(out_dir, exist_ok=True)
    stem = os.path.splitext(tile_name)[0]
    out_path = os.path.join(out_dir, stem + ".tif")

    main_path = indexes[main_ch.path].find(tile_name)
    if main_path is None:
        return  # skip tiles missing from main channel

    with rasterio.open(main_path) as main_ds:
        # Resolve CRS: prefer caller-supplied value, fall back to file metadata
        if target_crs:
            try:
                from rasterio.crs import CRS as _CRS

                crs = _CRS.from_user_input(target_crs)
            except Exception as e:
                raise ExportError(f"Invalid CRS '{target_crs}': {e}")
        elif main_ds.crs is not None:
            crs = main_ds.crs
        else:
            raise ExportError(
                f"Main channel file has no CRS and no CRS was provided — "
                f"cannot create GeoTIFF:\n{main_path}"
            )
        tf = main_ds.transform
        origin_x = tf.c
        origin_y = tf.f

    # Compute output dimensions at target resolution
    with rasterio.open(main_path) as main_ds:
        native_res = abs(main_ds.transform.a)
        scale = native_res / res
        out_w = max(1, round(main_ds.width * scale))
        out_h = max(1, round(main_ds.height * scale))
        # Recompute transform so pixel size = res
        new_transform = from_origin(origin_x, origin_y, res, res)

    # Collect all bands
    all_bands = []
    band_names = []
    nodata_val = None

    for ch in band_channels:
        src_path = indexes[ch.path].find(tile_name)
        if src_path is None:
            continue
        with rasterio.open(src_path) as src:
            if nodata_val is None:
                nodata_val = src.nodata
            data = src.read(
                out_shape=(src.count, out_h, out_w),
                resampling=Resampling.bilinear,
            ).astype(np.float32)
        for b in range(data.shape[0]):
            all_bands.append(data[b])
            bname = ch.name if data.shape[0] == 1 else f"{ch.name}_{b+1}"
            band_names.append(bname)

    if not all_bands:
        return

    stacked = np.stack(all_bands, axis=0)

    with rasterio.open(
        out_path,
        "w",
        driver="GTiff",
        height=out_h,
        width=out_w,
        count=len(all_bands),
        dtype="float32",
        crs=crs,
        transform=new_transform,
        nodata=nodata_val,
        compress="lzw",
    ) as dst:
        dst.write(stacked)
        # Write band descriptions
        for b_idx, bname in enumerate(band_names, start=1):
            dst.update_tags(b_idx, name=bname)


# ---------------------------------------------------------------------------
# World file writer
# ---------------------------------------------------------------------------

def _write_world_file(image_path: str, transform) -> None:
    """Write a 6-line world file alongside *image_path* from an affine *transform*.

    Lines: A (pixel width), D (row rotation), B (col rotation),
           E (pixel height, negative), C (UL x), F (UL y).
    """
    _, ext = os.path.splitext(image_path)
    wf_exts = WORLD_FILE_EXTENSIONS.get(ext.lower())
    if not wf_exts:
        return
    wf_ext = wf_exts[0]
    wf_path = os.path.splitext(image_path)[0] + wf_ext
    lines = [
        f"{transform.a:.10f}",  # A: pixel width
        f"{transform.d:.10f}",  # D: rotation y
        f"{transform.b:.10f}",  # B: rotation x
        f"{transform.e:.10f}",  # E: pixel height (negative)
        f"{transform.c:.10f}",  # C: upper-left x
        f"{transform.f:.10f}",  # F: upper-left y
    ]
    with open(wf_path, "w") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Image writing helper
# ---------------------------------------------------------------------------


def _write_image(out_path: str, data, fmt: str, nodata):
    """Write a CHW uint8 array to PNG or JPG using pillow."""
    from PIL import Image as PILImage
    import numpy as np

    arr = data  # (C, H, W)

    # Stretch to uint8 per band if not already
    if arr.dtype != np.uint8:
        out_bands = []
        for b in range(arr.shape[0]):
            band = arr[b].astype(np.float32)
            if nodata is not None:
                mask = band == nodata
                band[mask] = np.nan
            valid = band[np.isfinite(band)]
            if valid.size > 0:
                lo, hi = np.percentile(valid, [2, 98])
                if hi > lo:
                    band = np.clip((band - lo) / (hi - lo), 0, 1) * 255
                else:
                    band = np.zeros_like(band)
            else:
                band = np.zeros_like(band)
            out_bands.append(band.astype(np.uint8))
        arr = np.stack(out_bands, axis=0)

    c, h, w = arr.shape
    if c == 1:
        img = PILImage.fromarray(arr[0], mode="L")
    elif c == 3:
        img = PILImage.fromarray(np.moveaxis(arr, 0, -1), mode="RGB")
    elif c >= 4:
        img = PILImage.fromarray(np.moveaxis(arr[:4], 0, -1), mode="RGBA")
    else:
        img = PILImage.fromarray(arr[0], mode="L")

    if fmt == "jpg" and img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")

    save_kwargs = {}
    if fmt == "jpg":
        save_kwargs["quality"] = 92
        save_kwargs["subsampling"] = 0

    img.save(out_path, **save_kwargs)


# ---------------------------------------------------------------------------
# Filesystem helpers
# ---------------------------------------------------------------------------

def _native_resolution(path: str) -> Optional[float]:
    """Return the native ground resolution (units/px) from a rasterio-readable file."""
    try:
        import rasterio

        with rasterio.open(path) as ds:
            return abs(ds.transform.a)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Custom exception
# ---------------------------------------------------------------------------


class ExportError(Exception):
    pass
