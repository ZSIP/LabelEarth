#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Convert georeferenced vector outlines to YOLO segmentation labels.

For every raster in *raster_dir* the converter:
  1. reads all vector files from *vector_dir* (gpkg / geojson / shp),
     reprojects them to a common CRS (that of the first file),
  2. clips features to the raster footprint,
  3. converts geographic coordinates to normalised image-space [0, 1],
  4. writes a YOLO segmentation .txt file to *output_dir*,
  5. writes classes.txt at the end.

Each vector feature must have a class attribute with the class name. By
default the attribute is named ``class``, but any column name can be used
(e.g. ``RODZAJ`` for BDOT10k data) via the *class_attr* parameter.
Missing / empty values are filled with *default_class*.

Dependencies
------------
  geopandas, rasterio, shapely, pyproj
"""

import gc
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Dict, List, Optional, Tuple

# Re-exported as part of this module's public API (see tests/test_vector_attributes.py).
from libs.constants import VECTOR_EXTENSIONS
from libs.image_files import ImageIndex, read_prj_crs

SEG_EXT = ".seg.txt"

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_CLASS = "unknown"
DEFAULT_CLASS_ATTR = "class"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def polygon_to_yolo(
    raster_dir: str,
    vector_dir: str,
    output_dir: str,
    default_class: str = DEFAULT_CLASS,
    class_attr: str = DEFAULT_CLASS_ATTR,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    n_workers: Optional[int] = None,
) -> Tuple[int, List[str]]:
    """Convert rasters in *raster_dir* to YOLO segmentation labels.

    Parameters
    ----------
    raster_dir   : directory containing raster files (tif / png / jpg ...)
    vector_dir   : directory containing vector files (gpkg / geojson / shp)
    output_dir   : destination directory for .seg.txt files + classes.txt
    default_class: class name used when a feature has no value for *class_attr*
    class_attr   : name of the vector attribute holding the class name
                    (default: 'class'; e.g. use 'RODZAJ' for BDOT10k data)
    progress_cb  : optional callable(done: int, total: int) -- thread-safe
    should_cancel: optional callable returning True to abort
    n_workers    : parallel threads (default: min(cpu_count, 8))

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

        # Keep only polygon geometries
        all_vectors = all_vectors[
            all_vectors.geometry.geom_type.isin(["Polygon", "MultiPolygon"])
        ].copy()
        if all_vectors.empty:
            return 0, errors + ["No polygon/multipolygon features found in vector data."]

        # Spatial index for fast lookup
        sindex = all_vectors.sindex

        # Pre-build a deterministic class index (no mutation in worker threads)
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
                raster_path, all_vectors, sindex, ref_crs, class_to_idx, output_dir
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
            "vec_files",
            "gdfs",
            "ref_crs",
            "all_vectors",
            "sindex",
            "class_to_idx",
            "unique_classes",
            "raster_files",
            "future_map",
            "pool",
            "gdf",
        ):
            if name in locals():
                del locals()[name]
        gc.collect()


# ---------------------------------------------------------------------------
# Per-raster worker
# ---------------------------------------------------------------------------


