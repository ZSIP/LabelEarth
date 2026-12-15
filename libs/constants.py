SETTING_RECENT_FILES = "recentFiles"
SETTING_WIN_SIZE = "window/size"
SETTING_WIN_POSE = "window/position"
SETTING_LINE_COLOR = "line/color"
SETTING_FILL_COLOR = "fill/color"
SETTING_LAST_PROJECT = "lastProject"
SETTING_CLASS_COLORS = "class/colors"
DEFAULT_ENCODING = "utf-8"
TXT_EXT = ".txt"

# Raster formats handled everywhere in labelEarth: the GUI file list, channel
# matching, exporters and converters. The processing library reads all of them
# with rasterio/GDAL; the GUI decodes GEO_EXTENSIONS with rasterio and the rest
# with Qt. Use the helpers in libs.image_files rather than this tuple directly.
IMAGE_EXTENSIONS = (".tif", ".tiff", ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".asc", ".img", ".jp2")

# Formats Qt cannot decode reliably (float GeoTIFF, ASCII grid, ERDAS Imagine,
# JPEG 2000): the GUI opens them with rasterio.
GEO_EXTENSIONS = (".tif", ".tiff", ".asc", ".img", ".jp2")

# Vector formats accepted by the vector → YOLO converters
VECTOR_EXTENSIONS = (".gpkg", ".geojson", ".json", ".shp")

# World-file extensions per image extension; the first one is used when writing.
# A generic ``.wld`` file is accepted for every format when reading.
WORLD_FILE_EXTENSIONS = {
    ".png": (".pgw", ".pngw"),
    ".jpg": (".jgw", ".jpgw"),
    ".jpeg": (".jgw", ".jpgw"),
    ".tif": (".tfw",),
    ".tiff": (".tfw",),
    ".bmp": (".bpw",),
    ".gif": (".gfw",),
}
