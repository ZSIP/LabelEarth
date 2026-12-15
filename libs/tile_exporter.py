#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Export tiles from a segmentation project.

For each raster in the main channel directory:
  1. Resample all channels to the target resolution.
  2. Rasterize the corresponding YOLO-seg label file to a class-index mask
     (0 = background, class i → i + 1; uint8 for up to 255 classes, uint16
     above — the same rule as the annotation export).
  3. Slice both the resampled channel images and the mask into fixed-size tiles.
     Along each axis the fewest tiles are used whose neighbours overlap by at
     least *min_overlap* pixels (default 0) and that together cover the whole
     image; the first tile starts at 0, the last ends exactly at the image
     border, and the excess is spread evenly over all gaps between tiles
     (overlaps differ by at most 1 px). Example: 300 px, tile 120, min
     overlap 0 → 3 tiles at 0, 90, 180 (overlap 30 px each).
  4. Write tiles to separate output directories (one per channel + one for mask).

Output file names:  <original_stem>_<row>_<col>.<ext>

Mask tiles are written in the same format (PNG / JPG / NPY) as the channel
tiles, using the same tile-format radio button — there is no separate mask
format setting. No CRS metadata is embedded in the output rasters. When the
format is PNG or JPG and the source imagery is georeferenced, an optional
per-tile world file (.pgw / .jgw) can be written alongside each channel tile
and each mask tile so the tile's ground position/resolution stays recoverable.

