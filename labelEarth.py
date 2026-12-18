#!/usr/bin/env python
# -*- coding: utf-8 -*-
import logging
import os.path
import sys

from functools import partial

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

# Add internal libs
from libs.constants import (
    SETTING_CLASS_COLORS,
    SETTING_FILL_COLOR,
    SETTING_LAST_PROJECT,
    SETTING_LINE_COLOR,
    SETTING_RECENT_FILES,
    SETTING_WIN_POSE,
    SETTING_WIN_SIZE,
)
from gui.lib import (
    struct,
    newAction,
    newIcon,
    addActions,
    generateColorByText,
    load_class_colors,
    dump_class_colors,
)
from libs.settings import Settings
from gui.shape import Shape, DEFAULT_LINE_COLOR, DEFAULT_FILL_COLOR
from gui.stringBundle import StringBundle
from gui.labelDialog import LabelDialog
from gui.toolBar import ToolBar
from libs.yolo_obb_io import YoloOBBReader
from libs.constants import TXT_EXT

# Import new modular components
from actions.action_manager import ActionManager
from modules.file_operations import FileOperationsMixin, read
from modules.label_manager import LabelManagerMixin
from modules.project_manager import ProjectManagerMixin

# Import refactored modular components
from modules.ui_setup import UISetup
from modules.image_operations import ImageCache, ImageOperationsMixin
from modules.annotation_manager import AnnotationManagerMixin
from modules.zoom_view import ZoomViewMixin
from modules.dialogs import DialogsMixin
from modules.status_manager import StatusManagerMixin

__appname__ = "LabelEarth"

logger = logging.getLogger(__appname__)

# Settings keys written by versions that still had the labelImg-style
# directory mode; removed from the settings file on exit.
_OBSOLETE_SETTINGS = ("filename", "savedir", "orthophotodir", "classesfile", "lastOpenDir")


class WindowMixin(object):

    def menu(self, title, actions=None):
        menu = self.menuBar().addMenu(title)
        if actions:
            addActions(menu, actions)
        return menu

    def toolbar(self, title, actions=None):
        toolbar = ToolBar(title)
        toolbar.setObjectName("%sToolBar" % title)
        # toolbar.setOrientation(Qt.Vertical)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        if actions:
            addActions(toolbar, actions)
        self.addToolBar(Qt.LeftToolBarArea, toolbar)
        return toolbar


