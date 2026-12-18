# LabelEarth — User Manual

> Version 1.0.0 · December 2026

---

## Table of Contents

1. [Introduction](#1-introduction)
2. [Installation and first launch](#2-installation-and-first-launch)
   - 2.1 [System requirements](#21-system-requirements)
   - 2.2 [Installation — automated scripts (recommended)](#22-installation--automated-scripts-recommended)
   - 2.3 [AI weights (SAM2 / SAM-HQ)](#23-ai-weights-sam2--sam-hq)
   - 2.4 [Launching the application](#24-launching-the-application)
   - 2.5 [WSL2 / Linux display setup](#25-wsl2--linux-display-setup)
3. [Application window overview](#3-application-window-overview)
   - 3.1 [Main canvas](#31-main-canvas)
   - 3.2 [Left toolbar (Tools)](#32-left-toolbar-tools)
   - 3.3 [Top parameter toolbar](#33-top-parameter-toolbar)
   - 3.4 [Right panel — Label list](#34-right-panel--label-list)
   - 3.5 [Right panel — File list](#35-right-panel--file-list)
   - 3.6 [Right panel — Information](#36-right-panel--information)
   - 3.7 [Right panel — Channel selection](#37-right-panel--channel-selection)
4. [Projects](#4-projects)
   - 4.1 [Creating a new project](#41-creating-a-new-project)
   - 4.2 [Opening an existing project](#42-opening-an-existing-project)
   - 4.3 [Editing a project](#43-editing-a-project)
   - 4.4 [Closing a project](#44-closing-a-project)
   - 4.5 [Recent projects](#45-recent-projects)
   - 4.6 [Project file format (.lbproj)](#46-project-file-format-lbproj)
5. [Image navigation](#5-image-navigation)
   - 5.1 [Image list](#51-image-list)
   - 5.2 [Navigating between images](#52-navigating-between-images)
   - 5.3 [File list filters](#53-file-list-filters)
   - 5.4 [Marking an image as rejected](#54-marking-an-image-as-rejected)
   - 5.5 [Progress tracking](#55-progress-tracking)
6. [Zoom and view](#6-zoom-and-view)
7. [Multi-channel images](#7-multi-channel-images)
   - 7.1 [Channel preview panel](#71-channel-preview-panel)
   - 7.2 [Switching the active channel](#72-switching-the-active-channel)
   - 7.3 [Histogram and level adjustment](#73-histogram-and-level-adjustment)
8. [Annotation modes](#8-annotation-modes)
   - 8.1 [Select mode](#81-select-mode)
   - 8.2 [OBB — Oriented Bounding Box](#82-obb--oriented-bounding-box)
   - 8.3 [OBB — Edge mode (Shift+LMB)](#83-obb--edge-mode-shiftlmb)
   - 8.4 [Segmentation polygon](#84-segmentation-polygon)
   - 8.5 [Freehand polygon](#85-freehand-polygon)
   - 8.6 [Brush mode](#86-brush-mode)
   - 8.7 [Auto-segment — GrabCut](#87-auto-segment--grabcut)
   - 8.8 [Auto-segment — SAM2 (rectangle prompt)](#88-auto-segment--sam2-rectangle-prompt)
   - 8.9 [SAM2 — multiple mask mode](#89-sam2--multiple-mask-mode)
   - 8.10 [Measure tool — length and area](#810-measure-tool--length-and-area)
9. [Editing annotations](#9-editing-annotations)
   - 9.1 [Selecting and moving shapes](#91-selecting-and-moving-shapes)
   - 9.2 [Vertex editing](#92-vertex-editing)
   - 9.3 [Changing a class](#93-changing-a-class)
   - 9.4 [Deleting shapes](#94-deleting-shapes)
   - 9.5 [Undo and redo](#95-undo-and-redo)
   - 9.6 [Copy shape coordinates](#96-copy-shape-coordinates)
   - 9.7 [Class display colors](#97-class-display-colors)
10. [Saving annotations](#10-saving-annotations)
11. [Exporting data](#11-exporting-data)
    - 11.1 [Export channels (images)](#111-export-channels-images)
    - 11.2 [Export annotation results](#112-export-annotation-results)
    - 11.3 [Export tiles](#113-export-tiles)
    - 11.4 [Export statistics CSV](#114-export-statistics-csv)
12. [Format conversion](#12-format-conversion)
    - 12.1 [Convert YOLO labels format](#121-convert-yolo-labels-format)
    - 12.2 [Vector polygons → YOLO labels](#122-vector-polygons--yolo-labels)
    - 12.3 [Vector lines → YOLO labels](#123-vector-lines--yolo-labels)
    - 12.4 [Vector points → YOLO labels](#124-vector-points--yolo-labels)
    - 12.5 [Interactive line width adjustment](#125-interactive-line-width-adjustment)
    - 12.6 [YOLO labels → Vector polygons](#126-yolo-labels--vector-polygons)
13. [Preliminary segmentation (batch SAM2)](#13-preliminary-segmentation-batch-sam2)
    - 13.1 [Workflow overview](#131-workflow-overview)
    - 13.2 [Batch editor](#132-batch-editor)
    - 13.3 [Built-in presets](#133-built-in-presets)
    - 13.4 [Saving and loading batch configurations](#134-saving-and-loading-batch-configurations)
    - 13.5 [Running the batch](#135-running-the-batch)
14. [Headless library (labelearth_core)](#14-headless-library-labelearth_core)
    - 14.1 [Reading and writing YOLO files](#141-reading-and-writing-yolo-files)
    - 14.2 [Batch conversion](#142-batch-conversion)
    - 14.3 [Annotation export](#143-annotation-export)
    - 14.4 [Image and tile export](#144-image-and-tile-export)
    - 14.5 [Geospatial conversion functions](#145-geospatial-conversion-functions)
    - 14.6 [Re-buffering line labels](#146-re-buffering-line-labels)
    - 14.7 [Preliminary SAM2 segmentation](#147-preliminary-sam2-segmentation)
    - 14.8 [Project model](#148-project-model)
    - 14.9 [Status tracking](#149-status-tracking)
15. [Annotation file formats](#15-annotation-file-formats)
    - 15.1 [YOLO OBB (.txt)](#151-yolo-obb-txt)
    - 15.2 [YOLO segmentation (.seg.txt)](#152-yolo-segmentation-segtxt)
    - 15.3 [classes.txt](#153-classestxt)
    - 15.4 [Project file (.lbproj)](#154-project-file-lbproj)
    - 15.5 [Line sidecar (.lblines.json)](#155-line-sidecar-lblinesjson)
16. [Keyboard shortcuts — full reference](#16-keyboard-shortcuts--full-reference)
17. [Typical processing pipelines](#17-typical-processing-pipelines)
    - 17.1 [Manual OBB annotation workflow](#171-manual-obb-annotation-workflow)
    - 17.2 [Manual segmentation polygon workflow](#172-manual-segmentation-polygon-workflow)
    - 17.3 [AI-assisted annotation with SAM2](#173-ai-assisted-annotation-with-sam2)
    - 17.4 [Fully automatic preliminary segmentation pipeline](#174-fully-automatic-preliminary-segmentation-pipeline)
    - 17.5 [Vector geodata → YOLO training data pipeline](#175-vector-geodata--yolo-training-data-pipeline)
    - 17.6 [YOLO → vector round-trip pipeline](#176-yolo--vector-round-trip-pipeline)
18. [Troubleshooting](#18-troubleshooting)

---

## 1. Introduction

**LabelEarth** is an open-source annotation tool designed for satellite imagery and aerial orthophotos. It supports two annotation types:

- **OBB (Oriented Bounding Box)** — rotated rectangles exported in the YOLO OBB format. Suitable for elongated objects (buildings, vehicles, runways) whose alignment does not match the image axes.
- **Segmentation polygon** — closed polygons, suitable for irregular shapes (fields, water bodies, roads), that can be exported in two forms:
  - **YOLO segmentation format** (`.seg.txt`) — normalised polygon coordinates for YOLO-based object detection and instance segmentation models.
  - **Raster mask** (`<stem>.png`; uint8 for up to 255 classes, uint16 above) — pixel-level class-index images rendered at any target resolution. This format is directly usable with
    classical and deep-learning semantic segmentation frameworks such as **U²-Net**, fully-convolutional networks, or any pipeline that
    expects a pixel-wise ground-truth mask rather than vector labels.
  

**LabelEarth** was built as a substantially extended fork of [labelImg by Tzutalin](https://github.com/tzutalin/labelImg). Major additions include:

- Project-based dataset management with multiple image channels (RGB + DSM / DTM / NIR / any auxiliary band)
- SAM2 and SAM-HQ AI-assisted segmentation (both interactive and fully automatic batch mode)
- Geospatial raster and vector I/O (GeoTIFF, GPKG, GeoJSON, Shapefile)
- Full tile export pipeline for deep-learning training datasets, including paired image tiles and raster class masks
- A fully decoupled headless processing library (`labelearth_core`) that can run without a display in batch scripts, CI pipelines, or Jupyter notebooks

![Main application window with an orthophoto loaded, a few SEG annotations visible, and the right-side panels showing the label list and file list](images/um_1.1.png)

---

## 2. Installation and first launch

### 2.1 System requirements

| Component | Minimum | Tested |
|-----------|---------|--------|
| Python | 3.10 | 3.10, 3.11, 3.12 (CI) |
| git | 2.x | clone the repo; needed by `-Sam` on Windows to install SAM2 |
| OS | Linux, Windows 10, WSL2 | Ubuntu 22.04 on WSL2, Windows 11 |
| RAM | 4 GB | 16 GB for large rasters |
| GPU (optional) | NVIDIA driver supporting CUDA 12.6+ (PyTorch wheels bundle the CUDA runtime) | CUDA 12.x with torch 2.x |
| Display | X11, Wayland or Windows | WSLg or VcXsrv on WSL2; native on Windows |

### 2.2 Installation — automated scripts (recommended)

Two installer scripts are provided in the repository root:

| Script | Platform |
|--------|----------|
| `install_linux.sh` | Linux, Ubuntu, WSL2 |
| `install_windows.ps1` | Windows 10 / 11 (native) |

> **Prerequisite — git:** `git` must be installed **before** cloning the repository or running the installer.
> On Linux / WSL2 it is typically pre-installed (`git --version` to verify).
> On Windows, download and install [Git for Windows](https://git-scm.com/download/win) first.
> The Windows installer will attempt to install git via `winget` when `-Sam` is
> passed, but it cannot clone the repository without git being present from the start.

Each script installs Python 3.12 if no Python 3.10 or newer is found, creates (or reuses) the `labelEarth_env/` virtual environment, and installs all required packages. Rerunning a script updates the existing environment; use `--clean` / `-Clean` to rebuild it from scratch.

#### Linux / WSL2

```bash
# From the repository root:
bash install_linux.sh
```

Optional flags:

| Flag | Effect |
|------|--------|
| `--sam` | Also install SAM2 + SAM-HQ AI segmentation |
| `--cpu-only` | CPU-only PyTorch (implies `--sam`) |
| `--torch-index=IDX` | Force the PyTorch build: `cpu`, `cu126`, `cu128`, `cu130` (implies `--sam`) |
| `--skip-sys` | Skip system package step (apt/dnf/zypper) |
| `--clean` | Delete and recreate `labelEarth_env/` |

```bash
bash install_linux.sh --sam            # GUI + SAM2/SAM-HQ (CUDA build if an NVIDIA GPU is found)
bash install_linux.sh --cpu-only       # GUI + SAM2/SAM-HQ, no CUDA needed
```

What the script does automatically:

1. Detects the Linux distribution and package manager (apt / dnf / zypper).
2. Installs the **XCB / X11 / OpenGL** system libraries loaded by the Qt bundled in the PySide6 wheels. (Qt, GDAL, GEOS and PROJ themselves come bundled in the PySide6, rasterio, pyproj and shapely wheels.)
3. Uses the newest suitable Python found (3.12, 3.11, 3.10, 3.13, then `python3`). If there is none, installs **Python 3.12** — from the deadsnakes PPA on Ubuntu; on other distributions, install Python 3.10+ first.
4. Creates `labelEarth_env/` (or reuses an existing one) and runs `pip install -e ".[gui]"`.
5. Compiles `resources.py` from `resources.qrc` with the installed PySide6 (`pyside6-rcc`).
6. With `--sam`: installs PyTorch (the CUDA build matching the NVIDIA driver reported by `nvidia-smi`, otherwise CPU-only), SAM2 from GitHub (at a fixed commit) and the `[sam]` extra (SAM-HQ, timm, huggingface_hub).
7. Writes Qt/X11 environment variables into the venv activation script so they are set automatically on every `source labelEarth_env/bin/activate`.
8. Verifies the installation and prints launch instructions.

After installation:

```bash
./launch_labelearth.sh
```

#### Windows (native — no X11 required)

Open **PowerShell** (no administrator rights required) in the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File install_windows.ps1
```

Optional flags:

| Flag | Effect |
|------|--------|
| `-Sam` | Also install SAM2 + SAM-HQ (CUDA build if an NVIDIA GPU is found) |
| `-CpuOnly` | CPU-only PyTorch (implies `-Sam`) |
| `-TorchIndex IDX` | Force the PyTorch build: `cpu`, `cu126`, `cu128`, `cu130` (implies `-Sam`) |
| `-SkipPython` | Do not install Python; use an existing Python >= 3.10 only |
| `-Clean` | Delete and recreate `labelEarth_env\` |

```powershell
powershell -ExecutionPolicy Bypass -File install_windows.ps1 -Sam
```

What the script does automatically:

1. Checks that this is a native Windows session (not WSL2).
2. Locates Python 3.10+ via the `py` launcher, `PATH` or the default install folders. If not found, installs **Python 3.12** via `winget`. Falls back to downloading the installer from python.org if `winget` is unavailable.
3. Creates `labelEarth_env\` with `python -m venv` (or reuses an existing one).
4. Runs `pip install -e ".[gui]"`.
5. Compiles `resources.py` from `resources.qrc` using `pyside6-rcc` from the installed PySide6, so the Qt resource format matches the installed Qt version. (`resources.py` is not stored in the repository; if it is missing, the application also builds it on first start.)
6. With `-Sam`: installs PyTorch from the PyTorch package index (a CUDA build matching the NVIDIA driver, otherwise CPU-only — PyPI has only CPU builds for Windows), SAM2 from GitHub and the `[sam]` extra.
7. Creates `launch_labelearth.bat` and `launch_labelearth.ps1` in the repository root.
8. Verifies the installation and prints launch instructions. Any failed step stops the script with an error message.

After installation:

```
.\launch_labelearth.bat
```

or

```powershell
powershell -ExecutionPolicy Bypass -File launch_labelearth.ps1
```

> **Note:** On native Windows, PySide6 uses the Windows platform plugin — no X11 server is required. If you are running inside WSL2, use `install_linux.sh` from the WSL2 terminal instead.

### 2.3 AI weights (SAM2 / SAM-HQ)

All weights are downloaded automatically from Hugging Face Hub the first time a model is used. SAM-HQ models can also be pre-downloaded (e.g. before working offline):

```bash
python download_weights.py               # all SAM-HQ weights (~4.2 GB)
python download_weights.py --models vit_b_hq vit_tiny_hq  # selected models only
```

| Model group | Storage location |
|-------------|-----------------|
| SAM 2.1 (tiny / small / base plus / large) | `~/.cache/huggingface/` |
| SAM-HQ (vit_b / vit_l / vit_h / vit_tiny) | `weights/sam-hq/` |

### 2.4 Launching the application

```bash
source labelEarth_env/bin/activate
python labelEarth.py
```

Without arguments the last opened project is restored. To open a specific project, pass its file: `python labelEarth.py path/to/project.lbproj`.

Or use the provided scripts:

```bash
./launch_labelearth.sh       # Linux/WSL2 — launcher with X11 auto-detection
launch_labelearth.bat        # Windows    — generated by install_windows.ps1
```

### 2.5 WSL2 / Linux display setup

**WSL2 on Windows 11 (WSLg):** no setup is needed. WSLg provides the display and `launch_labelearth.sh` uses it.

**WSL2 without WSLg (Windows 10):** an X11 server must run on the Windows host.

1. Install an X11 server on Windows, e.g. [VcXsrv](https://sourceforge.net/projects/vcxsrv/)
   or [X410](https://x410.dev/).
2. Start VcXsrv with *"Disable access control"* enabled.
3. If `DISPLAY` is not set, `launch_labelearth.sh` (and `labelEarth_env/bin/activate`, written by `install_linux.sh`) points it at the Windows host, i.e. the default gateway of the WSL network. To set it manually:
   ```bash
   export DISPLAY=$(ip route show default | awk '{print $3; exit}'):0.0
   ```

See [WSL2_X11_Troubleshooting.md](WSL2_X11_Troubleshooting.md) for Qt/X11 display errors.

---

## 3. Application window overview

![SCREENSHOT: Annotated overview of the full application window with numbered callouts: (1) main canvas, (2) left toolbar, (3) top parameter toolbar, (4) Label list dock, (5) File list dock, (6) Information dock, (7) Channel dock](images/um_3.1.png)

### 3.1 Main canvas

The central area displays the currently active image. The canvas supports:

- Pan — in Select mode, drag with the **left mouse button** on an empty part of the image
- Zoom — **mouse wheel** (with or without Ctrl) or the toolbar zoom controls
- Drawing shapes in the currently selected mode
- Selecting and editing existing shapes

Two overlays are drawn over the image: the top-left one shows the active channel name and the image counter (*current / total*), the bottom-left one shows the project type (**OBB** or **SEG**).

A semi-transparent crosshair cursor follows the mouse in drawing modes.

### 3.2 Left toolbar (Tools)

The vertical toolbar on the left side contains (from top to bottom):

| Button | Shortcut | Description |
|--------|----------|-------------|
| Next image | ` →` | Navigate to the next image in the file list |
| Previous image | `←` | Navigate to the previous image |
| Toggle rejected | `X` | Mark/unmark current image as rejected |
|  | | |
| Select label | `Ctrl+J` | Select, move and edit existing shapes — see [8.1](#81-select-mode) |
| Rectangle draw | `R` | Draw an OBB (oriented bounding box) |
| Polygon draw | `P` | Draw a segmentation polygon |
| Freehand draw | `F` | Draw a freehand polygon |
| Brush segment | `B` | Paint with brush → polygon |
| Auto segment | `A` | Rectangle-guided auto-segment (GrabCut or SAM2) |
| Measure | `U` | Measure length (multiline) or area (polygon) — see [8.10](#810-measure-tool--length-and-area) |
| Delete | `Del` | Delete the selected shape |
|  | | |
| Zoom in | `Ctrl++` / `Ctrl+Shift+=` | Zoom in |
| Zoom field | — | Current zoom in percent; type a value to set it |
| Zoom out | `Ctrl+-` | Zoom out |
| Fit window | `Ctrl+F` | Zoom to fit the image in the window |
| Fit width | `Ctrl+Shift+F` | Zoom to fit the width |

### 3.3 Top parameter toolbar

The horizontal toolbar at the top is context-sensitive — it shows different controls depending on the currently active drawing mode:

| Active mode | Controls shown |
|-------------|----------------|
| Freehand / Brush / Auto-segment | **Simplification** (%) — RDP polygon simplification epsilon |
| Brush | **Brush size** (px), **✓ Done** button |
| Auto-segment | **Method** (grabcut / sam2) |
| SAM2 method | **Model** combo, **Device** (auto/cuda/cpu), **Weights** (auto/local file), checkpoint path, **Mode** (single/multiple) |
| Select mode | **Select mode** (Object / Vertices) |
| Measure | **Measure** (Length / Area), **Clear** button, live result readout |
| Line shape selected | **Line width** spinbox + slider + **Apply** button |

![Top parameter toolbar showing SAM2 controls expanded (model combo, device, weights, mode dropdown)](images/um_3_3.1.png)

### 3.4 Right panel — Label list

The **Labels** dock (top-right) lists all annotations for the current image in a three-level tree: an **All** root node, grouped by class, grouped by individual shapes. Each class node shows the class name and the count of shapes. Individual shape items can be:

- **Clicked** — selects the shape on the canvas
- **Double-clicked** — centers the view on the shape
- **Right-clicked** — context menu: *Change Class*, *Delete*, *Copy coords*

Every node (**All**, each class, and each shape) has a checkbox that controls canvas visibility:
- Unchecking a **shape** hides only that shape.
- Unchecking a **class** node hides every shape of that class and shows a partially-checked state on **All** if other classes remain visible.
- Unchecking the **All** root hides every annotation on the current image in one click; checking it again restores all of them.

Checkbox state propagates both ways — toggling a parent cascades to its children, and toggling all children of a class (or all classes) updates the parent to reflect the aggregate state (checked / unchecked / partially checked).

The button row above the list provides:
- **Change Class** button — opens the label dialog for the selected shape
- **Colors…** button — opens the [Class Colors dialog](#97-class-display-colors)
- **Show area** checkbox (unchecked by default) — when enabled, each shape item displays its
  ground area in square meters, rounded to a whole number, in parentheses after its class
  colour (e.g. a shape named *building* becomes `building (123 m²)`). The same `(123 m²)`
  suffix is also shown on the shape's class-name badge on the canvas. The area is computed
  from the shape's polygon/OBB vertices using the image's georeferencing (pixel size in
  ground units); it is left blank when the current image has no georeferencing or the shape
  has fewer than 3 vertices.

### 3.5 Right panel — File list

The **Files** dock lists all images in the current directory or project. Files are color-coded:
- **White** — not yet visited
- **Orange** — modified (annotations created or changed)
- **Red** — marked as rejected
- **Grey text** — image exceeds the size limit (see below)

**Size limit.** Images larger than 11000 × 11000 px (121 MP) are not loaded, because decoding them makes the interface unusable. The image header is read first (in the background for the whole file list; sizes are cached in `~/.labelEarthHeaders.json`). For an over-limit image the canvas shows a grey field crossed out with red diagonals and a notice with the actual and maximum size. Drawing, label loading and saving are disabled for such an image, so existing labels are never overwritten.

Above the list there are three filter drop-downs and an image counter (e.g. *"42 / 1086"*):

| Filter | Options |
|--------|---------|
| Rejected | All files / Show rejected only / Hide rejected |
| Modified | All files / Show modified only / Hide modified |
| Viewed | All files / Show viewed only / Hide viewed |

Navigation with keyboard shortcuts (`→`/`←`) respects the active filter — only visible images are cycled through. A progress bar is shown while the directory scan is running.

### 3.6 Right panel — Information

The **Information** dock has three tabs:

**Basic Info tab** — shows:

- Path to the current classes file
- Current image directory
- Labels directory

**Progress tab** — shows annotation statistics:
- *All* — total images in the project
- *Seen* — images that were visited
- *Edited* — images whose annotations you changed (marked as modified); images with untouched preliminary labels are not counted
- *Rejected* — images marked as rejected

**Histogram tab** — see [Section 7.3](#73-histogram-and-level-adjustment).

### 3.7 Right panel — Channel selection

The **Channel Selection** dock has two tabs:

**Previews tab** — shows thumbnail previews of all channels not currently displayed. Clicking a preview switches the main canvas to that channel.

**List tab** — shows radio buttons for all channels; selecting one switches the active channel.

---

## 4. Projects

A project is the primary organizational unit in LabelEarth. It stores:
- Annotation type (OBB or Segmentation)
- List of image channels with their directory paths
- Labels directory path
- Class list
- Per-image status tracking

### 4.1 Creating a new project

**File → New Project** (`Ctrl+N`)

![SCREENSHOT: New Project dialog with filled-in channels table, label type radio buttons, and class list text area](images/um_4_1.1.png)

The dialog has the following sections:

**Label type** — choose between:
- *OBB (Oriented Bounding Box)* — annotations saved as `.txt`
- *Segmentation (polygon)* — annotations saved as `.seg.txt`

**Image channels** — a table listing all data channels. The *first row* is the **main channel** (used as the primary display and for the file list). Additional rows are auxiliary channels (DSM, DTM, NIR, etc.).

For each channel:
- **Name** — a short identifier (e.g. `rgb`, `dsm`, `nir`)
- **Directory path** — directory containing the image files for this channel
- **Browse button** (the `…` column) — opens a directory picker

Images may be organised in subdirectories; every function (file list, channel switching, export, conversion) searches the channel directories with their subdirectories. The same scene is matched across channels by its file name stem, so `rgb/2024/north/a.png` and `dsm/a.tif` are the same scene. Labels are stored as `<stem>.txt` / `<stem>.seg.txt` in the single labels directory, so file name stems must be unique within a channel (if they are not, the first match is used and a warning is logged).

Buttons: *Add channel*, *Remove selected*, *↑ Move up*, *↓ Move down*

**Labels directory** — where `.txt` / `.seg.txt` annotation files will be saved. Can differ from the image directories.

**Classes** — a free-text area where each line is one class name. These classes populate the label dialog when drawing a new shape.

The **Create** button is disabled until the main channel directory exists, the labels directory and class list are non-empty, and (for *Save project as…*, when present) an output path is set. Click **Create** to save the project. You will be prompted to choose a `.lbproj` file path.

### 4.2 Opening an existing project

**File → Open Project** (`Ctrl+O`) — opens a `.lbproj` file. The application loads all channels, populates the file list from the main channel directory, and restores annotation status.

The last opened project is automatically re-opened on next launch.

**Relocated projects** — channel and labels directories are stored in the `.lbproj` file as absolute paths. If the whole project folder (channels, labels, and the `.lbproj` file) is copied to a different computer or drive, those paths may no longer exist. When this happens, LabelEarth asks you to pick a root directory to search; it then recursively looks for directories matching the original names (first match per name wins) and shows a review table with the old and newly found paths. Adjust any row with its **…** button if needed, then confirm to apply. You'll be offered the option to save the corrected paths back into the `.lbproj` file so you won't be asked again next time.

### 4.3 Editing a project

**File → Edit Project** (`Ctrl+Shift+E`) — opens the same dialog as *New Project* pre-populated with the current settings. Changes take effect immediately after clicking **Apply**.

### 4.4 Closing a project

**File → Close Project** (`Ctrl+W`) — unloads the current project and clears all panels.

### 4.5 Recent projects

**File → Open Recent** — a sub-menu listing up to 7 recently used projects.

### 4.6 Project file format (.lbproj)

A `.lbproj` file is a JSON file:

```json
{
  "label_type": "segmentation",
  "classes": ["building", "road", "vegetation"],
  "channels": [
    {"name": "rgb", "path": "/data/rgb"},
    {"name": "dsm", "path": "/data/dsm"}
  ],
  "labels_dir": "/data/labels",
  "stat": {
    "image_001.tif": {
      "modified": true,
      "rejected": false,
      "mod_time": "2026-05-12 14:03:51",
      "view_time": "2026-05-12 14:05:10",
      "modified_shapes": "[[\"building\", [[120, 48], [180, 48], [180, 96], [120, 96]]]]"
    }
  }
}
```

The image status (modified / rejected / last viewed, and which shapes were changed) is stored in the project file itself, under `stat`, keyed by the file name of the main-channel image. It is saved together with the project, so there is no separate status file. **File → Export stat as CSV…** writes the same data as a table (see [Section 11.4](#114-export-statistics-csv)).

```mermaid
graph TD
    ROOT["📁 project_root/"]
    ROOT --> LBPROJ["📄 my_project.lbproj  (settings + image status)"]
    ROOT --> RGBDIR["📁 rgb/  ← main image channel"]
    ROOT --> DSMDIR["📁 dsm/  ← optional extra channel"]
    ROOT --> LBLDIR["📁 labels/"]
    ROOT --> WGTDIR["📁 weights/  ← optional"]
    RGBDIR --> IMG1["image_001.tif"]
    RGBDIR --> IMG2["image_002.tif  …"]
    LBLDIR --> LBL1["image_001.seg.txt / .txt"]
    LBLDIR --> CLSTXT["classes.txt"]
```

---

## 5. Image navigation

### 5.1 Image list

Images are always opened through a project: the file list is populated automatically from the main channel directory (subdirectories included).

### 5.2 Navigating between images

| Action | Keyboard | Toolbar |
|--------|----------|---------|
| Next image | `→` | → button |
| Previous image | `←` | ← button |
| Jump to specific image | double-click in file list | — |

Navigation respects the active file list filters. If a filter is active, only the filtered subset of images is cycled through. If the current image is not visible in the (filtered) list, **Next** jumps to the first visible image.

Auto-save is triggered automatically when leaving an image that has unsaved annotations.

### 5.3 File list filters

The three filter drop-downs at the top of the File list can be combined freely:

```
Rejected: Hide rejected
Modified: Show modified only
Viewed:   All files
```

This example shows only modified images that have not been rejected. The
image counter updates to reflect the filtered count.

Below the drop-downs there is a **Filter** text box. Type a fragment of a file name
(case-insensitive) to show only the images whose names contain it; leave it empty to show
the whole list. The text filter combines with the drop-down filters and with image navigation.

### 5.4 Marking an image as rejected

Press `X` (or click the *Toggle Rejected* toolbar button) to mark the
current image as rejected. The image turns red in the file list. Rejected
images can be filtered out to focus on valid data.

### 5.5 Progress tracking

The **Progress** tab in the Information dock shows four counters:
- **All** — total images
- **Seen** — at least once visited
- **Edited** — annotations changed by the user (the image is marked as modified)
- **Rejected** — marked as rejected

These counters update in real time as you annotate. They can be exported to
CSV via **File → Export stat as CSV…**

---

## 6. Zoom and view

| Action | Shortcut |
|--------|----------|
| Zoom in | `Ctrl++` / `Ctrl+Shift+=` (`Ctrl+Numpad +`), or mouse wheel up |
| Zoom out | `Ctrl+-` (`Ctrl+Numpad -`), or mouse wheel down |
| Scroll the image | `Shift+Mouse Wheel` (vertical; horizontal with a horizontal wheel/touchpad) |
| Original size (100%) | `Ctrl+=` |
| Fit to window | `Ctrl+F` |
| Fit to width | `Ctrl+Shift+F` |
| Pan | In Select mode: left mouse button drag on an empty part of the image |

The zoom percentage can also be typed directly into the zoom widget in the toolbar.

---

## 7. Multi-channel images

LabelEarth can display multiple image channels for the same scene side-by-side. A typical setup might include:

- **RGB** — natural colour orthophoto (main channel)
- **DSM** — Digital Surface Model (elevation)
- **DTM** — Digital Terrain Model (bare earth)
- **Intensity** — LIDAR-based intensity channel

All channels must share the same filename across their respective directories.

### 7.1 Channel preview panel

The **Channel Selection** dock shows thumbnail previews of all channels not currently active. Thumbnails are rescaled automatically when the dock is resized.

![SCREENSHOT: Channel Selection dock with 3 preview thumbnails (RGB, DSM, Intensity) plus a List tab visible at the top](images/um_7_1.1.png)

### 7.2 Switching the active channel

- **Click a thumbnail** in the Previews tab, or
- **Select a radio button** in the List tab

All annotations are shared across channels — switching the channel only changes the image displayed, not the labels.

### 7.3 Histogram and level adjustment

The **Histogram** tab in the Information dock provides a per-channel brightness and contrast control.

![SCREENSHOT: Histogram tab showing a bar chart with Lo/Mid/Hi sliders below it and Auto/Apply/Reset buttons](images/um_7_3.1.png)

Controls:

| Control | Description |
|---------|-------------|
| **Lo** (slider + spinbox) | Black point (0–254). Pixels at or below this value are mapped to black. |
| **Hi** (slider + spinbox) | White point (1–255). Pixels at or above this value are mapped to white. |
| **Mid** (gamma, 0.05–9.99) | Gamma correction midpoint. Values < 1 brighten mid-tones; > 1 darken. |
| **Auto** button | Automatically sets Lo and Hi to the 2nd and 98th percentile of the current image. |
| **Apply** button | Applies the current Lo/Mid/Hi to the displayed image. |
| **Reset** button | Resets all values to default (Lo=0, Mid=1.0, Hi=255). |

Level settings are stored per-channel per-session and survive image navigation.

---

## 8. Annotation modes

> **SEG projects only:** Polygon draw (`P`), Freehand (`F`), Brush (`B`), Auto segment (`A`), SAM2 segment (`M`) and the *Vertices* sub-mode are available only in segmentation projects; in OBB projects their buttons are hidden. Rectangle draw (`R`), Select and Measure work in both project types.

### 8.1 Select mode

**Toolbar button / `Ctrl+J`**

In select mode you can click a shape to select it, then:
- **Drag the shape** (Object sub-mode) to move it
- **Drag a corner** (Object sub-mode) to scale the shape; hold `Ctrl` to scale symmetrically
- **Drag a corner with the right mouse button** (Object sub-mode) to rotate the shape
- **Drag a vertex** (Vertices sub-mode, segmentation polygons only) to reposition individual polygon points

OBB rectangles always keep their four corners and are edited only in the Object sub-mode (move, scale, rotate). The *Vertices* button is disabled in OBB projects.

The **Select mode** buttons in the top parameter toolbar switch between:
- **Object** — dragging moves the whole shape; vertices are not interactive
- **Vertices** — clicking/dragging individual vertices; right-click on a vertex removes it; right-click on an edge adds a new vertex at that point

![SCREENSHOT: A segmentation polygon selected with orange vertex handles visible and the "Vertices" button active in the parameter toolbar](images/um_8_1.1.png)

### 8.2 OBB — Oriented Bounding Box

**Toolbar button `R` (Rectangle Draw)**

Two-click workflow:
1. Click to place the first corner.
2. Move the mouse — an axis-aligned rectangle preview follows.
3. Click to place the opposite corner.
4. A label dialog opens; choose or type the class name.
5. To orient the box, select it and drag a corner with the right mouse button (see [8.1](#81-select-mode)). To draw an oriented box directly, use Edge mode (`Shift`).

![SCREENSHOT: In-progress OBB draw: an axis-aligned rectangle preview spanned by its diagonal](images/um_8_2.1.png)

OBB shapes are stored as 4 normalised corner coordinates in YOLO OBB format.

### 8.3 OBB — Edge mode (Shift+LMB)

A three-click alternative for drawing OBBs with precise edge alignment:
1. **Shift+Left click** to start edge drawing and place the first edge endpoint.
2. **Click** to place the second edge endpoint (defines the length and angle).
3. **Move** the mouse — the perpendicular width of the OBB follows the cursor.
4. **Click** to finalise the width.

This mode is useful when one edge of the object must be perfectly aligned (e.g. along a road centreline).

![SCREENSHOT: Edge mode step 2: first edge drawn as a solid line, mouse cursor perpendicular to the edge showing the width preview](images/um_8_3.1.png)

### 8.4 Segmentation polygon

**Toolbar button `P` (Polygon Draw)**

Click-to-add-vertex workflow:
1. Click to place the first vertex.
2. Click repeatedly to add more vertices. A live preview shows the current polygon edges.
3. **Double-click** on the last vertex (or on the first vertex) to close the polygon.
4. A label dialog opens.

![SCREENSHOT: Segmentation polygon in progress with ~6 vertices placed on the outline of a building and a dashed line connecting back to the first vertex](images/um_8_4.1.png)

Press `Esc` at any time to discard the in-progress polygon.

### 8.5 Freehand polygon

**Toolbar button `F` (Freehand Draw)**

Hold down **Left mouse button** and drag to draw the polygon outline. When you release the button the collected path is automatically simplified using
the Ramer-Douglas-Peucker algorithm (epsilon controlled by the **Simplification** spinbox in the top toolbar, as a % of perimeter).

Useful for quickly outlining irregular shapes such as agricultural fields or water bodies.

![SCREENSHOT: Freehand draw in progress with a rough hand-drawn path visible on the canvas over an agricultural field](images/um_8_5.1.png)

### 8.6 Brush mode

**Toolbar button `B` (Brush Segment)**

Paint a mask with a circular brush, then convert it to a polygon:

1. Activate brush mode.
2. Set the **Brush size** in the top toolbar (3–200 px), or press `[` / `]` to make the brush smaller / larger by 5 px.
3. **Left mouse button** — paint (adds to mask).
4. **Right mouse button** — erase (removes from mask).
5. When satisfied, click **✓ Done** in the top toolbar or press `Enter` to convert the painted mask to a polygon (simplified by the **Simplification** %).
6. A label dialog opens.

Press `Esc` to discard the current brush stroke without creating a shape.

![SCREENSHOT: Brush mode active: a semi-transparent orange painted mask over an irregularly shaped field, with the circular brush cursor visible](images/um_8_6.1.png)

### 8.7 Auto-segment — GrabCut

**Toolbar button `A` (Auto Segment)** with **Method = grabcut**

1. Draw a rectangle around the object (left-click drag).
2. LabelEarth runs OpenCV GrabCut inside the rectangle.
3. The resulting mask is converted to a polygon and the label dialog opens.

GrabCut works best on objects with a distinct colour contrast relative to the background.

### 8.8 Auto-segment — SAM2 (rectangle prompt)

**Toolbar button `A` (Auto Segment)** with **Method = sam2**, or the direct
**SAM2 Segment** action (`M`)

1. Select model, device, and weights source in the top parameter toolbar.
2. Draw a rectangle around the object (left-click drag).
3. SAM2 generates a segmentation mask for the region.
4. In **single** mode, the best mask is converted to a polygon.
5. The label dialog opens.

![SCREENSHOT: SAM2 parameter toolbar expanded, showing model = "base plus", device = "auto", mode = "single", with a building selected in the canvas and the resulting polygon overlay visible](images/um_8_8.1.png)

**SAM2 on OBB shapes:**
When an OBB annotation is selected in select mode and SAM2 is triggered, a special workflow runs:

1. The OBB region is extracted with white fill outside the box to remove context.
2. SAM2 segments the content inside the OBB.
3. The result is clipped back to the OBB footprint, producing a tight polygon.

### 8.9 SAM2 — multiple mask mode

Set **Mode = multiple** in the top parameter toolbar. After drawing the rectangle prompt, SAM2 returns all candidate masks ordered by confidence. Each mask is labelled with a counter overlay *"i/n"* above its bounding box.

Use left-click on individual mask labels to select the desired mask, then confirm with the label dialog.

---

### 8.10 Measure tool — length and area

**Toolbar button `U` (Measure)**

The Measure tool is a standalone ruler for quick on-canvas measurements — it never creates,
selects or edits annotation labels. While it is active, every click on the canvas is
exclusively interpreted as a measurement vertex; the usual shape-selection, panning and
context-menu behaviour is disabled until you switch back to another tool.

1. Click the **Measure** button in the left toolbar (or press `U`).
2. In the top parameter toolbar, choose the measurement type:
   - **Length** (default) — draws an open multiline (one or more connected segments).
   - **Area** — draws a closed polygon.
3. Click on the canvas to place vertices. A dashed preview segment follows the cursor,
   together with a live running value (shown both next to the cursor and in the **Measure**
   toolbar section).
4. Finish the current measurement by:
   - **Double-clicking** (works for both Length and Area), or
   - For **Area**, clicking back on the first point to close the polygon, or
   - Pressing **Enter**.
5. Press **Esc** to cancel the vertex currently being placed; pressing it again with no
   in-progress measurement switches back to **Select Label** mode.
6. Click **Clear** in the top toolbar to remove all measurements drawn so far.

When the current image is georeferenced, lengths are reported in meters (or kilometers for
long paths) and areas in square meters, computed from the image's pixel size. For
non-georeferenced images the tool falls back to reporting raw pixel units. Measurements are
visual aids only — they are not saved with the project and are cleared when you switch tools
or load a different image.

---

## 9. Editing annotations

### 9.1 Selecting and moving shapes

In **Select mode** (toolbar or `Ctrl+J`):
- **Click** a shape to select it (highlighted in orange).
- **Drag** the shape to move it (Object sub-mode).
- **Click outside** all shapes to deselect.
- **Right-click** on the canvas (no shape) → *Copy here* / *Move here* context menu (when a shape is in the clipboard).

#### Selecting from overlapping shapes

When multiple shapes overlap in the same area (e.g. after automatic SAM2 preliminary segmentation), standard click selection always picks the topmost shape. Two mechanisms let you reach the shapes underneath:

**Right-click → Select shape submenu**

Right-clicking anywhere in an area where 2 or more shapes overlap opens a *Select shape* context menu listing every shape at that point, top-to-bottom. The currently selected shape is shown in **bold**. Clicking an entry selects that shape immediately.

> This submenu is only shown when at least two shapes overlap under the cursor. When only one shape is present, the standard vertex/edge context menu appears as usual.

**Tab key — cycle through overlapping shapes**

After clicking inside an area with overlapping shapes, press **Tab** repeatedly (in Select mode) to cycle through all shapes stacked at that click position:

1. Click to select the topmost shape at any position.
2. Press `Tab` → selects the next shape in the stack.
3. Press `Tab` again → selects the next, and so on (wraps around).

The Tab cycle resets on every new mouse click. It can be combined with the right-click submenu — selecting a shape via the menu also initialises the Tab cycle at that position.

![SCREENSHOT: Right-click context menu open at a point where four crop_strip polygons overlap, listing each shape by class name with the currently selected one in bold](images/um_9_1.1.png)

### 9.2 Vertex editing

Switch to **Vertices** sub-mode (top parameter toolbar; segmentation projects only):
- **Drag a vertex** to reposition it.
- **Right-click on a vertex** to delete it (a polygon keeps at least 3 vertices).
- **Right-click on an edge** (between two vertices) to insert a new vertex at that point.

![SCREENSHOT: Vertices mode with a segmentation polygon selected, showing circular vertex handles on each corner and an "add vertex" cursor on a highlighted edge segment](images/um_9_2.1.png)

### 9.3 Changing a class

- **Edit → Change Class** (`Ctrl+E`)
- **Right-click the shape in the label list** → *Change Class*

The label dialog shows the configured class list plus a text field for free-form entry.

### 9.4 Deleting shapes

| Action | Shortcut | Description |
|--------|----------|-------------|
| Delete selected shape | `Del` | Removes the selected shape |
| Copy coordinates | `Ctrl+C`, or Label list context menu → *Copy coords* | Copies the shape's normalised coordinates to the clipboard (see [9.6](#96-copy-shape-coordinates)) |

### 9.5 Undo and redo

- **Ctrl+Z** — undo last operation
- **Ctrl+Y** or **Ctrl+Shift+Z** — redo

LabelEarth maintains a full undo history per image session (add shape, move shape, delete shape, move vertex, change class).

### 9.6 Copy shape coordinates

Select a shape in the **Label list** and press `Ctrl+C`, or right-click it → *Copy coords* — copies the shape's normalised coordinates to the system clipboard as plain text: `x1 y1 x2 y2 …` separated by spaces, 6 decimal places, without the class index.

### 9.7 Class display colors

**Labels panel → Colors… button**

Each class can be assigned a custom display color. Colors affect shape outlines and fill in the canvas as well as the label list items. Click a color swatch to open a color picker. Click **OK** to apply; colors are persisted across sessions.

---

## 10. Saving annotations

| Action | Shortcut | Description |
|--------|----------|-------------|
| Save | `Ctrl+S` or `S` | Save annotations to the current file |
| Save As | `Ctrl+Shift+S` | Save to a different file |

Annotations are saved to the **labels directory** configured in the project. The file name matches the image file name, with extension `.txt` (OBB) or `.seg.txt` (segmentation).

LabelEarth auto-saves when you navigate to a different image if there are unsaved changes.

---

## 11. Exporting data

### 11.1 Export channels (images)

**File → Export channels…** (`Ctrl+Shift+X`)

![SCREENSHOT: Export Channels dialog showing format radio buttons (PNG, JPG, NPY, GeoTIFF), output directory per channel, and target resolution field](images/um_11_1.1.png)

Export all project channels to a common format and resolution:

| Format | Description |
|--------|-------------|
| **PNG** | Lossless raster, 8-bit per channel; other data types are stretched to 0–255 (2–98 percentile) |
| **JPG** | Compressed, 8-bit (stretched like PNG), suitable for RGB only |
| **NPY** | NumPy float32 array, preserves full dynamic range (e.g. DSM values) |
| **GeoTIFF** | Multi-band GeoTIFF with CRS metadata (requires georeferenced main channel) |

Parameters:
- **Output directory** — one per channel (auto-created)
- **Channels to export** — one checkbox per channel (all checked by default); an unchecked channel is not exported (for GeoTIFF: its band is left out)
- **Skip images marked as “rejected”** — checked by default
- **Reference channel** — channel whose native resolution is shown and used as the default
- **Target resolution** — ground units per pixel (e.g. metres/px), applied to all exported channels
- **Create world file (.pgw / .jgw)** — checkbox, only enabled for **PNG**/**JPG** output (checked by default). When checked, a georeferencing sidecar file (`.pgw` for PNG, `.jgw` for JPG) is written next to every exported image, so the tile stays spatially referenceable even though PNG/JPG carry no embedded CRS. It is automatically disabled and unchecked for **NumPy** and **GeoTIFF** output, since `.npy` has no sidecar convention and GeoTIFF already embeds full georeferencing.

Progress is shown in a progress bar. Export runs in a background thread.

### 11.2 Export annotation results

**File → Export annotation results…** (`Ctrl+Shift+M`)

![SCREENSHOT: Export Annotations dialog showing mask type radio buttons, output directory, and resolution inputs](images/um_11_2.1.png)

Batch-export annotations for all images in the project to a chosen format
and resolution:

| Mask type | Output file | Description |
|-----------|-------------|-------------|
| **OBB** | `.txt` | YOLO OBB label files (8 normalised coords) |
| **Polygon** | `.seg.txt` | YOLO segmentation label files (normalised polygon) |
| **Raster mask** | `<stem>.png` (uint8 for up to 255 classes, uint16 above) | Pixel-level class-index mask image |

> **Raster mask export** renders each polygon annotation as a filled pixel region in a PNG (uint8 for up to 255 classes, uint16 above) where the pixel value equals the class index + 1 (0 = background). This format is independent of YOLO and can be consumed directly by any semantic segmentation framework that uses pixel-wise ground-truth masks — for example **U²-Net**, SegNet, DeepLab, or plain FCN pipelines.

Additional parameters:
- **Output directory** — label files (and `classes.txt`) or mask PNGs are written directly into it
- **Skip images marked as “rejected”** — checked by default
- **Reference channel** and **Resolution** — raster masks only; ground units per pixel (e.g. metres/px), pre-filled with the native resolution of the reference channel
- **Create world file (.pgw)** — checkbox, only enabled when **Raster mask** is the selected mask type (checked by default). When checked, a `.pgw` world file is written next to every exported mask PNG, provided the source imagery is georeferenced — allowing the mask to be reopened as a georeferenced raster. It is disabled and unchecked for **OBB** and **Polygon** exports, which use scale-invariant normalised coordinates and have no matching raster to georeference.

### 11.3 Export tiles

**File → Export tiles…** *(Segmentation projects only)*

![SCREENSHOT: Export Tiles dialog with tile size, minimum overlap, channel format (PNG/NumPy), world file and skip-rejected checkboxes, channel selection, reference channel/target resolution, per-channel and mask output directories, and a Threads spinbox](images/um_11_3.1.png)

Slice all project images and their corresponding annotation masks into fixed-size tiles. Along each axis LabelEarth uses the fewest tiles that cover the whole image while adjacent tiles overlap by at least the **Minimum overlap**. The first tile starts at the image edge and the last ends at the opposite edge. The remaining excess is spread evenly between all tiles, so the overlaps differ by at most 1 px. Example: a 300 px wide image, 120 px tiles and minimum overlap 0 give 3 tiles starting at 0, 90 and 180 px, each overlapping the next by 30 px. If the image size is a multiple of the tile size and the minimum overlap is 0, the tiles do not overlap.

| Parameter | Description |
|-----------|-------------|
| **Tile size** | Square tile width/height in pixels |
| **Minimum overlap** | Smallest overlap between adjacent tiles in pixels (default 0, at most tile size − 1). The actual overlap can be larger, because the excess is spread evenly |
| **Channel format** | PNG or NumPy (`.npy`) — applies to **both** channel tiles and mask tiles (no separate mask format setting; JPG is not offered here) |
| **Create world file (.pgw)** | Checkbox, only enabled for **PNG** format (checked by default). Writes a per-tile georeferencing sidecar file next to each exported channel tile *and* each mask tile, provided the source imagery is georeferenced. Disabled and unchecked for **NumPy** output. |
| **Skip images marked as “rejected”** | Checked by default; rejected images are not tiled |
| **Channels to export** | One checkbox per channel (all checked by default); unchecked channels produce no tiles |
| **Reference channel** | Channel whose raster metadata is used to resolve the target resolution |
| **Target resolution** | Ground units per pixel applied to all channels and the mask |
| **Output directories** | One per channel + one for masks (at least one must be set) |
| **Mask output** | Class-index raster mask, written in the same format selected above |
| **Threads** | Number of parallel worker threads used while processing rasters |

Tiles are named `<original_stem>_<row>_<col>.<ext>`, using 0-based row/column indices of the tile grid. Corresponding mask files follow the same naming convention.

> The tiled raster masks produced here are ready for use with semantic segmentation frameworks such as **U²-Net**, DeepLab, or any pipeline that trains on paired image / pixel-mask datasets.

```mermaid
flowchart LR
    IMG["Original image\n(e.g. 2048×2048 px)"]
    IMG --> SPLIT["Tile grid split\n(e.g. 4×4 tiles of 512×512 px)"]
    SPLIT --> TILE["One tile\n512×512 px"]
    TILE --> OUT1["rgb/image_0_0.png\n(RGB / multispectral patch)"]
    TILE --> OUT2["masks/image_0_0.png\n(class-index mask, same format, separate output dir)"]
```

### 11.4 Export statistics CSV

**File → Export stat as CSV…**

Exports per-image annotation statistics of the project to a `.csv` file (default name `stat.csv` in the labels directory), one row per image that has a status entry:

| Column | Content |
|--------|---------|
| `File` | image file name |
| `Modified` | `True` if the labels of the image were edited |
| `Rejected` | `True` if the image is marked as rejected |
| `Modification_time` | time of the last edit (`YYYY-MM-DD HH:MM:SS`), empty if never edited |
| `View_time` | time the image was last opened (`YYYY-MM-DD HH:MM:SS`), empty if never viewed |
| `Modified_shapes` | JSON list of the changed shapes, each as `[label, [[x, y], …]]` |

Useful for dataset progress tracking in spreadsheet tools or for filtering in subsequent processing scripts.

---

## 12. Format conversion

### 12.1 Convert YOLO labels format

**File → Convert YOLO labels format (from files)** (`Ctrl+Shift+C`)

![SCREENSHOT: Convert Labels dialog with OBB→Segmentation radio selected, source and output directory paths filled in](images/um_12_1.1.png)

Batch-convert a directory of annotation files between OBB and segmentation formats:

| Direction | Description |
|-----------|-------------|
| **OBB → Segmentation** | Converts `.txt` (4 corners) to `.seg.txt` (closed polygon) |
| **Segmentation → OBB** | Fits a minimum-area OBB to each polygon |

Parameters:
- **Source directory** — directory containing the input annotation files
- **Output directory** — where converted files are written
- **Image directory** (optional, for seg→OBB) — used to look up image sizes for per-file normalisation

Conversion runs in a background thread with a progress bar.

### 12.2 Vector polygons → YOLO labels

**File → Convert polygons to YOLO labels (from files)**

![SCREENSHOT: Vector→YOLO dialog for polygon conversion, showing raster directory, vector directory, output directory, and default class field](images/um_12_2.2.png)

Convert georeferenced polygon vector files to YOLO segmentation labels:

| Parameter | Description |
|-----------|-------------|
| **Raster directory** | Directory with GeoTIFF / PNG / JPG raster files |
| **Vector directory** | Directory with `.gpkg` / `.geojson` / `.shp` files |
| **Output directory** | Where `.seg.txt` + `classes.txt` will be written |
| **Default class** | Class name for features without a value in the class attribute |
| **Class attribute** | Vector column interpreted as the label class (default: `class`; e.g. use `RODZAJ` for BDOT10k data). The dropdown is automatically populated with the columns found in the first vector file as soon as a valid vector directory is set — pick one, or type a custom name |
| **Threads** | Number of rasters processed in parallel (default: number of CPU cores, at most 8) |

Each vector file must contain a string attribute holding the class name (by default named `class`, but any column can be selected). Features are reprojected to the CRS of the raster and coordinates are normalised to [0, 1].

In all three vector conversion dialogs (polygons, lines and points), attribute
discovery runs in the background. GeoPackage column definitions are read directly
from SQLite metadata without counting or loading features. **Run** waits until the
scan finishes; errors appear in the dialog log, and class names can still be entered
manually.

```mermaid
flowchart LR
    RASTER["GeoTIFF raster\n(CRS + pixel transform)"]
    VECTOR["GeoJSON / GPKG\npolygons\n(with configurable class attribute)"]
    REPROJ["Reproject vector\nto raster CRS"]
    CLIP["Clip to image extent"]
    NORM["Normalise coordinates\nto 0–1"]
    SEG["image.seg.txt\n(YOLO segmentation)"]
    CLS["classes.txt"]

    RASTER --> REPROJ
    VECTOR --> REPROJ
    REPROJ --> CLIP
    CLIP --> NORM
    NORM --> SEG
    NORM --> CLS
```

### 12.3 Vector lines → YOLO labels

**File → Convert lines to YOLO labels (from files)**

![SCREENSHOT: Line→YOLO dialog showing raster/vector/output dirs, default class, default width (m), and optional per-feature width attribute](images/um_12_3.1.png)

Convert georeferenced line/road vector features to YOLO segmentation labels by applying a flat-end buffer:

| Parameter | Description |
|-----------|-------------|
| **Raster directory** | Raster reference files |
| **Vector directory** | Line geometry vector files |
| **Output directory** | Destination for `.seg.txt`, `.lblines.json`, `classes.txt` |
| **Default class** | Class for features without a value in the class attribute |
| **Class attribute** | Vector column interpreted as the label class (default: `class`; e.g. use `RODZAJ` for BDOT10k data). The dropdown auto-populates with the columns of the first vector file once a valid vector directory is set — pick one, or type a custom name |
| **Buffer width** | Total width of the resulting strip in CRS units (e.g. metres): half of it on each side of the line |
| **Width attribute** | Optional vector attribute name for per-feature buffer width. The dropdown auto-populates with the *numeric* columns found once a valid vector directory is set |
| **Threads** | Number of rasters processed in parallel (default: number of CPU cores, at most 8) |

Both attribute lists are populated from a single schema read in the background,
so selecting a directory containing a large vector file does not block the dialog.

A **`.lblines.json` sidecar** is written alongside each `.seg.txt`. It stores the original centreline geometry so the buffer width can be adjusted later without re-running the full conversion (see [Section 12.5](#125-interactive-line-width-adjustment)).

### 12.4 Vector points → YOLO labels

**File → Convert points to YOLO labels (from files)**

![um_12_4.1](images/um_12_4.1.png)

Convert georeferenced point features to YOLO segmentation labels by applying a circular or square buffer:

| Parameter | Description |
|-----------|-------------|
| **Raster directory** | Raster reference files |
| **Vector directory** | Point geometry vector files |
| **Output directory** | Destination for `.seg.txt` + `classes.txt` |
| **Default class** | Class for features without a value in the class attribute |
| **Class attribute** | Vector column interpreted as the label class (default: `class`; e.g. use `RODZAJ` for BDOT10k data). The dropdown auto-populates with the columns of the first vector file once a valid vector directory is set — pick one, or type a custom name |
| **Buffer radius** | Radius in CRS units (polygon diameter = 2 × radius) |
| **Radius attribute** | Optional vector attribute name for per-feature radius. The dropdown auto-populates with the *numeric* columns found once a valid vector directory is set |
| **Buffer shape** | Circle (default) or Square |
| **Threads** | Number of rasters processed in parallel (default: number of CPU cores, at most 8) |

The class and radius attribute lists share a single background schema read, as in
the line conversion dialog.

### 12.5 Interactive line width adjustment

After loading a `.seg.txt` file produced from line vectors (i.e. when a corresponding `.lblines.json` sidecar exists), selecting a shape in the canvas reveals the **Line width** section in the top parameter toolbar:

- **Spinbox** — type a new width value (total strip width, CRS units)
- **Slider** — drag to adjust width in real time (live preview on canvas)
- **Apply button** — re-buffers the shape, stores its new width in the `.lblines.json` sidecar and saves the labels of the image (edits of the other shapes are kept)

![SCREENSHOT: A road polygon selected in the canvas with the Line width slider and spinbox visible in the top toolbar, the road polygon visually wider than before](images/um_12_5.1.png)

This allows quick correction of road widths (e.g. distinguishing 4-lane highways from country roads) without reopening the full conversion dialog.

### 12.6 YOLO labels → Vector polygons

**File → Convert YOLO labels to spatial polygons (from files)**

The reverse of [Section 12.2](#122-vector-polygons--yolo-labels): batch-convert a directory of YOLO label files (`.seg.txt` / `.txt`) back into a single georeferenced vector file, using the matching rasters to recover real-world coordinates. Both segmentation and OBB labels are accepted. An OBB label is converted as a 4-vertex polygon built from its four corners.

| Parameter | Description |
|-----------|-------------|
| **YOLO labels directory** | Directory with `.seg.txt` / `.txt` label files (and `classes.txt`) |
| **Raster directory** | Directory with the corresponding rasters, used to read the affine transform and CRS |
| **CRS** | Fallback CRS (e.g. `EPSG:2180`), only editable/required when the rasters have a transform but no embedded CRS |
| **Output format** | GeoPackage (`.gpkg`) or GeoJSON (`.geojson`) |
| **Output file** | Path to the single output vector file |

Before conversion, the raster directory is probed for georeferencing capability and one of three states is shown:

| Case | Status | Behaviour |
|------|--------|-----------|
| 1 | ✓ Full georeferencing (CRS + transform) | **Run** enabled immediately |
| 2 | ⚠ Transform present, no CRS | **CRS** field enabled — **Run** enabled once filled in |
| 3 | ✗ No spatial reference found | **Run** disabled — conversion not possible |

![SCREENSHOT: YOLO → Vector dialog with labels directory, raster directory, georeferencing status line, CRS field, output format radio buttons, and output file path](images/um_12_6.1.png)

Each output feature carries a `class` attribute (resolved from `classes.txt`) and a `basename` attribute (the source label file's stem). All label files in the directory are merged into the single output vector file. Objects split between tiles are joined: same-class polygons that overlap (tiles exported with overlap) or touch along a tile edge (adjacent tiles) become one feature, which keeps the attributes of its first part. Conversion runs in a background thread with a progress bar and log.

```mermaid
flowchart LR
    LBL["image.seg.txt / .txt\n(YOLO labels, normalised)"]
    RASTER["Matching raster\n(CRS + affine transform)"]
    DENORM["De-normalise coordinates\nusing raster transform"]
    MERGE["Merge all label files"]
    OUT["output.gpkg / output.geojson\n(class + basename attributes)"]

    LBL --> DENORM
    RASTER --> DENORM
    DENORM --> MERGE
    MERGE --> OUT
```

---

## 13. Preliminary segmentation (batch SAM2)

**File → Preliminary segmentation (SAM2, from files)…**

This dialog runs SAM2 Automatic Mask Generation (AMG) on an entire directory of raster images and produces YOLO segmentation labels as output, without any manual interaction per image.

![SCREENSHOT: Preliminary Segmentation dialog with the batch table on the left and the pass editor on the right](images/um_13.1.png)

### 13.1 Workflow overview

```mermaid
flowchart TD
    IN["📁 Raster directory\n(GeoTIFFs)"]

    subgraph PASSES["Passes run one after another for each raster (one per configured class)"]
        P1["Pass 1\nclass: building\nSAM2 AMG\n(points_per_side=32, crop_layers=1)"]
        P2["Pass 2\nclass: field\nSAM2 AMG\n(points_per_side=16)"]
    end

    IN --> P1
    IN --> P2

    P1 --> F1["Filter masks\n(min / max area %)"]
    P2 --> F2["Filter masks\n(min / max area %)"]
    F1 --> S1["Polygon simplification\n(RDP algorithm)"]
    F2 --> S2["Polygon simplification\n(RDP algorithm)"]
    S1 --> MERGE["Merge all passes\nper image"]
    S2 --> MERGE
    MERGE --> OUT1["📄 image.seg.txt\n(per raster)"]
    MERGE --> OUT2["📄 classes.txt"]
```

1. Select the **Raster directory** (images to segment).
2. Select the **Output directory** (where `.seg.txt` and `classes.txt` will be written).
3. Assemble a **batch** of passes — each pass is one model configuration + one class name.
4. Click **Run batch**.

Multiple passes on the same image are merged into a single `.seg.txt` file with different class indices. A single `classes.txt` is written at the end.

### 13.2 Batch editor

The dialog is split into two panels:

**Left — Batch table:** lists all passes in order. Columns show all key parameters at a glance.

**Right — Pass editor:** configure one pass:

| Parameter | Description |
|-----------|-------------|
| **Class name** | YOLO class label for this pass (required) |
| **Model** | SAM2 / SAM-HQ model variant |
| **Weights** | *auto (HF Hub)* downloads automatically; *local file* uses a `.pt`/`.pth` file |
| **Device** | *auto* / *cuda* / *cpu* |
| **Points per side** | Density of the automatic sampling grid. Higher → more, smaller masks. Range 4–64. |
| **IoU threshold** | Minimum predicted-IoU to keep a mask (0.50–1.00) |
| **Stability threshold** | Mask stability score threshold (0.50–1.00) |
| **NMS overlap** | Non-maximum suppression overlap threshold (0.50–1.00) |
| **Min area (%)** | Discard masks smaller than this % of image area (0–50%) |
| **Max area (%)** | Discard masks larger than this % of image area (0–100%) |
| **Crop layers** | Number of crop zoom levels (0 = disabled; 1 helps with small/elongated shapes) |
| **Simplification (%)** | RDP polygon simplification as % of perimeter (0 = off) |
| **Max masks/image** | Hard cap on total masks per image per pass (0 = unlimited) |

Batch management buttons:
- **Add pass** — appends the current editor configuration to the batch table
- **Update selected** — overwrites the selected row with the editor configuration
- **Remove selected** — deletes the selected row

### 13.3 Built-in presets

The **Fill from preset** drop-down at the top of the pass editor provides
five presets with tuned parameters:

| Preset | Suggested class | Description |
|--------|----------------|-------------|
| Large areas (fields) | `field` | Low sampling density, large area range |
| Buildings | `building` | High sampling density, tight area limits, 1 crop layer |
| Roads | `road` | Medium density, wide area range |
| Agricultural parcels | `parcel` | Low NMS to keep adjacent same-colour parcels separate |
| Crop strips | `crop_strip` | High density, 1 crop layer for thin elongated shapes |

Selecting a preset fills all editor fields; the class name can be changed
independently.

### 13.4 Saving and loading batch configurations

- **Save batch…** — saves the complete batch as a `.json` file
- **Load batch…** — loads a previously saved batch, replacing the current one

Batch JSON format:
```json
[
  {
    "class_name": "building",
    "model_type": "hiera_b+",
    "model_label": "base plus",
    "checkpoint": "",
    "device": "auto",
    "points_per_side": 32,
    "pred_iou_thresh": 0.88,
    "stability_score_thresh": 0.95,
    "box_nms_thresh": 0.70,
    "min_mask_area_pct": 0.05,
    "max_mask_area_pct": 30.0,
    "crop_n_layers": 1,
    "simplification": 0.008,
    "max_masks_per_image": 0
  }
]
```

### 13.5 Running the batch

Click **Run batch**. Progress is shown in a progress bar and a log panel at the bottom of the dialog. Each raster processed is reported as it completes. Errors (e.g. file not found, GPU OOM) are listed after the run.

The dialog remains open after completion so the log can be reviewed.

---

## 14. Headless library (labelearth_core)

All annotation processing functionality is available as a Python library, independently of the GUI.

```python
import labelearth_core as lec
print(lec.__version__)
```

### 14.1 Reading and writing YOLO files

**YOLO OBB (.txt):**

```python
from labelearth_core import YOLOOBBWriter, YoloOBBReader

# Write
writer = YOLOOBBWriter(filename="tile_001", imgSize=(1024, 1024, 3))
writer.addShape(
    label="building",
    points=[(100, 50), (300, 50), (300, 200), (100, 200)],
)
writer.save(targetFile="labels/tile_001.txt", classList=["building", "road"])

# Read — `image` is a QImage in the GUI or (height, width[, channels]) headless
reader = YoloOBBReader("labels/tile_001.txt", image=(1024, 1024, 3))
for label, corners, *_ in reader.getShapes():
    print(label, corners)   # [(x1, y1), …, (x4, y4)] in pixels
```

**YOLO Segmentation (.seg.txt):**

```python
from labelearth_core import YoloSegWriter, YoloSegReader, SEG_TXT_EXT

writer = YoloSegWriter(filename="tile_001", imgSize=(1024, 1024, 3))
writer.addShape(label="building",
                points=[(100,50),(300,50),(300,200),(100,200)])
writer.save(targetFile="labels/tile_001.seg.txt", classList=["building"])

reader = YoloSegReader("labels/tile_001.seg.txt", image=(1024, 1024, 3))
for label, points, *_ in reader.getShapes():
    print(label, points)   # [(x, y), ...] in pixels
```

### 14.2 Batch conversion

```python
from labelearth_core import convert_directory

ok, errors = convert_directory(
    src_dir="labels/obb",
    dst_dir="labels/seg",
    mode="obb2seg",          # or "seg2obb"
    classes=["building", "road"],
    img_dir="images/rgb",    # optional: for per-file size lookup
)
```

### 14.3 Annotation export

```python
from labelearth_core import Project, export_annotations

project = Project.load("my_dataset.lbproj")
ok, errors = export_annotations(
    project=project,
    output_dir="/data/export",
    target_resolution=0.5,     # raster masks only: ground units per pixel (0 = native)
    fmt="raster",              # "obb" | "polygon" | "raster"
)
```

`fmt="raster"` produces PNG class-index masks (uint8 for up to 255 classes, uint16 above; pixel = class index + 1, 0 = background). These are suitable not only for YOLO pipelines but also for classical and deep-learning semantic segmentation frameworks such as **U²-Net**, SegNet, or DeepLab — any framework that trains on pixel-wise ground-truth masks.

### 14.4 Image and tile export

```python
from labelearth_core import export_channels, export_tiles

# Export channels as PNG
export_channels(
    project=project,
    fmt="png",               # "png" | "jpg" | "npy" | "geotiff"
    output_dirs={"rgb": "/export/rgb", "dsm": "/export/dsm"},
    output_dir_geotiff="",
    target_channel="rgb",
    target_resolution=0,
)

# Slice into 512×512 tiles
export_tiles(
    project=project,
    tile_size=512,
    min_overlap=0,           # smallest overlap between adjacent tiles (px); excess is spread evenly
    fmt="png",
    output_dirs={"rgb": "/tiles/rgb"},
    mask_dir="/tiles/masks",
    target_resolution=0,     # 0 = native resolution of the main channel
)
```

### 14.5 Geospatial conversion functions

```python
from labelearth_core import polygon_to_yolo
from labelearth_core import line_to_yolo, get_available_numeric_attributes
from labelearth_core import point_to_yolo

# Polygon vector → YOLO
ok, errors = polygon_to_yolo(raster_dir, vector_dir, output_dir,
                              default_class="building",
                              class_attr="class")  # e.g. "RODZAJ" for BDOT10k

# Line vector → YOLO (with sidecar)
attrs = get_available_numeric_attributes("/data/vectors")  # width candidates
ok, errors = line_to_yolo(raster_dir, vector_dir, output_dir,
                           default_class="road",
                           class_attr="class",
                           default_width=5.0,
                           width_attr="road_width")

# Point vector → YOLO
ok, errors = point_to_yolo(raster_dir, vector_dir, output_dir,
                            default_class="tree",
                            class_attr="class",
                            default_radius=2.5,
                            buffer_shape="circle")  # or "square"

# YOLO labels → georeferenced vector (reverse direction)
from labelearth_core import yolo_to_vector, FORMAT_GPKG

ok, errors = yolo_to_vector(labels_dir, raster_dir, "output.gpkg",
                             output_format=FORMAT_GPKG,
                             crs_str=None)  # fallback CRS if rasters lack one
```

### 14.6 Re-buffering line labels

```python
from labelearth_core import rebuffer_from_sidecar, read_sidecar

# Read existing sidecar
sidecar = read_sidecar("tile_001.lblines.json")

# Regenerate .seg.txt with a new buffer width
rebuffer_from_sidecar(
    sidecar_path="tile_001.lblines.json",
    output_seg_path="tile_001.seg.txt",
    new_width=8.0,   # new total strip width in CRS units
)
```

### 14.7 Preliminary SAM2 segmentation

```python
from labelearth_core import preliminary_segment_batch

batch_items = [
    {
        "class_name": "building",
        "model_type": "hiera_b+",
        "checkpoint": "",       # empty → auto HF Hub
        "device": "auto",
        "points_per_side": 32,
        "pred_iou_thresh": 0.88,
        "stability_score_thresh": 0.95,
        "box_nms_thresh": 0.70,
        "min_mask_area_pct": 0.05,
        "max_mask_area_pct": 30.0,
        "crop_n_layers": 1,
        "simplification": 0.008,
        "max_masks_per_image": 0,
    },
]

ok, errors = preliminary_segment_batch(
    raster_dir="/data/ortho",
    output_dir="/data/labels",
    batch_items=batch_items,
)
```

### 14.8 Project model

```python
from labelearth_core import Project, Channel

# Create programmatically
project = Project()
project.label_type = "segmentation"
project.classes = ["building", "road"]
project.channels = [
    Channel(name="rgb", path="/data/rgb"),
    Channel(name="dsm", path="/data/dsm"),
]
project.labels_dir = "/data/labels"
project.save("my_dataset.lbproj")

# Load
project = Project.load("my_dataset.lbproj")
```

### 14.9 Status tracking

```python
from labelearth_core import StatTracker

tracker = StatTracker.for_project(project, main_dir="/data/rgb")
stats = tracker.get_stats()
# {'total': 1086, 'modified': 412, 'rejected': 23, 'seen': 680}

tracker.mark_modified("tile_001.png")
tracker.toggle_rejected("tile_002.png")
```

---

## 15. Annotation file formats

### 15.1 YOLO OBB (.txt)

One line per shape:
```
<class_index> <x1> <y1> <x2> <y2> <x3> <y3> <x4> <y4>
```

All coordinates are normalised to [0, 1] relative to image width/height. The four points are the four corners of the oriented bounding box in
clockwise order.

Example:
```
0 0.512 0.324 0.598 0.310 0.605 0.348 0.519 0.362
```

### 15.2 YOLO segmentation (.seg.txt)

One line per shape:
```
<class_index> <x1> <y1> <x2> <y2> ... <xn> <yn>
```

All coordinates normalised to [0, 1]. The polygon is closed implicitly.

Example (4-vertex rectangle):
```
1 0.097 0.049 0.292 0.049 0.292 0.195 0.097 0.195
```

### 15.3 classes.txt

A plain-text file with one class name per line. Class indices in annotation files refer to the line number (0-based) in this file.

```
building
road
vegetation
water
```

### 15.4 Project file (.lbproj)

JSON format — see [Section 4.6](#46-project-file-format-lbproj).

Image status is stored in the project file under `stat`: a JSON object mapping
the main-channel image file name → `{modified, rejected, mod_time, view_time,
modified_shapes}`.

### 15.5 Line sidecar (.lblines.json)

Generated by line-to-YOLO conversion alongside each `.seg.txt`:

```json
{
  "version": 1,
  "image": "tile_001.tif",
  "image_bounds": [321000.0, 5821976.0, 322024.0, 5823000.0],
  "crs": "EPSG:2180",
  "line_shapes": [
    {
      "label": "road",
      "class_id": 0,
      "width": 5.0,
      "centerline": [[321012.5, 5822987.3], [321150.0, 5822890.0], ...]
    }
  ]
}
```

| Key | Content |
|-----|---------|
| `image` | file name of the raster the labels belong to |
| `image_bounds` | raster extent `[left, bottom, right, top]` in the raster CRS |
| `crs` | raster CRS (`EPSG:<code>` when it has one, otherwise WKT) |
| `line_shapes` | one entry per line of the `.seg.txt`, in the same order; `null` for a shape that was not created from a line (e.g. drawn by hand). Saving the labels in the GUI rewrites the list in the new order, so it stays aligned after shapes are deleted or added |
| `label`, `class_id` | class name and its index in `classes.txt` |
| `width` | total strip width in CRS units (half on each side of the line) |
| `centerline` | line vertices in the raster CRS, clipped to the raster extent |

---

## 16. Keyboard shortcuts — full reference

### Drawing and editing

| Key | Action |
|-----|--------|
| `R` | Activate OBB (Rectangle) draw mode |
| `P` | Activate Segmentation polygon mode |
| `F` | Activate Freehand draw mode |
| `B` | Activate Brush mode |
| `A` | Activate Auto-segment mode (GrabCut/SAM2) |
| `M` | Activate SAM2 Segment mode |
| `U` | Activate Measure mode (length/area) |
| `Ctrl+J` | Activate Select/Edit mode |
| `Tab` | (in Select mode, after clicking) Cycle selection through overlapping shapes |
| `Shift+LMB` | (in OBB mode) Start edge-mode OBB drawing |
| `Esc` | Cancel current in-progress shape, brush stroke, or measurement |
| `Del` | Delete selected shape |
| `Ctrl+D` | Duplicate selected shape |
| `Ctrl+E` | Change class of selected shape |
| `Ctrl+Z` | Undo |
| `Ctrl+Y` / `Ctrl+Shift+Z` | Redo |

### Navigation

| Key | Action |
|-----|--------|
| `→` | Next image |
| `←` | Previous image |
| `X` | Toggle rejected flag |

### Saving

| Key | Action |
|-----|--------|
| `S` / `Ctrl+S` | Save annotations |
| `Ctrl+Shift+S` | Save As |
| `Ctrl+W` | Close project |

### View and zoom

| Key | Action |
|-----|--------|
| `Ctrl++` / `Ctrl+Shift+=` | Zoom in |
| `Ctrl+-` | Zoom out |
| `Ctrl+=` | 100% zoom (original size) |
| `Ctrl+F` | Fit window |
| `Ctrl+Shift+F` | Fit width |
| Mouse wheel (Ctrl optional) | Zoom in/out |
| Shift+Mouse wheel | Scroll the image |
| Left mouse drag on an empty area (Select mode) | Pan |

### Application

| Key | Action |
|-----|--------|
| `Ctrl+N` | New project |
| `Ctrl+O` | Open project |
| `Ctrl+Shift+E` | Edit project |
| `Ctrl+Shift+X` | Export channels |
| `Ctrl+Shift+M` | Export annotation results |
| `Ctrl+Shift+C` | Convert labels format |
| `Ctrl+Q` | Quit |

---

## 17. Typical processing pipelines

### 17.1 Manual OBB annotation workflow

```mermaid
flowchart TD
    A["File → New Project\n(label type: OBB)\nAdd RGB channel · set labels dir · define classes"]
    A --> B["Open project"]
    B --> C["Navigate to image  (key →)"]
    C --> D["Press R → OBB draw mode"]
    D --> E["Draw OBB over object\nAssign class in label dialog"]
    E --> SAVE["Ctrl+S — save annotations"]
    SAVE --> MORE{More images?}
    MORE -- "Yes  →  key →" --> C
    MORE -- No --> EXP["File → Export annotation results…\n(.txt files)"]
    EXP --> TRAIN["Train YOLO OBB model"]
```

1. **File → New Project** — label type: OBB, add RGB channel, set labels dir, define classes.
2. Navigate to the first image with `→`.
3. Press `R` to enter OBB draw mode.
4. Draw boxes over target objects. Type the class name in the label dialog.
5. Press `S` to save, then `→` to go to the next image.
6. After all images are annotated, **File → Export annotation results…** to export to the desired format and resolution.
7. Optionally: **File → Export stat as CSV…** to review coverage.

### 17.2 Manual segmentation polygon workflow

```mermaid
flowchart TD
    A["File → New Project\n(label type: Segmentation)\nAdd channel · set labels dir · define classes"]
    A --> B["Open project"]
    B --> C["Navigate to image  (key →)"]
    C --> D{"Draw mode"}
    D -- "P — click-vertex polygon" --> E["Draw polygon\n(double-click to close)"]
    D -- "F — freehand drag" --> E
    E --> LBL["Assign class in label dialog"]
    LBL --> SAVE["Ctrl+S — save"]
    SAVE --> MORE{More images?}
    MORE -- "Yes  →  key →" --> C
    MORE -- No --> SEG["Annotations as .seg.txt"]
    SEG --> TILES{Export tiles?}
    TILES -- Yes --> TILE["File → Export tiles…\n(512×512 patches + class-index masks)"]
    TILES -- No --> TRAIN["Train model"]
    TILE --> TRAIN
```

Same as 17.1 but:
- Choose **Segmentation** label type in the project.
- Use `P` (click-vertex polygon) or `F` (freehand drag) for drawing.
- After annotation: **File → Export tiles…** to create training patches with corresponding class-index masks.

### 17.3 AI-assisted annotation with SAM2

```mermaid
flowchart TD
    A["Load project"]
    A --> CFG["Configure top toolbar:\nMethod: sam2 · Model: base plus · Device: auto"]
    CFG --> B["Navigate to image  (key →)"]
    B --> C["Press A → Auto-segment\n(select sam2 method)"]
    C --> D["Draw rectangle prompt\naround target object"]
    D --> E["SAM2 returns polygon mask"]
    E --> GOOD{Result OK?}
    GOOD -- "No — adjust rectangle\nor switch model" --> D
    GOOD -- Yes --> F["Assign class"]
    F --> G["Review / correct vertices\n(Vertices edit mode)"]
    G --> SAVE["Ctrl+S — save"]
    SAVE --> MORE{More images?}
    MORE -- "Yes  →  key →" --> B
    MORE -- No --> DONE["Dataset complete"]
```

1. Configure SAM2 in the top parameter toolbar:
   - Method: `sam2`
   - Model: `base plus` (or heavier for better quality)
   - Device: `auto`
2. For each image, press `A` and draw a rectangle around the target object.
3. SAM2 produces a polygon. If the result is poor, adjust the rectangle or switch to a different model.
4. In Vertices mode, refine individual polygon vertices as needed.
5. Save with `S` and move to the next image.

**Tips:**

- Use **multiple** SAM2 mode to preview all candidate masks before selecting.

### 17.4 Fully automatic preliminary segmentation pipeline

```mermaid
flowchart TD
    IN["📁 Input: directory with GeoTIFFs"]
    IN --> DLG["File → Preliminary segmentation\n(SAM2, from files)…"]
    DLG --> CFG["Configure batch\n• Pass 1: Buildings preset\n• Pass 2: Large areas preset → class: field"]
    CFG --> RUN["Run batch\n(SAM2 AMG per image × per pass)"]

    subgraph PROC["Per-image processing (repeated for every raster)"]
        RUN --> AMG["SAM2 AMG generates all masks"]
        AMG --> FILT["Filter by min/max area %\n+ polygon simplification"]
        FILT --> MERGE["Merge all passes"]
    end

    MERGE --> OUT1["📄 .seg.txt per raster"]
    MERGE --> OUT2["📄 classes.txt"]
    OUT1 --> REV{Manual review?}
    OUT2 --> REV
    REV -- Yes --> GUI["Open output dir in GUI\nreview & correct labels"]
    GUI --> EXP["File → Export tiles…\n(training patches)"]
    REV -- No --> EXP
    EXP --> TRAIN["Training-ready dataset"]
```

1. **File → Preliminary segmentation (SAM2, from files)…**
2. Set **Raster directory** and **Output directory**.
3. Add passes: select the *Buildings* preset, click **Add pass**; select the *Large areas* preset, change class to `field`, click **Add pass**.
4. Click **Run batch**. The progress bar updates per raster.
5. After completion, open the output directory as a project to review and correct generated labels.

### 17.5 Vector geodata → YOLO training data pipeline

```mermaid
flowchart TD
    subgraph INPUTS["Inputs"]
        R["GeoTIFF rasters"]
        PV["GeoPackage / GeoJSON\npolygons  (class attribute)"]
        LV["GeoPackage / GeoJSON\nlines  (class + width attribute)"]
        PTV["GeoPackage / GeoJSON\npoints  (class attribute)"]
    end

    subgraph STEP1["Step 1 — Format conversion"]
        POLY["polygon_to_yolo"]
        LINE["line_to_yolo\n(+ .lblines.json sidecar)"]
        PNTS["point_to_yolo\n(buffer circle / square)"]
    end

    R --> POLY & LINE & PNTS
    PV --> POLY
    LV --> LINE
    PTV --> PNTS

    subgraph STEP2["Step 2 — Labels"]
        LBL[".seg.txt per raster"]
        CLS["classes.txt"]
    end

    POLY & LINE & PNTS --> LBL
    LBL --- CLS

    LBL --> REV{Manual review?}
    REV -- Yes --> GUI["Review & correct in GUI"]
    GUI --> TILES["File → Export Tiles  (512×512)"]
    REV -- No --> TILES

    subgraph OUTPUT["Output"]
        TILES --> TIMG["tiles/rgb/*.png\n(per-channel image patches)"]
        TILES --> TMSK["tiles/masks/*.png\n(class-index masks)"]
    end
```

1. Prepare vector data in GPKG / GeoJSON / Shapefile with a class attribute on each feature (any column name; defaults to `class`, e.g. `RODZAJ` for BDOT10k data).
2. Use **File → Convert polygons/lines/points to YOLO labels (from files)** with the appropriate dialog. Select the class attribute (or scan available columns), and configure buffer width for lines / radius for points.
3. Open the generated labels in the GUI for review.
4. For line annotations: use the **Line width** parameter toolbar control to adjust individual road widths interactively.
5. **File → Export tiles…** to slice into training patches.

---

### 17.6 YOLO → vector round-trip pipeline

An extension of [Section 17.5](#175-vector-geodata--yolo-training-data-pipeline) to a full round-trip: start from georeferenced vector data, produce YOLO labels, correct them by hand in the GUI, then convert the corrected labels back to vector geodata — a full round-trip.

```mermaid
flowchart TD
    subgraph A["Step 1 — Vector → YOLO"]
        PV["GeoPackage / GeoJSON\npolygons  (class attribute)"]
        R1["GeoTIFF rasters\n(tiled, may overlap/abut)"]
        POLY["polygon_to_yolo\n(File → Convert polygons to YOLO labels)"]
        PV --> POLY
        R1 --> POLY
        POLY --> LBL0[".seg.txt per tile\n+ classes.txt"]
    end

    LBL0 --> OPEN["Open project in GUI\n(File → Open Project)"]

    subgraph B["Step 2 — Manual correction"]
        OPEN --> EDIT["Review each tile:\nadd / delete / reshape polygons,\nfix class, fix boundary cuts"]
        EDIT --> SAVE["File → Save\n(updated .seg.txt per tile)"]
    end

    subgraph C["Step 3 — YOLO → Vector"]
        SAVE --> Y2V["yolo_to_vector\n(File → Convert YOLO labels\nto spatial polygons)"]
        R1 -.raster transform + CRS.-> Y2V
        Y2V --> MERGE["Merge same-class features:\n• overlapping tiles → union\n• touching split across a tile edge → union"]
        MERGE --> OUT["output.gpkg / output.geojson\n(class + basename attributes)"]
    end
```

1. Convert source vector polygons to YOLO segmentation labels — see [Section 12.2](#122-vector-polygons--yolo-labels). One `.seg.txt` is produced per raster tile.
2. Open the project in the GUI and correct labels tile by tile (reshape polygons, fix misclassifications, redraw objects cut by a tile boundary, etc.) — see [Section 8](#8-annotation-modes) and [Section 9](#9-editing-annotations). Save after each tile.
3. Convert the corrected labels back to a single georeferenced vector file with **File → Convert YOLO labels to spatial polygons (from files)** — see [Section 12.6](#126-yolo-labels--vector-polygons). The raster tiles supply the affine transform and CRS needed to de-normalise coordinates.
4. Because source rasters are often exported as overlapping or exactly abutting tiles, an object can appear twice (in the overlap) or be cut in two (at a shared edge). The converter automatically merges same-class features in both situations — full geometric overlap, or a touching edge that lies exactly on a tile border — into a single feature, keeping the attributes of the first-added part. No manual stitching of tile edges is required.

---

## 18. Troubleshooting

### Application does not start — Qt platform error

```
qt.qpa.plugin: Could not load the Qt platform plugin "xcb"
```

**Solution:** rerun the installer without `--skip-sys`; it installs the XCB/X11 libraries needed by the Qt bundled with PySide6:
```bash
bash install_linux.sh
```
See [WSL2_X11_Troubleshooting.md](WSL2_X11_Troubleshooting.md) for diagnosing the missing library.

### White/black canvas after loading an image

The canvas background color changes when an image is marked as rejected (light red) or when display levels are applied. If the image appears entirely white or black:
- Check the **Histogram** tab — reset levels with the **Reset** button.
- Check if the image is marked as rejected (toolbar button).

### SAM2 model not found / download fails

```
SAM2: checkpoint not found. Call SAM2Predictor.configure(...)
```

**Solutions:**

1. Run `python download_weights.py` to pre-download all managed weights.
2. In the GUI toolbar, set **Weights → local file** and browse to an existing `.pt` / `.pth` file.
3. Ensure the SAM packages are installed: `pip install -e ".[sam]"` (includes `huggingface_hub`).
4. If behind a proxy: set `HTTPS_PROXY` or use `HF_ENDPOINT` environment
   variable.

### Vector conversion produces no labels

- Verify that the vector CRS can be reprojected to the raster CRS (both must have valid EPSG codes or WKT definitions).
- Check that features actually intersect the raster footprint.
- Confirm that the `class` attribute exists in the vector file (use `get_available_class_attributes()` to inspect).

### Export tiles fails with "Segmentation projects only"

Tile export is only available for **Segmentation** projects. OBB projects must first convert labels with **File → Convert YOLO labels format** to segmentation format.

### WSL2: DISPLAY variable not set

On Windows 11, WSLg sets `DISPLAY` itself; if it is empty, run `wsl --update` and restart WSL (`wsl --shutdown`). Without WSLg, start an X server on Windows (e.g. VcXsrv) and run LabelEarth with `./launch_labelearth.sh`, which sets `DISPLAY` to the Windows host. To set it by hand:

```bash
export DISPLAY=$(ip route show default | awk '{print $3; exit}'):0.0
```

See [WSL2_X11_Troubleshooting.md](WSL2_X11_Troubleshooting.md) for more.

---

*LabelEarth is developed at the West Pomeranian University of Technology in Szczecin (ZUT). Contributions and bug reports are welcome via the project repository.*
