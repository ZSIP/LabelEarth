"""File operations module for labelEarth application.

This module provides file-related functionality including:
- Loading image files and the image list of a project
- Navigating between images
- Saving annotation files
- File dialog operations
"""

import logging
import os

from PySide6.QtWidgets import QApplication, QListWidgetItem
from PySide6.QtGui import QImage, QPixmap, QColor
from PySide6.QtCore import Qt

from libs.constants import TXT_EXT
from libs.segmentation_io import SEG_TXT_EXT
from libs.stat_tracker import StatTracker
from libs.geo_reader import is_geo_file
from gui.qimage_utils import load_as_qimage
from libs.image_files import ImageIndexes, find_image, scan_images
from gui.image_header import (
    exceeds_limit,
    header_cache,
    make_too_large_placeholder,
    too_large_message,
)

logger = logging.getLogger(__name__)


def read(filename, default=None):
    """Read binary file content."""
    try:
        with open(filename, "rb") as f:
            return f.read()
    except Exception:
        return default


class FileOperationsMixin:
    """Mixin class providing file operation methods for MainWindow."""

    def currentPath(self):
        return os.path.dirname(self.filePath) if self.filePath else "."

    def loadFile(self, filePath):
        """Load the image *filePath*.

        This is a thin, reentrancy-safe wrapper around ``_loadFileImpl``. Image
        and label loading is a multi-step process (decode image, load OBB
        labels, load segmentation labels, refresh UI). If the arrow-key
        shortcuts, the file list, or the channel switcher could trigger a
        *second* navigation while the first one is still running, state that
        belongs to different images could get mixed (e.g. labels from two
        different files ending up merged in the label list). To prevent this:

        * Scene-navigation widgets/actions are disabled for the duration of
          the load (see ``_setNavigationEnabled``), so the user simply cannot
          trigger another navigation while one is in flight.
        * A ``_loading_in_progress`` guard additionally rejects any reentrant
          call that might still occur through a non-UI path (e.g. a modal
          dialog pumping the event loop). Such calls are dropped with a
          warning rather than queued, because replaying them later with the
          caller's now-stale navigation flags (``_navigating_images``,
          ``_switching_channel``, saved zoom/scroll state, …) would be at
          least as risky as the original race.
        """
        if getattr(self, "_loading_in_progress", False):
            logger.warning(
                "Ignoring navigation request to %r — the previous image is still loading.",
                filePath,
            )
            return False

        self._loading_in_progress = True
        self._setNavigationEnabled(False)
        try:
            return self._loadFileImpl(filePath)
        finally:
            self._loading_in_progress = False
            self._setNavigationEnabled(True)

    def _setNavigationEnabled(self, enabled):
        """Enable/disable all the ways the user can trigger scene navigation.

        Covers the three documented navigation paths (arrow-key actions, the
        file list double-click, and the channel preview/radio switchers) so
        that none of them can start a new load while one is already running.
        """
        if hasattr(self, "actions"):
            if hasattr(self.actions, "openNextImg"):
                self.actions.openNextImg.setEnabled(enabled)
            if hasattr(self.actions, "openPrevImg"):
                self.actions.openPrevImg.setEnabled(enabled)
        if hasattr(self, "fileListWidget"):
            self.fileListWidget.setEnabled(enabled)
        if hasattr(self, "channelListRadios"):
            for radio in self.channelListRadios.values():
                radio.setEnabled(enabled)
        if hasattr(self, "channelRadios"):
            for radio in self.channelRadios.values():
                radio.setEnabled(enabled)
        if hasattr(self, "previewCanvases"):
            for canvas in self.previewCanvases:
                canvas.setEnabled(enabled)

    def _loadFileImpl(self, filePath):
        """Actual file-loading logic. Only call via ``loadFile()``."""
        normalized_target = os.path.normcase(os.path.normpath(filePath)) if filePath else None
        normalized_current = (
            os.path.normcase(os.path.normpath(self.filePath)) if self.filePath else None
        )
        if normalized_target and normalized_current and normalized_target == normalized_current:
            return True

        # Auto-save current file before loading a new one
        if self.filePath and filePath and self.filePath != filePath:
            self.autoSave()

        self.resetState()
        # Clear undo/redo history when switching to a new image
        if hasattr(self, "history"):
            self.history.clear()
        self.canvas.setEnabled(False)

        # Highlight the file item
        if filePath and self.fileListWidget.count() > 0:
            if filePath in self.mImgList:
                index = self.mImgList.index(filePath)
                fileWidgetItem = self.fileListWidget.item(index)
                fileWidgetItem.setSelected(True)

        if filePath and os.path.exists(filePath):
            _fname = os.path.basename(filePath)
            try:
                _fsize_mb = os.path.getsize(filePath) / 1_048_576
                _size_str = f" ({_fsize_mb:.1f} MB)" if _fsize_mb >= 0.1 else ""
            except OSError:
                _size_str = ""
            self.status(f"Loading: {_fname}{_size_str}\u2026")
            QApplication.setOverrideCursor(Qt.WaitCursor)
            # Note: intentionally no processEvents() here — pumping the event
            # loop mid-load is what allowed a second navigation request to
            # re-enter loadFile() and interleave with this one (see loadFile
            # docstring). The status text/cursor are applied as soon as
            # control returns to the event loop at the end of this call.

            # Check the header first: images above the pixel limit are never decoded.
            header_size = header_cache.get_size(filePath)
            if exceeds_limit(header_size):
                image = make_too_large_placeholder(header_size)
                self.imageData = None
                self.imageTooLarge = True
                self.status(too_large_message(header_size).replace("\n", " — "), 10000)
            # Prefer the already-decoded UI image to avoid re-reading and re-decod- ing
            # large GeoTIFFs on every channel hop.
            elif (cached_image := self.imageCache.get(filePath)) is not None and (
                not cached_image.isNull()
            ):
                image = cached_image
                self.imageData = None
            else:
                if is_geo_file(filePath):
                    # imageData is never used for geo rasters; avoid reading the
                    # whole (possibly multi-GB) file just to discard it.
                    self.imageData = None
                    image = load_as_qimage(filePath)
                else:
                    self.imageData = read(filePath, None)
                    image = QImage.fromData(self.imageData)
                if image is not None and not image.isNull():
                    self.imageCache.put(filePath, image)
            self._preloadNeighbors(filePath)
            if image is None:
                image = QImage()  # e.g. unreadable geo raster: reported below
            if image.isNull():
                self.errorMessage(
                    "Error opening file",
                    "<p>Make sure <i>%s</i> is a valid image file." % filePath,
                )
                self.status("Error reading %s" % filePath)
                QApplication.restoreOverrideCursor()
                return False

            if not self.imageTooLarge:
                self.status("Loaded %s" % os.path.basename(filePath))
            self.image = image
            self.filePath = filePath
            # Track the main-channel path separately so status lookups are
            # always relative to the main image, not the active channel file.
            # Don't overwrite it when switching channels or when navigating
            # while on a secondary channel (main_filePath is pre-set in that case).
            if not (hasattr(self, "_switching_channel") and self._switching_channel) and not (
                hasattr(self, "_navigating_images") and self._navigating_images
            ):
                self.main_filePath = filePath

            # Check if we're switching channels - if so, use saved zoom instead of initial
            if hasattr(self, "_switching_channel") and self._switching_channel:
                # Restore the original zoom mode and preserve the effective zoom level,
                # while taking the target image resolution into account.
                self.zoomMode = self._saved_zoom_mode
                if self._saved_zoom_mode == self.MANUAL_ZOOM:
                    saved_w = getattr(self, "_saved_channel_image_width", None)
                    if saved_w and saved_w > 0 and image.width() > 0:
                        # Preserve the same physical footprint on screen when different
                        # channel rasters have different native resolutions.
                        ratio = saved_w / image.width()
                        adjusted = max(1, min(500, round(self._saved_zoom_for_channel * ratio)))
                    else:
                        adjusted = self._saved_zoom_for_channel
                    self.zoomWidget.blockSignals(True)
                    self.zoomWidget.setValue(adjusted)
                    self.zoomWidget.blockSignals(False)
                # Suppress all repaints while the pixmap is swapped in
                self.canvas.setUpdatesEnabled(False)
                self.canvas.loadPixmap(QPixmap.fromImage(image))
                self.setClean()
                self.canvas.setEnabled(True)
                self.canvas.setUpdatesEnabled(True)
                # Recalculate fit modes from the actual image size of the target channel.
                # Do not force FIT_WINDOW here; preserve the previously selected mode.
                if self._saved_zoom_mode != self.MANUAL_ZOOM:
                    self.adjustScale()
                h_bar = self.scrollBars[Qt.Horizontal]
                v_bar = self.scrollBars[Qt.Vertical]
                self.paintCanvas()
                if h_bar.maximum() > 0:
                    h_bar.setValue(int(self._saved_h_scroll_percent * h_bar.maximum()))
                if v_bar.maximum() > 0:
                    v_bar.setValue(int(self._saved_v_scroll_percent * v_bar.maximum()))
            elif hasattr(self, "_navigating_images") and self._navigating_images:
                self.canvas.loadPixmap(QPixmap.fromImage(image))
                self.setClean()
                self.canvas.setEnabled(True)
                self.zoomMode = self._saved_zoom_mode_for_nav
                if self._saved_zoom_mode_for_nav == self.MANUAL_ZOOM:
                    self.zoomWidget.setValue(self._saved_zoom_for_nav)
                else:
                    self.adjustScale(initial=True)
                self.paintCanvas()
            else:
                self.canvas.loadPixmap(QPixmap.fromImage(image))
                self.setClean()
                self.canvas.setEnabled(True)
                self.adjustScale(initial=True)
                self.paintCanvas()

            if self.imageTooLarge:
                # Placeholder only: no drawing and no label loading/saving.
                self.canvas.setEnabled(False)

            self.toggleActions(True)

            # Load YOLO OBB annotation file if it exists
            basename = os.path.basename(os.path.splitext(self.filePath)[0])
            txtPath = os.path.join(self.oriented_bbox_dir, basename + TXT_EXT)

            if self.imageTooLarge:
                # Labels are normalised to the real image size; the placeholder has a
                # different one, so loading them would misplace (and later overwrite) them.
                self._initialAnnotationsState = self.captureAnnotationsState()
            elif os.path.isfile(txtPath):
                try:
                    _lsize_mb = os.path.getsize(txtPath) / 1_048_576
                    _lsize_str = f" ({_lsize_mb:.1f} MB)" if _lsize_mb >= 0.1 else ""
                except OSError:
                    _lsize_str = ""
                self.status(f"Loading labels: {os.path.basename(txtPath)}{_lsize_str}\u2026")
                # No processEvents() here either — see loadFile() docstring.
                self.loadYOLOTOBBXTByFilename(txtPath)
            else:
                self._initialAnnotationsState = self.captureAnnotationsState()

            # Load segmentation polygons if a .seg.txt file exists alongside
            if self.oriented_bbox_dir is not None and not self.imageTooLarge:
                seg_path = os.path.join(self.oriented_bbox_dir, basename + SEG_TXT_EXT)
                if os.path.isfile(seg_path):
                    try:
                        _ssize_mb = os.path.getsize(seg_path) / 1_048_576
                        _ssize_str = f" ({_ssize_mb:.1f} MB)" if _ssize_mb >= 0.1 else ""
                    except OSError:
                        _ssize_str = ""
                    self.status(f"Loading labels: {os.path.basename(seg_path)}{_ssize_str}\u2026")
                    # No processEvents() here either — see loadFile() docstring.
                    self.loadSegmentationTXT(seg_path)

            # If navigating between images, center on first object after loading labels
            if hasattr(self, "_navigating_images") and self._navigating_images:
                if self.canvas.shapes:
                    first_shape = self.canvas.shapes[0]
                    center = first_shape.getCenter()
                    scale = self.canvas.scale

                    scroll_width = self.scrollArea.viewport().width()
                    scroll_height = self.scrollArea.viewport().height()

                    offset = self.canvas.offsetToCenter()
                    center_x_canvas = (center.x() + offset.x()) * scale
                    center_y_canvas = (center.y() + offset.y()) * scale

                    target_scroll_x = center_x_canvas - scroll_width / 2
                    target_scroll_y = center_y_canvas - scroll_height / 2

                    h_bar = self.scrollBars[Qt.Horizontal]
                    v_bar = self.scrollBars[Qt.Vertical]
                    h_bar.setValue(int(target_scroll_x))
                    v_bar.setValue(int(target_scroll_y))
                    self.canvas.update()

            # Defensive consistency check: filePath is the file this call
            # loaded; if self.filePath no longer matches it, something swapped
            # the current image out from under this call (should no longer be
            # reachable now that loadFile() is reentrancy-guarded, but this
            # keeps a corrupted mix of labels from silently being marked
            # "clean" — and therefore eligible for autoSave — if it ever does).
            if self.filePath == filePath:
                self.setClean()
            else:
                logger.warning(
                    "Skipping setClean(): current file is %r, expected %r. Leaving "
                    "annotations marked dirty to avoid saving a possibly inconsistent "
                    "label set.",
                    self.filePath,
                    filePath,
                )
            self.updateWindowTitle()

            if (
                hasattr(self, "_switching_channel")
                and self._switching_channel
                and hasattr(self, "_saved_selected_index")
            ):
                saved_index = self._saved_selected_index
                if saved_index is not None and 0 <= saved_index < self.labelList.count():
                    self.labelList.setCurrentItem(self.labelList.item(saved_index))
                    self.labelList.item(saved_index).setSelected(True)
                elif self.labelList.count():
                    self.labelList.setCurrentItem(self.labelList.item(self.labelList.count() - 1))
                    self.labelList.item(self.labelList.count() - 1).setSelected(True)
            elif self.labelList.count():
                self.labelList.setCurrentItem(self.labelList.item(self.labelList.count() - 1))
                self.labelList.item(self.labelList.count() - 1).setSelected(True)

            self.updateRejectedButtonState()
            self.updateChannelPreviews()

            if hasattr(self, "channelGroup"):
                self.channelGroup.setEnabled(True)

            if self.stat_tracker and self.filePath:
                filename = self._main_filename()
                if filename:
                    self.stat_tracker.mark_viewed(filename)
                self.updateProgressWidget()

            # Update histogram tab with the freshly loaded image
            if hasattr(self, "histogramWidget"):
                if self.imageTooLarge:
                    self.histogramWidget.reset()
                else:
                    channel_key = self.getCurrentChannelName() or "main"
                    self.histogramWidget.setImage(self.image, channel_key)

            self.canvas.setFocus()
            QApplication.restoreOverrideCursor()

            return True
        return False

    def _channel_image(self, directory, reference_name):
        """Image under a channel *directory* (subdirectories included) matching
        *reference_name* — same name, or same stem with another extension.

        Each channel directory is walked once per opened project; images added
        to a subdirectory later are found after the project is reopened.
        """
        indexes = getattr(self, "_image_indexes", None)
        if indexes is None:
            indexes = self._image_indexes = ImageIndexes()
        if not directory or not reference_name:
            return None
        return find_image(directory, reference_name, indexes[directory])

    def scanAllImages(self, folderPath):
        """All images (IMAGE_EXTENSIONS) under *folderPath*, subdirectories included."""
        return scan_images(folderPath)

    def _startHeaderPrefetch(self):
        """Read the headers of all listed images in the background.

        The sizes are cached (and persisted), so opening an image never has to
        probe it again, and over-limit images are flagged in the file list.
        """
        if not getattr(self, "_headerSignalConnected", False):
            header_cache.headerRead.connect(self._onHeaderRead)
            self._headerSignalConnected = True
        self._imgListIndex = {p: i for i, p in enumerate(self.mImgList)}
        for path in self.mImgList:
            size = header_cache.peek(path)
            if size is not None:
                self._markOversizedItem(path, size)
        header_cache.prefetch(self.mImgList)

    def _onHeaderRead(self, path):
        size = header_cache.peek(path)
        if size is not None:
            self._markOversizedItem(path, size)

    def _markOversizedItem(self, path, size):
        if not exceeds_limit(size):
            return
        index = getattr(self, "_imgListIndex", {}).get(path)
        if index is None or index >= self.fileListWidget.count():
            return
        item = self.fileListWidget.item(index)
        if item is None or item.text() != path:
            return
        item.setForeground(QColor(130, 130, 130))
        item.setToolTip(too_large_message(size))

    def importFromProject(self, project):
        """Import images and directories from a Project object.

        Sets up main_dir, oriented_bbox_dir, secondary_dirs, mImgList,
        stat_tracker, … from the Project data.
        """
        if not project or not project.channels:
            return

        main_ch = project.channels[0]
        self.main_dir = main_ch.path
        self.main_name = main_ch.name
        self.oriented_bbox_dir = project.labels_dir

        # Secondary channels
        self.secondary_dirs = {}
        self.secondary_dir_names = {}
        self.secondary_names = set()
        self.secondary_channel_order = []
        for ch in project.channels[1:]:
            self.secondary_dirs[ch.name] = ch.path
            self.secondary_dir_names[ch.name] = os.path.basename(ch.path)
            self.secondary_names.add(ch.name)
            self.secondary_channel_order.append(ch.name)

        # Ensure labels dir exists
        if not os.path.exists(self.oriented_bbox_dir):
            try:
                os.makedirs(self.oriented_bbox_dir)
            except Exception as e:
                self.errorMessage("Error", f"Could not create labels directory: {e}")
                return

        # Scan images from the main channel
        self.filePath = None
        self.fileListWidget.clear()

        # Show indeterminate progress bar while scanning
        if hasattr(self, "fileListProgressBar"):
            self.fileListProgressBar.setRange(0, 0)
            self.fileListProgressBar.setFormat("Scanning images…")
            self.fileListProgressBar.show()
            QApplication.processEvents()

        self.mImgList = self.scanAllImages(self.main_dir)
        self._image_indexes = ImageIndexes()  # channel directories, walked on first use

        try:
            self.stat_tracker = StatTracker.for_project(project, self.main_dir)
        except Exception as e:
            logger.error("Error initialising StatTracker: %s", e)
            self.stat_tracker = None

        # Populate session modified-shape cache from the project stat
        self._session_modified_keys = {}
        if self.stat_tracker:
            all_keys = self.stat_tracker.load_all_modified_shape_keys()
            for img_path in self.mImgList:
                filename = os.path.basename(img_path)
                if filename in all_keys:
                    self._session_modified_keys[img_path] = all_keys[filename]

        if hasattr(self, "infoTextWidget"):
            self.updateInfoWidget()

        if hasattr(self, "progressAllLabel"):
            self.updateProgressWidget()

        # Rebuild channel selection UI to match the new project's channels
        if hasattr(self, "channelDock"):
            self.rebuildChannelUI()

        self.openNextImg()

        total = len(self.mImgList)
        if hasattr(self, "fileListProgressBar") and total > 0:
            self.fileListProgressBar.setRange(0, total)
            self.fileListProgressBar.setValue(0)
            self.fileListProgressBar.setFormat("Loading files…  %p%")
            self.fileListProgressBar.show()
            QApplication.processEvents()
        for i, imgPath in enumerate(self.mImgList):
            item = QListWidgetItem(imgPath)
            filename = os.path.basename(imgPath)
            if self.stat_tracker:
                if self.stat_tracker.is_rejected(filename):
                    item.setBackground(QColor(255, 180, 180))
                elif self.stat_tracker.is_modified(filename):
                    item.setBackground(QColor(255, 220, 150))
            self.fileListWidget.addItem(item)
            if i % 100 == 0:
                if hasattr(self, "fileListProgressBar"):
                    self.fileListProgressBar.setValue(i)
                QApplication.processEvents()

        if hasattr(self, "rejectedFilterCombo"):
            if hasattr(self, "fileListProgressBar"):
                self.fileListProgressBar.setRange(0, 0)
                self.fileListProgressBar.setFormat("Applying filters…")
                QApplication.processEvents()
            self.fileListWidget.setUpdatesEnabled(False)
            self.applyFileListFilters()
            self.fileListWidget.setUpdatesEnabled(True)

        if hasattr(self, "fileListProgressBar"):
            self.fileListProgressBar.hide()

        self._startHeaderPrefetch()

    def _file_item_passes_filters(self, filename):
        """True when *filename* (basename) passes the name filter and the
        rejected/modified/viewed combo filters."""
        name_edit = getattr(self, "fileNameFilterEdit", None)
        needle = name_edit.text().strip().lower() if name_edit is not None else ""
        if needle and needle not in filename.lower():
            return False

        tracker = getattr(self, "stat_tracker", None)
        if not tracker or not hasattr(self, "rejectedFilterCombo"):
            return True

        rejected_filter = self.rejectedFilterCombo.currentData()
        modified_filter = self.modifiedFilterCombo.currentData()
        viewed_filter = self.viewedFilterCombo.currentData()

        for mode, value in (
            (rejected_filter, tracker.is_rejected(filename)),
            (modified_filter, tracker.is_modified(filename)),
            (viewed_filter, tracker.is_viewed(filename)),
        ):
            if mode == "only" and not value:
                return False
            if mode == "exclude" and value:
                return False
        return True

    def applyFileListFilters(self, *_args):
        """Show/hide file list items according to the name filter and status filters."""
        if not hasattr(self, "fileListWidget"):
            return
        for i in range(self.fileListWidget.count()):
            item = self.fileListWidget.item(i)
            filename = os.path.basename(item.text())
            item.setHidden(not self._file_item_passes_filters(filename))

    def updateSingleFileVisibility(self, filename):
        """Update visibility of a single file in the file list based on current filters."""
        if not hasattr(self, "fileListWidget"):
            return
        for i in range(self.fileListWidget.count()):
            item = self.fileListWidget.item(i)
            if os.path.basename(item.text()) == filename:
                item.setHidden(not self._file_item_passes_filters(filename))
                break

    def _get_current_channel(self):
        """Return the channel name of the currently viewed image, or None."""
        if not self.filePath:
            return None
        current_dir = os.path.normpath(os.path.dirname(self.filePath))
        if getattr(self, "current_project", None):
            for ch in self.current_project.channels:
                if os.path.normpath(ch.path) == current_dir:
                    return ch.name
        return None

    def _get_target_filename_for_channel(self, filename, current_channel):
        """Resolve target filename when navigating in a secondary channel view."""
        if not current_channel:
            return filename
        base_filename = os.path.basename(filename)

        project = getattr(self, "current_project", None)
        if not project or current_channel == project.channels[0].name:
            return filename
        for ch in project.channels[1:]:
            if ch.name == current_channel:
                found = self._channel_image(ch.path, base_filename)
                return found if found else filename
        return filename

    def _resolve_index_in_list(self):
        """Resolve current image index in mImgList, accounting for secondary channels."""
        if self.filePath in self.mImgList:
            return self.mImgList.index(self.filePath)
        # main_filePath always holds the main-channel path regardless of which
        # channel is currently displayed — use it first.
        main_fp = getattr(self, "main_filePath", None)
        if main_fp and main_fp in self.mImgList:
            return self.mImgList.index(main_fp)
        # Fallback: the main-channel image with the same name or stem
        # (e.g. ortho=.png, DTM=.tiff).
        current_filename = os.path.basename(self.filePath)
        if getattr(self, "current_project", None) and self.current_project.channels:
            main_path = self._channel_image(self.current_project.channels[0].path, current_filename)
            if main_path in self.mImgList:
                return self.mImgList.index(main_path)
        self.statusBar().showMessage("Cannot navigate: current file not in image list")
        return None

    def _is_index_hidden(self, index):
        """True when the file-list row for mImgList[index] is hidden by the filters."""
        if not hasattr(self, "fileListWidget"):
            return False
        list_item = self.fileListWidget.item(index)
        return list_item is not None and list_item.isHidden()

    def _first_visible_index(self):
        """Index of the first image visible in the file list (len(mImgList) if none)."""
        index = 0
        while index < len(self.mImgList) and self._is_index_hidden(index):
            index += 1
        return index

    def openPrevImg(self, _value=False):
        if self.oriented_bbox_dir is not None:
            if self.dirty is True:
                self.saveFile()
        self._flush_stat_to_project()

        if len(self.mImgList) <= 0:
            return
        if self.filePath is None:
            return

        currIndex = self._resolve_index_in_list()
        if currIndex is None:
            return

        # Find previous visible (non-filtered) item
        prevIndex = currIndex - 1
        while prevIndex >= 0 and self._is_index_hidden(prevIndex):
            prevIndex -= 1

        if prevIndex >= 0:
            filename = self.mImgList[prevIndex]
            if filename:
                saved_zoom_value = self.zoomWidget.value()
                saved_zoom_mode = self.zoomMode
                current_channel = self._get_current_channel()
                target_filename = self._get_target_filename_for_channel(filename, current_channel)

                self._navigating_images = True
                self._saved_zoom_for_nav = saved_zoom_value
                self._saved_zoom_mode_for_nav = saved_zoom_mode
                # Set main_filePath to the main-channel file BEFORE loadFile so
                # it is never overwritten by the secondary-channel target path.
                self.main_filePath = filename
                self.loadFile(target_filename)
                self._navigating_images = False

    def openNextImg(self, _value=False):
        if self.oriented_bbox_dir is not None:
            if self.dirty is True:
                self.saveFile()
        self._flush_stat_to_project()

        if len(self.mImgList) <= 0:
            return

        filename = None
        if self.filePath is None:
            nextIndex = self._first_visible_index()
            if nextIndex < len(self.mImgList):
                filename = self.mImgList[nextIndex]
        else:
            currIndex = self._resolve_index_in_list()
            if currIndex is None:
                return
            if self._is_index_hidden(currIndex):
                # Current image is filtered out of the list: jump to the
                # first image that is visible instead of its hidden neighbours.
                nextIndex = self._first_visible_index()
            else:
                # Find next visible (non-filtered) item
                nextIndex = currIndex + 1
                while nextIndex < len(self.mImgList) and self._is_index_hidden(nextIndex):
                    nextIndex += 1
            if nextIndex < len(self.mImgList):
                filename = self.mImgList[nextIndex]

        if filename:
            saved_zoom_value = self.zoomWidget.value()
            saved_zoom_mode = self.zoomMode
            current_channel = self._get_current_channel()
            target_filename = self._get_target_filename_for_channel(filename, current_channel)

            self._navigating_images = True
            self._saved_zoom_for_nav = saved_zoom_value
            self._saved_zoom_mode_for_nav = saved_zoom_mode
            # Set main_filePath to the main-channel file BEFORE loadFile so
            # it is never overwritten by the secondary-channel target path.
            self.main_filePath = filename
            self.loadFile(target_filename)
            self._navigating_images = False

    def saveFile(self, _value=False):
        """Save the labels of the current image into the project's labels directory."""
        if not self.oriented_bbox_dir or not self.filePath:
            return
        savedFileName = os.path.splitext(os.path.basename(self.filePath))[0]
        self._saveFile(os.path.join(self.oriented_bbox_dir, savedFileName))

    def saveFileAs(self, _value=False):
        assert not self.image.isNull(), "cannot save empty image"
        self._saveFile(self.saveFileDialog())

    def _flush_stat_to_project(self):
        """Write lbproj to disk if stat has unsaved changes (deferred stat save)."""
        project = getattr(self, "current_project", None)
        path = getattr(self, "current_project_path", None)
        if project and path:
            project.save_if_stat_dirty(path)

    def _saveFile(self, annotationFilePath):
        if annotationFilePath and self.saveLabels(annotationFilePath):
            self.setClean()
            if hasattr(self, "history"):
                self.history.mark_clean()
            self.statusBar().showMessage("Saved to  %s" % annotationFilePath)
            self.statusBar().show()

    def closeProject(self, _value=False):
        """Close the current project and clear all dependent panels."""
        if not self.mayContinue():
            return

        self._flush_stat_to_project()
        # Close the currently open image first (saves if dirty, resets canvas/labels)
        self.resetState()
        self.canvas.loadPixmap(None)
        self.setClean()
        self.toggleActions(False)
        self.canvas.setEnabled(False)
        self.actions.saveAs.setEnabled(False)

        # Clear project-level state
        self.current_project = None
        self.mImgList = []
        self._image_indexes = ImageIndexes()
        header_cache.cancel_prefetch()
        self.main_dir = None
        self.secondary_dirs = {}
        self.secondary_dir_names = {}
        self.secondary_names = set()
        self.secondary_channel_order = []
        self.stat_tracker = None

        # Clear file list panel
        if hasattr(self, "fileListWidget"):
            self.fileListWidget.clear()
        if hasattr(self, "fileListProgressBar"):
            self.fileListProgressBar.hide()

        # Reset filter combos to default "all"
        if hasattr(self, "fileNameFilterEdit"):
            self.fileNameFilterEdit.blockSignals(True)
            self.fileNameFilterEdit.clear()
            self.fileNameFilterEdit.blockSignals(False)
        for combo_name in ("rejectedFilterCombo", "modifiedFilterCombo", "viewedFilterCombo"):
            combo = getattr(self, combo_name, None)
            if combo is not None:
                combo.blockSignals(True)
                combo.setCurrentIndex(0)
                combo.blockSignals(False)

        # Reset info widget (Directories tab)
        if hasattr(self, "infoTextWidget"):
            self.infoTextWidget.setPlainText("No project open.")

        # Reset progress labels (Progress tab)
        for attr, default in (
            ("progressAllLabel", "All: 0"),
            ("progressSeenLabel", "Seen: 0"),
            ("progressEditedLabel", "Edited: 0"),
            ("progressRejectedLabel", "Rejected: 0"),
        ):
            widget = getattr(self, attr, None)
            if widget is not None:
                widget.setText(default)

        # Reset histogram (Histogram tab)
        if hasattr(self, "histogramWidget"):
            self.histogramWidget.reset()

        # Reset channel dock UI back to a single empty preview
        if hasattr(self, "channelDock"):
            self.main_name = ""
            self.rebuildChannelUI()

        # Reset window title
        self.setWindowTitle("LabelEarth")

        # Force canvas repaint so overlay labels (channel name / OBB/SEG) disappear.
        # paintEvent returns early when pixmap is None, so call _update_overlays directly.
        if hasattr(self, "canvas"):
            self.canvas._update_overlays()
            self.canvas.update()

        self.statusBar().showMessage("Project closed.")
        self.statusBar().show()
