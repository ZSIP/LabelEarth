#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Convert YOLO segmentation labels (.seg.txt / .txt) to geospatial vector files.

For every label file in *labels_dir* the converter:
  1. Finds the matching raster in *raster_dir* (same stem, any image extension).
  2. Reads the raster's affine transform and CRS (embedded, world file, or .prj sidecar).
  3. Converts normalised YOLO polygon coordinates → geographic space.
  4. Collects the features of all label files.
  5. Merges same-class features that belong to one object split between
     tiles: polygons that overlap (tiles exported with overlap) and polygons
     that touch along a segment lying on a tile edge (adjacent tiles). The
     merged feature keeps the attributes of its first part.
  6. Writes a single GeoJSON or GeoPackage output file.

OBB label files (plain ``.txt``) are read as well: their four corners are
converted as a 4-vertex polygon.

Each output feature carries:
    class     – class name (from classes.txt in *labels_dir*, else "class_<idx>")
    basename  – label file stem (no extension)

Georef cases
------------
    1 – Raster has embedded CRS + non-trivial transform (e.g. GeoTIFF)
    2 – Transform available (world file or embedded) but no CRS — user must supply
    3 – No spatial reference at all — conversion not possible
"""

import logging
import os
from typing import Callable, List, Optional, Tuple

from libs.image_files import (
    ImageIndexes,
    find_sample_image,
    read_prj_crs,
    read_world_file,
)

logger = logging.getLogger(__name__)


FORMAT_GEOJSON = "GeoJSON"
FORMAT_GPKG = "GPKG"


# ---------------------------------------------------------------------------
# Georef probe
# ---------------------------------------------------------------------------


def probe_georef(raster_dir: str) -> dict:
    """Probe a sample raster in *raster_dir* for georeferencing capability.

    Returns a dict with keys:
        case    – 1, 2, or 3
        message – human-readable description
        crs     – pyproj.CRS or None  (populated for case 1)
    """
    sample = _find_sample_raster(raster_dir)
    if sample is None:
        return {"case": 3, "message": "No raster files found in the directory.", "crs": None}
    return _probe_file(sample)


def _probe_file(raster_path: str) -> dict:
    import rasterio

    try:
        with rasterio.open(raster_path) as ds:
            transform = ds.transform
            raw_crs = ds.crs
    except Exception as exc:
        return {"case": 3, "message": f"Cannot open raster: {exc}", "crs": None}

    has_transform = _is_geo_transform(transform)
    if not has_transform:
        has_transform = read_world_file(raster_path) is not None

    if not has_transform:
        return {
            "case": 3,
            "message": (
                "No spatial reference found. " "Conversion to a geospatial format is not possible."
            ),
            "crs": None,
        }

    valid_crs = _validate_crs(raw_crs)

    # Try .prj sidecar if embedded CRS is missing or invalid
    if valid_crs is None:
        valid_crs = read_prj_crs(raster_path)

    if valid_crs is not None:
        return {
            "case": 1,
            "message": f"Full georeferencing available — CRS: {_crs_label(valid_crs)}.",
            "crs": valid_crs,
        }

    return {
        "case": 2,
        "message": (
            "Spatial transform found, but no CRS. "
            "Please specify the coordinate reference system below."
        ),
        "crs": None,
    }


def _is_geo_transform(transform) -> bool:
    """Return True when the affine transform carries real geospatial information."""
    a, e, c, f = transform.a, transform.e, transform.c, transform.f
    return not (abs(a) == 1.0 and abs(e) == 1.0 and c == 0.0 and f == 0.0)


def _validate_crs(crs):
    if crs is None:
        return None
    try:
        from pyproj import CRS as _CRS

        return _CRS.from_user_input(crs)
    except Exception:
        return None


def _crs_label(crs) -> str:
    try:
        epsg = crs.to_epsg()
        if epsg:
            return f"EPSG:{epsg}"
        auth = crs.to_authority()
        if auth:
            return f"{auth[0]}:{auth[1]}"
    except Exception:
        pass
    return str(crs)[:60]


def _find_sample_raster(directory: str) -> Optional[str]:
    return find_sample_image(directory)


# ---------------------------------------------------------------------------
# Main conversion
# ---------------------------------------------------------------------------


def yolo_to_vector(
    labels_dir: str,
    raster_dir: str,
    output_path: str,
    output_format: str = FORMAT_GEOJSON,
    crs_str: Optional[str] = None,
    progress_cb: Optional[Callable[[int, int], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> Tuple[int, List[str]]:
    """Convert all YOLO label files in *labels_dir* to a single vector file.

    Parameters
    ----------
    labels_dir    : directory with .seg.txt / .txt label files
    raster_dir    : directory with corresponding rasters (for georeferencing)
    output_path   : output file path (.geojson or .gpkg)
    output_format : FORMAT_GEOJSON or FORMAT_GPKG
    crs_str       : fallback CRS string (e.g. 'EPSG:2180') for rasters without CRS
    progress_cb   : optional (done, total) callback
    should_cancel : optional callable returning True to abort

    Returns
    -------
    (ok_count, error_list)
    """
    import geopandas as gpd

    label_files = _find_label_files(labels_dir)
    if not label_files:
        return 0, ["No label files (.seg.txt / .txt) found in the specified directory."]

    class_names = _load_classes(labels_dir)
    total = len(label_files)
    ok = 0
    errors = []
    indexes = ImageIndexes()  # raster_dir is walked once, when first needed
    records = []
    output_crs = None

    for i, label_path in enumerate(label_files):
        if should_cancel and should_cancel():
            errors.append("Conversion cancelled by user.")
            break
        if progress_cb:
            progress_cb(i, total)

        stem = _label_stem(label_path)
        raster_path = _find_raster(raster_dir, stem, indexes)
        if raster_path is None:
            errors.append(f"No raster found for label '{os.path.basename(label_path)}'")
            continue

        try:
            transform, file_crs, width, height = _get_raster_georef(raster_path, crs_str)
        except Exception as exc:
            errors.append(f"Georef error for '{os.path.basename(raster_path)}': {exc}")
            continue

        if file_crs is None:
            errors.append(
                f"No CRS for '{os.path.basename(raster_path)}' "
                f"and no fallback CRS provided — skipping."
            )
            continue

        if output_crs is None:
            output_crs = file_crs

        try:
            polys = _parse_label_file(label_path, transform, width, height, class_names)
        except Exception as exc:
            errors.append(f"Parse error in '{os.path.basename(label_path)}': {exc}")
            continue

        for cls, geom, touches_border in polys:
            records.append(
                {
                    "class": cls,
                    "basename": stem,
                    "geometry": geom,
                    "touches_border": touches_border,
                }
            )
        ok += 1

    if progress_cb:
        progress_cb(total, total)

    if not records:
        return ok, errors + ["No polygon features found across all processed label files."]

    # Tiles may overlap or be exactly adjacent: merge same-class objects that are
    # either duplicated by overlapping tiles, or were cut in two by a tile edge.
    records = _merge_split_and_overlapping(records)

    gdf = gpd.GeoDataFrame(
        [
            {"class": r["class"], "basename": r["basename"], "geometry": r["geometry"]}
            for r in records
        ],
        crs=output_crs,
    )

    out_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(out_dir, exist_ok=True)
    try:
        if output_format == FORMAT_GEOJSON:
            gdf.to_file(output_path, driver="GeoJSON")
        else:
            layer = os.path.splitext(os.path.basename(output_path))[0]
            gdf.to_file(output_path, driver="GPKG", layer=layer)
    except Exception as exc:
        errors.append(f"Write error: {exc}")
        return ok, errors

    return ok, errors


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _find_label_files(labels_dir: str) -> List[str]:
    """Collect label files; .seg.txt takes precedence over .txt for the same stem."""
    seg, txt = {}, {}
    try:
        for f in sorted(os.listdir(labels_dir)):
            fl = f.lower()
            p = os.path.join(labels_dir, f)
            if fl.endswith(".seg.txt"):
                seg[f[:-8]] = p  # strip ".seg.txt" (8 chars)
            elif fl.endswith(".txt") and fl != "classes.txt":
                txt[os.path.splitext(f)[0]] = p
    except OSError:
        pass
    merged = {**txt, **seg}  # .seg.txt overrides .txt
    return sorted(merged.values())


def _label_stem(label_path: str) -> str:
    name = os.path.basename(label_path)
    return name[:-8] if name.lower().endswith(".seg.txt") else os.path.splitext(name)[0]


def _load_classes(labels_dir: str) -> dict:
    p = os.path.join(labels_dir, "classes.txt")
    if not os.path.isfile(p):
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            return {i: ln.strip() for i, ln in enumerate(f) if ln.strip()}
    except (OSError, ValueError) as exc:
        logger.warning("Cannot read %s, class names will be missing: %s", p, exc)
        return {}


def _find_raster(raster_dir: str, stem: str, indexes: ImageIndexes) -> Optional[str]:
    """Raster ``<stem>.<ext>`` under *raster_dir* (subdirectories included)."""
    return indexes[raster_dir].find_stem(stem)


def _get_raster_georef(raster_path: str, fallback_crs_str: Optional[str] = None):
    """Return (affine_transform, crs_or_None, width, height)."""
    import rasterio

    with rasterio.open(raster_path) as ds:
        transform = ds.transform
        raw_crs = ds.crs
        width = ds.width
        height = ds.height

    valid_crs = _validate_crs(raw_crs)

    # If rasterio did not pick up a world file, try manually
    if not _is_geo_transform(transform):
        wf = read_world_file(raster_path)
        if wf is not None:
            from affine import Affine

            # World file order: a, d, b, e, c, f
            a, d, b, e, c, f = wf
            transform = Affine(a, b, c, d, e, f)

    # Try .prj sidecar
    if valid_crs is None:
        valid_crs = read_prj_crs(raster_path)

    # User-supplied fallback
    if valid_crs is None and fallback_crs_str:
        valid_crs = _validate_crs(fallback_crs_str)

    return transform, valid_crs, width, height


def _parse_label_file(label_path, transform, width, height, class_names) -> list:
    """Return list of (class_name, Polygon, touches_border) from a YOLO segmentation label file.

    Expected line format: ``class_idx x1 y1 x2 y2 … xn yn``
    Coordinates are normalised [0, 1] relative to image width / height.
    Lines with fewer than 3 coordinate pairs are silently skipped.

    ``touches_border`` is True when the polygon has an edge running exactly along
    one of the tile's four borders (x=0, x=1, y=0 or y=1 in normalised space),
    i.e. the object may have been cut in two by the tiling grid.
    """
    from shapely.geometry import Polygon

    results = []
    with open(label_path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            parts = line.split()
            n = len(parts)
            # class_idx + at least 3 (x,y) pairs = 7 values minimum; count must be odd
            if n < 7 or (n - 1) % 2 != 0:
                continue
            try:
                cls_idx = int(parts[0])
                coords = [float(v) for v in parts[1:]]
            except ValueError:
                continue

            cls_name = class_names.get(cls_idx, f"class_{cls_idx}")

            # Normalised → pixel → geographic coordinates
            pts = []
            touches_border = False
            n_pts = len(coords) // 2
            for k in range(n_pts):
                j = k * 2
                nx1, ny1 = coords[j], coords[j + 1]
                j2 = ((k + 1) % n_pts) * 2
                nx2, ny2 = coords[j2], coords[j2 + 1]
                if _edge_on_tile_border(nx1, ny1, nx2, ny2):
                    touches_border = True

                px = nx1 * width
                py = ny1 * height
                # Affine forward transform: (c + a*px + b*py, f + d*px + e*py)
                gx = transform.c + px * transform.a + py * transform.b
                gy = transform.f + px * transform.d + py * transform.e
                pts.append((gx, gy))

            if len(pts) >= 3:
                results.append((cls_name, Polygon(pts), touches_border))

    return results


_BORDER_EPS = 1e-6


def _edge_on_tile_border(x1: float, y1: float, x2: float, y2: float) -> bool:
    """Return True when segment (x1,y1)-(x2,y2), in normalised [0,1] coords, runs
    along one of the tile's four borders (i.e. the object was clipped there)."""
    if abs(x1) < _BORDER_EPS and abs(x2) < _BORDER_EPS:
        return True
    if abs(x1 - 1.0) < _BORDER_EPS and abs(x2 - 1.0) < _BORDER_EPS:
        return True
    if abs(y1) < _BORDER_EPS and abs(y2) < _BORDER_EPS:
        return True
    if abs(y1 - 1.0) < _BORDER_EPS and abs(y2 - 1.0) < _BORDER_EPS:
        return True
    return False


