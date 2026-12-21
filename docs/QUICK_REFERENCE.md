# Quick Reference Card — LabelEarth

## 📋 File Structure

```
labelEarth/
├── labelEarth.py              ← Main window and entry point
├── download_weights.py        ← Pre-download SAM2 / SAM-HQ weights
├── pyproject.toml             ← Package metadata, dependencies and optional-dependency sets
├── resources.qrc              ← Qt resources (icons, UI strings); compiled to resources.py
├── install_linux.sh           ← Linux / WSL2 installer (system libs, venv, packages)
├── install_windows.ps1        ← Windows installer
├── launch_labelearth.sh       ← Linux / WSL2 launcher (venv, display setup, resources)
├── docs/                      ← USER_MANUAL.md, QUICK_REFERENCE.md, WSL2_X11_Troubleshooting.md, images/
├── tests/                     ← pytest suite (headless API, conversions, GUI pieces offscreen)
├── .github/workflows/tests.yml← CI: pytest on Python 3.10 / 3.11 / 3.12
├── labelearth_core/
│   └── __init__.py            ← Headless public API (re-exports from libs/)
├── libs/                      ← Processing library (no Qt; checked by tests/test_headless_core.py)
│   ├── yolo_obb_io.py         ← YOLO OBB read / write
│   ├── segmentation_io.py     ← YOLO segmentation read / write
│   ├── yolo_coords.py         ← Normalised coordinates, polygon filling, class-mask dtype
│   ├── annotation_converter.py← OBB ↔ segmentation batch conversion
│   ├── annotation_exporter.py ← Export to OBB / polygon / raster masks
│   ├── image_exporter.py      ← Channel resampling / PNG / NPY / GeoTIFF export
│   ├── tile_exporter.py       ← Fixed-size tile slicing
│   ├── vector_to_yolo.py      ← Polygon GIS vector → YOLO labels
│   ├── line_to_yolo.py        ← Line GIS vector → YOLO labels + .lblines.json
│   ├── point_to_yolo.py       ← Point GIS vector → YOLO labels
│   ├── yolo_to_vector.py      ← YOLO labels → GIS vector
│   ├── vector_schema.py       ← Attribute scanning of vector files
│   ├── preliminary_seg.py     ← Batch SAM2 automatic segmentation
│   ├── sam2_predictor.py      ← SAM2 / SAM-HQ wrapper (masks → (x, y) polygons)
│   ├── weight_downloader.py   ← HuggingFace weight download helper
│   ├── geo_reader.py          ← Raster reader (GeoTIFF, ASC …) → display RGBA array, geo metadata
│   ├── image_files.py         ← Image lookup (subdirectories included, ImageIndex), world files, .prj CRS
│   ├── project.py             ← Project serialisation (Channel, Project)
│   ├── stat_tracker.py        ← Per-image status (modified / rejected / viewed)
│   ├── settings.py            ← Persistent user settings
│   ├── constants.py           ← Shared constants, incl. supported image / vector extensions
│   └── version.py
├── gui/                       ← Reusable Qt components
│   ├── canvas.py              ← Drawing canvas widget
│   ├── shape.py               ← Shape classes (OBB, segmentation)
│   ├── history.py             ← Undo / redo stack
│   ├── label_tree_widget.py   ← Label list tree
│   ├── hashableQListWidgetItem.py ← Tree item used by the label list
│   ├── labelDialog.py         ← Class name input dialog
│   ├── histogram.py           ← Histogram computation and level adjustment on QImage
│   ├── histogram_widget.py    ← Histogram panel
│   ├── image_header.py        ← Image size probe, size limit and placeholder image
│   ├── qimage_utils.py        ← QImage ↔ numpy, geo raster → QImage
│   ├── toolBar.py, zoomWidget.py
│   ├── lib.py                 ← Qt helpers (icons, actions, class colours)
│   ├── stringBundle.py        ← UI strings
│   └── qt_resources.py        ← Builds / loads the compiled Qt resources
├── modules/                   ← Parts of the main window
│   ├── ui_setup.py            ← Widget layout
│   ├── image_operations.py    ← Channel switching, previews, image cache
│   ├── annotation_manager.py  ← Load / save annotations
│   ├── zoom_view.py           ← Zoom / scroll helpers
│   ├── dialogs.py             ← Generic dialogs
│   ├── file_operations.py     ← Open / save / navigation
│   ├── project_manager.py     ← Project open / save / recent
│   ├── project_dialogs.py     ← Project creation / edit dialogs
│   ├── status_manager.py      ← Review status (viewed / modified / rejected), progress, window title
│   ├── label_manager.py       ← Label list entries, shape area (Show area)
│   ├── class_colors_dialog.py ← Per-class colour editor
│   ├── export_dialog.py       ← Image channel export dialog
│   ├── export_annotations_dialog.py ← Annotation export dialog
│   ├── convert_annotations_dialog.py← OBB↔seg conversion dialog
│   ├── tile_export_dialog.py  ← Tile export dialog
│   ├── vector_to_yolo_dialog.py    ← Polygon → YOLO dialog
│   ├── line_to_yolo_dialog.py      ← Line → YOLO dialog (writes .lblines.json)
│   ├── point_to_yolo_dialog.py     ← Point → YOLO dialog
│   ├── yolo_to_vector_dialog.py    ← YOLO → vector dialog
│   ├── preliminary_seg_dialog.py   ← Batch SAM2 segmentation dialog
│   ├── vector_attribute_scanner.py ← Background attribute scan for the vector dialogs
│   └── task_worker.py         ← Background thread for the batch dialogs
└── actions/
    └── action_manager.py      ← QAction definitions
```