Dependencies: rasterio, numpy, Pillow, opencv-python-headless
"""

import logging
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from typing import Callable, Dict, List, Optional

import numpy as np

from libs.image_files import ImageIndexes
from libs.project import stem_key
from libs.segmentation_io import SEG_TXT_EXT
from libs.yolo_coords import class_mask_dtype, fill_polygons, new_class_mask, read_label_lines

logger = logging.getLogger(__name__)



# ---------------------------------------------------------------------------
# Public entry-point
# ---------------------------------------------------------------------------


class TileExportError(Exception):
    pass


def export_tiles(
    project,  # libs.project.Project
    tile_size: int,  # pixels (square)
    fmt: str,  # "png" | "jpg" | "npy"  applied to both channel and mask tiles
    output_dirs: Dict[str, str],  # channel_name → output dir
    mask_dir: str,  # output dir for mask tiles
    target_resolution: float,  # ground units / px; 0 = native of main channel
    create_world_file: bool = True,  # PNG/JPG tiles only: write a .pgw/.jgw sidecar
    include_rejected: bool = False,  # when False (default), skip images marked as "rejected"
    selected_channels: Optional[List[str]] = None,  # channel names to export; None/empty → all
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    n_workers: Optional[int] = None,
    min_overlap: int = 0,  # minimum overlap of adjacent tiles in pixels (0 ≤ min_overlap < tile_size)
):
    """Run the tile export.

    *progress_cb* is called as ``progress_cb(done, total, message)``.
    *should_cancel* is called periodically; if it returns True, export is aborted.

    Raises ``TileExportError`` on hard failures.
    """

    if not project or not project.channels:
        raise TileExportError("No project or channels to export.")
    if tile_size < 1:
        raise TileExportError("Tile size must be at least 1 pixel.")
    if not 0 <= min_overlap < tile_size:
        raise TileExportError(
            f"Minimum overlap must be between 0 and {tile_size - 1} px "
            f"(tile size {tile_size} px), got {min_overlap}."
        )
    if mask_dir and fmt == "jpg" and class_mask_dtype(len(project.classes)) != np.uint8:
        raise TileExportError(
            "JPG mask tiles can hold at most 255 classes. Use PNG or NPY for this project."
        )

    # --- restrict output to the selected channels (mask is unaffected) ------
    if selected_channels:
        output_dirs = {
            name: path for name, path in output_dirs.items() if name in selected_channels
        }
        if not output_dirs and not mask_dir:
            raise TileExportError("No channels selected for export.")

    main_ch = project.channels[0]
    # One walk per channel directory (subdirectories included); the indexes are
    # complete before the worker threads start, so they are only read there.
    indexes = ImageIndexes()
    for ch in project.channels:
        indexes[ch.path]
    tile_names = indexes[main_ch.path].names
    if not tile_names:
        raise TileExportError(f"No images found in main channel directory:\n{main_ch.path}")

    # Filter rejected (unless explicitly included)
    if not include_rejected:
        rejected_stems = project.rejected_stems()
        tile_names = [t for t in tile_names if stem_key(t) not in rejected_stems]
        if not tile_names:
            raise TileExportError("All images are marked as rejected — nothing to export.")

    # Resolve target resolution from the main channel if not set
    if target_resolution <= 0:
        res = _native_resolution(indexes[main_ch.path].find(tile_names[0]))
        if res is None:
            raise TileExportError(
                "Cannot determine native resolution. Please set target resolution manually."
            )
    else:
        res = target_resolution

    # Create output dirs
    for d in list(output_dirs.values()) + [mask_dir]:
        os.makedirs(d, exist_ok=True)

    total = len(tile_names)

    if n_workers is None:
        n_workers = min(os.cpu_count() or 1, 8)

    done_count = 0
    lock = Lock()
    all_errors: List[str] = []

    with ThreadPoolExecutor(max_workers=n_workers) as pool:
        future_to_name = {
            pool.submit(
                _process_one_image,
                tile_name,
                project,
                res,
                tile_size,
                fmt,
                output_dirs,
                mask_dir,
                create_world_file,
                indexes,
                min_overlap,
            ): tile_name
            for tile_name in tile_names
        }
        for future in as_completed(future_to_name):
            if should_cancel and should_cancel():
                pool.shutdown(wait=False, cancel_futures=True)
                raise TileExportError("Export cancelled by user.")
            tile_name = future_to_name[future]
            errs = future.result()
            with lock:
                done_count += 1
                all_errors.extend(errs)
                current = done_count
            if progress_cb:
                progress_cb(current, total, tile_name)

    if progress_cb:
        progress_cb(total, total, "Done")

    if all_errors:
        summary = "\n".join(all_errors[:15])
        if len(all_errors) > 15:
            summary += f"\n… and {len(all_errors) - 15} more error(s)"
        raise TileExportError(f"{len(all_errors)} error(s):\n{summary}")


def _process_one_image(
    tile_name: str,
    project,
    res: float,
    tile_size: int,
    fmt: str,
    output_dirs: Dict[str, str],
    mask_dir: str,
    create_world_file: bool = True,
    indexes: Optional[ImageIndexes] = None,
    min_overlap: int = 0,
) -> List[str]:
    """Process one source image: resample, rasterize, slice, save.

    Returns a list of error strings (empty list = success).
    Thread-safe: reads shared project metadata; writes only uniquely-named files.
    """
    errors: List[str] = []
    stem = os.path.splitext(tile_name)[0]
    if indexes is None:
        indexes = ImageIndexes()

    # ── resample all channels to target resolution ──────────────────
    channel_arrays: Dict[str, np.ndarray] = {}
    channel_transforms: Dict[str, Optional[object]] = {}
    target_h = target_w = None
    mask_transform = None

    for ch in project.channels:
        src_path = indexes[ch.path].find(tile_name)
        if src_path is None:
            continue
        try:
            arr, h, w, transform = _resample_to_resolution(src_path, res)
            channel_arrays[ch.name] = arr
            channel_transforms[ch.name] = transform
            if target_h is None:
                target_h, target_w = h, w
                mask_transform = transform
        except Exception as exc:
            errors.append(f"{ch.name}/{tile_name}: resample failed: {exc}")

    if not channel_arrays:
        errors.append(f"{tile_name}: no channel data — skipping")
        return errors

    if target_h is None:
        errors.append(f"{tile_name}: cannot determine output size — skipping")
        return errors

    # ── rasterize labels → class-index mask ─────────────────────────
    seg_path = _find_label_file(project.labels_dir, stem)
    mask = _rasterize_seg(seg_path, target_h, target_w, project.classes)

    # ── compute tile grid ────────────────────────────────────────────
    row_starts = _tile_starts(target_h, tile_size, min_overlap)
    col_starts = _tile_starts(target_w, tile_size, min_overlap)

    # ── slice and save ───────────────────────────────────────────────
    for r_idx, r0 in enumerate(row_starts):
        r1 = min(r0 + tile_size, target_h)
        for c_idx, c0 in enumerate(col_starts):
            c1 = min(c0 + tile_size, target_w)
            tile_stem = f"{stem}_{r_idx}_{c_idx}"

            for ch in project.channels:
                out_dir = output_dirs.get(ch.name, "")
                if not out_dir:
                    continue
                arr = channel_arrays.get(ch.name)
                if arr is None:
                    continue
                ch_slice = arr[:, r0:r1, c0:c1]
                ch_slice = _pad_to_tile(ch_slice, tile_size)
                tile_transform = None
                full_transform = channel_transforms.get(ch.name)
                if full_transform is not None:
                    from affine import Affine

                    tile_transform = full_transform * Affine.translation(c0, r0)
                try:
                    _save_channel_tile(
                        ch_slice, out_dir, tile_stem, fmt, tile_transform, create_world_file
                    )
                except Exception as exc:
                    errors.append(f"{ch.name}/{tile_stem}: save failed: {exc}")

            if mask_dir:
                mask_slice = mask[r0:r1, c0:c1]
                mask_slice = _pad_to_tile(mask_slice[np.newaxis], tile_size)[0]
                mask_tile_transform = None
                if mask_transform is not None:
                    from affine import Affine

                    mask_tile_transform = mask_transform * Affine.translation(c0, r0)
                try:
                    _save_mask_tile(
                        mask_slice, mask_dir, tile_stem, fmt, mask_tile_transform, create_world_file
                    )
                except Exception as exc:
                    errors.append(f"mask/{tile_stem}: save failed: {exc}")

    return errors


# ---------------------------------------------------------------------------
# Tile grid helpers
# ---------------------------------------------------------------------------


def _tile_starts(size: int, tile: int, min_overlap: int = 0) -> List[int]:
    """Return the list of tile start positions along one axis.

    Uses the fewest tiles of length *tile* that cover ``[0, size)`` while
    adjacent tiles overlap by at least *min_overlap* pixels. The first tile
    starts at 0 and the last one ends exactly at *size*; the remaining excess
    is spread evenly, so all overlaps differ by at most 1 px and none is
    smaller than *min_overlap*.

    Example: ``_tile_starts(300, 120)`` → ``[0, 90, 180]`` (overlaps 30 px).
    If *size* <= *tile* a single tile starting at 0 is returned (the tile is
    zero-padded by the caller).
    """
    if size <= tile:
        return [0]
    max_step = tile - min_overlap  # largest start-to-start distance allowed
    if max_step < 1:
        raise ValueError(f"min_overlap ({min_overlap}) must be smaller than the tile ({tile})")
    span = size - tile  # start position of the last tile
    gaps = -(-span // max_step)  # ceil: number of steps between first and last tile
    # Integer rounding to the nearest pixel (half up). Every step is
    # floor or ceil of span / gaps, and ceil(span / gaps) <= max_step,
    # so every overlap is >= min_overlap.
    return [(i * span * 2 + gaps) // (2 * gaps) for i in range(gaps + 1)]


# ---------------------------------------------------------------------------
# Raster helpers
# ---------------------------------------------------------------------------


def _resample_to_resolution(src_path: str, res: float):
    """Open *src_path* and resample to *res* ground units/px.

    Returns (CHW uint8 array, height, width, transform_or_None). ``transform``
    is the affine transform of the full resampled image, or ``None`` when the
    source has no real spatial reference.
    Values are NOT stretched — raw data is returned as uint8 (stretched 2-98 %)
    for visual channels, or float32 for npy usage (we normalise in _save_channel_tile).
    """
    import rasterio
    from rasterio.enums import Resampling

    with rasterio.open(src_path) as src:
        native_res = abs(src.transform.a) if src.transform.a else res
        scale = native_res / res
        new_w = max(1, round(src.width * scale))
        new_h = max(1, round(src.height * scale))
        data = src.read(
            out_shape=(src.count, new_h, new_w),
            resampling=Resampling.lanczos,
        )
        nodata = src.nodata
        has_geo = src.transform.c != 0.0 or src.transform.f != 0.0
        transform = None
        if has_geo:
            transform = src.transform * src.transform.scale(src.width / new_w, src.height / new_h)

    # Stretch to uint8 per band
    out_bands = []
    for b in range(data.shape[0]):
        band = data[b].astype(np.float32)
        if nodata is not None:
            band[band == nodata] = np.nan
        valid = band[np.isfinite(band)]
        if valid.size > 0:
            lo, hi = np.percentile(valid, [2, 98])
            if hi > lo:
                band = np.clip((band - lo) / (hi - lo), 0.0, 1.0) * 255.0
            else:
                band = np.zeros_like(band)
        else:
            band = np.zeros_like(band)
        out_bands.append(band.astype(np.uint8))

    arr = np.stack(out_bands, axis=0)  # CHW uint8
    return arr, new_h, new_w, transform


def _native_resolution(path: Optional[str]) -> Optional[float]:
    if path is None:
        return None
    try:
        import rasterio

        with rasterio.open(path) as ds:
            return abs(ds.transform.a) or None
    except Exception:
        return None


def _find_label_file(labels_dir: str, stem: str) -> Optional[str]:
    """Return path to <labels_dir>/<stem>.seg.txt if it exists."""
    if not labels_dir:
        return None
    path = os.path.join(labels_dir, stem + SEG_TXT_EXT)
    return path if os.path.isfile(path) else None


# ---------------------------------------------------------------------------
# Mask rasterization
# ---------------------------------------------------------------------------


def _rasterize_seg(
    seg_path: Optional[str],
    height: int,
    width: int,
    classes: List[str],
) -> np.ndarray:
    """Return a (H, W) class-index mask (see :func:`new_class_mask`) from a YOLO-seg label file.

    Pixel value = class index + 1 (background = 0).
    If *seg_path* is None or the file is empty the mask is all zeros.
    """
    mask = new_class_mask(height, width, len(classes))
    if seg_path is None or not os.path.isfile(seg_path):
        return mask

    try:
        rows = read_label_lines(seg_path, len(classes) or None, obb=False)
    except OSError as exc:
        logger.warning("Cannot read %s, its mask tiles stay empty: %s", seg_path, exc)
        return mask

    # cls_idx is 0-based, mask value = idx + 1 so background stays 0
    polygons = [(list(zip(coords[0::2], coords[1::2])), cls_idx + 1) for cls_idx, coords in rows]

    fill_polygons(mask, polygons)
    return mask


# ---------------------------------------------------------------------------
# Tile padding
# ---------------------------------------------------------------------------


def _pad_to_tile(arr: np.ndarray, tile_size: int) -> np.ndarray:
    """Zero-pad CHW (or HW wrapped as 1HW) array to tile_size × tile_size."""
    c, h, w = arr.shape
    if h == tile_size and w == tile_size:
        return arr
    out = np.zeros((c, tile_size, tile_size), dtype=arr.dtype)
    out[:, :h, :w] = arr
    return out


# ---------------------------------------------------------------------------
# Save helpers
# ---------------------------------------------------------------------------


def _save_channel_tile(
    arr: np.ndarray,
    out_dir: str,
    stem: str,
    fmt: str,
    transform=None,
    create_world_file: bool = True,
):
    """Save CHW uint8 array as PNG, JPG or NPY.

    For PNG/JPG, when *create_world_file* is True and *transform* is not None
    (i.e. the source tile is georeferenced), a .pgw/.jgw sidecar is written.
    """
    os.makedirs(out_dir, exist_ok=True)
    if fmt == "npy":
        np.save(os.path.join(out_dir, stem + ".npy"), arr)
        return
    ext = ".png" if fmt == "png" else ".jpg"
    from PIL import Image as PILImage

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
    save_kw = {"quality": 92, "subsampling": 0} if fmt == "jpg" else {}
    out_path = os.path.join(out_dir, stem + ext)
    img.save(out_path, **save_kw)

    if create_world_file and transform is not None:
        from libs.image_exporter import _write_world_file

        _write_world_file(out_path, transform)


def _save_mask_tile(
    mask: np.ndarray,
    out_dir: str,
    stem: str,
    fmt: str = "png",
    transform=None,
    create_world_file: bool = True,
):
    """Save an HW class-index mask in the same format as the channel tiles.

    uint8 masks are written as 8-bit images, uint16 masks (more than 255
    classes) as 16-bit PNG; JPG supports only uint8 (checked in export_tiles).

    NOTE: JPG is lossy — compression artifacts can shift class-index values
    at object boundaries, so PNG or NPY is recommended for exact masks.
    For PNG/JPG, when *create_world_file* is True and *transform* is not None,
    a .pgw/.jgw sidecar is written next to the mask.
    """
    os.makedirs(out_dir, exist_ok=True)
    if fmt == "npy":
        np.save(os.path.join(out_dir, stem + ".npy"), mask)
        return

    from PIL import Image as PILImage

    ext = ".png" if fmt == "png" else ".jpg"
    img = PILImage.fromarray(mask)  # "L" for uint8, "I;16" for uint16
    save_kw = {"quality": 92, "subsampling": 0} if fmt == "jpg" else {}
    out_path = os.path.join(out_dir, stem + ext)
    img.save(out_path, **save_kw)

    if create_world_file and transform is not None:
        from libs.image_exporter import _write_world_file

        _write_world_file(out_path, transform)
