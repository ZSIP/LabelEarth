# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""labelEarth Core — headless annotation processing library.

This package exposes all data-processing functionality of labelEarth
without any dependency on Qt (PySide6) or a display server.  It can be used
in batch pipelines, Jupyter notebooks, cloud environments, or any
Python script that needs to read, write or convert geospatial annotation
files.

Quick-start
-----------
>>> from labelearth_core import YOLOOBBWriter, YoloOBBReader, Project
>>> from labelearth_core import convert_directory
>>> from labelearth_core import export_annotations
>>> from labelearth_core import export_tiles
>>> from labelearth_core import polygon_to_yolo, line_to_yolo, point_to_yolo
>>> from labelearth_core import yolo_to_vector, FORMAT_GEOJSON, FORMAT_GPKG

Full API reference
------------------
IO — YOLO OBB
    YOLOOBBWriter          write YOLO OBB annotation files (.txt)
    YoloOBBReader          read  YOLO OBB annotation files

IO — YOLO Segmentation
    YoloSegWriter          write YOLO segmentation files (.seg.txt)
    YoloSegReader          read  YOLO segmentation files
    SEG_TXT_EXT            file extension constant (.seg.txt)

Format conversion
    convert_directory      batch-convert a directory OBB↔segmentation

Annotation export
    export_annotations     export annotations to OBB / polygon / raster masks

Image & tile export
    export_channels        resample and export image channels (PNG/JPG/NPY/GeoTIFF)
    export_tiles           slice images + masks into fixed-size tiles

Geospatial conversion
    polygon_to_yolo         convert georeferenced vector polygons → YOLO labels
    line_to_yolo            convert georeferenced lines/multilines → YOLO labels + .lblines.json sidecars
    rebuffer_from_sidecar   re-generate .seg.txt from a .lblines.json sidecar with a new width
    read_sidecar            read a .lblines.json sidecar file
    point_to_yolo           convert georeferenced points → YOLO labels (circle / square buffer)
    get_available_numeric_attributes  numeric attributes of the first vector file
                            (candidates for a width / radius attribute)
    get_available_class_attributes    all attributes of the first vector file
                            (candidates for a class attribute)
    yolo_to_vector          convert YOLO labels → georeferenced vector files (GeoJSON / GeoPackage)
    probe_georef            probe raster directory for georeferencing capability
    FORMAT_GEOJSON          output format constant for GeoJSON
    FORMAT_GPKG             output format constant for GeoPackage

Preliminary segmentation
    preliminary_segment_batch  batch SAM2 automatic segmentation (needs the
                               optional ``sam`` dependencies at call time)

Project model
    Project                .lbproj project serialisation / deserialisation
    Channel                single image channel descriptor

Status tracking
    StatTracker            per-image annotation status (modified / rejected / viewed)

Exceptions
    ExportError            raised by export_channels on hard failure
    TileExportError        raised by export_tiles on hard failure
"""

# ---------------------------------------------------------------------------
# IO — YOLO OBB
# ---------------------------------------------------------------------------
from libs.yolo_obb_io import YOLOOBBWriter, YoloOBBReader

# ---------------------------------------------------------------------------
# IO — YOLO Segmentation / Polygon JSON
# ---------------------------------------------------------------------------
from libs.segmentation_io import (
    YoloSegWriter,
    YoloSegReader,
    SEG_TXT_EXT,
)

# ---------------------------------------------------------------------------
# Format conversion
# ---------------------------------------------------------------------------
from libs.annotation_converter import convert_directory

# ---------------------------------------------------------------------------
# Annotation export
# ---------------------------------------------------------------------------
from libs.annotation_exporter import export_annotations

# ---------------------------------------------------------------------------
# Image & tile export
# ---------------------------------------------------------------------------
from libs.image_exporter import export_channels, ExportError
from libs.tile_exporter import export_tiles, TileExportError

# ---------------------------------------------------------------------------
# Geospatial vector → YOLO labels
# ---------------------------------------------------------------------------
from libs.vector_to_yolo import polygon_to_yolo
from libs.line_to_yolo import line_to_yolo, rebuffer_from_sidecar, read_sidecar
from libs.point_to_yolo import point_to_yolo
from libs.vector_schema import (
    get_available_class_attributes,
    get_available_numeric_attributes,
)

# ---------------------------------------------------------------------------
# YOLO labels → Geospatial vector
# ---------------------------------------------------------------------------
from libs.yolo_to_vector import (
    yolo_to_vector,
    probe_georef,
    FORMAT_GEOJSON,
    FORMAT_GPKG,
)

# ---------------------------------------------------------------------------
# Preliminary segmentation (SAM2)
# ---------------------------------------------------------------------------
from libs.preliminary_seg import preliminary_segment_batch

# ---------------------------------------------------------------------------
# Project model
# ---------------------------------------------------------------------------
from libs.project import Project, Channel

# ---------------------------------------------------------------------------
# Status tracking
# ---------------------------------------------------------------------------
from libs.stat_tracker import StatTracker

# ---------------------------------------------------------------------------
# Package metadata
# ---------------------------------------------------------------------------
from libs.version import __version__

__all__ = [
    # OBB IO
    "YOLOOBBWriter",
    "YoloOBBReader",
    # Segmentation IO
    "YoloSegWriter",
    "YoloSegReader",
    "SEG_TXT_EXT",
    # Conversion
    "convert_directory",
    # Export
    "export_annotations",
    "export_channels",
    "ExportError",
    "export_tiles",
    "TileExportError",
    # Geospatial
    "polygon_to_yolo",
    "yolo_to_vector",
    "probe_georef",
    "FORMAT_GEOJSON",
    "FORMAT_GPKG",
    "line_to_yolo",
    "rebuffer_from_sidecar",
    "read_sidecar",
    "point_to_yolo",
    "get_available_numeric_attributes",
    "get_available_class_attributes",
    # Preliminary segmentation
    "preliminary_segment_batch",
    # Project
    "Project",
    "Channel",
    # Tracking
    "StatTracker",
    # Version
    "__version__",
]
