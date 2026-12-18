"""Action manager for centralizing all application actions."""

from functools import partial
from PySide6.QtWidgets import QWidgetAction

from gui.lib import newAction, fmtShortcut


class ActionManager:
    """Manages all actions for the main window."""

    def __init__(self, main_window):
        self.main_window = main_window
        self.getStr = lambda strId: main_window.stringBundle.getString(strId)

    def create_all_actions(self):
        """Create all actions and return them as a dictionary."""
        action = partial(newAction, self.main_window)

        actions = {}

        # File actions
        actions.update(self._create_file_actions(action))

        # Edit actions
        actions.update(self._create_edit_actions(action))

        # View actions
        actions.update(self._create_view_actions(action))

        # Navigation actions
        actions.update(self._create_navigation_actions(action))

        # Zoom actions
        actions.update(self._create_zoom_actions(action))


        return actions

    def _create_file_actions(self, action):
        """Create file-related actions."""
        return {
            "quit": action(
                self.getStr("quit"),
                self.main_window.close,
                "Ctrl+Q",
                "quit",
                self.getStr("quitApp"),
            ),
            "newProject": action(
                "New Project",
                self.main_window.newProjectDialog,
                "Ctrl+N",
                "file",
                "Create a new project (.lbproj)",
            ),
            "openProject": action(
                "Open Project",
                self.main_window.openProjectDialog,
                "Ctrl+O",
                "open",
                "Open an existing project (.lbproj)",
            ),
            "editProject": action(
                "Edit Project",
                self.main_window.editProjectDialog,
                "Ctrl+Shift+E",
                "labels",
                "Edit settings of the current project",
            ),
            "save": action(
                self.getStr("save"),
                self.main_window.saveFile,
                ["Ctrl+S", "S"],
                "save",
                self.getStr("saveDetail"),
                enabled=False,
            ),
            "saveAs": action(
                self.getStr("saveAs"),
                self.main_window.saveFileAs,
                "Ctrl+Shift+S",
                "save-as",
                self.getStr("saveAsDetail"),
                enabled=False,
            ),
            "close": action(
                "Close Project",
                self.main_window.closeProject,
                "Ctrl+W",
                "close",
                "Close the current project and clear all panels",
            ),
            "exportChannels": action(
                "Export channels…",
                self.main_window.openExportDialog,
                "Ctrl+Shift+X",
                "save",
                "Export channel images to PNG, JPG, NPY or GeoTIFF",
                enabled=False,
            ),
            "convertAnnotations": action(
                "Convert YOLO labels format (from files)",
                self.main_window.openConvertAnnotationsDialog,
                "Ctrl+Shift+C",
                "save",
                "Convert annotations between OBB and segmentation formats",
                enabled=True,
            ),
            "exportAnnotations": action(
                "Export annotation results…",
                self.main_window.openExportAnnotationsDialog,
                "Ctrl+Shift+M",
                "save",
                "Export annotations as OBB, polygon or raster mask at a chosen resolution",
                enabled=False,
            ),
            "exportStatCsv": action(
                "Export stat as CSV…",
                self.main_window.exportStatCsv,
                None,
                "save",
                "Export image-tracking statistics from the project to a CSV file",
                enabled=False,
            ),
            "polygonToYolo": action(
                "Convert polygons to YOLO labels (from files)",
                self.main_window.openPolygonToYoloDialog,
                None,
                "save",
                "Convert georeferenced polygon files (gpkg/geojson/shp) to YOLO segmentation labels",
            ),
            "lineToYolo": action(
                "Convert lines to YOLO labels (from files)",
                self.main_window.openLineToYoloDialog,
                None,
                "save",
                "Convert georeferenced line files (gpkg/geojson/shp) to YOLO segmentation labels",
            ),
            "pointToYolo": action(
                "Convert points to YOLO labels (from files)",
                self.main_window.openPointToYoloDialog,
                None,
                "save",
                "Convert georeferenced point files (gpkg/geojson/shp) to YOLO segmentation labels",
            ),
            "yoloToVector": action(
                "Convert YOLO labels to spatial polygons (from files)",
                self.main_window.openYoloToVectorDialog,
                None,
                "save",
                "Convert YOLO segmentation labels to georeferenced vector polygons (GeoJSON / GeoPackage)",
            ),
            "preliminarySegmentation": action(
                "Preliminary segmentation (SAM2, from files)…",
                self.main_window.openPreliminarySegmentationDialog,
                None,
                "save",
                "Run SAM2 automatic mask generation on a directory of rasters and export as YOLO labels",
            ),
            "exportTiles": action(
                "Export tiles…",
                self.main_window.openTileExportDialog,
                None,
                "save",
                "Slice project images and masks into fixed-size tiles (SEG projects only)",
                enabled=False,
            ),
        }

    def _create_edit_actions(self, action):
        """Create edit-related actions."""
        return {
            "undo": action(
                "&Undo",
                self.main_window.undoAction,
                "Ctrl+Z",
                "undo",
                "Undo last operation",
                enabled=False,
            ),
            "redo": action(
                "&Redo",
                self.main_window.redoAction,
                ["Ctrl+Y", "Ctrl+Shift+Z"],
                "undo",
                "Redo last undone operation",
                enabled=False,
            ),
            "create": action(
                "Rectangle\nDraw",
                self.main_window.setRectDrawMode,
                "r",
                "label_rectangle",
                self.getStr("crtBoxDetail"),
                enabled=False,
                checkable=True,
            ),
            "delete": action(
                self.getStr("delBox"),
                self.main_window.deleteSelectedShape,
                "Delete",
                "delete",
                self.getStr("delBoxDetail"),
                enabled=False,
            ),
            "copy": action(
                self.getStr("dupBox"),
                self.main_window.copySelectedShape,
                "Ctrl+D",
                "copy",
                self.getStr("dupBoxDetail"),
                enabled=False,
            ),
            "edit": action(
                "Change Class",
                self.main_window.editLabel,
                "Ctrl+E",
                "edit",
                "Change class of selected label",
                enabled=False,
            ),
        }

    def _create_view_actions(self, action):
        """Create view-related actions."""
        return {
            "selectLabel": action(
                "Select\nLabel",
                self.main_window.setEditMode,
                None,
                "label_pointer",
                "Select and move existing labels",
                enabled=False,
                checkable=True,
            ),
            "segPolygonMode": action(
                "Polygon\nDraw",
                self.main_window.setSegPolygonMode,
                "p",
                "label_polygon",
                "Draw a segmentation polygon — click to add vertices, double-click to close",
                enabled=False,
                checkable=True,
            ),
            "freehandMode": action(
                "Freehand\nDraw",
                self.main_window.setFreehandMode,
                "f",
                "label_freehand",
                "Draw a freehand polygon \u2014 hold and drag to draw",
                enabled=False,
                checkable=True,
            ),
            "editMode": action(
                "&Edit\nRectBox",
                self.main_window.setEditMode,
                "Ctrl+J",
                "edit",
                "Move and edit Boxs",
                enabled=False,
            ),
            "brushMode": action(
                "Brush\nSegment",
                self.main_window.setBrushMode,
                "b",
                "label_brush",
                "Paint a mask with the brush → convert to segmentation polygon  "
                "(LMB=paint, RMB=erase, Enter=commit, [/]=resize brush, Esc=clear)",
                enabled=False,
                checkable=True,
            ),
            "grabcutMode": action(
                "Auto\nSegment",
                self.main_window.setGrabcutMode,
                "a",
                "label_magic",
                "Draw a rectangle → auto-segment with GrabCut or SAM2",
                enabled=False,
                checkable=True,
            ),
            "sam2Mode": action(
                "SAM2\nSegment",
                self.main_window.setSam2Mode,
                "m",
                "label_magic",
                "Draw a rectangle → auto-segment with SAM2 (Segment Anything Model 2)",
                enabled=False,
            ),
            "measureMode": action(
                "Measure",
                self.main_window.setMeasureMode,
                "u",
                "measure",
                "Measure length (multiline) or area (polygon) — does not create or edit labels",
                enabled=False,
                checkable=True,
            ),
        }

    def _create_navigation_actions(self, action):
        """Create navigation-related actions."""
        openNextImg = action(
            self.getStr("nextImg"),
            self.main_window.openNextImg,
            "Right",
            "next",
            self.getStr("nextImgDetail"),
        )
        openPrevImg = action(
            self.getStr("prevImg"),
            self.main_window.openPrevImg,
            "Left",
            "prev",
            self.getStr("prevImgDetail"),
        )
        # Disable key auto-repeat for scene navigation: holding the arrow key
        # down must not fire a burst of overlapping openNextImg/openPrevImg
        # calls while the previous image/labels are still loading.
        openNextImg.setAutoRepeat(False)
        openPrevImg.setAutoRepeat(False)
        return {
            "openNextImg": openNextImg,
            "openPrevImg": openPrevImg,
            "toggleRejected": action(
                self.getStr("rejectedImg"),
                self.main_window.toggleRejected,
                "x",
                "rejected",
                self.getStr("rejectedImgDetail"),
                checkable=True,
            ),
        }

    def _create_zoom_actions(self, action):
        """Create zoom-related actions."""
        zoom = QWidgetAction(self.main_window)
        zoom.setDefaultWidget(self.main_window.zoomWidget)
        self.main_window.zoomWidget.setWhatsThis(
            "Zoom in or out of the image. Also accessible with"
            " %s and the mouse wheel from the canvas." % fmtShortcut("Ctrl+[-+]")
        )
        self.main_window.zoomWidget.setEnabled(False)

        return {
            "zoom": zoom,
            "zoomIn": action(
                self.getStr("zoomin"),
                partial(self.main_window.addZoom, 10),
                # "+" is Shift+= on most keyboard layouts, which Qt does not
                # match against plain "Ctrl++" - accept both.
                ["Ctrl++", "Ctrl+Shift++"],
                "zoom-in",
                self.getStr("zoominDetail"),
                enabled=False,
            ),
            "zoomOut": action(
                self.getStr("zoomout"),
                partial(self.main_window.addZoom, -10),
                "Ctrl+-",
                "zoom-out",
                self.getStr("zoomoutDetail"),
                enabled=False,
            ),
            "zoomOrg": action(
                self.getStr("originalsize"),
                partial(self.main_window.setZoom, 100),
                "Ctrl+=",
                "zoom",
                self.getStr("originalsizeDetail"),
                enabled=False,
            ),
            "fitWindow": action(
                self.getStr("fitWin"),
                self.main_window.setFitWindow,
                "Ctrl+F",
                "fit-window",
                self.getStr("fitWinDetail"),
                checkable=True,
                enabled=False,
            ),
            "fitWidth": action(
                self.getStr("fitWidth"),
                self.main_window.setFitWidth,
                "Ctrl+Shift+F",
                "fit-width",
                self.getStr("fitWidthDetail"),
                checkable=True,
                enabled=False,
            ),
        }

