"""Fast vector attribute discovery shared by the YOLO converters."""

import logging
import os

from libs.constants import VECTOR_EXTENSIONS
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import List, Tuple

logger = logging.getLogger(__name__)

_NUMERIC_DTYPE_PREFIXES = ("int", "uint", "float", "bool")


def _read_gpkg_schema(path: str) -> Tuple[List[str], List[str]]:
    """Read column declarations without GDAL's potentially expensive feature count."""
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        layer = db.execute(
            "SELECT table_name FROM gpkg_contents WHERE data_type = 'features' LIMIT 1"
        ).fetchone()
        if layer is None:
            layer = db.execute(
                "SELECT table_name FROM gpkg_contents WHERE data_type = 'attributes' LIMIT 1"
            ).fetchone()
        if layer is None:
            raise ValueError(f"No vector layers found in '{path}'")
        geometry_columns = {
            row[0] for row in db.execute(
                "SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?",
                (layer[0],),
            )
        }
        quoted_table = '"' + layer[0].replace('"', '""') + '"'
        columns = db.execute(f"PRAGMA table_info({quoted_table})").fetchall()

    fields, dtypes = [], []
    for _, name, sql_type, _, _, primary_key in columns:
        if primary_key or name in geometry_columns:
            continue
        sql_type = sql_type.upper().split("(")[0].strip()
        if sql_type == "BOOLEAN":
            dtype = "bool"
        elif sql_type in ("TINYINT", "SMALLINT", "MEDIUMINT", "INT", "INTEGER", "BIGINT"):
            dtype = "int64"
        elif sql_type in ("FLOAT", "DOUBLE", "REAL"):
            dtype = "float64"
        else:
            dtype = "object"
        fields.append(name)
        dtypes.append(dtype)
    return fields, dtypes


def _read_vector_schema(path: str) -> Tuple[List[str], List[str]]:
    """Return (field_names, dtype_strings) without loading feature data.

    GeoPackages use SQLite metadata directly: GDAL may otherwise count all
    features even during ``read_info``. Other formats use pyogrio when available,
    falling back to reading a single row with geopandas.
    """
    if os.path.splitext(path)[1].lower() == ".gpkg":
        return _read_gpkg_schema(path)
    try:
        import pyogrio
    except ImportError:
        import geopandas as gpd

        gdf = gpd.read_file(path, rows=1)
        cols = [c for c in gdf.columns if c != "geometry"]
        return cols, [str(gdf[c].dtype) for c in cols]
    info = pyogrio.read_info(path)
    return list(info["fields"]), [str(d) for d in info["dtypes"]]


def get_attribute_choices(vector_dir: str) -> Tuple[List[str], List[str]]:
    """Return (numeric_fields, all_fields) from one schema read.

    Read errors propagate so the caller can report them to the user.
    """
    vec_files = sorted(
        os.path.join(vector_dir, f)
        for f in os.listdir(vector_dir)
        if os.path.splitext(f)[1].lower() in VECTOR_EXTENSIONS
    )
    if not vec_files:
        return [], []
    fields, dtypes = _read_vector_schema(vec_files[0])
    numeric = sorted(
        f for f, dt in zip(fields, dtypes) if dt.startswith(_NUMERIC_DTYPE_PREFIXES)
    )
    return numeric, sorted(fields)


def get_available_numeric_attributes(vector_dir: str) -> List[str]:
    """Return sorted numeric columns of the first vector file, logging read errors."""
    try:
        numeric, _ = get_attribute_choices(vector_dir)
        return numeric
    except Exception as exc:
        logger.warning("Cannot read vector attributes: %s", exc)
        return []


def get_available_class_attributes(vector_dir: str) -> List[str]:
    """Return sorted non-geometry columns of the first file, logging read errors."""
    try:
        _, fields = get_attribute_choices(vector_dir)
        return fields
    except Exception as exc:
        logger.warning("Cannot read vector attributes: %s", exc)
        return []
