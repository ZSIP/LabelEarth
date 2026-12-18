# GUI code layout

The main window of LabelEarth (`MainWindow` in `labelEarth.py`) is assembled from
mixins in `modules/`. Dialogs and background workers for the menu commands live
in the same package. Reusable Qt widgets are in `gui/`, and the QAction
definitions in `actions/`.

## Package layout

| Package | Contents | Needs Qt |
|---------|----------|----------|
| `libs/` | Processing library: label I/O, conversions, exporters, raster reading, SAM2 wrapper, project and settings | no |
| `labelearth_core/` | Public headless API (re-exports from `libs/`) | no |
| `gui/` | Reusable Qt components: canvas, shapes and undo history, label tree, histogram, toolbar, zoom, label dialog, Qt helpers | yes |
| `modules/` | Parts of the main window: mixins, menu dialogs, background workers | yes |
| `actions/` | QAction definitions (`action_manager.py`) | yes |

`libs/` must not import Qt (PySide6; checked by `tests/test_headless_core.py`), so
GUI code depends on `libs/`, never the other way round. The dialogs only collect
parameters; the work itself is done by `libs/` functions, run in a background
thread by `task_worker.py`.

## Main window mixins

```python
class MainWindow(QMainWindow, WindowMixin, ImageOperationsMixin,
                 AnnotationManagerMixin, ZoomViewMixin, DialogsMixin,
                 FileOperationsMixin, LabelManagerMixin,
                 ProjectManagerMixin, StatusManagerMixin):
```

`WindowMixin` (menus and toolbars) is defined in `labelEarth.py`; the others are below.

| Module | Class | Responsibility |
|--------|-------|----------------|
| `ui_setup.py` | `UISetup`, `ResizeEventFilter` | Creates the docks and widgets: label list, file list, information tabs, channel previews, canvas and scroll area |
| `image_operations.py` | `ImageOperationsMixin`, `ImageCache` | Image loading and preloading cache, switching between the project's channels, channel previews |
| `annotation_manager.py` | `AnnotationManagerMixin` | Loading and saving labels: YOLO OBB (`.txt`) and segmentation (`.seg.txt`), plus the `.lblines.json` line sidecars used by the *Line width* control |
| `zoom_view.py` | `ZoomViewMixin` | Zoom, fit window / fit width, scrolling, centring on a shape |
| `dialogs.py` | `DialogsMixin` | File and directory dialogs, message boxes |
| `file_operations.py` | `FileOperationsMixin` | File list, image scanning and lookup across channels, navigation, filters, saving |
| `label_manager.py` | `LabelManagerMixin` | Adding and removing shape entries in the label list; *Show area* (shape area in m² from the pixel size) |
| `project_manager.py` | `ProjectManagerMixin` | Creating, opening and editing `.lbproj` projects |
| `status_manager.py` | `StatusManagerMixin` | Review status (viewed / modified / rejected), progress counters, window title |

## Dialogs and workers

| Module | Menu command / role |
|--------|---------------------|
| `project_dialogs.py` | New / Edit Project; locating moved directories |
| `export_dialog.py` | Export channels |
| `export_annotations_dialog.py` | Export annotation results (OBB, polygon, raster mask) |
| `tile_export_dialog.py` | Export tiles (channels + class-index masks) |
| `convert_annotations_dialog.py` | Convert YOLO labels format (OBB ↔ segmentation) |
| `vector_to_yolo_dialog.py` | Convert polygons to YOLO labels |
| `line_to_yolo_dialog.py` | Convert lines to YOLO labels (writes `.lblines.json`) |
| `point_to_yolo_dialog.py` | Convert points to YOLO labels |
| `yolo_to_vector_dialog.py` | Convert YOLO labels to spatial polygons |
| `preliminary_seg_dialog.py` | Preliminary segmentation (SAM2 / SAM-HQ, batch) |
| `class_colors_dialog.py` | Class display colors |
| `vector_attribute_scanner.py` | Background scan of vector attributes for the conversion dialogs |
| `task_worker.py` | `TaskWorker`: runs a `libs/` batch function in a `QThread` with progress and cancel |

## Adding functionality

1. Put the processing code in `libs/` (no Qt) and export it from `labelearth_core` if it is public.
2. Add the dialog or mixin method here; run long tasks through `TaskWorker`.
3. Add the action in `actions/action_manager.py`.
4. Add tests in `tests/` and update `docs/USER_MANUAL.md`.