class MainWindow(
    QMainWindow,
    WindowMixin,
    ImageOperationsMixin,
    AnnotationManagerMixin,
    ZoomViewMixin,
    DialogsMixin,
    FileOperationsMixin,
    LabelManagerMixin,
    ProjectManagerMixin,
    StatusManagerMixin,
):
    FIT_WINDOW, FIT_WIDTH, MANUAL_ZOOM = list(range(3))

    def __init__(self, projectPath=None):
        super(MainWindow, self).__init__()
        self.setWindowTitle(__appname__)

        # Load setting in the main thread
        self.settings = Settings()
        self.settings.load()
        settings = self.settings
        # Restore user-defined class colors (must happen before any shapes are drawn)
        load_class_colors(settings.get(SETTING_CLASS_COLORS, {}))

        # Load string bundle for i18n
        self.stringBundle = StringBundle.getBundle()

        # Labels directory of the open project (set by importFromProject)
        self.oriented_bbox_dir = None

        # Channel layout of the open project (set by importFromProject)
        self.main_name = ""
        self.secondary_names = set()
        self.secondary_dir_names = {}

        # Images of the main channel of the open project
        self.mImgList = []
        self.main_dir = None
        self.labelHist = []

        # Statistics tracker for image modification status
        self.stat_tracker = None

        # Current project
        self.current_project = None
        self.current_project_path = None

        # Initialize zoom view from ZoomViewMixin
        self.initZoomView()

        # Image cache for preloading
        self.imageCache = ImageCache(max_size=3)
        # True while the canvas shows the "image too large" placeholder
        self.imageTooLarge = False

        # Whether we need to save or not.
        self.dirty = False
        # Always holds the main-channel (ortho) file path, unchanged when
        # switching to a secondary channel (DTM, hillshade, …).
        self.main_filePath = None

        self._noSelectionSlot = False
        self._autoSaving = False  # Flag to prevent recursive auto-save calls
        self._initialAnnotationsState = None  # Store initial state of annotations
        self._session_modified_keys = (
            {}
        )  # filePath -> set of shape-identity keys touched this session

        # Main widgets and related state.
        self.labelDialog = LabelDialog(parent=self, listItem=self.labelHist)

        self.itemsToShapes = {}
        self.shapesToItems = {}
        self.prevLabelText = ""

        # ========================================================================
        # UI SETUP - Using modular UISetup class
        # ========================================================================
        ui_setup = UISetup(self)
        ui_setup.setup_all_widgets()
        # All widgets are now created: canvas, scrollArea, labelList, fileListWidget,
        # channelPreviewWidget, zoomWidget, docks, etc.

        # Actions - Using ActionManager for cleaner code organization
        action_manager = ActionManager(self)
        all_actions = action_manager.create_all_actions()

        # Keep action helper for canvas context menu
        action = partial(newAction, self)

        # Extract individual actions from the dictionary
        quit = all_actions["quit"]
        newProject = all_actions["newProject"]
        openProject = all_actions["openProject"]
        editProject = all_actions["editProject"]
        openNextImg = all_actions["openNextImg"]
        openPrevImg = all_actions["openPrevImg"]
        toggleRejected = all_actions["toggleRejected"]
        save = all_actions["save"]
        saveAs = all_actions["saveAs"]
        close = all_actions["close"]
        exportChannels = all_actions["exportChannels"]
        convertAnnotations = all_actions["convertAnnotations"]
        exportAnnotations = all_actions["exportAnnotations"]
        exportStatCsv = all_actions["exportStatCsv"]
        polygonToYolo = all_actions["polygonToYolo"]
        lineToYolo = all_actions["lineToYolo"]
        pointToYolo = all_actions["pointToYolo"]
        yoloToVector = all_actions["yoloToVector"]
        preliminarySegmentation = all_actions["preliminarySegmentation"]
        exportTiles = all_actions["exportTiles"]
        selectLabel = all_actions["selectLabel"]
        segPolygonMode = all_actions["segPolygonMode"]
        editMode = all_actions["editMode"]
        brushMode = all_actions["brushMode"]
        grabcutMode = all_actions["grabcutMode"]
        sam2Mode = all_actions["sam2Mode"]
        freehandMode = all_actions["freehandMode"]
        measureMode = all_actions["measureMode"]
        create = all_actions["create"]
        delete = all_actions["delete"]
        copy = all_actions["copy"]
        zoom = all_actions["zoom"]
        zoomIn = all_actions["zoomIn"]
        zoomOut = all_actions["zoomOut"]
        zoomOrg = all_actions["zoomOrg"]
        fitWindow = all_actions["fitWindow"]
        fitWidth = all_actions["fitWidth"]
        edit = all_actions["edit"]
        undo = all_actions["undo"]
        redo = all_actions["redo"]

        # Group zoom controls into a list for easier toggling.
        zoomActions = (self.zoomWidget, zoomIn, zoomOut, zoomOrg, fitWindow, fitWidth)
        # zoomMode (FIT_WINDOW) and scalers are set by initZoomView() above.

        # Set fitWindow as checked by default
        fitWindow.setChecked(True)

        # Set default action for edit button
        self.editButton.setDefaultAction(edit)

        # Copy coordinates action
        copyCoords = action(
            "Copy coords",
            self.copyCoordinates,
            "Ctrl+C",
            "copy",
            "Copy normalized coordinates to clipboard",
        )

        # Lavel list context menu.
        labelMenu = QMenu()
        addActions(labelMenu, (edit, delete, None, copyCoords))
        self.labelList.setContextMenuPolicy(Qt.CustomContextMenu)
        self.labelList.customContextMenuRequested.connect(self.popLabelListMenu)

        # Store actions for further handling.
        self.actions = struct(
            save=save,
            saveAs=saveAs,
            newProject=newProject,
            openProject=openProject,
            editProject=editProject,
            exportChannels=exportChannels,
            convertAnnotations=convertAnnotations,
            exportAnnotations=exportAnnotations,
            exportTiles=exportTiles,
            polygonToYolo=polygonToYolo,
            lineToYolo=lineToYolo,
            pointToYolo=pointToYolo,
            yoloToVector=yoloToVector,
            preliminarySegmentation=preliminarySegmentation,
            close=close,
            toggleRejected=toggleRejected,
            create=create,
            delete=delete,
            edit=edit,
            copy=copy,
            undo=undo,
            redo=redo,
            selectLabel=selectLabel,
            segPolygonMode=segPolygonMode,
            editMode=editMode,
            brushMode=brushMode,
            grabcutMode=grabcutMode,
            sam2Mode=sam2Mode,
            freehandMode=freehandMode,
            measureMode=measureMode,
            zoom=zoom,
            zoomIn=zoomIn,
            zoomOut=zoomOut,
            zoomOrg=zoomOrg,
            fitWindow=fitWindow,
            fitWidth=fitWidth,
            zoomActions=zoomActions,
            fileMenuActions=(
                newProject,
                openProject,
                editProject,
                close,
                exportChannels,
                exportAnnotations,
                exportStatCsv,
                exportTiles,
                convertAnnotations,
                polygonToYolo,
                lineToYolo,
                pointToYolo,
                yoloToVector,
                preliminarySegmentation,
                save,
                saveAs,
                quit,
            ),
            editMenuFull=(
                undo,
                redo,
                None,
                create,
                segPolygonMode,
                freehandMode,
                brushMode,
                grabcutMode,
                measureMode,
                None,
                edit,
                delete,
            ),
            beginnerContext=(create, edit, delete),
            onLoadActive=(
                close,
                create,
                selectLabel,
                editMode,
                segPolygonMode,
                freehandMode,
                exportChannels,
                exportAnnotations,
                exportStatCsv,
                brushMode,
                grabcutMode,
                sam2Mode,
                measureMode,
            ),
            onShapesPresent=(saveAs,),
        )
        # Kept as separate attributes (not part of the struct literal above)
        # so loadFile() can disable/re-enable scene navigation while a load
        # is in progress, without affecting any of the other action groups.
        self.actions.openNextImg = openNextImg
        self.actions.openPrevImg = openPrevImg

        self.menus = struct(
            file=self.menu("&File"),
            edit=self.menu("&Edit"),
            view=self.menu("&View"),
            recentFiles=QMenu("Open &Recent"),
            labelList=labelMenu,
        )

        addActions(
            self.menus.file,
            (
                newProject,
                openProject,
                editProject,
                close,
                self.menus.recentFiles,
                None,
                exportChannels,
                exportAnnotations,
                exportStatCsv,
                exportTiles,
                None,
                convertAnnotations,
                polygonToYolo,
                lineToYolo,
                pointToYolo,
                yoloToVector,
                preliminarySegmentation,
                None,
                save,
                saveAs,
                None,
                quit,
            ),
        )
        addActions(
            self.menus.view,
            (
                None,
                None,
                None,
                zoomIn,
                zoomOut,
                zoomOrg,
                None,
                fitWindow,
                fitWidth,
            ),
        )

        self.menus.file.aboutToShow.connect(self.updateFileMenu)

        # Keyboard-only actions (no menu entry or toolbar button). A QAction's
        # shortcut works only once the action is added to a widget.
        self.addActions([copy, editMode, sam2Mode, copyCoords])

        # Custom context menu for the canvas widget:
        addActions(self.canvas.menus[0], self.actions.beginnerContext)
        addActions(
            self.canvas.menus[1],
            (
                action("&Copy here", self.copyShape),
                action("&Move here", self.moveShape),
            ),
        )

        self.tools = self.toolbar("Tools")
        self.actions.toolbar = (
            openNextImg,
            openPrevImg,
            toggleRejected,
            None,
            selectLabel,
            create,
            segPolygonMode,
            freehandMode,
            brushMode,
            grabcutMode,
            measureMode,
            delete,
            None,
            zoomIn,
            zoom,
            zoomOut,
            fitWindow,
            fitWidth,
        )

        # --- Parameters toolbar (top) for per-tool settings ---
        self._params_toolbar = QToolBar("Tool Parameters")
        self._params_toolbar.setObjectName("ToolParamsToolBar")
        self._params_toolbar.setMovable(False)
        self._params_toolbar.setMinimumHeight(36)
        self.addToolBar(Qt.TopToolBarArea, self._params_toolbar)

        # -- Simplification spinbox (shown for FD, BS, AS) --
        self._simplif_action_label = self._params_toolbar.addWidget(QLabel("  Simplification: "))
        self._brush_eps_spin = QDoubleSpinBox()
        self._brush_eps_spin.setRange(0.05, 5.0)
        self._brush_eps_spin.setValue(1.0)
        self._brush_eps_spin.setSingleStep(0.05)
        self._brush_eps_spin.setDecimals(2)
        self._brush_eps_spin.setSuffix(" %")
        self._brush_eps_spin.setFixedWidth(80)
        self._brush_eps_spin.valueChanged.connect(lambda v: self.canvas.setBrushEpsilon(v))
        self._simplif_action_spin = self._params_toolbar.addWidget(self._brush_eps_spin)
        self._simplif_actions = [self._simplif_action_label, self._simplif_action_spin]

        # -- Brush size (shown for BS only) --
        self._params_toolbar.addSeparator()
        self._brush_size_action_sep = self._params_toolbar.actions()[-1]
        self._brush_size_label = QLabel("  Brush size: ")
        self._brush_size_action_label = self._params_toolbar.addWidget(self._brush_size_label)
        self._brush_size_spin = QSpinBox()
        self._brush_size_spin.setRange(3, 200)
        self._brush_size_spin.setValue(20)
        self._brush_size_spin.setSuffix(" px")
        self._brush_size_spin.setFixedWidth(80)
        self._brush_size_spin.valueChanged.connect(lambda v: self.canvas.setBrushSize(v))
        self._brush_size_action_spin = self._params_toolbar.addWidget(self._brush_size_spin)
        self._brush_size_actions = [
            self._brush_size_action_sep,
            self._brush_size_action_label,
            self._brush_size_action_spin,
        ]

        # -- Done button (shown for BS only, active once user starts painting) --
        self._params_toolbar.addSeparator()
        self._done_btn_sep = self._params_toolbar.actions()[-1]
        self._done_btn = QPushButton("  ✓ Done  ")
        self._done_btn.setStyleSheet(
            "QPushButton { background-color: #4CAF50; color: white; font-weight: bold;"
            " border-radius: 4px; padding: 3px 8px; }"
            "QPushButton:disabled { background-color: #aaaaaa; color: #dddddd; }"
        )
        self._done_btn.setEnabled(False)
        self._done_btn.clicked.connect(self._onBrushDone)
        self._done_btn_action = self._params_toolbar.addWidget(self._done_btn)
        self._done_btn_actions = [self._done_btn_sep, self._done_btn_action]

        # -- Auto-segment Method combo (grabcut / sam2), visible only in AS mode --
        self._params_toolbar.addSeparator()
        self._auto_method_sep = self._params_toolbar.actions()[-1]
        self._auto_method_action_label = self._params_toolbar.addWidget(QLabel("  Method: "))
        self._auto_method_combo = QComboBox()
        self._auto_method_combo.addItem("grabcut")
        self._auto_method_combo.addItem("sam2")
        self._auto_method_combo.setCurrentIndex(0)  # default: grabcut
        self._auto_method_combo.setFixedWidth(90)
        self._auto_method_combo.currentIndexChanged.connect(self._onAutoMethodChanged)
        self._auto_method_action_combo = self._params_toolbar.addWidget(self._auto_method_combo)
        self._auto_method_actions = [
            self._auto_method_sep,
            self._auto_method_action_label,
            self._auto_method_action_combo,
        ]

        # --- SAM2 config block (visible only in sam2 method) ---
        from libs.sam2_predictor import SAM2Predictor as _SAM2P

        self._params_toolbar.addSeparator()
        self._sam2_action_sep = self._params_toolbar.actions()[-1]

        # Model combobox
        self._sam2_action_model_label = self._params_toolbar.addWidget(QLabel("  Model: "))
        self._sam2_model_combo = QComboBox()
        # Friendly label → internal model type
        self._SAM2_MODEL_MAP = {
            "tiny": "hiera_t",
            "small": "hiera_s",
            "base plus": "hiera_b+",
            "large": "hiera_l",
            # HQ-SAM (segment_anything_hq) — auto-downloads from lkeab/hq-sam
            "HQ-SAM B": "vit_b_hq",
            "HQ-SAM L": "vit_l_hq",
            "HQ-SAM H": "vit_h_hq",
            "HQ-SAM tiny": "vit_tiny_hq",
        }
        for _label in [
            "tiny",
            "small",
            "base plus",
            "large",
            "HQ-SAM B",
            "HQ-SAM L",
            "HQ-SAM H",
            "HQ-SAM tiny",
        ]:
            self._sam2_model_combo.addItem(_label)
        _rev_map = {v: k for k, v in self._SAM2_MODEL_MAP.items()}
        _display = _rev_map.get(_SAM2P._model_type, "base plus")
        _idx = self._sam2_model_combo.findText(_display)
        self._sam2_model_combo.setCurrentIndex(_idx if _idx >= 0 else 2)  # default: base plus
        self._sam2_model_combo.currentIndexChanged.connect(self._onSam2ModelChanged)
        self._sam2_action_model = self._params_toolbar.addWidget(self._sam2_model_combo)

        # Device combobox (auto / cuda / cpu)
        self._sam2_action_device_label = self._params_toolbar.addWidget(QLabel("  Device: "))
        self._sam2_device_combo = QComboBox()
        for _dev in ["auto", "cuda", "cpu"]:
            self._sam2_device_combo.addItem(_dev)
        self._sam2_device_combo.setCurrentIndex(0)  # default: auto
        self._sam2_device_combo.setFixedWidth(80)
        self._sam2_device_combo.currentIndexChanged.connect(self._applySam2Config)
        self._sam2_action_device = self._params_toolbar.addWidget(self._sam2_device_combo)

        # Weights combobox (auto = HF Hub / local file)
        self._sam2_action_weights_label = self._params_toolbar.addWidget(QLabel("  Weights: "))
        self._sam2_weights_combo = QComboBox()
        self._sam2_weights_combo.addItem("auto (HF Hub)")
        self._sam2_weights_combo.addItem("local file")
        self._sam2_weights_combo.setFixedWidth(120)
        if _SAM2P._checkpoint and os.path.isfile(_SAM2P._checkpoint):
            self._sam2_weights_combo.setCurrentIndex(1)
        else:
            self._sam2_weights_combo.setCurrentIndex(0)
        self._sam2_weights_combo.currentIndexChanged.connect(self._onSam2WeightsModeChanged)
        self._sam2_action_weights = self._params_toolbar.addWidget(self._sam2_weights_combo)

        # PT file row (shown only when "local file" is selected)
        self._sam2_chk_edit = QLineEdit(
            _SAM2P._checkpoint if os.path.isfile(_SAM2P._checkpoint) else ""
        )
        self._sam2_chk_edit.setFixedWidth(220)
        self._sam2_chk_edit.setPlaceholderText("path to .pt file")
        self._sam2_chk_edit.editingFinished.connect(self._applySam2Config)
        self._sam2_action_chk_edit = self._params_toolbar.addWidget(self._sam2_chk_edit)
        self._sam2_browse_btn = QPushButton("…")
        self._sam2_browse_btn.setFixedWidth(28)
        self._sam2_browse_btn.clicked.connect(self._browseSam2Checkpoint)
        self._sam2_action_browse = self._params_toolbar.addWidget(self._sam2_browse_btn)

        # SAM2 Mode combo (single / multiple) — appended after weights block
        self._params_toolbar.addSeparator()
        self._sam2_seg_mode_sep = self._params_toolbar.actions()[-1]
        self._sam2_seg_mode_action_label = self._params_toolbar.addWidget(QLabel("  Mode: "))
        self._sam2_seg_mode_combo = QComboBox()
        self._sam2_seg_mode_combo.addItem("single")
        self._sam2_seg_mode_combo.addItem("multiple")
        self._sam2_seg_mode_combo.setCurrentIndex(0)
        self._sam2_seg_mode_combo.setFixedWidth(90)
        self._sam2_seg_mode_action_combo = self._params_toolbar.addWidget(self._sam2_seg_mode_combo)
        self._sam2_seg_mode_actions = [
            self._sam2_seg_mode_sep,
            self._sam2_seg_mode_action_label,
            self._sam2_seg_mode_action_combo,
        ]

        # -- Select sub-mode: Object (no vertex interaction) vs Vertices (full edit) --
        self._params_toolbar.addSeparator()
        self._select_submode_sep = self._params_toolbar.actions()[-1]
        self._select_submode_label_action = self._params_toolbar.addWidget(
            QLabel("  Select mode: ")
        )
        self._select_obj_btn = QToolButton()
        self._select_obj_btn.setText("Object")
        self._select_obj_btn.setToolTip(
            "Object mode — drag moves the whole shape; vertices are not interactive"
        )
        self._select_obj_btn.setCheckable(True)
        self._select_obj_btn.setChecked(True)
        self._select_vtx_btn = QToolButton()
        self._select_vtx_btn.setText("Vertices")
        self._select_vtx_btn.setToolTip(
            "Vertices mode — click/drag individual vertices; right-click to add/remove"
        )
        self._select_vtx_btn.setCheckable(True)
        self._select_submode_group = QButtonGroup(self)
        self._select_submode_group.setExclusive(True)
        self._select_submode_group.addButton(self._select_obj_btn, 0)
        self._select_submode_group.addButton(self._select_vtx_btn, 1)
        self._select_submode_group.buttonClicked.connect(self._onSelectSubModeChanged)
        self._select_obj_action = self._params_toolbar.addWidget(self._select_obj_btn)
        self._select_vtx_action = self._params_toolbar.addWidget(self._select_vtx_btn)
        self._select_mode_actions = [
            self._select_submode_sep,
            self._select_submode_label_action,
            self._select_obj_action,
            self._select_vtx_action,
        ]

        # -- Measure tool: Length / Area type toggle, Clear button, live result --
        self._params_toolbar.addSeparator()
        self._measure_sep = self._params_toolbar.actions()[-1]
        self._measure_type_label_action = self._params_toolbar.addWidget(QLabel("  Measure: "))
        self._measure_length_btn = QToolButton()
        self._measure_length_btn.setText("Length")
        self._measure_length_btn.setToolTip("Draw a multiline — click to add points, double-click to finish")
        self._measure_length_btn.setCheckable(True)
        self._measure_length_btn.setChecked(True)
        self._measure_area_btn = QToolButton()
        self._measure_area_btn.setText("Area")
        self._measure_area_btn.setToolTip(
            "Draw a polygon — click to add points, double-click or click the "
            "first point again to close and finish"
        )
        self._measure_area_btn.setCheckable(True)
        self._measure_type_group = QButtonGroup(self)
        self._measure_type_group.setExclusive(True)
        self._measure_type_group.addButton(self._measure_length_btn, 0)
        self._measure_type_group.addButton(self._measure_area_btn, 1)
        self._measure_type_group.buttonClicked.connect(self._onMeasureTypeChanged)
        self._measure_length_action = self._params_toolbar.addWidget(self._measure_length_btn)
        self._measure_area_action = self._params_toolbar.addWidget(self._measure_area_btn)

        self._measure_clear_btn = QPushButton("Clear")
        self._measure_clear_btn.setToolTip("Discard all measurements drawn on the canvas")
        self._measure_clear_btn.clicked.connect(
            lambda: hasattr(self, "canvas") and self.canvas.clearMeasurements()
        )
        self._measure_clear_action = self._params_toolbar.addWidget(self._measure_clear_btn)

        self._measure_result_label = QLabel("")
        self._measure_result_label.setStyleSheet("font-weight: bold; padding: 0 6px;")
        self._measure_result_action = self._params_toolbar.addWidget(self._measure_result_label)

        self._measure_actions = [
            self._measure_sep,
            self._measure_type_label_action,
            self._measure_length_action,
            self._measure_area_action,
            self._measure_clear_action,
            self._measure_result_action,
        ]

        # Group all SAM2 config actions (hidden by default, shown only in SAM2 method)
        self._sam2_config_actions = [
            self._sam2_action_sep,
            self._sam2_action_model_label,
            self._sam2_action_model,
            self._sam2_action_device_label,
            self._sam2_action_device,
            self._sam2_action_weights_label,
            self._sam2_action_weights,
            self._sam2_action_chk_edit,
            self._sam2_action_browse,
        ]
        # PT file widgets hidden until "local file" is chosen
        self._sam2_ptfile_actions = [self._sam2_action_chk_edit, self._sam2_action_browse]

        # -- Line Width (shown when a line-converted SEG shape is selected) --
        self._params_toolbar.addSeparator()
        self._line_width_sep = self._params_toolbar.actions()[-1]
        self._line_width_action_label = self._params_toolbar.addWidget(QLabel("  Line width: "))
        self._line_width_spin = QDoubleSpinBox()
        self._line_width_spin.setRange(0.01, 100_000.0)
        self._line_width_spin.setDecimals(2)
        self._line_width_spin.setSingleStep(0.5)
        self._line_width_spin.setValue(5.0)
        self._line_width_spin.setFixedWidth(90)
        self._line_width_spin.setToolTip("Buffer width (CRS units) for the selected line shape")
        self._line_width_action_spin = self._params_toolbar.addWidget(self._line_width_spin)

        self._line_width_slider = QSlider(Qt.Horizontal)
        self._line_width_slider.setRange(1, 10000)  # stored as value × 100 → [0.01, 100.0]
        self._line_width_slider.setValue(500)  # default 5.0
        self._line_width_slider.setFixedWidth(160)
        self._line_width_slider.setToolTip("Drag to change buffer width of the selected shape")
        self._line_width_action_slider = self._params_toolbar.addWidget(self._line_width_slider)

        self._line_width_apply_btn = QPushButton("Apply")
        self._line_width_apply_btn.setFixedWidth(60)
        self._line_width_apply_btn.setToolTip(
            "Re-buffer this shape and update the .seg.txt file on disk"
        )
        self._line_width_apply_btn.clicked.connect(self._onLineWidthApply)
        self._line_width_action_apply = self._params_toolbar.addWidget(self._line_width_apply_btn)

        self._line_width_actions = [
            self._line_width_sep,
            self._line_width_action_label,
            self._line_width_action_spin,
            self._line_width_action_slider,
            self._line_width_action_apply,
        ]

        # Debounce timer for the line-width slider
        self._line_width_timer = QTimer(self)
        self._line_width_timer.setSingleShot(True)
        self._line_width_timer.timeout.connect(self._onLineWidthChanged)

        # Wire slider ↔ spinbox (mutual update without recursion)
        self._line_width_slider.valueChanged.connect(self._onLineWidthSliderChanged)
        self._line_width_spin.valueChanged.connect(self._onLineWidthSpinChanged)
        self._line_width_updating = False  # guard flag

        # Hide all toolbar sections by default; shown via _show_params_for_mode()
        for _a in (
            self._simplif_actions
            + self._brush_size_actions
            + self._done_btn_actions
            + self._auto_method_actions
            + self._sam2_config_actions
            + self._sam2_seg_mode_actions
            + self._select_mode_actions
            + self._measure_actions
            + self._line_width_actions
        ):
            _a.setVisible(False)
        self._params_toolbar.setVisible(True)

        self.canvas.measureValueChanged.connect(self._onMeasureValueChanged)

        self.statusBar().showMessage("%s started." % __appname__)
        self.statusBar().show()

        # Application state.
        self.image = QImage()
        self.filePath = None
        self.recentFiles = []
        self.maxRecent = 7
        self.lineColor = None
        self.fillColor = None

        # Recent projects only; older versions also stored single images here.
        self.recentFiles = [
            f for f in settings.get(SETTING_RECENT_FILES) or [] if f.lower().endswith(".lbproj")
        ]

        # Do NOT restore window state to keep dock widgets always visible

        # Handle window geometry - only set if not maximized
        size = _as_qsize(settings.get(SETTING_WIN_SIZE), QSize(600, 500))
        position = QPoint(0, 0)
        saved_position = _as_qpoint(settings.get(SETTING_WIN_POSE), position)

        # Only restore size and position if not maximized
        if not self.isMaximized():
            # Fix the multiple monitors issue
            for screen in QGuiApplication.screens():
                if screen.availableGeometry().contains(saved_position):
                    position = saved_position
                    break
            self.resize(size)
            self.move(position)

        # Open the project given on the command line, otherwise the last one
        if not projectPath:
            projectPath = settings.get(SETTING_LAST_PROJECT)
        if projectPath and os.path.isfile(projectPath):
            self.queueEvent(partial(self.openProject, projectPath))
        Shape.line_color = self.lineColor = _as_qcolor(
            settings.get(SETTING_LINE_COLOR), DEFAULT_LINE_COLOR
        )
        Shape.fill_color = self.fillColor = _as_qcolor(
            settings.get(SETTING_FILL_COLOR), DEFAULT_FILL_COLOR
        )
        self.canvas.setDrawingColor(self.lineColor)

        # Populate the File menu dynamically.
        self.updateFileMenu()

        # Callbacks:
        self.zoomWidget.valueChanged.connect(self.paintCanvas)

        # Undo/Redo history
        from gui.history import UndoStack

        self.history = UndoStack(max_depth=20)
        self.history.set_actions(self.actions.undo, self.actions.redo)

        self.populateModeActions()

        # Display cursor coordinates at the right of status bar
        self.labelCoordinates = QLabel("")
        self.statusBar().addPermanentWidget(self.labelCoordinates)

        # Initialize the info widget display
        self.updateInfoWidget()

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Control:
            self.canvas.setDrawingShapeToSquare(False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Control:
            # Draw rectangle if Ctrl is pressed
            self.canvas.setDrawingShapeToSquare(True)

    def showEvent(self, event):
        """Handle window show event to ensure proper display after maximizing"""
        super(MainWindow, self).showEvent(event)

        # Ensure dock widgets are visible and properly sized on first show
        if not hasattr(self, "_docks_initialized"):
            self._docks_initialized = True
            QTimer.singleShot(100, self.ensureDockWidgetsVisible)

        # Delay scale adjustment to ensure window is fully shown
        if self.canvas and not self.image.isNull() and self.zoomMode != self.MANUAL_ZOOM:
            QTimer.singleShot(50, self.adjustScale)

    def noShapes(self):
        return not self.itemsToShapes

    def populateModeActions(self):
        self.tools.clear()
        addActions(self.tools, self.actions.toolbar)
        self.canvas.menus[0].clear()
        addActions(self.canvas.menus[0], self.actions.beginnerContext)
        self.menus.edit.clear()
        addActions(self.menus.edit, self.actions.editMenuFull)
        if hasattr(self, "_update_toolbar_for_label_type"):
            self._update_toolbar_for_label_type()

    def setDirty(self):
        self.dirty = True
        self.actions.save.setEnabled(True)

        # Update stat tracker whenever annotations are modified.
        # Always use the main-channel filename so that status is correctly
        # recorded even when a secondary channel (DTM, hillshade…) is active.
        if self.stat_tracker and self.filePath:
            filename = self._main_filename()
            if filename:
                self.stat_tracker.mark_modified(filename)

                # Update canvas background color
                if hasattr(self, "canvas"):
                    self.canvas.updateBackgroundColor()
                self.updateScrollAreaBackground()
                self.updateFileListItemColor(filename)

                # Update window title with new status
                self.updateWindowTitle()

    def setClean(self):
        self.dirty = False
        self.actions.save.setEnabled(False)
        self.actions.create.setEnabled(True)
        # Note: shape.modified flags are intentionally NOT cleared here.
        # They are managed by _session_modified_keys and persist across image navigation.

    def markShapeModified(self, shape):
        """Mark a single shape as modified and update its list item."""
        if shape is None:
            return
        shape.modified = True
        item = self.shapesToItems.get(shape)
        if item:
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)
        self._refreshLabelItemArea(shape)
        # Persist key so the flag survives navigation and application restarts
        # Keyed by the main-channel image: labels are shared by all channels.
        main_fp = self._main_file_path()
        if main_fp and shape.points:
            key = self._shape_key(shape)
            self._session_modified_keys.setdefault(main_fp, set()).add(key)
            if self.stat_tracker:
                self.stat_tracker.mark_shape_modified(os.path.basename(main_fp), key)

    @staticmethod
    def _shape_key(shape):
        """Stable identity key: rounded pixel coords + label. Survives save/reload."""
        pts = tuple((round(p.x()), round(p.y())) for p in shape.points)
        return (shape.label or "", pts)

    def _restoreModifiedFlags(self):
        """Re-apply modified visual flag to shapes touched earlier in this session."""
        main_fp = self._main_file_path()
        if not main_fp:
            return
        keys = self._session_modified_keys.get(main_fp)
        if not keys:
            return
        for shape, item in self.shapesToItems.items():
            if shape.points and self._shape_key(shape) in keys:
                shape.modified = True
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)
        if hasattr(self, "canvas"):
            self.canvas.repaint()

    def markSelectedShapeModified(self):
        """Slot connected to canvas.shapeMoved — marks the active shape as modified."""
        self.markShapeModified(self.canvas.selectedShape)

    def toggleActions(self, value=True):
        """Enable/Disable widgets which depend on an opened image."""
        for z in self.actions.zoomActions:
            z.setEnabled(value)
        for action in self.actions.onLoadActive:
            action.setEnabled(value)

    def queueEvent(self, function):
        QTimer.singleShot(200, function)

    def ensureDockWidgetsVisible(self):
        """Ensure all dock widgets are visible when no saved state exists"""
        from PySide6.QtCore import Qt

        docks = []
        if hasattr(self, "infodock"):
            docks.append(self.infodock)
        if hasattr(self, "filedock"):
            docks.append(self.filedock)
        if hasattr(self, "dock"):
            docks.append(self.dock)
        if hasattr(self, "channelDock"):
            docks.append(self.channelDock)

        # Make sure all are visible
        for dock in docks:
            dock.setVisible(True)
            dock.show()

        # Resize all docks to reasonable sizes
        if docks:
            sizes = [400] * len(docks)  # Give each dock 400 pixels width
            self.resizeDocks(docks, sizes, Qt.Horizontal)

        # Force layout update
        self.update()
        self.repaint()

    def status(self, message, delay=5000):
        self.statusBar().showMessage(message, delay)

    def _preloadNeighbors(self, current_filepath):
        """Preload previous and next images in background"""
        if not self.mImgList or current_filepath not in self.mImgList:
            return

        try:
            current_idx = self.mImgList.index(current_filepath)
            to_preload = []

            # Add next image
            if current_idx + 1 < len(self.mImgList):
                to_preload.append(self.mImgList[current_idx + 1])

            # Add previous image
            if current_idx - 1 >= 0:
                to_preload.append(self.mImgList[current_idx - 1])

            # Preload in background
            if to_preload:
                self.imageCache.preload(to_preload, read)
        except (ValueError, IndexError):
            pass

    # Removed: updateBboxInfo (bbox info panel deleted)

    def resetState(self):
        self.itemsToShapes.clear()
        self.shapesToItems.clear()
        self.labelList.clear()
        self.filePath = None
        self.imageData = None
        self.imageTooLarge = False
        self._initialAnnotationsState = None  # Reset initial state
        self._current_sidecar_path = None  # clear line-sidecar reference

        if hasattr(self, "labelCoordinates"):
            self.labelCoordinates.clear()
        # Bbox info panel removed: nothing to clear

    def currentItem(self):
        items = self.labelList.selectedItems()
        if items:
            return items[0]
        return None

    def addRecentFile(self, filePath):
        if filePath in self.recentFiles:
            self.recentFiles.remove(filePath)
        elif len(self.recentFiles) >= self.maxRecent:
            self.recentFiles.pop()
        self.recentFiles.insert(0, filePath)

    ## Callbacks ##

    def toggleDrawingSensitive(self, drawing=True):
        """In the middle of drawing, toggling between modes should be disabled."""
        self.actions.editMode.setEnabled(not drawing)
        # Update Done button state when brush mask changes
        if hasattr(self, "_done_btn") and self.canvas.drawingMode == "brush":
            has_mask = self.canvas._brushMask is not None
            self._done_btn.setEnabled(has_mask)
        if not drawing:
            # Cancel creation.
            self.canvas.setEditing(True)
            self.canvas.restoreCursor()
            self.actions.create.setEnabled(True)

    def toggleDrawMode(self, edit=True):
        self.canvas.setEditing(edit)
        self.actions.editMode.setEnabled(not edit)

    def _uncheck_all_mode_buttons(self):
        """Uncheck all exclusive mode toolbar buttons."""
        for _act_name in (
            "selectLabel",
            "create",
            "segPolygonMode",
            "freehandMode",
            "brushMode",
            "grabcutMode",
            "measureMode",
        ):
            _act = getattr(self.actions, _act_name, None)
            if _act and _act.isCheckable():
                _act.setChecked(False)

    def _show_params_for_mode(self, mode):
        """Show only the top-toolbar widgets relevant to *mode*.

        mode is one of: 'select', 'rect', 'polygon', 'freehand', 'brush', 'autoseg'
        """
        if not hasattr(self, "_simplif_actions"):
            return
        # Hide everything first
        for _a in (
            self._simplif_actions
            + self._brush_size_actions
            + self._done_btn_actions
            + self._auto_method_actions
            + self._sam2_config_actions
            + self._sam2_seg_mode_actions
            + self._select_mode_actions
            + self._measure_actions
        ):
            _a.setVisible(False)

        if mode == "freehand":
            for _a in self._simplif_actions:
                _a.setVisible(True)
        elif mode == "brush":
            for _a in self._simplif_actions:
                _a.setVisible(True)
            for _a in self._brush_size_actions:
                _a.setVisible(True)
            for _a in self._done_btn_actions:
                _a.setVisible(True)
            # Done button enabled only when brush mask exists
            has_mask = hasattr(self, "canvas") and self.canvas._brushMask is not None
            self._done_btn.setEnabled(has_mask)
        elif mode == "autoseg":
            for _a in self._simplif_actions:
                _a.setVisible(True)
            for _a in self._auto_method_actions:
                _a.setVisible(True)
            # SAM2 config visible only when method == sam2
            method = self._auto_method_combo.currentText()
            if method == "sam2":
                from libs.sam2_predictor import SAM2Predictor

                _rev = {v: k for k, v in self._SAM2_MODEL_MAP.items()}
                _disp = _rev.get(SAM2Predictor._model_type, "base plus")
                idx = self._sam2_model_combo.findText(_disp)
                self._sam2_model_combo.setCurrentIndex(idx if idx >= 0 else 2)
                if SAM2Predictor._checkpoint and os.path.isfile(SAM2Predictor._checkpoint):
                    self._sam2_weights_combo.setCurrentIndex(1)
                    self._sam2_chk_edit.setText(SAM2Predictor._checkpoint)
                else:
                    self._sam2_weights_combo.setCurrentIndex(0)
                for _a in self._sam2_config_actions:
                    _a.setVisible(True)
                for _a in self._sam2_seg_mode_actions:
                    _a.setVisible(True)
                self._onSam2WeightsModeChanged()
        elif mode == "select":
            for _a in self._select_mode_actions:
                _a.setVisible(True)
            # 'rect', 'polygon' → no params shown
        elif mode == "measure":
            for _a in self._measure_actions:
                _a.setVisible(True)

    def _onBrushDone(self):
        """Called when the green Done button is clicked in Brush Segment mode."""
        if hasattr(self, "canvas") and self.canvas._brushMask is not None:
            self.canvas._commitBrush()

    def _onSelectSubModeChanged(self, btn):
        """Switch canvas vertex_edit_mode based on Object/Vertices button."""
        vertex_mode = self._select_submode_group.id(btn) == 1  # 1 = Vertices
        project = getattr(self, "current_project", None)
        is_seg = bool(project and getattr(project, "label_type", "obb") == "segmentation")
        if vertex_mode and not is_seg:
            # Defensive: Vertices mode is SEG-only, button should already be
            # disabled for OBB projects, but don't let canvas state drift.
            vertex_mode = False
            self._select_obj_btn.setChecked(True)
        if hasattr(self, "canvas"):
            self.canvas.vertex_edit_mode = vertex_mode
            # Clear any stale vertex highlight when switching to Object mode
            if not vertex_mode:
                self.canvas.hVertex = None
                self.canvas.hEdge = self.canvas.hEdgeShape = self.canvas.hEdgePoint = None
                self.canvas.update()

    def setRectDrawMode(self):
        """Activate rectangle (OBB) drawing mode — the RD toggle button."""
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(False)
        self.canvas.setDrawingMode("obb")
        self.actions.create.setChecked(True)
        self.actions.editMode.setEnabled(True)
        self._show_params_for_mode("rect")
        self.canvas.setFocus()

    def setSegPolygonMode(self):
        """Activate polygon segmentation drawing mode."""
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(False)
        self.canvas.setDrawingMode("segmentation")
        self.actions.editMode.setEnabled(True)
        self.actions.segPolygonMode.setChecked(True)
        self._show_params_for_mode("polygon")
        self.canvas.setFocus()

    def _update_toolbar_for_label_type(self):
        """Show/hide toolbar actions based on current project label type."""
        project = getattr(self, "current_project", None)
        is_seg = bool(project and getattr(project, "label_type", "obb") == "segmentation")
        self.actions.create.setVisible(True)  # always show Rectangle Draw
        self.actions.segPolygonMode.setVisible(is_seg)
        self.actions.segPolygonMode.setEnabled(is_seg)
        self.actions.freehandMode.setVisible(is_seg)
        self.actions.freehandMode.setEnabled(is_seg)
        self.actions.brushMode.setVisible(is_seg)
        self.actions.brushMode.setEnabled(is_seg)
        self.actions.grabcutMode.setVisible(is_seg)
        self.actions.grabcutMode.setEnabled(is_seg)
        # sam2Mode has no button; hiding it also disables its "M" shortcut.
        self.actions.sam2Mode.setVisible(is_seg)
        self.actions.sam2Mode.setEnabled(is_seg)
        # Vertices sub-mode only makes sense for segmentation polygons — OBB
        # shapes are always 4 fixed corners, edited only as a whole object.
        if hasattr(self, "_select_vtx_btn"):
            self._select_vtx_btn.setEnabled(is_seg)
            self._select_vtx_btn.setToolTip(
                "Vertices mode — click/drag individual vertices; right-click to add/remove"
                if is_seg
                else "Vertices mode is only available for segmentation (SEG) labels"
            )
        # Ensure we always start in SL (select) mode after a project change
        self.setEditMode()

    def setEditMode(self):
        self._uncheck_all_mode_buttons()
        self.toggleDrawMode(True)
        # Reset drawingMode to obb so brush/grabcut overlays don't linger
        self.canvas.setDrawingMode("obb")
        self.labelSelectionChanged()
        self.actions.selectLabel.setChecked(True)
        self._show_params_for_mode("select")
        # Always enter Object sub-mode when activating Select Label
        if hasattr(self, "_select_obj_btn"):
            self._select_obj_btn.setChecked(True)
            self.canvas.vertex_edit_mode = False
        self.canvas.setFocus()

    def setBrushMode(self):
        """Activate the brush-paint segmentation tool."""
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(False)
        self.canvas.setDrawingMode("brush")
        self.actions.editMode.setEnabled(True)
        self.actions.brushMode.setChecked(True)
        self._show_params_for_mode("brush")
        self.canvas.setFocus()

    def setGrabcutMode(self):
        """Activate the Auto Segment tool (GrabCut or SAM2 via Method combo)."""
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(False)
        method = getattr(self, "_auto_method_combo", None)
        mode = method.currentText() if method is not None else "grabcut"
        self.canvas.setDrawingMode(mode)
        self.actions.editMode.setEnabled(True)
        self.actions.grabcutMode.setChecked(True)
        self._show_params_for_mode("autoseg")
        self.canvas.setFocus()

    def setFreehandMode(self):
        """Activate the freehand polygon drawing tool."""
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(False)
        self.canvas.setDrawingMode("freehand")
        self.actions.editMode.setEnabled(True)
        self.actions.freehandMode.setChecked(True)
        self._show_params_for_mode("freehand")
        self.canvas.setFocus()

    def setMeasureMode(self):
        """Activate the standalone Measure tool (length multiline / area polygon).

        While active, clicking on the canvas never selects, creates or edits
        labels — see Canvas.setMeasuring().
        """
        self._uncheck_all_mode_buttons()
        self.canvas.setEditing(True)
        measure_type = "area" if self._measure_area_btn.isChecked() else "length"
        self.canvas.setMeasuring(True, measure_type)
        self.actions.measureMode.setChecked(True)
        self.actions.editMode.setEnabled(True)
        self._show_params_for_mode("measure")
        self._measure_result_label.setText("")
        self.canvas.setFocus()

    def _onMeasureTypeChanged(self, btn):
        """Switch between Length and Area while the Measure tool is active."""
        measure_type = "area" if self._measure_type_group.id(btn) == 1 else "length"
        if hasattr(self, "canvas"):
            self.canvas.setMeasureType(measure_type)

    def _onMeasureValueChanged(self, text):
        """Update the live/finished measurement readout in the top toolbar."""
        self._measure_result_label.setText(text)

    def _sam_available(self):
        """Return True if PyTorch is installed; otherwise explain how to add it."""
        from libs.sam2_predictor import TORCH_MISSING_MESSAGE, torch_available

        if torch_available():
            return True
        QMessageBox.warning(self, "SAM2 not available", TORCH_MISSING_MESSAGE)
        return False

    def _onAutoMethodChanged(self):
        """Called when the Method combo (grabcut/sam2) changes in Auto Segment mode."""
        method = self._auto_method_combo.currentText()
        if method == "sam2" and not self._sam_available():
            self._auto_method_combo.setCurrentText("grabcut")  # re-enters this slot
            return
        self.canvas.setDrawingMode(method)
        # Re-apply param toolbar for autoseg to refresh SAM2 config visibility
        self._show_params_for_mode("autoseg")

    def setSam2Mode(self):
        """Shortcut ``M``: Auto Segment with Method = sam2.

        Selects sam2 in the Method combo and activates Auto Segment, so the
        toolbar button and the SAM2 parameter bar match the active tool.
        """
        if not self.actions.grabcutMode.isVisible():
            return  # Auto Segment exists only in segmentation projects
        if not self._sam_available():
            return
        self._auto_method_combo.setCurrentText("sam2")
        self.setGrabcutMode()

    def _onSam2ModelChanged(self):
        """Adjust weights mode automatically when the model type changes.

        - HQ-SAM types  → switch to 'local file' (auto-downloads if absent)
        - hiera_* types → keep current weights mode
        """
        from libs.sam2_predictor import SAM2Predictor

        selected_type = self._SAM2_MODEL_MAP.get(
            self._sam2_model_combo.currentText(), self._sam2_model_combo.currentText()
        )
        if selected_type in SAM2Predictor._HQ_TYPES:
            # HQ-SAM defaults to local file mode (auto-downloads if file absent)
            if self._sam2_weights_combo.currentIndex() != 1:
                self._sam2_weights_combo.setCurrentIndex(1)
                return  # _onSam2WeightsModeChanged will call _applySam2Config
        self._applySam2Config()

    def _onSam2WeightsModeChanged(self):
        """Show/hide the PT file input depending on the Weights combo selection."""
        if not hasattr(self, "_sam2_ptfile_actions"):
            return
        local = self._sam2_weights_combo.currentIndex() == 1  # "local file"
        for _a in self._sam2_ptfile_actions:
            _a.setVisible(local)
        self._applySam2Config()

    def _applySam2Config(self):
        """Apply current toolbar SAM2 config fields to the predictor."""
        from libs.sam2_predictor import SAM2Predictor

        # Resolve device: "auto" → cuda if available, else cpu
        dev_text = self._sam2_device_combo.currentText()
        if dev_text == "auto":
            try:
                import torch

                resolved_device = "cuda" if torch.cuda.is_available() else "cpu"
            except Exception:  # torch missing or broken CUDA setup
                resolved_device = "cpu"
        else:
            resolved_device = dev_text

        # Resolve checkpoint: "local file" → use text field, else empty (HF Hub)
        if self._sam2_weights_combo.currentIndex() == 1:
            checkpoint = self._sam2_chk_edit.text().strip()
        else:
            checkpoint = ""

        SAM2Predictor.configure(
            checkpoint=checkpoint,
            model_type=self._SAM2_MODEL_MAP.get(
                self._sam2_model_combo.currentText(), self._sam2_model_combo.currentText()
            ),
            device=resolved_device,
        )

    def _browseSam2Checkpoint(self):
        """Open a file dialog to pick a SAM2 checkpoint file."""
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select SAM2 checkpoint",
            "",
            "Model files (*.pt *.pth)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            self._sam2_chk_edit.setText(path)
            self._applySam2Config()

    def updateFileMenu(self):
        """Fill File → Open Recent with the recently opened projects."""
        menu = self.menus.recentFiles
        menu.clear()
        current = self.current_project_path
        files = [f for f in self.recentFiles if f != current and os.path.exists(f)]
        for i, f in enumerate(files):
            icon = newIcon("labels")
            action = QAction(icon, "&%d %s" % (i + 1, QFileInfo(f).fileName()), self)
            action.triggered.connect(partial(self.openProject, f))
            menu.addAction(action)

    def popLabelListMenu(self, point):
        self.menus.labelList.exec(self.labelList.mapToGlobal(point))

    def copyCoordinates(self):
        """Copy normalized coordinates of selected label to clipboard"""
        item = self.currentItem()
        if item is None:
            return

        # Get shape from item
        if item not in self.itemsToShapes:
            return

        shape = self.itemsToShapes[item]

        # Get image dimensions for normalization
        if self.image is None:
            return

        img_width = self.image.width()
        img_height = self.image.height()

        # Same normalisation as the label writers (libs.yolo_coords)
        from libs.yolo_coords import pixel_to_norm

        # Normalize all points
        normalized_coords = []
        for point in shape.points:
            x_norm = pixel_to_norm(point.x(), img_width)
            y_norm = pixel_to_norm(point.y(), img_height)
            normalized_coords.append(f"{x_norm:.6f} {y_norm:.6f}")

        # Format as single line with all coordinates
        coords_str = " ".join(normalized_coords)

        # Copy to clipboard
        clipboard = QApplication.clipboard()
        clipboard.setText(coords_str)

        # Show feedback
        self.statusBar().showMessage(f"Copied coordinates: {coords_str}", 2000)

    def openClassColorsDialog(self):
        from modules.class_colors_dialog import ClassColorsDialog
        import gui.lib as _lib

        # Collect known classes: project classes + anything in labelHist
        class_names = []
        if self.current_project and self.current_project.classes:
            class_names = list(self.current_project.classes)
        for name in self.labelHist or []:
            if name not in class_names:
                class_names.append(name)

        if not class_names:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.information(
                self, "Class Colors", "No classes defined. Open a project first."
            )
            return

        dlg = ClassColorsDialog(class_names, parent=self)
        if dlg.exec() == QDialog.Accepted:
            _lib._custom_class_colors.clear()
            _lib._custom_class_colors.update(dlg.get_overrides())
            self._refresh_shape_colors()

    def _refresh_shape_colors(self):
        """Reapply generateColorByText to all visible shapes and list items."""
        for shape, item in self.shapesToItems.items():
            color = generateColorByText(shape.label)
            shape.line_color = color
            shape.fill_color = color
            item.setBackground(color)
        if hasattr(self, "canvas"):
            self.canvas.update()

    def editLabel(self):
        if not self.canvas.editing():
            return
        item = self.currentItem()

        # Create a new dialog with current labelHist (available classes)
        if len(self.labelHist) > 0:
            editDialog = LabelDialog(parent=self, listItem=self.labelHist)
        else:
            editDialog = LabelDialog(parent=self, listItem=None)

        old_text = item.text()
        text = editDialog.popUp(old_text)
        if text is not None:
            item.setText(text)
            item.setBackground(generateColorByText(text))
            shape = self.itemsToShapes.get(item)
            self.markShapeModified(shape)
            # Record class change for undo
            if shape is not None and text != old_text:
                from gui.history import ChangeClassCommand

                self.history.push(ChangeClassCommand(shape, old_text, text), self)
            self.setDirty()

    def fileitemDoubleClicked(self, item=None):
        currIndex = self.mImgList.index(item.text())
        if currIndex < len(self.mImgList):
            filename = self.mImgList[currIndex]
            if filename:
                # Save current view state (zoom and scroll position)
                saved_zoom_value = self.zoomWidget.value()
                saved_zoom_mode = self.zoomMode

                # Remember current channel by checking file path
                current_channel = self._get_current_channel()

                # If viewing a secondary channel, calculate the path in that channel
                target_filename = self._get_target_filename_for_channel(filename, current_channel)

                # Set flag to maintain zoom and center on first object
                self._navigating_images = True
                self._saved_zoom_for_nav = saved_zoom_value
                self._saved_zoom_mode_for_nav = saved_zoom_mode
                # Set main_filePath to the main-channel file BEFORE loadFile, exactly
                # like openNextImg/openPrevImg do. loadFile() skips updating
                # main_filePath while _navigating_images is True (trusting the
                # caller already set it), so without this the double-click path
                # used to leave main_filePath stale when double-clicking while a
                # secondary channel was active — causing arrow-key navigation,
                # stat tracking (_main_filename) and channel resolution to
                # subsequently act on the wrong image.
                self.main_filePath = filename

                # Persist status changes of the image being left, as the
                # arrow-key navigation (openNextImg / openPrevImg) does.
                self._flush_stat_to_project()
                self.loadFile(target_filename)

                # Clear the flag
                self._navigating_images = False

    # React to canvas signals.
    def shapeSelectionChanged(self, selected=False):
        if self._noSelectionSlot:
            self._noSelectionSlot = False
        else:
            shape = self.canvas.selectedShape
            if shape:
                self.shapesToItems[shape].setSelected(True)
            else:
                self.labelList.clearSelection()
        self.actions.delete.setEnabled(selected)
        self.actions.copy.setEnabled(selected)
        self.actions.edit.setEnabled(selected)
        self._updateLineWidthToolbar()

    def copySelectedShape(self):
        copied = self.canvas.copySelectedShape()
        self.addLabel(copied)
        self.markShapeModified(copied)
        # Record for undo
        from gui.history import AddShapeCommand

        self.history.push(AddShapeCommand(copied), self)
        # fix copy and delete
        self.shapeSelectionChanged(True)

    def navigateLabelList(self, direction):
        """Select previous (direction=-1) or next (direction=+1) item in labelList."""
        count = self.labelList.count()
        if count == 0:
            return
        current = self.labelList.currentRow()
        if current < 0:
            new_row = 0 if direction > 0 else count - 1
        else:
            new_row = (current + direction) % count
        self.labelList.setCurrentRow(new_row)
        self.labelSelectionChanged()

    def labelSelectionChanged(self):
        item = self.currentItem()
        if item and self.canvas.editing():
            self._noSelectionSlot = True
            self.canvas.selectShape(self.itemsToShapes[item])

    def _updateLineWidthToolbar(self):
        """Show/hide the Line Width toolbar block depending on the selected shape."""
        shape = self.canvas.selectedShape
        has_sidecar = (
            shape is not None
            and getattr(shape, "sidecar_index", None) is not None
            and getattr(self, "_current_sidecar_path", None) is not None
        )
        for _a in self._line_width_actions:
            _a.setVisible(has_sidecar)

        if not has_sidecar:
            return

        # Pre-fill the spin/slider with the stored width for this shape
        from libs.line_to_yolo import get_shape_stored_width, read_sidecar

        sidecar = read_sidecar(self._current_sidecar_path)
        if sidecar is None:
            return
        stored = get_shape_stored_width(sidecar, shape.sidecar_index)
        if stored is not None:
            self._line_width_updating = True
            self._line_width_spin.setValue(stored)
            self._line_width_slider.setValue(max(1, min(10000, int(round(stored * 100)))))
            self._line_width_updating = False

    def _onLineWidthSliderChanged(self, value: int):
        if self._line_width_updating:
            return
        self._line_width_updating = True
        self._line_width_spin.setValue(value / 100.0)
        self._line_width_updating = False
        self._line_width_timer.start(200)

    def _onLineWidthSpinChanged(self, value: float):
        if self._line_width_updating:
            return
        self._line_width_updating = True
        slider_val = max(1, min(10000, int(round(value * 100))))
        self._line_width_slider.setValue(slider_val)
        self._line_width_updating = False
        self._line_width_timer.start(200)

    def _onLineWidthChanged(self):
        """Debounced callback: preview the re-buffered shape on the canvas."""
        self._applyLineWidthToShape(write_to_disk=False)

    def _onLineWidthApply(self):
        """Apply button: re-buffer the shape and persist the .seg.txt file."""
        self._applyLineWidthToShape(write_to_disk=True)

    def _applyLineWidthToShape(self, write_to_disk: bool = False):
        """Re-buffer the selected shape with the current width value.

        Parameters
        ----------
        write_to_disk : bool
            If True, also save the labels of the current image (the canvas, so
            manual edits of other shapes are kept). The shape's width is always
            stored in the sidecar.
        """
        shape = self.canvas.selectedShape
        if shape is None or getattr(shape, "sidecar_index", None) is None:
            return
        sidecar_path = getattr(self, "_current_sidecar_path", None)
        if not sidecar_path:
            return

        from libs.line_to_yolo import rebuffer_single_shape_points, read_sidecar, write_sidecar

        sidecar = read_sidecar(sidecar_path)
        if sidecar is None:
            return

        width = self._line_width_spin.value()
        img_w = self.canvas.pixmap.width() if self.canvas.pixmap else self.image.width()
        img_h = self.canvas.pixmap.height() if self.canvas.pixmap else self.image.height()

        new_pts = rebuffer_single_shape_points(sidecar, shape.sidecar_index, width, img_w, img_h)
        if new_pts is None:
            return

        # Replace points in-place on the shape
        from PySide6.QtCore import QPointF
        from gui.shape import SegmentationShape

        if isinstance(shape, SegmentationShape):
            shape._invalidate_path()

        shape.points = [QPointF(x, y) for x, y in new_pts]
        self.markShapeModified(shape)
        self.setDirty()
        self.canvas.update()

        # Always persist the width so it survives reselection and reopening the project
        line_shapes = sidecar.get("line_shapes", [])
        if shape.sidecar_index < len(line_shapes) and line_shapes[shape.sidecar_index]:
            line_shapes[shape.sidecar_index]["width"] = width
            try:
                write_sidecar(sidecar_path, sidecar)
            except OSError as exc:
                self.statusBar().showMessage(f"Could not save sidecar: {exc}", 4000)
                return

        if write_to_disk:
            # Save the canvas (not a rebuild from the sidecar): manual edits of
            # the other shapes stay, and the sidecar is realigned on save.
            self.saveFile()
            self.statusBar().showMessage(
                f"Shape re-buffered at {width:.2f} CRS units — saved.", 3000
            )

    def labelItemChanged(self, item):
        # Root "All" toggled: propagate to all class nodes and shape items.
        if item.parent() is None and item is self.labelList.all_root():
            state = item.checkState(0)
            self.labelList.blockSignals(True)
            # Iterate through all class nodes (children of All)
            for i in range(item.childCount()):
                class_node = item.child(i)
                class_node.setCheckState(0, state)
                # Iterate through all shape items in each class
                for j in range(class_node.childCount()):
                    shape_item = class_node.child(j)
                    shape_item.setCheckState(state)
                    shape = self.itemsToShapes.get(shape_item)
                    if shape is not None:
                        self.canvas.setShapeVisible(shape, state == Qt.Checked)
            self.labelList.blockSignals(False)
            return

        # Class-node toggled: propagate check state to all child shape items.
        if item.parent() is self.labelList.all_root():
            state = item.checkState(0)
            self.labelList.blockSignals(True)
            for i in range(item.childCount()):
                child = item.child(i)
                child.setCheckState(state)  # single-arg shim on HashableQListWidgetItem
                shape = self.itemsToShapes.get(child)
                if shape is not None:
                    self.canvas.setShapeVisible(shape, state == Qt.Checked)
            self.labelList.blockSignals(False)
            self.labelList._update_all_root_from_classes()
            return

        # Shape item changed.
        shape = self.itemsToShapes.get(item)
        if shape is None:
            return
        label = item.text()
        if label != shape.label:
            shape.label = item.text()
            shape.line_color = generateColorByText(shape.label)
            self.markShapeModified(shape)
            self.setDirty()
        else:  # User probably changed item visibility
            self.canvas.setShapeVisible(shape, item.checkState() == Qt.Checked)
            # Update parent class node state based on children
            class_node = item.parent()
            if class_node is not None:
                self.labelList.blockSignals(True)
                self.labelList._update_class_node_from_shapes(class_node)
                # Update All root state based on class node states
                self.labelList._update_all_root_from_classes()
                self.labelList.blockSignals(False)

    # Callback functions:
    def newShape(self):
        """Pop-up and give focus to the label editor.

        position MUST be in global coordinates.
        """
        if len(self.labelHist) > 0:
            self.labelDialog = LabelDialog(parent=self, listItem=self.labelHist)

        text = self.labelDialog.popUp(text=self.prevLabelText)
        if text is not None:
            self.prevLabelText = text
            generate_color = generateColorByText(text)
            shape = self.canvas.setLastLabel(text, generate_color, generate_color)
            self.addLabel(shape)
            self.markShapeModified(shape)
            # Record add-shape for undo
            from gui.history import AddShapeCommand

            self.history.push(AddShapeCommand(shape), self)
            # After shape committed, stay in current drawing mode where appropriate.
            mode = self.canvas.drawingMode
            if mode in ("brush", "grabcut", "sam2"):
                # Stay in the same auto-seg / brush mode; just reset Done button
                if mode == "brush" and hasattr(self, "_done_btn"):
                    self._done_btn.setEnabled(False)
            elif mode in ("segmentation", "freehand"):
                pass  # stay in polygon drawing mode for the next shape
            else:
                # OBB mode → stay in RD mode ready for next rectangle
                pass
            self.setDirty()

            if text not in self.labelHist:
                self.labelHist.append(text)
        else:
            # self.canvas.undoLastLine()
            self.canvas.resetAllLines()
            # Stay in current drawing mode after Cancel/Esc in label dialog
            _mode = self.canvas.drawingMode
            if _mode == "segmentation":
                self.setSegPolygonMode()
            elif _mode == "freehand":
                self.setFreehandMode()
            elif _mode == "brush":
                self.setBrushMode()
            elif _mode in ("grabcut", "sam2"):
                self.setGrabcutMode()
            else:
                self.setRectDrawMode()

    def getCurrentChannelName(self):
        """Get the name of the currently displayed channel."""
        if not self.filePath:
            return None
        current_dir = os.path.normpath(os.path.dirname(self.filePath))
        if getattr(self, "current_project", None):
            for ch in self.current_project.channels:
                if os.path.normpath(ch.path) == current_dir:
                    return ch.name.upper()
        return None

    def resizeEvent(self, event):
        # Rescale and redraw main image
        if self.canvas and not self.image.isNull() and self.zoomMode != self.MANUAL_ZOOM:
            # Use QTimer to delay adjustScale to avoid conflicts during maximizing
            QTimer.singleShot(0, self.adjustScale)
            # Redraw canvas after scale adjustment
            QTimer.singleShot(50, self.paintCanvas)

        # Refresh preview images to maintain aspect ratio at new size
        if hasattr(self, "channelTabWidget") and self.channelTabWidget:
            if hasattr(self, "filePath") and self.filePath:
                QTimer.singleShot(100, self.updateChannelPreviews)

        super(MainWindow, self).resizeEvent(event)

    def closeEvent(self, event):
        # Auto-save if there are unsaved changes
        if self.dirty and self.filePath and self.oriented_bbox_dir:
            self.saveFile()
        # Persist per-image status (rejected / viewed / modified) to the .lbproj;
        # otherwise changes made since the last navigation would be lost.
        self._flush_stat_to_project()

        settings = self.settings
        # Save window geometry only if not maximized
        if not self.isMaximized():
            # Plain tuples, not Qt objects: the pickle must not depend on a Qt binding
            settings[SETTING_WIN_SIZE] = (self.size().width(), self.size().height())
            settings[SETTING_WIN_POSE] = (self.pos().x(), self.pos().y())
        else:
            # Keep the previous size/position for when window is restored
            pass
        # Do NOT save window state to keep dock widgets always visible
        # settings[SETTING_WIN_STATE] = self.saveState()
        settings[SETTING_LINE_COLOR] = self.lineColor.getRgb()
        settings[SETTING_FILL_COLOR] = self.fillColor.getRgb()
        settings[SETTING_RECENT_FILES] = self.recentFiles

        # Save last project path
        if getattr(self, "current_project_path", None) and os.path.exists(
            self.current_project_path
        ):
            settings[SETTING_LAST_PROJECT] = self.current_project_path
        else:
            settings[SETTING_LAST_PROJECT] = ""

        # Drop keys written by older versions (directory mode, classes file, …)
        for key in _OBSOLETE_SETTINGS:
            settings.data.pop(key, None)

        settings[SETTING_CLASS_COLORS] = dump_class_colors()
        settings.save()

    def undoAction(self):
        self.history.undo(self)

    def redoAction(self):
        self.history.redo(self)

    def deleteSelectedShape(self):
        shape = self.canvas.selectedShape
        if shape is None:
            return
        # Record removal for undo before the shape is detached
        from gui.history import RemoveShapeCommand

        cmd = RemoveShapeCommand(shape)
        self.remLabel(self.canvas.deleteSelected())
        self.history.push(cmd, self)
        self.setDirty()
        if self.noShapes():
            for action in self.actions.onShapesPresent:
                action.setEnabled(False)

    def copyShape(self):
        self.canvas.endMove(copy=True)
        self.addLabel(self.canvas.selectedShape)
        self.setDirty()

    def moveShape(self):
        self.canvas.endMove(copy=False)
        self.setDirty()

    def loadYOLOTOBBXTByFilename(self, txtPath):
        """Load YOLO OBB format annotation file"""
        if self.filePath is None:
            return
        if os.path.isfile(txtPath) is False:
            return

        # Check if image and canvas pixmap are properly loaded
        if self.image is None or self.image.isNull():
            logger.warning("Cannot load annotations: image not loaded")
            return
        if not hasattr(self, "canvas") or self.canvas.pixmap is None:
            logger.warning("Cannot load annotations: canvas pixmap not ready")
            return

        # Defensive guard: txtPath is derived from self.filePath by the caller
        # (loadFile) right before this method runs. If self.filePath no longer
        # matches the file txtPath was computed for, the current image has
        # changed since the call was made and loading these labels now would
        # attach one image's annotations to a different, already-displayed
        # image. This should no longer be reachable now that loadFile() is
        # reentrancy-guarded, but is kept as a defense-in-depth check.
        expected_stem = os.path.basename(txtPath)
        if expected_stem.lower().endswith(TXT_EXT):
            expected_stem = expected_stem[: -len(TXT_EXT)]
        current_stem = os.path.splitext(os.path.basename(self.filePath))[0]
        if expected_stem != current_stem:
            logger.warning(
                "Skipping stale OBB annotation load for %r; current image is now %r",
                txtPath,
                self.filePath,
            )
            return

        try:
            # Use current classes from labelHist if available, otherwise let YoloOBBReader find classes.txt
            current_classes = self.labelHist if self.labelHist else None
            tYoloOBBParseReader = YoloOBBReader(
                txtPath, self.image, current_classes=current_classes
            )
            shapes = tYoloOBBParseReader.getShapes()
            self.loadOBBLabels(shapes)
        except Exception as e:
            # Don't crash, just continue without loading labels
            logger.error("Error loading YOLO OBB file %s: %s", txtPath, e)


