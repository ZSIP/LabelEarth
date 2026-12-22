# LabelEarth

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25337200.svg)](https://doi.org/10.5281/zenodo.25337200)

LabelEarth is a Python tool for annotating satellite and aerial orthophoto imagery with **oriented bounding boxes (OBB)** and **segmentation polygons** in YOLO format, and exports them as YOLO labels or as class-index masks for semantic segmentation.

It provides both a full graphical user interface (GUI) built on PySide6 (Qt 6) and a **headless Python library** (`labelearth_core`) that can be used without a display server in batch pipelines, notebooks, or custom applications.

LabelEarth is developed as a substantially extended fork of [labelImg by Tzutalin](https://github.com/tzutalin/labelImg) (MIT License). Key additions include: project-based dataset management with a review workflow (each image is marked as viewed, modified or rejected), multi-channel image support (RGB + DSM/DTM/NIR), bidirectional conversion between GIS vector data (polygons, lines, points) and YOLO labels, SAM2 and SAM-HQ AI-assisted segmentation, geospatial raster and vector I/O, tile export, and a fully decoupled processing library.

---

## Documentation

Full documentation is located in the [`docs/`](docs/) directory:

| File | Contents |
|------|----------|
| [`docs/USER_MANUAL.md`](docs/USER_MANUAL.md) | Complete user manual |
| [`docs/QUICK_REFERENCE.md`](docs/QUICK_REFERENCE.md) | Developer quick reference: package layout, installation variants, core API |
| [`docs/WSL2_X11_Troubleshooting.md`](docs/WSL2_X11_Troubleshooting.md) | Running the GUI under WSL2 (WSLg or an X server) and fixing Qt/X11 display errors |
| [`modules/README.md`](modules/README.md) | Layout of the GUI code (`modules/`, `gui/`, `actions/`) |

---

## Table of Contents

1. [Requirements](#requirements)
2. [Installation](#installation)
   - [GUI application](#gui-application)
   - [Headless library only](#headless-library-only)
3. [GUI Usage](#gui-usage)
   - [Creating a project](#creating-a-project)
   - [Annotation modes](#annotation-modes)
   - [Keyboard shortcuts](#keyboard-shortcuts)
   - [File list filtering](#file-list-filtering)
   - [Export](#export)
4. [Library Usage](#library-usage)
   - [Reading and writing YOLO OBB files](#reading-and-writing-yolo-obb-files)
   - [Reading and writing segmentation files](#reading-and-writing-segmentation-files)
   - [Converting annotation formats](#converting-annotation-formats)
   - [Exporting annotations](#exporting-annotations)
   - [Exporting images and tiles](#exporting-images-and-tiles)
   - [Converting vector polygons to YOLO labels](#converting-vector-polygons-to-yolo-labels)
   - [Converting vector lines to YOLO labels](#converting-vector-lines-to-yolo-labels)
   - [Converting vector points to YOLO labels](#converting-vector-points-to-yolo-labels)
   - [Re-buffering line labels](#re-buffering-line-labels)
   - [Converting YOLO labels back to vector polygons](#converting-yolo-labels-back-to-vector-polygons)
   - [Batch preliminary segmentation (SAM2)](#batch-preliminary-segmentation-sam2)
   - [Project model](#project-model)
   - [Status tracking](#status-tracking)
5. [SAM2 / SAM-HQ weights](#sam2--sam-hq-weights)
6. [Running the tests](#running-the-tests)
7. [License](#license)
8. [Citation](#citation)

---

## Requirements

| Component | Minimum version | Notes |
|-----------|----------------|-------|
| Python | 3.10 | tested on 3.10, 3.11 and 3.12 (CI) |
| numpy | 1.24 | |
| rasterio | 1.3 | GeoTIFF / ASC raster I/O |
| PySide6-Essentials | 6.8 | GUI only (Qt 6) |
| geopandas | 0.14 | geospatial conversion, export |
| shapely | 2.0 | |
| pyproj | 3.6 | |
| opencv-python-headless | 4.8 | annotation conversion, segmentation |
| Pillow | 9.0 | image export |
| torch ≥ 2.5.1 + torchvision | optional | SAM2 / SAM-HQ segmentation modes |
| SAM2, segment-anything-hq, timm | optional | SAM2 / SAM-HQ models |
| huggingface_hub | optional | automatic model weight download |
| **git** | **2.x** | **clone the repository; required by `-Sam` on Windows to install SAM2** |

---

## Installation

### Automated installation (recommended)

> **Prerequisite — git:** git must be installed before you run any installer.
> On Linux / WSL2 it is usually pre-installed. On Windows, download
> [Git for Windows](https://git-scm.com/download/win) and install it first.
> The Windows installer (`install_windows.ps1`) will attempt to install git
> automatically via `winget` if it is missing and `-Sam` is used, but having
> it in place from the start avoids any interruption.

Two installer scripts are provided — choose the one that matches your platform:

#### Linux / WSL2

```bash
# Clone the repository
git clone https://github.com/ZSIP/LabelEarth.git
cd LabelEarth

# Run the installer (XCB/X11 libs, Python 3.12 if no Python >= 3.10 is found, venv, all packages)
bash install_linux.sh

# Launch
./launch_labelearth.sh
```

Optional flags:

| Flag | Effect |
|------|--------|
| `--sam` | Also install SAM2 + SAM-HQ AI segmentation support |
| `--cpu-only` | Use CPU-only PyTorch (implies `--sam`, no CUDA required) |
| `--torch-index=IDX` | Force the PyTorch build: `cpu`, `cu126`, `cu128` or `cu130` (implies `--sam`) |
| `--skip-sys` | Skip system package installation (apt/dnf/zypper step) |
| `--clean` | Delete and recreate `labelEarth_env/` (by default it is reused) |

```bash
bash install_linux.sh --sam          # GUI + SAM2/SAM-HQ (CUDA build if an NVIDIA GPU is found)
bash install_linux.sh --cpu-only     # GUI + SAM2/SAM-HQ, CPU-only
```

With `--sam` the PyTorch build is chosen from `nvidia-smi`: the NVIDIA driver
must support CUDA 12.6 or newer (the CUDA toolkit / `nvcc` is not needed —
PyTorch wheels bundle the CUDA runtime). Without a GPU, or with an older
driver, CPU-only PyTorch is installed.

> **WSL2 note:** On Windows 11 (WSLg) the GUI opens without any extra setup. Without WSLg, an X11 server (e.g. VcXsrv) must be running on Windows before launching the GUI; `launch_labelearth.sh` then points `DISPLAY` at the Windows host. See [docs/WSL2_X11_Troubleshooting.md](docs/WSL2_X11_Troubleshooting.md).

#### Windows (native)

Run the PowerShell installer from the repository root. If no Python 3.10 or newer is found, Python 3.12 is installed automatically via `winget` (or downloaded from python.org if `winget` is not available).

> **git required:** git must already be on `PATH`. Install [Git for Windows](https://git-scm.com/download/win) before running the script.
> (When `-Sam` is passed the script also tries to install git via `winget` if it is missing, but it cannot clone the repository without git being present from the start.)

```powershell
# Clone the repository
git clone https://github.com/ZSIP/LabelEarth.git
cd LabelEarth

# Run the installer (Admin NOT required)
powershell -ExecutionPolicy Bypass -File install_windows.ps1

# Launch
.\launch_labelearth.bat
```

Optional flags:

| Flag | Effect |
|------|--------|
| `-Sam` | Also install SAM2 + SAM-HQ AI segmentation support (CUDA build if an NVIDIA GPU is found) |
| `-CpuOnly` | CPU-only PyTorch (implies `-Sam`) |
| `-TorchIndex IDX` | Force the PyTorch build: `cpu`, `cu126`, `cu128` or `cu130` (implies `-Sam`) |
| `-SkipPython` | Do not install Python; use an existing Python >= 3.10 only |
| `-Clean` | Delete and recreate `labelEarth_env\` (by default it is reused) |

```powershell
powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam
powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam -CpuOnly
```

> On native Windows, PySide6 uses the Windows platform plugin — no X11 server is required.

---

### Manual installation

<details>
<summary>Click to expand manual steps</summary>

#### GUI application

```bash
# 1. Clone the repository
git clone https://github.com/ZSIP/LabelEarth.git
cd LabelEarth

# 2. Create and activate a virtual environment (Python 3.10+ required)
python3 -m venv labelEarth_env
source labelEarth_env/bin/activate   # Windows: labelEarth_env\Scripts\activate

# 3. Install all GUI dependencies
pip install -e ".[gui]"

# 4. Compile the Qt resources (icons, UI strings).
#    Optional: if resources.py is missing, LabelEarth builds it on first start.
pyside6-rcc -o resources.py resources.qrc

# 5. Launch
python labelEarth.py        # or: labelearth
```

Without arguments the last opened project is restored. A project file can also
be given on the command line: `python labelEarth.py path/to/project.lbproj`.

On Linux / WSL2 where Qt cannot find a display, set the platform plugin before
launching:

```bash
export QT_QPA_PLATFORM=xcb
python labelEarth.py
```

#### Optional: AI-assisted segmentation (SAM2 / SAM-HQ)

```bash
# 1. PyTorch — pick the build for your hardware (cpu, cu126, cu128, cu130),
#    see https://pytorch.org/get-started/locally/
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu

# 2. SAM2 from Meta (not on PyPI), built against the PyTorch installed above;
#    SAM2_BUILD_CUDA=0 skips its optional CUDA extension (Windows: set SAM2_BUILD_CUDA=0)
SAM2_BUILD_CUDA=0 pip install --no-build-isolation \
    "git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4"

# 3. SAM-HQ, timm and huggingface_hub
pip install -e ".[gui,sam]"
```

Model weights are downloaded automatically on first use from Hugging Face Hub (see [SAM2 / SAM-HQ weights](#sam2--sam-hq-weights)).

</details>

---

### Headless library only

If you only need the processing library without the GUI:

```bash
pip install -e ".[geo]"
```

Or for minimal install (OBB / segmentation IO only, no geospatial dependencies):

```bash
pip install -e .
```

Import the public API:

```python
import labelearth_core
```

---

## GUI Usage

### Creating a project

1. Go to **File → New Project** and fill in:
   - **Label type**: OBB or Segmentation
   - **Classes**: list of class names
   - **Channels**: main RGB directory plus optional auxiliary channels (DSM, DTM, NIR, …)
   - **Labels directory**: where annotation `.txt` files will be saved
2. The project is saved as a `.lbproj` JSON file; re-open with **File → Open Project**.

### Annotation modes

| Mode | Button / Key | Description |
|------|-------------|-------------|
| OBB (oriented bounding box) | `R` | Two clicks at opposite corners draw a rectangle, which can then be rotated and scaled; `Shift` (Edge mode) draws one edge first and then the width |
| Segmentation polygon | `P` | Draw a free polygon (click to add vertices, double-click to close) |
| Freehand | `F` | Drag with the left mouse button to draw the outline; the polygon is simplified automatically |
| Brush | `B` | Paint a mask with a circular brush; it is converted to a polygon when done |
| Auto-segment (GrabCut / SAM2) | `A` | Rectangle-prompted GrabCut or SAM2 segmentation (method chosen in the top toolbar) |
| SAM2 Segment (direct) | `M` | Rectangle-prompted SAM2 / SAM-HQ segmentation, no method switch needed |
| Edit / Select | `Ctrl+J` | Move or edit existing shapes |
| Measure | `U` | Measure length or area (metres for georeferenced images, pixels otherwise); nothing is saved |

`P`, `F`, `B`, `A`, `M` and vertex editing are available only in segmentation projects. In OBB projects a rectangle is edited as a whole: drag it to move, drag a corner to scale (`Ctrl`: symmetric), or drag a corner with the right mouse button to rotate.

### Keyboard shortcuts

| Key | Action |
|-----|--------|
| `R` | Create OBB annotation |
| `P` | Create segmentation polygon |
| `→` | Next image |
| `←` | Previous image |
| `S` / `Ctrl+S` | Save annotations |
| `Del` | Delete selected shape |
| `Ctrl+Z` / `Ctrl+Y` | Undo / Redo |
| `Ctrl+D` | Duplicate selected shape |
| `Ctrl++` / `Ctrl+-` | Zoom in / out |
| `X` | Toggle rejected flag for current image |

To copy a shape's normalised coordinates to the clipboard, select it in the **Labels** list and press `Ctrl+C` (or right-click it and choose **Copy coords**).

See [docs/USER_MANUAL.md § 16](docs/USER_MANUAL.md#16-keyboard-shortcuts--full-reference) for the complete shortcut reference.

### File list filtering

The **File List** panel (right side) has three filter drop-downs:

- **Rejected** — *All files* / *Show rejected only* / *Hide rejected*
- **Modified** — *All files* / *Show modified only* / *Hide modified*
- **Viewed** — *All files* / *Show viewed only* / *Hide viewed*

Navigation with the arrow keys and toolbar buttons respects the active filter:
only visible (non-filtered) images are cycled through.

### Export

All export functions are in the **File** menu:

| Menu item | Description |
|-----------|-------------|
| Export annotation results… | Batch-export labels as OBB / polygon / raster masks |
| Export channels… | Resample and export image channels (PNG / JPG / NPY / GeoTIFF) |
| Export tiles… | Slice images and masks into fixed-size tiles (segmentation projects only) |
| Export stat as CSV… | Save annotation status spreadsheet |
| Convert YOLO labels format (from files) | Batch-convert OBB ↔ segmentation from a source directory to an output directory |
| Convert polygons to YOLO labels (from files) | Convert GIS polygon vector layers to YOLO segmentation labels |
| Convert lines to YOLO labels (from files) | Convert GIS line/road layers to YOLO segmentation labels; writes `.lblines.json` sidecars for re-buffering |
| Convert points to YOLO labels (from files) | Convert GIS point layers to YOLO segmentation labels (circle or square buffer) |
| Convert YOLO labels to spatial polygons (from files) | Convert YOLO labels (segmentation or OBB) back to a single georeferenced vector file (GeoPackage / GeoJSON); objects split between tiles are merged |
| Preliminary segmentation (SAM2, from files)… | Batch automatic SAM2 segmentation of a raster directory; assembles multiple passes (classes) into one `.seg.txt` per raster |

---

## Library Usage

All headless functionality is available through the `labelearth_core` package.

### Reading and writing YOLO OBB files

```python
from labelearth_core import YOLOOBBWriter, YoloOBBReader

# --- Write ---
writer = YOLOOBBWriter(filename="tile_001", imgSize=(1024, 1024, 3))
# Add a bounding box: four corner points in pixel coordinates
writer.addShape(
    label="building",
    points=[(100, 50), (300, 50), (300, 200), (100, 200)],
)
writer.save(targetFile="labels/tile_001.txt", classList=["building", "road"])

# --- Read ---
# `image` gives the image size needed to de-normalise the coordinates:
# a QImage in the GUI, or a (height, width[, channels]) tuple in headless use.
reader = YoloOBBReader("labels/tile_001.txt", image=(1024, 1024, 3))
# shapes: list of (label, [(x1, y1), …, (x4, y4)], line_color, fill_color) —
# the same layout as YoloSegReader.getShapes()
for label, corners, *_ in reader.getShapes():
    print(label, corners)   # 4 corners in pixel coordinates
```

Coordinates follow the standard YOLO convention: normalised value = pixel
coordinate / image size (0 = left/top image edge, 1 = right/bottom edge).

### Reading and writing segmentation files

```python
from labelearth_core import YoloSegWriter, YoloSegReader, SEG_TXT_EXT

# --- Write ---
writer = YoloSegWriter(filename="tile_001", imgSize=(1024, 1024, 3))
writer.addShape(
    label="building",
    points=[(100, 50), (300, 50), (300, 200), (100, 200)],
)
writer.save(targetFile="labels/tile_001.seg.txt", classList=["building"])

# --- Read ---
reader = YoloSegReader("labels/tile_001.seg.txt", image=(1024, 1024, 3))
# shapes: list of (label, [(x, y), ...], line_color, fill_color)
for label, points, *_ in reader.getShapes():
    print(label, points)
```

### Converting annotation formats

```python
from labelearth_core import convert_directory

ok, errors = convert_directory(
    src_dir="labels/obb",
    dst_dir="labels/seg",
    mode="obb2seg",          # or "seg2obb"
    classes=["building", "road"],
    img_dir="images/rgb",    # optional: used to determine image size per file
)
print(f"Converted {ok} files; {len(errors)} errors")
```

### Exporting annotations

```python
from labelearth_core import Project, export_annotations

project = Project.load("my_dataset.lbproj")

ok, errors = export_annotations(
    project=project,
    output_dir="/data/export",
    target_resolution=0.5,     # raster masks only: ground units per pixel (0 = native)
    fmt="raster",              # "obb" | "polygon" | "raster"
)
print(f"Exported {ok} annotation files")
```

### Exporting images and tiles

```python
from labelearth_core import Project, export_channels, export_tiles

project = Project.load("my_dataset.lbproj")

# Resample and export all channels as PNG
export_channels(
    project=project,
    fmt="png",               # "png" | "jpg" | "npy" | "geotiff"
    output_dirs={"rgb": "/export/rgb", "dsm": "/export/dsm"},
    output_dir_geotiff="",
    target_channel="rgb",
    target_resolution=0,     # 0 = auto (native resolution)
)

# Slice into 512×512 tiles with class masks
export_tiles(
    project=project,
    tile_size=512,
    fmt="png",
    output_dirs={"rgb": "/tiles/rgb"},
    mask_dir="/tiles/masks",
    target_resolution=0,     # 0 = native resolution of the main channel
    min_overlap=0,           # minimum overlap of adjacent tiles (px); excess is spread evenly
)
```

### Converting vector polygons to YOLO labels

```python
from labelearth_core import polygon_to_yolo

ok, errors = polygon_to_yolo(
    raster_dir="/data/ortho",
    vector_dir="/data/vectors",    # .gpkg / .geojson / .shp
    output_dir="/data/labels",
    default_class="building",
    class_attr="class",            # vector column used as the label class (e.g. "RODZAJ" for BDOT10k)
)
print(f"Processed {ok} rasters; {len(errors)} errors")
```

### Converting vector lines to YOLO labels

Line features are buffered into strips of a configurable total width to produce polygon masks.
A `.lblines.json` sidecar is written alongside each `.seg.txt` so the buffer
width can be adjusted later without re-running the full conversion.

```python
from labelearth_core import line_to_yolo

ok, errors = line_to_yolo(
    raster_dir="/data/ortho",
    vector_dir="/data/vectors",    # .gpkg / .geojson / .shp with line geometries
    output_dir="/data/labels",
    default_class="road",
    class_attr="class",            # vector column used as the label class (e.g. "RODZAJ" for BDOT10k)
    default_width=5.0,             # total strip width in CRS units (e.g. metres)
    width_attr="road_width",       # optional: per-feature width attribute
)
print(f"Processed {ok} rasters; {len(errors)} errors")
```

### Converting vector points to YOLO labels

Point features are buffered by a configurable radius into circle or square polygons.

```python
from labelearth_core import point_to_yolo

ok, errors = point_to_yolo(
    raster_dir="/data/ortho",
    vector_dir="/data/vectors",    # .gpkg / .geojson / .shp with point geometries
    output_dir="/data/labels",
    default_class="tree",
    class_attr="class",            # vector column used as the label class (e.g. "RODZAJ" for BDOT10k)
    default_radius=2.5,            # buffer radius in CRS units (diameter = 2 × radius)
    radius_attr="crown_radius",    # optional: per-feature radius attribute
    buffer_shape="circle",         # "circle" (default) or "square"
)
print(f"Processed {ok} rasters; {len(errors)} errors")
```

### Re-buffering line labels

When road widths change or need adjustment, regenerate `.seg.txt` files directly from the `.lblines.json` sidecars without re-running the full vector conversion. The file is rebuilt from the stored centre lines only, so shapes drawn by hand and manual vertex edits are not kept (in the GUI use the **Line width** control instead, which changes one shape and keeps the rest):

```python
from labelearth_core import rebuffer_from_sidecar, read_sidecar, get_available_numeric_attributes

# List numeric attributes of the first vector file in a directory (width candidates);
# get_available_class_attributes lists all attributes (class candidates)
attrs = get_available_numeric_attributes("/data/vectors")
print(attrs)  # ['road_width', 'lanes', ...]

# Re-generate one .seg.txt from its sidecar with a new buffer width
rebuffer_from_sidecar(
    sidecar_path="/data/labels/tile_001.lblines.json",
    output_seg_path="/data/labels/tile_001.seg.txt",
    new_width=8.0,                 # new total strip width in CRS units
)
```

### Converting YOLO labels back to vector polygons

Convert a directory of YOLO labels (`.seg.txt`, or OBB `.txt` read as 4-vertex polygons) back into one georeferenced vector file. Each label file is matched with the raster of the same name, which supplies the affine transform and CRS. Same-class objects split between tiles are merged into one feature: polygons that overlap (tiles exported with overlap) and polygons that touch along a tile edge.

```python
from labelearth_core import probe_georef, yolo_to_vector, FORMAT_GPKG

info = probe_georef("/data/ortho")   # case 1: CRS + transform, 2: transform only, 3: none
print(info["message"])

ok, errors = yolo_to_vector(
    labels_dir="/data/labels",     # .seg.txt / .txt files and classes.txt
    raster_dir="/data/ortho",
    output_path="/data/roads.gpkg",
    output_format=FORMAT_GPKG,     # or FORMAT_GEOJSON
    crs_str=None,                  # fallback CRS (e.g. "EPSG:2180") for case 2
)
print(f"Converted {ok} label files; {len(errors)} errors")
```

Each feature has a `class` attribute (from `classes.txt`) and a `basename` attribute (the label file name).

### Batch preliminary segmentation (SAM2)

Run automatic SAM2 segmentation on a directory of rasters.  Multiple passes (each with its own model, parameters and class name) are merged into one `.seg.txt` per raster.

```python
from labelearth_core import preliminary_segment_batch

batch_items = [
    {
        "class_name": "building",
        "model_type": "hiera_b+",    # SAM2 model key
        "checkpoint": "",            # empty = auto-download from HF Hub
        "device": "auto",
        "points_per_side": 32,
        "pred_iou_thresh": 0.88,
        "stability_score_thresh": 0.95,
        "box_nms_thresh": 0.70,
        "min_mask_area_pct": 0.05,
        "max_mask_area_pct": 30.0,
        "crop_n_layers": 1,
        "simplification": 0.008,    # RDP epsilon as fraction of perimeter
        "max_masks_per_image": 0,   # 0 = unlimited
    },
    {
        "class_name": "road",
        "model_type": "hiera_b+",
        "checkpoint": "",
        "device": "auto",
        "points_per_side": 20,
        "pred_iou_thresh": 0.84,
        "stability_score_thresh": 0.90,
        "box_nms_thresh": 0.60,
        "min_mask_area_pct": 0.1,
        "max_mask_area_pct": 60.0,
        "crop_n_layers": 0,
        "simplification": 0.008,
        "max_masks_per_image": 0,
    },
]

ok, errors = preliminary_segment_batch(
    raster_dir="/data/ortho",
    output_dir="/data/labels",
    batch_items=batch_items,
)
print(f"Segmented {ok} rasters; {len(errors)} errors")
```

The GUI equivalent is **File → Preliminary Segmentation** which provides a batch editor with built-in presets (Large areas (fields), Buildings, Roads, Agricultural parcels, Crop strips).

### Project model

```python
from labelearth_core import Project, Channel

# Create a new project programmatically
project = Project()
project.label_type = "obb"
project.classes = ["building", "road", "vegetation"]
project.channels = [
    Channel(name="rgb",  path="/data/rgb"),
    Channel(name="dsm",  path="/data/dsm"),
]
project.labels_dir = "/data/labels"
project.save("my_dataset.lbproj")

# Load an existing project
project = Project.load("my_dataset.lbproj")
print(project.classes)
```

### Status tracking

```python
from labelearth_core import Project, StatTracker

project = Project.load("my_dataset.lbproj")
tracker = StatTracker.for_project(project, main_dir="/data/rgb")

print(tracker.get_stats())
# {'total': 1086, 'modified': 412, 'rejected': 23, 'seen': 680}

tracker.mark_modified("tile_001.png")
tracker.toggle_rejected("tile_002.png")
```

---

## SAM2 / SAM-HQ weights

Weight files (`.pt` / `.pth`) are **not** included in the repository due to their size.  They come from two sources:

| Group | Architecture | Source | License |
|-------|-------------|--------|---------|
| SAM 2.1 originals (`tiny` / `small` / `base plus` / `large`) | hiera_t–l | Fetched automatically by `SAM2ImagePredictor.from_pretrained()` from Meta's official HF repos (`facebook/sam2.1-hiera-*`). No manual step needed. | Apache 2.0 |
| SAM-HQ (`HQ-SAM B/L/H/tiny`) | vit_b/l/h/tiny | Downloaded automatically from [`lkeab/hq-sam`](https://huggingface.co/lkeab/hq-sam) into `weights/sam-hq/`. | Apache 2.0 |

### Pre-downloading SAM-HQ weights

To download the SAM-HQ weights before first use (useful for offline environments),
run in the activated environment (`huggingface_hub` comes with the `[sam]` extra):

```bash
# Download everything (~4.2 GB; skips files already present)
python download_weights.py

# Options:
python download_weights.py --models vit_b_hq vit_tiny_hq  # selected models only
python download_weights.py --force       # re-download even if files exist
```

| Model type | File | Size |
|------------|------|------|
| `vit_tiny_hq` | `sam_hq_vit_tiny.pth` | 43 MB |
| `vit_b_hq` | `sam_hq_vit_b.pth` | 379 MB |
| `vit_l_hq` | `sam_hq_vit_l.pth` | 1.3 GB |
| `vit_h_hq` | `sam_hq_vit_h.pth` | 2.6 GB |

### Using weights already on disk

In the GUI toolbar, set **Weights → local file** and browse to the `.pt` / `.pth` file.  This works for any SAM2 or SAM-HQ checkpoint regardless of origin.

### HF cache location

SAM 2.1 originals are cached in `~/.cache/huggingface/` by the `huggingface_hub` library.  Set the `HF_HOME` environment variable to change the location. SAM-HQ files are stored directly in `weights/sam-hq/` inside the project directory.

---

## Running the tests

```bash
pip install -e ".[gui,dev]"
QT_QPA_PLATFORM=offscreen python -m pytest -q
```

GitHub Actions runs the same suite on Python 3.10, 3.11 and 3.12 for every push and pull request (`.github/workflows/tests.yml`). `tests/test_docs_examples.py` checks that the API examples in this README match the library.

---

## License

[MIT License](LICENSE)

Copyright (c) 2015–Present Tzutalin (original [labelImg](https://github.com/tzutalin/labelImg))  
Copyright (c) 2024–Present Witold Maćków, West Pomeranian University of Technology in Szczecin

LabelEarth's own code is MIT-licensed. LabelEarth is based on [labelImg](https://github.com/tzutalin/labelImg) by Tzutalin, used under the MIT License; the labelImg copyright notice is kept in [LICENSE](LICENSE). It uses PySide6 and Qt 6 under the LGPL v3; a distribution that bundles them must meet the LGPL v3 terms. This repository does not include PySide6: the installers download it from PyPI.

Third-party material retains its own license. [NOTICE](NOTICE) lists the files derived from labelImg, the bundled icons and the full license texts.

**Bundled in this repository**

| Component | License |
|-----------|---------|
| labelImg (Tzutalin), original code of the derived files | MIT |
| [Lucide](https://lucide.dev) icons in `resources/icons/` (20 of 27 files; some derived from Feather) | ISC (Feather-derived icons also MIT) |

**Used at runtime (installed separately, not redistributed)**

| Component | License |
|-----------|---------|
| PySide6-Essentials (Qt for Python) and shiboken6 | LGPL v3, GPL v2 or GPL v3 / commercial (used here under the LGPL v3) |
| Qt 6 (bundled in the PySide6 wheels) | LGPL v3 |
| numpy, rasterio, geopandas, shapely | BSD 3-Clause |
| pyproj | MIT |
| opencv-python-headless | Apache 2.0 (OpenCV 4.5+) |
| Pillow | MIT-CMU (HPND) |
| torch, torchvision | BSD 3-Clause |
| SAM 2 (Meta AI) | Apache 2.0 |
| SAM-HQ (`segment-anything-hq`, SysCV) | Apache 2.0 |
| timm, huggingface_hub | Apache 2.0 |
| SAM 2.1 and SAM-HQ model weights (Hugging Face) | Apache 2.0 |

---

## Citation

If you use LabelEarth in your research, please cite the software.
Use the metadata in [CITATION.cff](CITATION.cff) (GitHub: "Cite this repository")
or the Zenodo DOI [10.5281/zenodo.25337200](https://doi.org/10.5281/zenodo.25337200),
which always resolves to the latest version.

```
@software{labelearth,
  author    = {Maćków, Witold},
  title     = {LabelEarth},
  publisher = {Zenodo},
  doi       = {10.5281/zenodo.25337200},
  url       = {https://github.com/ZSIP/LabelEarth}
}
```

Original labelImg:

```
Tzutalin. LabelImg. Git code (2015). https://github.com/tzutalin/labelImg
```