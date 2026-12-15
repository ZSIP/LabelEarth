#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Convert georeferenced line/multiline vector data to YOLO segmentation labels.

For every raster in *raster_dir* the converter:
  1. reads all vector files from *vector_dir* (gpkg / geojson / shp),
     reprojects them to a common CRS (that of the first file),
  2. clips line features to the raster footprint,
  3. applies a flat-cap buffer of *width/2* to each line to create a polygon
     (flat caps mean the buffer does NOT extend beyond the line endpoints),
  4. converts geographic coordinates to normalised image-space [0, 1],
  5. writes a YOLO segmentation .txt file to *output_dir*,
  6. writes a .lblines.json sidecar alongside each .seg.txt
     (stores the original centerline coordinates for later re-buffering),
  7. writes classes.txt at the end.

Each vector feature must have a class attribute with the class name. By
default the attribute is named ``class``, but any column name can be used
(e.g. ``RODZAJ`` for BDOT10k data) via the *class_attr* parameter.
Missing / empty values are filled with *default_class*.

Buffer width is taken from the *width_attr* attribute of each feature when
specified; features without that attribute fall back to *default_width*.

Dependencies
------------
  geopandas, rasterio, shapely, pyproj
"""

import gc
import json
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Dict, List, Optional, Tuple

# Re-exported as part of this module's public API (see tests/test_vector_attributes.py).
from libs.constants import VECTOR_EXTENSIONS
from libs.image_files import ImageIndex, read_prj_crs

logger = logging.getLogger(__name__)

SEG_EXT = ".seg.txt"
SIDECAR_EXT = ".lblines.json"


DEFAULT_CLASS = "unknown"
DEFAULT_CLASS_ATTR = "class"
DEFAULT_WIDTH = 5.0  # CRS units (e.g. metres for projected CRS)

# Shapely cap_style integer: 1=round, 2=flat, 3=square
# "flat" means the buffer ends exactly at the line endpoints without extending.
_CAP_STYLE_FLAT = 2


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def line_to_yolo(
    raster_dir: str,
    vector_dir: str,
    output_dir: str,
    default_class: str = DEFAULT_CLASS,
    class_attr: str = DEFAULT_CLASS_ATTR,
    default_width: float = DEFAULT_WIDTH,
    width_attr: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    n_workers: Optional[int] = None,
) -> Tuple[int, List[str]]:
    """Convert line/multiline vector data to YOLO segmentation labels.

    Parameters
    ----------
    raster_dir    : directory containing raster files (tif / png / jpg …)
    vector_dir    : directory containing vector files (gpkg / geojson / shp)
    output_dir    : destination directory for .seg.txt, .lblines.json, classes.txt
    default_class : class name used when a feature has no value for *class_attr*
    class_attr    : name of the vector attribute holding the class name
                    (default: 'class'; e.g. use 'RODZAJ' for BDOT10k data)
    default_width : total width of the strip in CRS units (half of it on each
                    side of the line); used when *width_attr* is
                    None or when a feature has no valid value for that attribute
    width_attr    : attribute name to read the buffer width from (per feature),
                    or None to always use *default_width*
    progress_cb   : optional callable(done: int, total: int) – thread-safe
    should_cancel : optional callable returning True to abort
    n_workers     : parallel threads (default: min(cpu_count, 8))

    Returns
    -------
    (ok_count, errors)
    """
    try:
        import geopandas as gpd
        import rasterio  # noqa: F401
    except ImportError as exc:
        return 0, [
            f"Missing dependency: {exc}. "
            "Install with: pip install geopandas rasterio pyproj shapely"
        ]

    def _log(msg: str):
        if log_cb:
            log_cb(msg)

    errors: List[str] = []
    os.makedirs(output_dir, exist_ok=True)

    try:
        # ------------------------------------------------------------------
        # 1. Check raster files first so empty raster directories fail fast
        # ------------------------------------------------------------------
        raster_files = ImageIndex(raster_dir).paths  # warns about duplicate stems
        if not raster_files:
            _log(f"Raster scan complete: no raster files found in '{raster_dir}'.")
            return 0, errors + [f"No raster files found in '{raster_dir}'"]
        _log(f"Raster scan complete: found {len(raster_files)} raster file(s) in '{raster_dir}'.")

        # ------------------------------------------------------------------
        # 2. Load and merge all vector files
        # ------------------------------------------------------------------
        vec_files = sorted(
            os.path.join(vector_dir, f)
            for f in os.listdir(vector_dir)
            if os.path.splitext(f)[1].lower() in VECTOR_EXTENSIONS
        )
        if not vec_files:
            _log(f"Vector scan complete: no vector files found in '{vector_dir}'.")
            return 0, [f"No vector files found in '{vector_dir}'"]

        _log(f"Vector scan complete: found {len(vec_files)} vector file(s) in '{vector_dir}'.")

        gdfs: list = []
        ref_crs = None
        for vf in vec_files:
            try:
                size_bytes = os.path.getsize(vf)
                _log(f"Reading vector file '{os.path.basename(vf)}' ({size_bytes} bytes)...")
                gdf = gpd.read_file(vf)
                if gdf.empty:
                    _log(f"Vector file '{os.path.basename(vf)}' is empty; skipping.")
                    continue
                if ref_crs is None:
                    ref_crs = gdf.crs
                    gdfs.append(gdf)
                else:
                    if gdf.crs != ref_crs:
                        gdf = gdf.to_crs(ref_crs)
                    gdfs.append(gdf)
                _log(f"Loaded '{os.path.basename(vf)}' with {len(gdf)} feature(s).")
            except Exception as exc:
                _log(f"Failed to read '{vf}': {exc}")
                errors.append(f"Cannot read '{vf}': {exc}")

        if not gdfs:
            return 0, errors + ["No valid vector features loaded."]

        import pandas as pd

        all_vectors = gpd.GeoDataFrame(pd.concat(gdfs, ignore_index=True), crs=ref_crs)

        # Build the internal 'class' column from *class_attr*; fill missing values
        # with default_class
        if class_attr not in all_vectors.columns:
            all_vectors["class"] = default_class
        else:
            all_vectors["class"] = all_vectors[class_attr].fillna(default_class).astype(str)
            mask_empty = all_vectors["class"].str.strip() == ""
            all_vectors.loc[mask_empty, "class"] = default_class

        # Keep only line geometries
        all_vectors = all_vectors[
            all_vectors.geometry.geom_type.isin(["LineString", "MultiLineString"])
        ].copy()
        if all_vectors.empty:
            return 0, errors + ["No LineString/MultiLineString features found in vector data."]

        # Spatial index for fast clip-candidate lookup
        sindex = all_vectors.sindex

        # Deterministic class index (no mutation in worker threads)
        unique_classes: List[str] = sorted(set(all_vectors["class"].tolist()))
        class_to_idx: Dict[str, int] = {c: i for i, c in enumerate(unique_classes)}

        total = len(raster_files)

        if n_workers is None:
            n_workers = min(os.cpu_count() or 1, 8)

        done_count = 0
        done_lock = threading.Lock()
        ok_count = 0
        result_errors: List[str] = list(errors)

        def _task(raster_path: str):
            _log(f"Processing raster '{os.path.basename(raster_path)}' ...")
            err = _process_one_raster(
                raster_path,
                all_vectors,
                sindex,
                ref_crs,
                class_to_idx,
                output_dir,
                default_width,
                width_attr,
            )
            return (err is None), err

        # ------------------------------------------------------------------
        # 3. Process rasters in parallel
        # ------------------------------------------------------------------
        with ThreadPoolExecutor(max_workers=n_workers) as pool:
            future_map = {pool.submit(_task, rp): rp for rp in raster_files}
            for future in as_completed(future_map):
                if should_cancel and should_cancel():
                    pool.shutdown(wait=False, cancel_futures=True)
                    result_errors.append("Conversion cancelled by user.")
                    break
                success, err_msg = future.result()
                with done_lock:
                    done_count += 1
                    if success:
                        ok_count += 1
                    else:
                        result_errors.append(err_msg)
                    current_done = done_count
                if progress_cb:
                    progress_cb(current_done, total)

        classes_path = os.path.join(output_dir, "classes.txt")
        with open(classes_path, "w", encoding="utf-8") as f:
            for cls in unique_classes:
                f.write(cls + "\n")

        return ok_count, result_errors
    finally:
        for name in (
            "raster_files",
            "vec_files",
            "gdfs",
            "ref_crs",
            "all_vectors",
            "sindex",
            "class_to_idx",
            "unique_classes",
            "future_map",
            "pool",
            "gdf",
        ):
            if name in locals():
                del locals()[name]
        gc.collect()


# ---------------------------------------------------------------------------
# Re-buffer public helpers
# ---------------------------------------------------------------------------


def rebuffer_single_shape_points(
    sidecar: dict,
    shape_index: int,
    new_width: float,
    img_w: int,
    img_h: int,
) -> Optional[List[Tuple[float, float]]]:
    """Re-buffer a single line shape and return its new pixel-space points.

    Parameters
    ----------
    sidecar     : dict loaded from a .lblines.json file
    shape_index : index into sidecar["line_shapes"]
    new_width   : new buffer width in CRS units
    img_w, img_h: pixel dimensions of the canvas image

    Returns
    -------
    List of (x_px, y_px) tuples ready to replace shape.points, or None on failure.
    """
    line_shapes = sidecar.get("line_shapes", [])
    if shape_index < 0 or shape_index >= len(line_shapes):
        return None

    bounds = sidecar.get("image_bounds")
    if not bounds or len(bounds) != 4:
        return None

    left, bottom, right, top = bounds
    entry = line_shapes[shape_index]
    if not entry:  # shape not created from a line (see realign_sidecar)
        return None
    centerline = entry.get("centerline", [])
    if len(centerline) < 2:
        return None

    try:
        from shapely.geometry import LineString

        line_geom = LineString(centerline)
        buffered = line_geom.buffer(new_width / 2.0, cap_style=_CAP_STYLE_FLAT)
    except Exception as exc:
        logger.warning("Cannot buffer line shape %d: %s", shape_index, exc)
        return None

    if buffered.is_empty:
        return None

    # Take the first polygon from the buffer result
    polygons = list(_iter_polygons(buffered))
    if not polygons:
        return None

    ring = _polygon_to_simple_ring(polygons[0])
    norm = _geo_to_norm(ring, left, bottom, right, top)
    if len(norm) < 3:
        return None

    # Convert from normalised [0,1] to pixel coordinates
    from libs.yolo_coords import norm_to_pixel

    return [(norm_to_pixel(nx, img_w), norm_to_pixel(ny, img_h)) for nx, ny in norm]


def get_shape_stored_width(sidecar: dict, shape_index: int) -> Optional[float]:
    """Return the stored buffer width for *shape_index* from a sidecar, or None."""
    line_shapes = sidecar.get("line_shapes", [])
    if 0 <= shape_index < len(line_shapes) and line_shapes[shape_index]:
        return line_shapes[shape_index].get("width")
    return None


def rebuffer_from_sidecar(
    sidecar_path: str,
    output_seg_path: str,
    new_width: float,
    use_stored_widths: bool = False,
) -> Optional[str]:
    """Re-generate a YOLO .seg.txt from a .lblines.json sidecar with a new width.

    The file is rebuilt from the stored centerlines only: shapes that were not
    created from a line (``null`` entries) and manual vertex edits are not
    kept. The GUI therefore re-buffers single shapes and saves the canvas
    instead of calling this function.

    Parameters
    ----------
    sidecar_path    : path to the .lblines.json file
    output_seg_path : path to write the new .seg.txt file
    new_width       : buffer width in CRS units (fallback when a shape has no stored width)
    use_stored_widths : if True, each shape uses its own stored "width" from the sidecar

    Returns
    -------
    None on success, error string on failure.
    """
    sidecar = read_sidecar(sidecar_path)
    if sidecar is None:
        return f"Cannot read sidecar: '{sidecar_path}'"

    bounds = sidecar.get("image_bounds")
    if not bounds or len(bounds) != 4:
        return f"Invalid image_bounds in sidecar: '{sidecar_path}'"

    left, bottom, right, top = bounds
    line_shapes = sidecar.get("line_shapes", [])

    seg_lines = []
    for shape_index, shape in enumerate(line_shapes):
        if not shape:  # shape not created from a line — no centerline to buffer
            continue
        cls_idx = shape.get("class_id", 0)
        centerline = shape.get("centerline", [])
        if len(centerline) < 2:
            continue
        width = new_width
        if use_stored_widths and shape.get("width") is not None:
            width = float(shape["width"])
        try:
            from shapely.geometry import LineString

            line_geom = LineString(centerline)
            buffered = line_geom.buffer(width / 2.0, cap_style=_CAP_STYLE_FLAT)
        except Exception as exc:
            logger.warning("Skipping line shape %d of %s: %s", shape_index, sidecar_path, exc)
            continue

        if buffered.is_empty:
            continue

        for poly in _iter_polygons(buffered):
            ring = _polygon_to_simple_ring(poly)
            coords = _geo_to_norm(ring, left, bottom, right, top)
            if len(coords) < 3:
                continue
            flat = " ".join(f"{x:.6f} {y:.6f}" for x, y in coords)
            seg_lines.append(f"{cls_idx} {flat}")

    try:
        with open(output_seg_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(seg_lines))
            if seg_lines:
                fh.write("\n")
    except Exception as exc:
        return f"Cannot write '{output_seg_path}': {exc}"

    return None


def read_sidecar(sidecar_path: str) -> Optional[dict]:
    """Read a .lblines.json sidecar file. Returns None if not found or invalid."""
    if not os.path.isfile(sidecar_path):
        return None
    try:
        with open(sidecar_path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        logger.warning("Cannot read line sidecar %s: %s", sidecar_path, exc)
        return None


def write_sidecar(sidecar_path: str, sidecar: dict) -> None:
    """Write a .lblines.json sidecar file (raises OSError on failure)."""
    with open(sidecar_path, "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, indent=2)


def realign_sidecar(
    sidecar: dict,
    source_indices: List[Optional[int]],
    labels: List[str],
    class_list: List[str],
) -> dict:
    """Return a copy of *sidecar* whose ``line_shapes`` match a re-saved .seg.txt.

    ``line_shapes[i]`` describes line *i* of the .seg.txt. When the labels are
    edited (shapes deleted, added or reordered) and saved again, the sidecar
    must follow, otherwise a width change would re-buffer the wrong shape.

    Parameters
    ----------
    sidecar        : sidecar dict that matches the *previous* .seg.txt
    source_indices : for every shape of the new .seg.txt, in file order, its
                     index in the old ``line_shapes``, or None when the shape
                     was not created from a line (e.g. drawn by hand)
    labels         : class name of every shape of the new .seg.txt, in order
    class_list     : class list used to write the .seg.txt (class index =
                     position in this list)

    Entries of shapes without a source line are ``null``. ``label`` and
    ``class_id`` follow the shape, so a class change made in the GUI is kept.
    """
    old = sidecar.get("line_shapes", [])
    cls_idx = {c: i for i, c in enumerate(class_list)}
    new_shapes: List[Optional[dict]] = []
    for src, label in zip(source_indices, labels):
        if src is None or not (0 <= src < len(old)) or not old[src]:
            new_shapes.append(None)
            continue
        entry = dict(old[src])
        entry["label"] = label
        if label in cls_idx:
            entry["class_id"] = cls_idx[label]
        new_shapes.append(entry)
    out = dict(sidecar)
    out["line_shapes"] = new_shapes
    return out


# ---------------------------------------------------------------------------
# Per-raster worker (internal)
# ---------------------------------------------------------------------------


def _process_one_raster(
    raster_path: str,
    all_vectors,
    sindex,
    ref_crs,
    class_to_idx: Dict[str, int],
    output_dir: str,
    default_width: float,
    width_attr: Optional[str],
) -> Optional[str]:
    """Process one raster: write .seg.txt + .lblines.json sidecar.

    Returns None on success, or an error string on failure.
    Thread-safe: reads shared structures; writes only to its own output files.
    """
    import rasterio

    stem = os.path.splitext(os.path.basename(raster_path))[0]
    out_seg_path = os.path.join(output_dir, stem + SEG_EXT)
    out_sidecar_path = os.path.join(output_dir, stem + SIDECAR_EXT)

    try:
        with rasterio.open(raster_path) as ds:
            raster_crs = ds.crs
            bounds = ds.bounds
    except Exception as exc:
        return f"Cannot open raster '{raster_path}': {exc}"

    if not raster_crs:
        raster_crs = read_prj_crs(raster_path)
    if not raster_crs:
        raster_crs = ref_crs

    try:
        bbox_in_ref = _bbox_to_crs(bounds, raster_crs, ref_crs)
    except Exception as exc:
        return f"CRS transform failed for '{raster_path}': {exc}"

    candidate_idx = list(sindex.intersection(bbox_in_ref.bounds))
    if not candidate_idx:
        open(out_seg_path, "w").close()
        _write_empty_sidecar(out_sidecar_path, os.path.basename(raster_path), bounds, raster_crs)
        return None

    candidates = all_vectors.iloc[candidate_idx].copy()
    candidates = candidates[candidates.geometry.intersects(bbox_in_ref)].copy()
    if candidates.empty:
        open(out_seg_path, "w").close()
        _write_empty_sidecar(out_sidecar_path, os.path.basename(raster_path), bounds, raster_crs)
        return None

    # Clip lines to raster footprint
    candidates["geometry"] = candidates.geometry.intersection(bbox_in_ref)
    candidates = candidates[~candidates.geometry.is_empty].copy()

    # Reproject clipped lines to raster CRS for pixel-space buffering
    if ref_crs != raster_crs:
        try:
            candidates = candidates.to_crs(raster_crs)
        except Exception as exc:
            return f"Re-projection failed for '{raster_path}': {exc}"

    seg_lines = []
    sidecar_shapes = []

    for _, row in candidates.iterrows():
        cls_name = str(row["class"])
        cls_idx = class_to_idx.get(cls_name, 0)

        # Determine buffer width for this feature
        width = default_width
        if width_attr is not None and width_attr in row.index:
            try:
                val = row[width_attr]
                if val is not None and not (isinstance(val, float) and val != val):
                    width = float(val)
            except (TypeError, ValueError):
                pass

        for line_geom, orig_coords in _iter_linestrings(row.geometry):
            if len(orig_coords) < 2:
                continue

            try:
                buffered = line_geom.buffer(width / 2.0, cap_style=_CAP_STYLE_FLAT)
            except Exception as exc:
                logger.warning("Skipping a line of class %r in %s: %s", cls_name, raster_path, exc)
                continue

            if buffered.is_empty:
                continue

            for poly in _iter_polygons(buffered):
                ring = _polygon_to_simple_ring(poly)
                coords = _geo_to_norm(
                    ring,
                    bounds.left,
                    bounds.bottom,
                    bounds.right,
                    bounds.top,
                )
                if len(coords) < 3:
                    continue
                flat = " ".join(f"{x:.6f} {y:.6f}" for x, y in coords)
                seg_lines.append(f"{cls_idx} {flat}")
                # One sidecar entry per written .seg.txt line (same order), with
                # the centerline in the raster CRS, so line i ↔ line_shapes[i].
                sidecar_shapes.append(
                    {
                        "label": cls_name,
                        "class_id": cls_idx,
                        "width": width,
                        "centerline": [list(pt) for pt in orig_coords],
                    }
                )

    # Write .seg.txt
    with open(out_seg_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(seg_lines))
        if seg_lines:
            fh.write("\n")

    # Write .lblines.json sidecar
    crs_str = str(raster_crs) if raster_crs else ""
    sidecar = {
        "version": 1,
        "image": os.path.basename(raster_path),
        "image_bounds": [bounds.left, bounds.bottom, bounds.right, bounds.top],
        "crs": crs_str,
        "line_shapes": sidecar_shapes,
    }
    with open(out_sidecar_path, "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, indent=2)

    return None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _write_empty_sidecar(path: str, image_name: str, bounds, crs) -> None:
    crs_str = str(crs) if crs else ""
    sidecar = {
        "version": 1,
        "image": image_name,
        "image_bounds": [bounds.left, bounds.bottom, bounds.right, bounds.top],
        "crs": crs_str,
        "line_shapes": [],
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh, indent=2)


def _iter_linestrings(geom):
    """Yield (LineString, coords_list) from a LineString or MultiLineString."""
    from shapely.geometry import GeometryCollection, LineString, MultiLineString

    if isinstance(geom, LineString):
        yield geom, list(geom.coords)
    elif isinstance(geom, MultiLineString):
        for part in geom.geoms:
            yield part, list(part.coords)
    elif isinstance(geom, GeometryCollection):
        for sub in geom.geoms:
            yield from _iter_linestrings(sub)


def _bbox_to_crs(bounds, src_crs, dst_crs):
    """Return a Shapely box in *dst_crs* for *bounds* expressed in *src_crs*."""
    from shapely.geometry import box
    from pyproj import Transformer

    bbox = box(bounds.left, bounds.bottom, bounds.right, bounds.top)
    if src_crs == dst_crs:
        return bbox

    transformer = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    xs = [bounds.left, bounds.right, bounds.left, bounds.right]
    ys = [bounds.bottom, bounds.bottom, bounds.top, bounds.top]
    tx, ty = transformer.transform(xs, ys)
    return box(min(tx), min(ty), max(tx), max(ty))


def _iter_polygons(geom):
    """Yield individual Polygon objects from a Polygon or MultiPolygon."""
    from shapely.geometry import GeometryCollection, MultiPolygon, Polygon

    if isinstance(geom, Polygon):
        yield geom
    elif isinstance(geom, MultiPolygon):
        for part in geom.geoms:
            yield part
    elif isinstance(geom, GeometryCollection):
        for sub in geom.geoms:
            yield from _iter_polygons(sub)


def _polygon_to_simple_ring(poly):
    """Convert a Polygon (possibly with holes) to a flat coordinate list.

    Uses the bridge-cut technique so holes are correctly handled by the
    even-odd fill rule used in YOLO SEG rendering.
    """
    ext_coords = list(poly.exterior.coords)[:-1]

    for interior in poly.interiors:
        int_coords = list(interior.coords)[:-1]

        best_dist = float("inf")
        best_ei = 0
        best_ii = 0
        for ei, ec in enumerate(ext_coords):
            for ii, ic in enumerate(int_coords):
                d2 = (ec[0] - ic[0]) ** 2 + (ec[1] - ic[1]) ** 2
                if d2 < best_dist:
                    best_dist = d2
                    best_ei = ei
                    best_ii = ii

        int_rot = int_coords[best_ii:] + int_coords[:best_ii]
        ext_coords = ext_coords[: best_ei + 1] + int_rot + [int_rot[0]] + ext_coords[best_ei:]

    return ext_coords


def _geo_to_norm(coords, left, bottom, right, top):
    """Convert geographic ring coordinates to normalised [0, 1] image coords.

    Y-axis is flipped: geographic top → image y=0, bottom → y=1.
    """
    w = right - left
    h = top - bottom
    result = []
    for x, y in coords:
        nx = max(0.0, min(1.0, (x - left) / w))
        ny = max(0.0, min(1.0, (top - y) / h))
        result.append((nx, ny))
    if len(result) > 1 and result[0] == result[-1]:
        result = result[:-1]
    return result