# Settings hold window geometry and colours as plain tuples (files written by
# the PyQt5 version are read back as tuples too, see libs/settings.py).
def _as_qsize(value, default):
    if isinstance(value, QSize):
        return value
    try:
        return QSize(int(value[0]), int(value[1]))
    except (TypeError, ValueError, IndexError):
        return default


def _as_qpoint(value, default):
    if isinstance(value, QPoint):
        return value
    try:
        return QPoint(int(value[0]), int(value[1]))
    except (TypeError, ValueError, IndexError):
        return default


def _as_qcolor(value, default):
    if isinstance(value, QColor):
        return QColor(value)
    try:
        return QColor(*(int(v) for v in value[:4]))
    except (TypeError, ValueError):
        return QColor(default)


def get_main_app(argv=None):
    """
    Standard boilerplate Qt application code.
    Do everything but app.exec() -- so that we can test the application in one thread

    Usage: labelEarth.py [project.lbproj]
    Without an argument the last opened project is restored.
    """
    argv = list(argv) if argv else [__appname__]
    app = QApplication(argv)
    app.setApplicationName(__appname__)
    app.setWindowIcon(newIcon("app"))
    win = MainWindow(argv[1] if len(argv) >= 2 else None)
    win.show()
    return app, win


# Route unhandled exceptions in slots to the default hook, which only prints
# them (PyQt5 used to abort the whole application without this override).
def except_hook(cls, exception, traceback):
    sys.__excepthook__(cls, exception, traceback)


def main():
    """construct main app and run it"""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    app, win = get_main_app(sys.argv)
    rc = app.exec()
    # Destroy the window while the QApplication still exists.  Reference cycles
    # (signal connections, lambdas) keep it alive past main(); PySide6 would then
    # free its Qt objects during interpreter shutdown, after the application,
    # and the process could crash on exit.
    win.deleteLater()
    del win
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return rc


if __name__ == "__main__":
    sys.excepthook = except_hook
    sys.exit(main())
