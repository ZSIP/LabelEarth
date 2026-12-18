#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
UI Setup Module - Handles creation and configuration of all UI widgets
"""


from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from gui.label_tree_widget import LabelTreeWidget
from gui.zoomWidget import ZoomWidget
from gui.histogram_widget import HistogramWidget


class ResizeEventFilter(QObject):
    """Event filter to detect widget resize events"""

    resized = Signal()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.resized.emit()
        return super().eventFilter(obj, event)


class UISetup:
    """Handles all UI widget creation and layout setup"""

    def __init__(self, main_window):
        self.main_window = main_window

    def setup_all_widgets(self):
        """Setup all UI widgets - main entry point"""
        self._setup_label_list()
        self._setup_file_list()
        self._setup_information_dock()
        self._setup_channel_preview()
        self._setup_zoom_and_color()
        self._setup_canvas_area()
        self._setup_resize_filters()
        self._setup_dock_positions()  # Setup dock positions and features

    def _setup_label_list(self):
        """Setup label list widget and dock"""
        mw = self.main_window
        getStr = lambda strId: mw.stringBundle.getString(strId)

        listLayout = QVBoxLayout()
        listLayout.setContentsMargins(0, 0, 0, 0)

        # Button row: "Change Class" (editButton) + "Colors…"
        btnRowWidget = QWidget()
        btnRow = QHBoxLayout(btnRowWidget)
        btnRow.setContentsMargins(0, 0, 0, 0)
        btnRow.setSpacing(4)

        mw.editButton = QToolButton()
        mw.editButton.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        btnRow.addWidget(mw.editButton)

        mw.classColorsButton = QToolButton()
        mw.classColorsButton.setText("Colors…")
        mw.classColorsButton.setToolTip("Assign custom display colors to label classes")
        mw.classColorsButton.clicked.connect(lambda: mw.openClassColorsDialog())
        btnRow.addWidget(mw.classColorsButton)
        btnRow.addStretch()

        mw.showAreaCheckbox = QCheckBox("Show area")
        mw.showAreaCheckbox.setChecked(False)
        mw.showAreaCheckbox.setToolTip(
            "Display each shape's ground area in square meters (requires a georeferenced image)"
        )
        mw.showAreaCheckbox.toggled.connect(mw.onShowAreaToggled)
        btnRow.addWidget(mw.showAreaCheckbox)

        listLayout.addWidget(btnRowWidget)

        # Create label list (tree grouped by class)
        mw.labelList = LabelTreeWidget()
        labelListContainer = QWidget()
        labelListContainer.setLayout(listLayout)
        mw.labelList.itemActivated.connect(mw.labelSelectionChanged)
        mw.labelList.itemSelectionChanged.connect(mw.labelSelectionChanged)
        mw.labelList.itemDoubleClicked.connect(mw.centerOnShape)
        mw.labelList.itemChanged.connect(lambda item, col: mw.labelItemChanged(item))
        listLayout.addWidget(mw.labelList)

        mw.dock = QDockWidget(getStr("boxLabelText"), mw)
        mw.dock.setObjectName(getStr("labels"))
        mw.dock.setWidget(labelListContainer)

    def _setup_file_list(self):
        """Setup file list widget and dock"""
        mw = self.main_window
        getStr = lambda strId: mw.stringBundle.getString(strId)

        mw.fileListWidget = QListWidget()
        mw.fileListWidget.itemDoubleClicked.connect(mw.fileitemDoubleClicked)
        mw.fileListWidget.setContextMenuPolicy(Qt.CustomContextMenu)
        mw.fileListWidget.customContextMenuRequested.connect(mw.showFileListContextMenu)

        # Create filter controls (without GroupBox title)
        filterWidget = QWidget()
        filterLayout = QVBoxLayout()
        filterLayout.setContentsMargins(5, 5, 5, 5)
        filterLayout.setSpacing(5)

        # Rejected filter
        rejectedFilterLayout = QHBoxLayout()
        rejectedFilterLayout.setSpacing(5)
        rejectedLabel = QLabel("Rejected:")
        rejectedLabel.setMinimumWidth(60)
        rejectedLabel.setMaximumWidth(60)
        mw.rejectedFilterCombo = QComboBox()
        mw.rejectedFilterCombo.addItem("All files", "all")
        mw.rejectedFilterCombo.addItem("Show rejected only", "only")
        mw.rejectedFilterCombo.addItem("Hide rejected", "exclude")
        mw.rejectedFilterCombo.currentIndexChanged.connect(mw.applyFileListFilters)
        rejectedFilterLayout.addWidget(rejectedLabel)
        rejectedFilterLayout.addWidget(mw.rejectedFilterCombo)

        # Modified filter
        modifiedFilterLayout = QHBoxLayout()
        modifiedFilterLayout.setSpacing(5)
        modifiedLabel = QLabel("Modified:")
        modifiedLabel.setMinimumWidth(60)
        modifiedLabel.setMaximumWidth(60)
        mw.modifiedFilterCombo = QComboBox()
        mw.modifiedFilterCombo.addItem("All files", "all")
        mw.modifiedFilterCombo.addItem("Show modified only", "only")
        mw.modifiedFilterCombo.addItem("Hide modified", "exclude")
        mw.modifiedFilterCombo.currentIndexChanged.connect(mw.applyFileListFilters)
        modifiedFilterLayout.addWidget(modifiedLabel)
        modifiedFilterLayout.addWidget(mw.modifiedFilterCombo)

        # Viewed filter
        viewedFilterLayout = QHBoxLayout()
        viewedFilterLayout.setSpacing(5)
        viewedLabel = QLabel("Viewed:")
        viewedLabel.setMinimumWidth(60)
        viewedLabel.setMaximumWidth(60)
        mw.viewedFilterCombo = QComboBox()
        mw.viewedFilterCombo.addItem("All files", "all")
        mw.viewedFilterCombo.addItem("Show viewed only", "only")
        mw.viewedFilterCombo.addItem("Hide viewed", "exclude")
        mw.viewedFilterCombo.currentIndexChanged.connect(mw.applyFileListFilters)
        viewedFilterLayout.addWidget(viewedLabel)
        viewedFilterLayout.addWidget(mw.viewedFilterCombo)

        filterLayout.addLayout(rejectedFilterLayout)
        filterLayout.addLayout(modifiedFilterLayout)
        filterLayout.addLayout(viewedFilterLayout)
        filterWidget.setLayout(filterLayout)

        filelistLayout = QVBoxLayout()
        filelistLayout.setContentsMargins(0, 0, 0, 0)
        filelistLayout.addWidget(filterWidget)

        # Filename filter: case-insensitive substring match on file names
        nameFilterWidget = QWidget()
        nameFilterLayout = QHBoxLayout(nameFilterWidget)
        nameFilterLayout.setContentsMargins(5, 0, 5, 5)
        nameFilterLayout.setSpacing(5)
        nameFilterLabel = QLabel("Filter:")
        nameFilterLabel.setMinimumWidth(60)
        nameFilterLabel.setMaximumWidth(60)
        mw.fileNameFilterEdit = QLineEdit()
        mw.fileNameFilterEdit.setPlaceholderText("part of file name…")
        mw.fileNameFilterEdit.setClearButtonEnabled(True)
        mw.fileNameFilterEdit.textChanged.connect(mw.applyFileListFilters)
        nameFilterLayout.addWidget(nameFilterLabel)
        nameFilterLayout.addWidget(mw.fileNameFilterEdit)
        filelistLayout.addWidget(nameFilterWidget)

        # Image counter label: "123 / 1000"
        mw.imageCounterLabel = QLabel("")
        mw.imageCounterLabel.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        mw.imageCounterLabel.setStyleSheet(
            "QLabel { color: #666; font-size: 11px; padding: 0 4px; }"
        )
        mw.imageCounterLabel.setFixedHeight(18)
        filelistLayout.addWidget(mw.imageCounterLabel)

        # Progress bar shown during loading
        mw.fileListProgressBar = QProgressBar()
        mw.fileListProgressBar.setRange(0, 0)  # indeterminate by default
        mw.fileListProgressBar.setTextVisible(True)
        mw.fileListProgressBar.setFormat("Loading…  %p%")
        mw.fileListProgressBar.setFixedHeight(18)
        mw.fileListProgressBar.hide()
        filelistLayout.addWidget(mw.fileListProgressBar)

        filelistLayout.addWidget(mw.fileListWidget)
        fileListContainer = QWidget()
        fileListContainer.setLayout(filelistLayout)

        mw.filedock = QDockWidget(getStr("fileList"), mw)
        mw.filedock.setObjectName(getStr("files"))
        mw.filedock.setWidget(fileListContainer)

    def _setup_information_dock(self):
        """Setup information dock widget with tabs for directories info and progress"""
        mw = self.main_window

        # Create tab widget
        mw.informationTabWidget = QTabWidget()

        # ===== Tab 1: Project summary (channels, labels dir, classes) =====
        directoriesTab = QWidget()
        directoriesLayout = QVBoxLayout()
        directoriesLayout.setContentsMargins(0, 0, 0, 0)

        mw.infoTextWidget = QTextEdit()
        mw.infoTextWidget.setReadOnly(True)
        mw.infoTextWidget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        mw.infoTextWidget.setPlainText("No project open.")
        directoriesLayout.addWidget(mw.infoTextWidget, stretch=1)
        directoriesTab.setLayout(directoriesLayout)

        # ===== Tab 2: Progress =====
        progressTab = QWidget()
        progressLayout = QVBoxLayout()
        progressLayout.setContentsMargins(0, 0, 0, 0)
        progressLayout.setSpacing(2)

        # Create labels for All, Seen, Edited, and Rejected
        mw.progressAllLabel = QLabel("All: 0")
        mw.progressSeenLabel = QLabel("Seen: 0")
        mw.progressEditedLabel = QLabel("Edited: 0")
        mw.progressRejectedLabel = QLabel("Rejected: 0")

        # Style the labels with background colors matching file list colors
        # White for all and seen, light orange (255, 220, 150) for edited, light red (255, 180, 180) for rejected
        mw.progressAllLabel.setStyleSheet(
            "QLabel { background-color: rgb(255, 255, 255); padding: 5px; border: 1px solid #ccc; }"
        )
        mw.progressSeenLabel.setStyleSheet(
            "QLabel { background-color: rgb(255, 255, 255); padding: 5px; border: 1px solid #ccc; }"
        )
        mw.progressEditedLabel.setStyleSheet(
            "QLabel { background-color: rgb(255, 220, 150); padding: 5px; border: 1px solid #ccc; }"
        )
        mw.progressRejectedLabel.setStyleSheet(
            "QLabel { background-color: rgb(255, 180, 180); padding: 5px; border: 1px solid #ccc; }"
        )

        # Set minimum height for visibility
        mw.progressAllLabel.setMinimumHeight(25)
        mw.progressSeenLabel.setMinimumHeight(25)
        mw.progressEditedLabel.setMinimumHeight(25)
        mw.progressRejectedLabel.setMinimumHeight(25)

        progressLayout.addWidget(mw.progressAllLabel)
        progressLayout.addWidget(mw.progressSeenLabel)
        progressLayout.addWidget(mw.progressEditedLabel)
        progressLayout.addWidget(mw.progressRejectedLabel)
        progressTab.setLayout(progressLayout)

        # Add tabs to tab widget
        mw.informationTabWidget.addTab(directoriesTab, "Basic Info")
        mw.informationTabWidget.addTab(progressTab, "Progress")

        # ===== Tab 3: Histogram =====
        mw.histogramWidget = HistogramWidget(mw)
        mw.informationTabWidget.addTab(mw.histogramWidget, "Histogram")

        # Create the dock widget
        mw.infodock = QDockWidget("Information", mw)
        mw.infodock.setObjectName("info")
        mw.infodock.setWidget(mw.informationTabWidget)
        mw.infodock.setMinimumHeight(150)

    def _setup_channel_preview(self):
        """Setup channel preview widget with tabs for Previews and List views"""
        mw = self.main_window

        # Create tab widget to hold both preview and list views
        mw.channelTabWidget = QTabWidget()

        # ===== Tab 1: Previews =====
        previewTab = QWidget()
        previewLayout = QHBoxLayout()
        previewLayout.setContentsMargins(2, 2, 2, 2)
        previewLayout.setSpacing(2)

        # Calculate how many preview canvases we need
        # Total channels = main + all secondary channels
        # When viewing one channel, we need to show all others
        total_channels = 1 + len(mw.secondary_names)  # main + secondary
        num_previews = max(1, total_channels - 1)  # minus the current one being viewed

        # Create dynamic list of preview canvases
        mw.previewCanvases = []
        mw.previewChannelNames = []

        for i in range(num_previews):
            canvas = self._create_preview_canvas(i)
            mw.previewCanvases.append(canvas)
            mw.previewChannelNames.append("")
            previewLayout.addWidget(canvas, 1)

        previewTab.setLayout(previewLayout)

        # ===== Tab 2: List (Radio Buttons) =====
        listTab = QWidget()
        listLayout = QVBoxLayout()
        listLayout.setContentsMargins(5, 5, 5, 5)
        listLayout.setSpacing(3)

        # Create radio buttons for all channels
        mw.channelListRadios = {}

        # Main channel radio button
        main_radio = QRadioButton(mw.main_name)
        main_radio.setChecked(True)  # Default selection
        main_radio.toggled.connect(lambda checked: mw.switchChannel("main") if checked else None)
        mw.channelListRadios["main"] = main_radio
        listLayout.addWidget(main_radio)

        # Secondary channels radio buttons
        for channel_name in sorted(mw.secondary_names):
            dir_name = mw.secondary_dir_names.get(channel_name, channel_name)
            radio = QRadioButton(dir_name)
            radio.toggled.connect(
                lambda checked, ch=channel_name: (mw.switchChannel(ch) if checked else None)
            )
            mw.channelListRadios[channel_name] = radio
            listLayout.addWidget(radio)

        # Add stretch to push radio buttons to the top
        listLayout.addStretch()
        listTab.setLayout(listLayout)

        # Add both tabs to the tab widget
        mw.channelTabWidget.addTab(previewTab, "Previews")
        mw.channelTabWidget.addTab(listTab, "List")

        # Create the dock and add the tab widget
        mw.channelDock = QDockWidget("Channel Selection", mw)
        mw.channelDock.setObjectName("channelSelection")
        mw.channelDock.setWidget(mw.channelTabWidget)

        # Disable all channel radio buttons initially (until an image is loaded)
        for radio in mw.channelListRadios.values():
            radio.setEnabled(False)

    def _create_preview_canvas(self, index):
        """Create a single preview canvas"""
        mw = self.main_window
        canvas = QLabel()
        canvas.setMinimumSize(50, 25)
        canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        canvas.setScaledContents(False)
        canvas.setAlignment(Qt.AlignCenter)
        canvas.setStyleSheet("QLabel { background-color: #444; border: 1px solid #555; }")
        canvas.setCursor(Qt.PointingHandCursor)
        canvas.mousePressEvent = lambda event, idx=index: mw.onPreviewClick(idx)
        return canvas

    def _setup_zoom_and_color(self):
        """Setup zoom widget"""
        mw = self.main_window
        mw.zoomWidget = ZoomWidget()

    def _setup_canvas_area(self):
        """Setup main canvas and scroll area"""
        from gui.canvas import Canvas

        mw = self.main_window
        mw.canvas = Canvas(parent=mw, main_window=mw)
        mw.canvas.zoomRequest.connect(mw.zoomRequest)
        mw.canvas.setDrawingShapeToSquare(mw.settings.get("draw_square", False))

        scroll = QScrollArea()
        scroll.setWidget(mw.canvas)
        scroll.setWidgetResizable(True)
        mw.scrollBars = {
            Qt.Vertical: scroll.verticalScrollBar(),
            Qt.Horizontal: scroll.horizontalScrollBar(),
        }
        mw.scrollArea = scroll
        mw.canvas.scrollRequest.connect(mw.scrollRequest)
        mw.canvas.newShape.connect(mw.newShape)
        mw.canvas.shapeMoved.connect(mw.setDirty)
        mw.canvas.shapeMoved.connect(mw.markSelectedShapeModified)
        mw.canvas.selectionChanged.connect(mw.shapeSelectionChanged)
        mw.canvas.drawingPolygon.connect(mw.toggleDrawingSensitive)
        mw.canvas.navigateLabel.connect(mw.navigateLabelList)

        # Set scroll area as central widget (bbox info panel removed)
        mw.setCentralWidget(mw.scrollArea)

    def _setup_dock_positions(self):
        """Setup dock widget positions and features"""
        mw = self.main_window

        mw.addDockWidget(Qt.RightDockWidgetArea, mw.infodock)
        mw.addDockWidget(Qt.RightDockWidgetArea, mw.filedock)
        mw.addDockWidget(Qt.RightDockWidgetArea, mw.dock)
        mw.addDockWidget(Qt.RightDockWidgetArea, mw.channelDock)

        # Make all dock widgets always visible and non-movable
        # Remove all features to make them fixed (no closing, no floating, no moving)
        mw.infodock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        mw.filedock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        mw.dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        mw.channelDock.setFeatures(QDockWidget.NoDockWidgetFeatures)

        # Force visibility
        mw.infodock.setVisible(True)
        mw.filedock.setVisible(True)
        mw.dock.setVisible(True)
        mw.channelDock.setVisible(True)

        # Prevent toggling visibility
        mw.infodock.toggleViewAction().setEnabled(False)
        mw.filedock.toggleViewAction().setEnabled(False)
        mw.dock.toggleViewAction().setEnabled(False)
        mw.channelDock.toggleViewAction().setEnabled(False)

        # Add separators between dock widgets
        mw.setStyleSheet("""
            QMainWindow::separator {
                background-color: #555;
                width: 2px;
                height: 2px;
            }
            QMainWindow::separator:hover {
                background-color: #777;
            }
            """)

    def _setup_resize_filters(self):
        """Setup event filters for resize detection"""
        mw = self.main_window

        # Channel preview resize filter
        mw.channelPreviewResizeFilter = ResizeEventFilter()
        mw.channelTabWidget.installEventFilter(mw.channelPreviewResizeFilter)
        mw.channelPreviewResizeFilter.resized.connect(mw.onChannelPreviewResize)

        # Scroll area resize filter
        mw.scrollResizeFilter = ResizeEventFilter()
        mw.scrollArea.installEventFilter(mw.scrollResizeFilter)
        mw.scrollResizeFilter.resized.connect(mw.onScrollAreaResize)

        # Central widget resize filter
        mainPanel = mw.centralWidget()
        mw.centralResizeFilter = ResizeEventFilter()
        mainPanel.installEventFilter(mw.centralResizeFilter)
        mw.centralResizeFilter.resized.connect(mw.onCentralWidgetResize)

        # Dock widget resize filter
        mw.dockResizeFilter = ResizeEventFilter()
        mw.dock.installEventFilter(mw.dockResizeFilter)
        mw.dockResizeFilter.resized.connect(mw.onDockResize)