## 🚀 Quick Start

```bash
# 1. Activate the virtual environment
source labelEarth_env/bin/activate

# 2. Launch GUI (or ./launch_labelearth.sh, which also sets up the display)
python labelEarth.py

# Optional, only with the [sam] extras: pre-download SAM2 / SAM-HQ weights
# (otherwise they are downloaded automatically on first use)
python download_weights.py
```

## 🖥️ Key GUI Actions

| Action | Where |
|--------|-------|
| New / Open project | File → New Project / Open Project |
| Draw OBB | `R` |
| Draw segmentation polygon | `P` |
| Auto-segment (rectangle prompt, GrabCut/SAM2) | `A` |
| SAM2 Segment (direct, rectangle prompt) | `M` |
| Measure length/area | `U` |
| Next / Previous image | `→` / `←` |
| Save | `Ctrl+S` |
| Undo / Redo | `Ctrl+Z` / `Ctrl+Y` |
| Export annotations | File → Export annotation results… |
| Export tiles | File → Export tiles… |
| Convert polygons to YOLO labels | File → Convert polygons to YOLO labels (from files) |
| Convert lines to YOLO labels | File → Convert lines to YOLO labels (from files) |
| Convert points to YOLO labels | File → Convert points to YOLO labels (from files) |
| Convert YOLO labels to vector | File → Convert YOLO labels to spatial polygons (from files) |
| Batch SAM2 segmentation | File → Preliminary segmentation (SAM2, from files)… |

