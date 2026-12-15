#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Convert georeferenced point/multipoint vector data to YOLO segmentation labels.

For every raster in *raster_dir* the converter:
  1. reads all vector files from *vector_dir* (gpkg / geojson / shp),
     reprojects them to a common CRS (that of the first file),
  2. clips point features to the raster footprint,
  3. applies a buffer of *radius* to each point to create a polygon
     (circle or axis-aligned square depending on *shape*),
  4. converts geographic coordinates to normalised image-space [0, 1],
  5. writes a YOLO segmentation .txt file to *output_dir*,
  6. writes classes.txt at the end.

Each vector feature must have a class attribute with the class name. By
default the attribute is named ``class``, but any column name can be used
(e.g. ``RODZAJ`` for BDOT10k data) via the *class_attr* parameter.
Missing / empty values are filled with *default_class*.

Buffer radius is taken from the *radius_attr* attribute of each feature when
specified; features without that attribute fall back to *default_radius*.
The ``radius`` is the half-width, so the resulting circle/square has a
diameter of ``2 * radius`` in CRS units.

Dependencies
------------
  geopandas, rasterio, shapely, pyproj
"""

import gc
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


DEFAULT_CLASS = "unknown"
DEFAULT_CLASS_ATTR = "class"
DEFAULT_RADIUS = 2.5  # CRS units (half-width → diameter = 5 m for EPSG:2180)

# Buffer shape constants
SHAPE_CIRCLE = "circle"
SHAPE_SQUARE = "square"

# Number of polygon vertices used to approximate a circle
_CIRCLE_RESOLUTION = 32


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def point_to_yolo(
    raster_dir: str,
    vector_dir: str,
    output_dir: str,
    default_class: str = DEFAULT_CLASS,
    class_attr: str = DEFAULT_CLASS_ATTR,
    default_radius: float = DEFAULT_RADIUS,
    radius_attr: Optional[str] = None,
    buffer_shape: str = SHAPE_CIRCLE,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    log_cb: Optional[Callable[[str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    n_workers: Optional[int] = None,
) -> Tuple[int, List[str]]:
    """Convert point/multipoint vector data to YOLO segmentation labels.

    Parameters
    ----------
    raster_dir     : directory containing raster files (tif / png / jpg …)
    vector_dir     : directory containing vector files (gpkg / geojson / shp)
    output_dir     : destination directory for .seg.txt + classes.txt
    default_class  : class name used when a feature has no value for *class_attr*
    class_attr     : name of the vector attribute holding the class name
                     (default: 'class'; e.g. use 'RODZAJ' for BDOT10k data)
    default_radius : buffer radius in CRS units; used when *radius_attr* is
                     None or when a feature has no valid value for that attribute
    radius_attr    : attribute name to read the buffer radius from (per feature),
                     or None to always use *default_radius*
    buffer_shape   : ``'circle'`` (default) or ``'square'``
    progress_cb    : optional callable(done: int, total: int) – thread-safe
    should_cancel  : optional callable returning True to abort
    n_workers      : parallel threads (default: min(cpu_count, 8))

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

        # Keep only point geometries
        all_vectors = all_vectors[
            all_vectors.geometry.geom_type.isin(["Point", "MultiPoint"])
        ].copy()
        if all_vectors.empty:
            return 0, errors + ["No Point/MultiPoint features found in vector data."]

        # Spatial index for fast clip-candidate lookup
        sindex = all_vectors.sindex

        # Deterministic class index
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
                default_radius,
                radius_attr,
                buffer_shape,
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
# Per-raster worker (internal)
# ---------------------------------------------------------------------------


def _make_polygon(point_geom, radius: float, shape: str):
    """Buffer a Point geometry into a polygon.

    Parameters
    ----------
    point_geom : shapely Point
    radius     : half-width in CRS units
    shape      : ``'circle'`` or ``'square'``
    """
    if shape == SHAPE_SQUARE:
        # axis-aligned square: join_style=2 (mitre) prevents rounding of corners
        return point_geom.buffer(radius, resolution=1, cap_style=3, join_style=2)
    else:
        # circle with _CIRCLE_RESOLUTION segments
        return point_geom.buffer(radius, resolution=_CIRCLE_RESOLUTION)


def _iter_polygons(geom):
    """Yield individual Polygon objects from a geometry (Polygon or Multi*)."""
    from shapely.geometry import MultiPolygon, Polygon

    if isinstance(geom, Polygon):
        yield geom
    elif isinstance(geom, MultiPolygon):
        yield from geom.geoms


def _polygon_to_simple_ring(poly) -> List[Tuple[float, float]]:
    """Return exterior ring coordinates of a Polygon, excluding the closing duplicate."""
    coords = list(poly.exterior.coords)
    if len(coords) > 1 and coords[0] == coords[-1]:
        coords = coords[:-1]
    return coords