def _process_one_raster(
    raster_path: str,
    all_vectors,
    sindex,
    ref_crs,
    class_to_idx: Dict[str, int],
    output_dir: str,
) -> Optional[str]:
    """Process one raster and write the corresponding .seg.txt file.

    Returns None on success, or an error string on failure.
    Thread-safe: reads shared structures; writes only to its own output file.
    """
    import rasterio

    stem = os.path.splitext(os.path.basename(raster_path))[0]
    out_path = os.path.join(output_dir, stem + SEG_EXT)

    try:
        with rasterio.open(raster_path) as ds:
            raster_crs = ds.crs
            bounds = ds.bounds
    except Exception as exc:
        return f"Cannot open raster '{raster_path}': {exc}"

    # PNG (and other formats) may have a world file for georeferencing but no
    # embedded CRS.  Try a .prj sidecar first; if that is absent too, assume
    # the raster is already in the same CRS as the vector data so no
    # reprojection is needed.
    if not raster_crs:
        raster_crs = read_prj_crs(raster_path)
    if not raster_crs:
        raster_crs = ref_crs  # assume same CRS as vector data

    try:
        bbox_in_ref = _bbox_to_crs(bounds, raster_crs, ref_crs)
    except Exception as exc:
        return f"CRS transform failed for '{raster_path}': {exc}"

    candidate_idx = list(sindex.intersection(bbox_in_ref.bounds))
    if not candidate_idx:
        open(out_path, "w").close()
        return None

    candidates = all_vectors.iloc[candidate_idx].copy()
    candidates = candidates[candidates.geometry.intersects(bbox_in_ref)].copy()
    if candidates.empty:
        open(out_path, "w").close()
        return None

    # Fix any invalid geometries before intersection (self-intersections in
    # source data cause GEOSException / TopologyException).
    try:
        from shapely.validation import make_valid as _make_valid

        candidates["geometry"] = candidates.geometry.apply(_make_valid)
    except ImportError:
        candidates["geometry"] = candidates.geometry.buffer(0)

    candidates["geometry"] = candidates.geometry.intersection(bbox_in_ref)
    candidates = candidates[~candidates.geometry.is_empty].copy()

    if ref_crs != raster_crs:
        try:
            candidates = candidates.to_crs(raster_crs)
        except Exception as exc:
            return f"Re-projection failed for '{raster_path}': {exc}"

    lines = []
    for _, row in candidates.iterrows():
        cls_name = str(row["class"])
        cls_idx = class_to_idx.get(cls_name, 0)

        for poly in _iter_polygons(row.geometry):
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
            lines.append(f"{cls_idx} {flat}")

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))
        if lines:
            fh.write("\n")

    return None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
    """Yield individual Polygon objects from a Polygon or MultiPolygon.
    GeometryCollection parts that are not Polygon/MultiPolygon are ignored.
    """
    from shapely.geometry import Polygon, MultiPolygon, GeometryCollection

    if isinstance(geom, Polygon):
        yield geom
    elif isinstance(geom, MultiPolygon):
        for part in geom.geoms:
            yield part
    elif isinstance(geom, GeometryCollection):
        for sub in geom.geoms:
            yield from _iter_polygons(sub)


def _polygon_to_simple_ring(poly):
    """Convert a Polygon (possibly with interior holes) to a flat coordinate
    list representing a single closed ring, using the *bridge-cut* technique.

    For each hole the algorithm:
      1. Finds the closest vertex pair (exterior vertex ↔ hole vertex).
      2. Inserts the hole ring into the exterior ring at that point, tracing
         the hole and returning to the same exterior vertex.

    The resulting ring, rendered with the **even-odd fill rule** (used by both
    OpenCV ``fillPoly`` and Qt ``QPainterPath.OddEvenFill``), correctly leaves
    the hole areas empty — they are crossed by the boundary an even number of
    times.

    Returns a list of (x, y) tuples (open ring — no closing duplicate).
    """
    ext_coords = list(poly.exterior.coords)[:-1]  # drop closing duplicate

    for interior in poly.interiors:
        int_coords = list(interior.coords)[:-1]  # drop closing duplicate

        # Find the closest vertex pair between current exterior and this hole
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

        # Rotate the hole ring so it starts at the closest vertex
        int_rot = int_coords[best_ii:] + int_coords[:best_ii]

        # Stitch: ext[0..ei] → hole_ring → hole_start (close bridge) → ext[ei..]
        # The bridge entry (ext[ei] → int_rot[0]) and bridge exit
        # (int_rot[0] → ext[ei]) are the reverse of each other; with even-odd
        # fill they cancel out, leaving the hole interior correctly unfilled.
        ext_coords = (
            ext_coords[: best_ei + 1]
            + int_rot
            + [int_rot[0]]  # return to hole-entry = bridge exit
            + ext_coords[best_ei:]
        )

    return ext_coords


def _geo_to_norm(coords, left, bottom, right, top):
    """Convert geographic ring coordinates to normalised [0,1] image coords.

    The Y axis is flipped: geographic top → image y=0, bottom → y=1.
    """
    w = right - left
    h = top - bottom
    result = []
    for x, y in coords:
        nx = max(0.0, min(1.0, (x - left) / w))
        ny = max(0.0, min(1.0, (top - y) / h))
        result.append((nx, ny))
    # Remove closing duplicate (rings are closed: first == last)
    if len(result) > 1 and result[0] == result[-1]:
        result = result[:-1]
    return result
