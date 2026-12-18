#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Image Operations Module - Handles image loading, caching, channel switching, and previews
"""

import logging
import os
from collections import OrderedDict
from threading import Lock, Thread

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from libs.geo_reader import is_geo_file
from gui.qimage_utils import load_as_qimage
from gui.image_header import exceeds_limit, header_cache, make_too_large_placeholder

logger = logging.getLogger(__name__)



class ImageCache:
    """LRU cache for preloading neighboring images.

    Optimized for UI rendering: cache already-decoded QImage objects instead of
    raw file bytes, so channel switching and repeated rewinds do not reopen and
    re-decode large rasters.
    """

    def __init__(self, max_size=3):
        self.max_size = max_size
        self.cache = OrderedDict()
        self._preload_thread = None
        # The preload() background thread and the GUI thread both read/write
        # self.cache (get/put are called from loadFile() on the GUI thread
        # while _load() below runs on a worker thread). OrderedDict is not
        # thread-safe, so guard all access with a lock to avoid races that
        # could corrupt the cache or raise during iteration/eviction.
        self._lock = Lock()

    def get(self, filepath):
        """Get cached UI image object from cache."""
        with self._lock:
            if filepath in self.cache:
                self.cache.move_to_end(filepath)
                return self.cache[filepath]
            return None

    def put(self, filepath, data):
        """Put a UI image object into the cache."""
        if data is None:
            return
        with self._lock:
            if filepath in self.cache:
                self.cache.move_to_end(filepath)
                self.cache[filepath] = data
            else:
                self.cache[filepath] = data
                if len(self.cache) > self.max_size:
                    self.cache.popitem(last=False)

    def preload(self, filepaths, read_func):
        """Preload images in background thread.

        This remains intentionally lightweight: it only loads neighboring files and
        caches the decoded UI image, without forcing a full QPixmap conversion.
        """
        if self._preload_thread and self._preload_thread.is_alive():
            return

        def _load():
            for fp in filepaths:
                with self._lock:
                    already_cached = fp in self.cache
                if not fp or not os.path.exists(fp) or already_cached:
                    continue
                try:
                    if header_cache.is_too_large(fp):
                        continue
                    data = read_func(fp, None)
                    if data is None:
                        continue
                    if is_geo_file(fp):
                        qimage = load_as_qimage(fp)
                    else:
                        qimage = QImage.fromData(data)
                    if qimage is not None and not qimage.isNull():
                        self.put(fp, qimage)
                except Exception as exc:
                    # Best effort: the image is decoded again when it is opened.
                    logger.debug("Preloading %s failed: %s", fp, exc)

        self._preload_thread = Thread(target=_load, daemon=True)
        self._preload_thread.start()

    def clear(self):
        """Clear the cache."""
        with self._lock:
            self.cache.clear()


class ImageOperationsMixin:
    """Mixin class for image-related operations"""

    def switchChannel(self, channel):
        """Show the current image in another channel of the project."""
        if not self.filePath:
            return

        # Save current view state (zoom and scroll position)
        saved_zoom_value = self.zoomWidget.value()
        saved_zoom_mode = self.zoomMode
        h_bar = self.scrollBars[Qt.Horizontal]
        v_bar = self.scrollBars[Qt.Vertical]

        # Calculate scroll position as percentage
        if h_bar.maximum() > 0:
            saved_h_scroll_percent = h_bar.value() / h_bar.maximum()
        else:
            saved_h_scroll_percent = 0

        if v_bar.maximum() > 0:
            saved_v_scroll_percent = v_bar.value() / v_bar.maximum()
        else:
            saved_v_scroll_percent = 0

        # Save currently selected label index
        saved_selected_index = None
        if self.labelList.currentItem():
            saved_selected_index = self.labelList.currentRow()

        current_filename = os.path.basename(self.filePath)

        # Channel directories come from the project (set by importFromProject)
        channel_dirs = {"main": self.main_dir}
        channel_dirs.update(getattr(self, "secondary_dirs", {}))

        if not channel_dirs.get(channel):
            return

        target_dir = channel_dirs[channel]

        # Same file name, or same stem with another image extension
        target_path = self._channel_image(target_dir, current_filename)

        # Load the target image if it exists
        if target_path:
            # Save current image width so loadFile can scale zoom for different resolutions
            if hasattr(self, "image") and self.image and not self.image.isNull():
                self._saved_channel_image_width = self.image.width()
            else:
                self._saved_channel_image_width = None

            # Set flag to skip initial scale adjustment in loadFile
            self._switching_channel = True
            self._saved_zoom_for_channel = saved_zoom_value
            self._saved_zoom_mode = saved_zoom_mode
            self._saved_h_scroll_percent = saved_h_scroll_percent
            self._saved_v_scroll_percent = saved_v_scroll_percent
            self._saved_selected_index = saved_selected_index

            loaded = self.loadFile(target_path)

            # Clear the flag
            self._switching_channel = False

            # Only reflect the switch in the radio buttons if the load actually
            # went through — loadFile() can reject the request (e.g. another
            # load was still in progress), in which case the displayed image
            # did not change and the radios must not claim otherwise.
            if loaded:
                # Update radio buttons in List tab to reflect current channel
                if hasattr(self, "channelListRadios") and channel in self.channelListRadios:
                    self.channelListRadios[channel].setChecked(True)

                # Also update radio buttons in the label panel (if they exist)
                if hasattr(self, "channelRadios") and channel in self.channelRadios:
                    self.channelRadios[channel].setChecked(True)
        else:
            self.statusBar().showMessage(f"Could not find {channel} image for current file")
            self.statusBar().show()

    def rebuildChannelUI(self):
        """Rebuild the channel selection dock to match the current project's channels.

        Call this after importFromProject has set main_name, secondary_names,
        secondary_dir_names and secondary_channel_order.
        """
        if not hasattr(self, "channelDock"):
            return

        new_tab_widget = QTabWidget()

        # ===== Tab 1: Previews =====
        previewTab = QWidget()
        previewLayout = QHBoxLayout()
        previewLayout.setContentsMargins(2, 2, 2, 2)
        previewLayout.setSpacing(2)

        total_channels = 1 + len(self.secondary_names)
        num_previews = max(1, total_channels - 1)

        self.previewCanvases = []
        self.previewChannelNames = []

        for i in range(num_previews):
            canvas = QLabel()
            canvas.setMinimumSize(50, 25)
            canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            canvas.setScaledContents(False)
            canvas.setAlignment(Qt.AlignCenter)
            canvas.setStyleSheet("QLabel { background-color: #444; border: 1px solid #555; }")
            canvas.setCursor(Qt.PointingHandCursor)
            canvas.mousePressEvent = lambda event, idx=i: self.onPreviewClick(idx)
            self.previewCanvases.append(canvas)
            self.previewChannelNames.append("")
            previewLayout.addWidget(canvas, 1)

        previewTab.setLayout(previewLayout)

        # ===== Tab 2: List (Radio Buttons) =====
        listTab = QWidget()
        listLayout = QVBoxLayout()
        listLayout.setContentsMargins(5, 5, 5, 5)
        listLayout.setSpacing(3)

        self.channelListRadios = {}

        # Main channel — always first
        main_radio = QRadioButton(self.main_name)
        main_radio.setChecked(True)
        main_radio.toggled.connect(lambda checked: self.switchChannel("main") if checked else None)
        self.channelListRadios["main"] = main_radio
        listLayout.addWidget(main_radio)

        # Secondary channels in project-defined order
        channel_order = getattr(self, "secondary_channel_order", sorted(self.secondary_names))
        for channel_name in channel_order:
            dir_name = self.secondary_dir_names.get(channel_name, channel_name)
            radio = QRadioButton(dir_name)
            radio.toggled.connect(
                lambda checked, ch=channel_name: self.switchChannel(ch) if checked else None
            )
            self.channelListRadios[channel_name] = radio
            listLayout.addWidget(radio)

        listLayout.addStretch()
        listTab.setLayout(listLayout)

        new_tab_widget.addTab(previewTab, "Previews")
        new_tab_widget.addTab(listTab, "List")

        self.channelTabWidget = new_tab_widget
        self.channelDock.setWidget(new_tab_widget)

        # Disable all radios until an image is confirmed loaded
        for radio in self.channelListRadios.values():
            radio.setEnabled(False)

    def updateChannelPreviews(self):
        """Update the small preview canvases showing other channels"""
        if not self.filePath:
            return

        # Get current image path components
        current_dir = os.path.dirname(self.filePath)
        current_filename = os.path.basename(self.filePath)

        # Determine which channel is currently displayed
        current_channel = None
        # Build list of all channels: main + all secondary channels (sorted for consistency)
        all_channels = ["main"] + sorted(list(self.secondary_names))

        # Channels are identified by their exact directory path.
        project = getattr(self, "current_project", None)
        if project and project.channels:
            norm_dir = os.path.normcase(os.path.normpath(current_dir))
            for idx, ch in enumerate(project.channels):
                if os.path.normcase(os.path.normpath(ch.path)) == norm_dir:
                    current_channel = "main" if idx == 0 else ch.name
                    break

        if not current_channel:
            return

        # Detect available channels (exclude current channel)
        available_channels = [ch for ch in all_channels if ch != current_channel]

        # Check which channels actually exist (for ALL channels including current)
        all_channels_info = {}
        for channel in all_channels:
            if channel == "main":
                channel_dir = self.main_dir
            else:
                channel_dir = self.secondary_dirs.get(channel, "")

            dir_exists = os.path.exists(channel_dir)
            # Same file name, or same stem with another extension (main=.png, channel=.tif)
            file_exists = dir_exists and self._channel_image(channel_dir, current_filename) is not None

            all_channels_info[channel] = {
                "dir": channel_dir,
                "dir_exists": dir_exists,
                "file_exists": file_exists,
            }

        # Update radio buttons state in List tab based on availability
        self._updateChannelRadioButtons(all_channels_info)

        # Build channels_info for preview (exclude current channel)
        channels_info = [
            {
                "name": ch,
                "dir": all_channels_info[ch]["dir"],
                "dir_exists": all_channels_info[ch]["dir_exists"],
                "file_exists": all_channels_info[ch]["file_exists"],
            }
            for ch in available_channels
        ]

        # Clear all previews if none available
        if not channels_info:
            self._clearAllPreviews()
            return

        # Use all available preview canvases (dynamically created)
        num_canvases = len(self.previewCanvases)

        # Clear all previews first
        self._clearAllPreviews()

        # Load and display preview images for all available channels
        for idx, channel_info in enumerate(channels_info[:num_canvases]):
            if idx >= num_canvases:
                break

            canvas_widget = self.previewCanvases[idx]
            channel_name = channel_info["name"]
            channel_dir = channel_info["dir"]

            if not channel_info["dir_exists"]:
                channel_display_name = (
                    self.main_name
                    if channel_name == "main"
                    else self.secondary_dir_names.get(channel_name, channel_name)
                )
                self._showChannelPlaceholder(
                    canvas_widget,
                    idx,
                    channel_name,
                    f"no {channel_display_name.upper()} dir",
                )
                continue
            elif not channel_info["file_exists"]:
                channel_display_name = (
                    self.main_name
                    if channel_name == "main"
                    else self.secondary_dir_names.get(channel_name, channel_name)
                )
                self._showChannelPlaceholder(
                    canvas_widget,
                    idx,
                    channel_name,
                    f"no {channel_display_name.upper()} file",
                )
                continue

            # Image files only — world files etc. are never matched
            target_path = self._channel_image(channel_dir, current_filename)

            # Load and display the preview image
            if target_path:
                try:
                    preview_size = header_cache.get_size(target_path)
                    if exceeds_limit(preview_size):
                        pixmap = QPixmap.fromImage(make_too_large_placeholder(preview_size, 400))
                    elif is_geo_file(target_path):
                        qi = load_as_qimage(target_path)
                        pixmap = QPixmap.fromImage(qi) if (qi and not qi.isNull()) else QPixmap()
                    else:
                        pixmap = QPixmap(target_path)
                    if not pixmap.isNull():
                        # Scale to fill the entire canvas, cropping if necessary
                        widget_size = canvas_widget.size()
                        scaled_pixmap = pixmap.scaled(
                            widget_size,
                            Qt.KeepAspectRatioByExpanding,
                            Qt.SmoothTransformation,
                        )

                        # Crop to fit the widget if scaled image is larger
                        if (
                            scaled_pixmap.width() > widget_size.width()
                            or scaled_pixmap.height() > widget_size.height()
                        ):
                            x = (scaled_pixmap.width() - widget_size.width()) // 2
                            y = (scaled_pixmap.height() - widget_size.height()) // 2
                            scaled_pixmap = scaled_pixmap.copy(
                                x, y, widget_size.width(), widget_size.height()
                            )

                        labeled_pixmap = self._drawChannelLabel(scaled_pixmap, channel_name)
                        canvas_widget.setPixmap(labeled_pixmap)
                        self._setChannelName(idx, channel_name)
                except Exception as e:
                    logger.warning("Error loading preview for %s: %s", channel_name, e)
                    canvas_widget.clear()
                    self._setChannelName(idx, "")

    def _clearAllPreviews(self):
        """Clear all preview canvases"""
        for i, canvas in enumerate(self.previewCanvases):
            canvas.clear()
            if i < len(self.previewChannelNames):
                self.previewChannelNames[i] = ""

    def _setChannelName(self, canvas_index, channel_name):
        """Set the channel name for a preview canvas by index"""
        if 0 <= canvas_index < len(self.previewChannelNames):
            self.previewChannelNames[canvas_index] = channel_name

    def _updateChannelRadioButtons(self, channels_info):
        """Update radio buttons state based on channel availability.
        If a selected radio button is being disabled, select the first available one."""
        # Update radio buttons in List tab
        if hasattr(self, "channelListRadios"):
            first_enabled_radio = None
            selected_radio_disabled = False
            for channel_name, radio in self.channelListRadios.items():
                if channel_name in channels_info:
                    info = channels_info[channel_name]
                    is_available = info["dir_exists"] and info["file_exists"]
                    radio.setEnabled(is_available)
                    if is_available and first_enabled_radio is None:
                        first_enabled_radio = radio
                    # Check if the currently checked radio is being disabled
                    if radio.isChecked() and not is_available:
                        selected_radio_disabled = True
            # If the selected radio was disabled, select the first enabled one
            if selected_radio_disabled and first_enabled_radio is not None:
                first_enabled_radio.setChecked(True)

        # Update radio buttons in label panel (if they exist)
        if hasattr(self, "channelRadios"):
            first_enabled_radio = None
            selected_radio_disabled = False
            for channel_name, radio in self.channelRadios.items():
                if channel_name in channels_info:
                    info = channels_info[channel_name]
                    is_available = info["dir_exists"] and info["file_exists"]
                    radio.setEnabled(is_available)
                    if is_available and first_enabled_radio is None:
                        first_enabled_radio = radio
                    if radio.isChecked() and not is_available:
                        selected_radio_disabled = True
            if selected_radio_disabled and first_enabled_radio is not None:
                first_enabled_radio.setChecked(True)

    def _drawChannelLabel(self, pixmap, channel_name):
        """Draw channel name label on pixmap"""
        labeled_pixmap = QPixmap(pixmap)
        painter = QPainter(labeled_pixmap)

        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)

        # Map channel_name to display name (same logic as getCurrentChannelName)
        if channel_name == "main":
            display_name = self.main_name.upper()
        else:
            # For secondary channels, use the name of the channel directory
            dir_name = self.secondary_dir_names.get(channel_name, channel_name)
            display_name = dir_name.upper()

        text_rect = painter.fontMetrics().boundingRect(display_name)
        padding = 4
        bg_rect = text_rect.adjusted(-padding, -padding, padding, padding)
        bg_rect.moveTo(2, 2)

        painter.fillRect(bg_rect, QColor(0, 0, 0, 180))
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(bg_rect, Qt.AlignCenter, display_name)

        painter.end()
        return labeled_pixmap

    def _showChannelPlaceholder(self, canvas_widget, canvas_index, channel_name, message):
        """Show a placeholder with a message for unavailable channels"""
        placeholder = QPixmap(canvas_widget.size())
        placeholder.fill(QColor(68, 68, 68))

        painter = QPainter(placeholder)
        font = QFont()
        font.setBold(True)
        font.setPointSize(10)
        painter.setFont(font)
        painter.setPen(QColor(180, 180, 180))
        painter.drawText(placeholder.rect(), Qt.AlignCenter, message)
        painter.end()

        canvas_widget.setPixmap(placeholder)
        self._setChannelName(canvas_index, "")

    def onPreviewClick(self, canvas_index):
        """Handle click on preview canvas to switch to that channel"""
        channel_name = ""
        if 0 <= canvas_index < len(self.previewChannelNames):
            channel_name = self.previewChannelNames[canvas_index]

        # Check if channel_name is valid (either main or one of the secondary channels)
        all_channels = ["main"] + list(self.secondary_names)
        if channel_name in all_channels:
            self.switchChannel(channel_name)

    def scheduleChannelPreviewRefresh(self, delay_ms=250):
        """Debounce preview refreshes caused by resize/layout churn."""
        if not hasattr(self, "_channel_preview_timer"):
            self._channel_preview_timer = QTimer(self)
            self._channel_preview_timer.setSingleShot(True)
            self._channel_preview_timer.timeout.connect(self.updateChannelPreviews)
        self._channel_preview_timer.start(delay_ms)

    def onChannelPreviewResize(self):
        """Handle resize of channel preview widget"""
        if hasattr(self, "filePath") and self.filePath:
            self.scheduleChannelPreviewRefresh(250)