def _geo_to_norm(
    ring: List[Tuple[float, float]],
    left: float,
    bottom: float,
    right: float,
    top: float,
) -> List[Tuple[float, float]]:
    """Convert geographic (x, y) ring to normalised [0, 1] image-space coords.

    Geographic origin: (left, top); x increases right, y increases down in image.
    """
    w = right - left
    h = top - bottom
    if w == 0 or h == 0:
        return []
    return [
        (
            max(0.0, min(1.0, (x - left) / w)),
            max(0.0, min(1.0, (top - y) / h)),
        )
        for x, y in ring
    ]


def _process_one_raster(
    raster_path: str,
    all_vectors,
    sindex,
    ref_crs,
    class_to_idx: Dict[str, int],
    output_dir: str,
    default_radius: float,
    radius_attr: Optional[str],
    buffer_shape: str,
) -> Optional[str]:
    """Process one raster: write .seg.txt.

    Returns None on success, or an error string on failure.
    Thread-safe: reads shared structures; writes only to its own output file.
    """
    import rasterio

    stem = os.path.splitext(os.path.basename(raster_path))[0]
    out_seg_path = os.path.join(output_dir, stem + SEG_EXT)

    try:
        with rasterio.open(raster_path) as ds:
            raster_crs = ds.crs
            bounds = ds.bounds
    except Exception as exc:
        return f"Cannot open raster '{raster_path}': {exc}"

    # PNG (and other formats) may have a world file for georeferencing but no
    # embedded CRS, or may have a malformed projection string that PyProj
    # cannot parse.  Try a .prj sidecar first; if absent or unreadable,
    # assume the raster is in the same CRS as the vector data.
    if not raster_crs:
        raster_crs = read_prj_crs(raster_path)
    if not raster_crs:
        raster_crs = ref_crs  # assume same CRS as vector data

    # Validate that PyProj can actually use the CRS (catches malformed
    # projection strings that rasterio accepts but PROJ rejects).
    try:
        from pyproj import CRS as _ProjCRS

        _ProjCRS.from_user_input(raster_crs)
    except Exception as exc:
        logger.warning(
            "Unusable CRS of %s (%s); assuming the CRS of the vector data", raster_path, exc
        )
        raster_crs = ref_crs

    try:
        from shapely.geometry import box

        raster_box = box(bounds.left, bounds.bottom, bounds.right, bounds.top)

        # Reproject raster footprint to vector CRS for spatial query
        if raster_crs != ref_crs:
            from pyproj import Transformer

            transformer = Transformer.from_crs(raster_crs, ref_crs, always_xy=True)
            corners = [
                transformer.transform(bounds.left, bounds.bottom),
                transformer.transform(bounds.right, bounds.top),
            ]
            query_box = box(
                min(c[0] for c in corners),
                min(c[1] for c in corners),
                max(c[0] for c in corners),
                max(c[1] for c in corners),
            )
        else:
            query_box = raster_box

        # Fast candidate selection via spatial index
        candidate_idx = list(sindex.intersection(query_box.bounds))
        if not candidate_idx:
            # No features intersect this raster — write empty file
            with open(out_seg_path, "w", encoding="utf-8") as fh:
                pass
            return None

        candidates = all_vectors.iloc[candidate_idx]

        # Reproject candidates to raster CRS if needed
        if candidates.crs != raster_crs:
            candidates = candidates.to_crs(raster_crs)

        left = bounds.left
        bottom = bounds.bottom
        right = bounds.right
        top = bounds.top

        seg_lines = []

        for _, row in candidates.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue

            label = str(row.get("class", DEFAULT_CLASS))
            cls_idx = class_to_idx.get(label, 0)

            # Resolve radius for this feature
            radius = default_radius
            if radius_attr and radius_attr in row.index:
                try:
                    v = float(row[radius_attr])
                    if v > 0:
                        radius = v
                except (TypeError, ValueError):
                    pass

            # Explode MultiPoint into individual Points
            from shapely.geometry import MultiPoint, Point

            points = []
            if isinstance(geom, Point):
                points = [geom]
            elif isinstance(geom, MultiPoint):
                points = list(geom.geoms)

            for pt in points:
                # Skip points outside the raster footprint
                if not raster_box.contains(pt):
                    continue

                poly = _make_polygon(pt, radius, buffer_shape)
                if poly is None or poly.is_empty:
                    continue

                for p in _iter_polygons(poly):
                    ring = _polygon_to_simple_ring(p)
                    coords = _geo_to_norm(ring, left, bottom, right, top)
                    if len(coords) < 3:
                        continue
                    flat = " ".join(f"{x:.6f} {y:.6f}" for x, y in coords)
                    seg_lines.append(f"{cls_idx} {flat}")

        with open(out_seg_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(seg_lines))
            if seg_lines:
                fh.write("\n")

        return None

    except Exception as exc:
        return f"Error processing '{raster_path}': {exc}"