def _merge_split_and_overlapping(records: List[dict]) -> List[dict]:
    """Merge features that are really the same object seen across tiles.

    Handles two cases (only ever merging features of the same class):
      * the tiles overlap and both captured the (whole or partial) object, so
        the two polygons overlap in space;
      * the tiles are exactly adjacent and the object was cut by the shared
        edge, so the two polygons touch along a segment that lies on a tile
        border rather than at a single point.

    The merged feature's attributes come from the first record added (earliest
    in *records*, i.e. the first one written to the database), and its
    geometry is the union of every part in the group.
    """
    from shapely.strtree import STRtree
    from shapely.ops import unary_union

    n = len(records)
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    geoms = [r["geometry"] for r in records]
    tree = STRtree(geoms)
    for i, geom in enumerate(geoms):
        for j in tree.query(geom):
            j = int(j)
            if j <= i or records[i]["class"] != records[j]["class"]:
                continue
            inter = geom.intersection(geoms[j])
            if inter.is_empty:
                continue
            if inter.area > 0:
                union(i, j)  # case 1: overlapping tiles capture the same object
            elif records[i]["touches_border"] and records[j]["touches_border"] and inter.length > 0:
                union(i, j)  # case 2: object cut in two by a shared tile edge

    groups: dict = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)

    merged = []
    for idxs in groups.values():
        idxs.sort()
        first = records[idxs[0]]
        if len(idxs) == 1:
            merged.append(first)
            continue
        merged.append(
            {
                "class": first["class"],
                "basename": first["basename"],
                "geometry": unary_union([records[i]["geometry"] for i in idxs]),
                "touches_border": first["touches_border"],
            }
        )
    return merged