See [USER_MANUAL.md § 16](USER_MANUAL.md#16-keyboard-shortcuts--full-reference) for the complete shortcut reference.

## 📦 labelearth_core — headless API

```python
import labelearth_core as lec

# ── YOLO OBB ──────────────────────────────────────────────────────────────
w = lec.YOLOOBBWriter("labels/tile", imgSize=(1024, 1024, 3))
w.addShape(label="building", points=[(x1, y1), (x2, y2), (x3, y3), (x4, y4)])
w.save(targetFile="labels/tile.txt", classList=["building"])

# image = QImage (GUI) or (height, width[, channels]) tuple (headless)
shapes = lec.YoloOBBReader("labels/tile.txt", image=(1024, 1024, 3)).getShapes()
# → [(label, [(x1, y1), …, (x4, y4)], line_color, fill_color), …]

# ── YOLO Segmentation ─────────────────────────────────────────────────────
w = lec.YoloSegWriter("labels/tile", imgSize=(1024, 1024, 3))
w.addShape(label="building", points=[(x, y), …])
w.save(targetFile="labels/tile.seg.txt", classList=["building"])

shapes = lec.YoloSegReader("labels/tile.seg.txt", image=(1024, 1024, 3)).getShapes()
# → [(label, [(x, y), …], line_color, fill_color), …]

# ── Format conversion ─────────────────────────────────────────────────────
ok, errors = lec.convert_directory(src_dir, dst_dir, mode="obb2seg",
                                    classes=["building"], img_dir=None)

# ── Annotation / image / tile export ──────────────────────────────────────
ok, errors = lec.export_annotations(project, output_dir,
                                     target_resolution=0.5, fmt="raster")
lec.export_channels(project, fmt="png", output_dirs={…}, output_dir_geotiff="",
                    target_channel="rgb", target_resolution=0)
lec.export_tiles(project, tile_size=512, min_overlap=0, fmt="png",
                 output_dirs={…}, mask_dir="…", target_resolution=0)

# ── Geospatial vector → YOLO ──────────────────────────────────────────────
ok, errors = lec.polygon_to_yolo(raster_dir, vector_dir, output_dir,
                                  default_class="building",
                                  class_attr="class")     # e.g. "RODZAJ" for BDOT10k

ok, errors = lec.line_to_yolo(raster_dir, vector_dir, output_dir,
                               default_class="road",
                               class_attr="class",
                               default_width=5.0,      # total strip width, metres
                               width_attr="road_w")    # optional attribute

ok, errors = lec.point_to_yolo(raster_dir, vector_dir, output_dir,
                                default_class="tree",
                                class_attr="class",
                                default_radius=2.5,
                                buffer_shape="circle")     # or "square"

# ── Re-buffer lines (adjust road widths without re-converting) ────────────
# Rebuilds the whole .seg.txt from the stored centre lines (manual edits are not kept)
lec.rebuffer_from_sidecar("tile.lblines.json", "tile.seg.txt", new_width=8.0)
attrs = lec.get_available_numeric_attributes("/data/vectors")  # width / radius candidates
fields = lec.get_available_class_attributes("/data/vectors")   # class-attribute candidates

# ── YOLO → georeferenced vector ───────────────────────────────────────────
info = lec.probe_georef(raster_dir)   # {'case': 1|2|3, 'message': …, 'crs': …}
ok, errors = lec.yolo_to_vector(labels_dir, raster_dir, "out.gpkg",
                                output_format=lec.FORMAT_GPKG)  # merges objects split between tiles

# ── Project model ─────────────────────────────────────────────────────────
project = lec.Project.load("my_dataset.lbproj")
print(project.classes, project.label_type)

# ── Status tracking ───────────────────────────────────────────────────────
tracker = lec.StatTracker.for_project(project, main_dir="/data/rgb")
print(tracker.get_stats())   # {'total': …, 'modified': …, 'rejected': …, 'seen': …}
```

## ⚙️ Installation — dependency sets (pyproject.toml)

| Extra | Command | What's included |
|-------|---------|----------------|
| minimal (OBB/seg IO only) | `pip install -e .` | numpy, rasterio |
| headless geo | `pip install -e ".[geo]"` | + geopandas, shapely, pyproj, opencv, Pillow |
| GUI | `pip install -e ".[gui]"` | + PySide6 (everything in geo) |
| SAM2 / SAM-HQ | `pip install -e ".[sam]"` | + torch, torchvision, segment-anything-hq, timm, huggingface_hub |
| everything | `pip install -e ".[all]"` | all of the above |

SAM2 itself must be installed separately (not on PyPI), after PyTorch
(`install_linux.sh --sam` / `install_windows.ps1 -Sam` do all of this):
```bash
SAM2_BUILD_CUDA=0 pip install --no-build-isolation \
    "git+https://github.com/facebookresearch/sam2.git@2b90b9f5ceec907a1c18123530e92e794ad901a4"
```

## 🏋️ Weight Download

```bash
python download_weights.py               # download SAM-HQ weights (~4.2 GB)
python download_weights.py --models vit_b_hq vit_tiny_hq  # selected models only
python download_weights.py --force       # re-download even if files exist
```

| Group | Location |
|-------|---------|
| SAM 2.1 originals (tiny/small/base+/large) | `~/.cache/huggingface/` (auto) |
| SAM-HQ (vit_b/l/h/tiny) | `weights/sam-hq/` |

## 🧪 Smoke Tests

```bash
source labelEarth_env/bin/activate

# Core library
python -c "import labelearth_core; print(labelearth_core.__version__)"

# GUI imports
python -c "from PySide6.QtWidgets import QApplication; print('Qt OK')"

# Test suite (needs the [dev] extras: pip install -e ".[gui,dev]")
QT_QPA_PLATFORM=offscreen python -m pytest -q

# Run application
python labelEarth.py
```

## 📚 Documentation

| File | Contents |
|------|---------|
| [`README.md`](../README.md) | Overview, installation, API examples |
| [`USER_MANUAL.md`](USER_MANUAL.md) | Complete user manual (GUI and headless library) |
| `QUICK_REFERENCE.md` | This page |
| [`WSL2_X11_Troubleshooting.md`](WSL2_X11_Troubleshooting.md) | Running the GUI under WSL2 / X11, display errors |
| [`../modules/README.md`](../modules/README.md) | Layout of the GUI code |

---

**Last Updated**: 2026-12-14  
**Version**: 1.1.0
