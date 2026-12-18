"""Status management module for labelEarth application.

Handles image status tracking, visual feedback, and UI updates
related to file status (normal/modified/rejected).
"""

import os

from PySide6.QtGui import QColor

from libs.image_files import find_sample_image

try:
    from libs.geo_reader import get_geo_info as _get_geo_info

    _GEO_AVAILABLE = True
except Exception:
    _GEO_AVAILABLE = False

_APP_NAME = "LabelEarth"


def _channel_geo_html(channel_path: str, reference_filename: str = None) -> str:
    """Return an HTML snippet describing geo metadata for a channel directory."""
    if not _GEO_AVAILABLE:
        return ""
    sample = find_sample_image(channel_path, reference_filename)
    if sample is None:
        return ""
    try:
        info = _get_geo_info(sample)
    except Exception:
        return ""
    if not info["has_geo"]:
        return "<br>&nbsp;&nbsp;&nbsp;&nbsp;" "<small style='color:#999'>geo: none</small>"
    pw = info.get("pixel_width")
    ph = info.get("pixel_height")
    units = info.get("units") or ""
    if pw is not None and ph is not None:
        if abs(pw - ph) < max(pw, ph) * 0.001:
            res_str = f"{pw:.4g} {units}/px" if units else f"{pw:.4g} /px"
        else:
            res_str = f"{pw:.4g} × {ph:.4g} {units}/px" if units else f"{pw:.4g} × {ph:.4g}/px"
    else:
        res_str = ""
    source = info.get("source") or ""
    crs = info.get("crs") or ""
    parts = [p for p in (source, res_str, crs) if p]
    detail = " · ".join(parts)
    return "<br>&nbsp;&nbsp;&nbsp;&nbsp;" f"<small style='color:#4a8'>geo: {detail}</small>"


class StatusManagerMixin:
    """Mixin for status display and tracking methods."""

    def _main_file_path(self):
        """Path of the main-channel image of the current scene, or None.

        When a secondary channel (DTM, hillshade…) is active, ``self.filePath``
        points to the channel file rather than the main (ortho) image.
        ``self.main_filePath`` always holds the main channel path regardless of
        the active channel.  Statistics, the file list and the modified-shape
        cache are all keyed by the main-channel image.
        """
        return getattr(self, "main_filePath", None) or getattr(self, "filePath", None)

    def _main_filename(self):
        """Basename of the main-channel image (the stat-tracker key), or None."""
        main_fp = self._main_file_path()
        return os.path.basename(main_fp) if main_fp else None

    def updateInfoWidget(self):
        if not hasattr(self, "infoTextWidget"):
            return

        if getattr(self, "current_project", None):
            project = self.current_project
            project_name = os.path.basename(getattr(self, "current_project_path", "") or "")
            ref_filename = (
                os.path.basename(self.filePath) if getattr(self, "filePath", None) else None
            )
            channels_html = ""
            for ch in project.channels:
                geo = _channel_geo_html(ch.path, ref_filename)
                channels_html += f"&nbsp;&nbsp;• <b>{ch.name}</b>: {ch.path}{geo}<br>"
            labels_dir = project.labels_dir or "<i>not set</i>"
            classes_list = project.classes[:8]
            classes_str = ", ".join(classes_list)
            if len(project.classes) > 8:
                classes_str += f" … (+{len(project.classes) - 8} more)"
            info_html = (
                f"<b>Project:</b> {project_name}<br>"
                f"<b>Type:</b> {project.label_type.upper()}<br>"
                f"<b>Channels:</b><br>{channels_html}"
                f"<b>Labels dir:</b> {labels_dir}<br>"
                f"<b>Classes ({len(project.classes)}):</b> {classes_str}"
            )
        else:
            info_html = "No project open."

        self.infoTextWidget.setHtml(info_html)

    def updateImageCounter(self):
        """Update the 'X / N' counter label above the file list."""
        if not hasattr(self, "imageCounterLabel"):
            return
        total = self.fileListWidget.count()
        if total == 0:
            self.imageCounterLabel.setText("")
            return
        current = -1
        # Use main_filePath so the counter is correct even when a secondary
        # channel (DTM, hillshade…) is active and filePath points elsewhere.
        main_fp = self._main_file_path()
        if main_fp:
            fp_base = os.path.basename(main_fp)
            for i in range(total):
                item_text = self.fileListWidget.item(i).text()
                if item_text == main_fp or os.path.basename(item_text) == fp_base:
                    current = i
                    break
        if current >= 0:
            self.imageCounterLabel.setText(f"{current + 1} / {total}")
        else:
            self.imageCounterLabel.setText(f"— / {total}")

    def updateProgressWidget(self):
        """Update the progress widget with current statistics from stat_tracker."""
        if not hasattr(self, "progressAllLabel") or not self.stat_tracker:
            return
        stats = self.stat_tracker.get_stats()
        self.progressAllLabel.setText(f"All: {len(self.mImgList)}")
        self.progressSeenLabel.setText(f"Seen: {stats.get('seen', 0)}")
        self.progressEditedLabel.setText(f"Edited: {stats.get('modified', 0)}")
        self.progressRejectedLabel.setText(f"Rejected: {stats.get('rejected', 0)}")

    def getImageStatus(self):
        """Get the current image status for canvas background coloring."""
        if not self.filePath or not hasattr(self, "stat_tracker") or not self.stat_tracker:
            return "normal"
        filename = self._main_filename()
        if not filename:
            return "normal"
        if self.stat_tracker.is_rejected(filename):
            return "rejected"
        elif self.stat_tracker.is_modified(filename):
            return "modified"
        return "normal"

    def updateWindowTitle(self):
        """Update window title with current file path, image dimensions, file size and status."""
        if not self.filePath:
            self.setWindowTitle(_APP_NAME)
            self.updateImageCounter()
            return
        title = _APP_NAME + " " + self.filePath

        # Append image dimensions (pixels)
        image = getattr(self, "image", None)
        if image and not image.isNull():
            title += f"  [{image.width()} × {image.height()} px, "
        else:
            title += "  ["

        # Append file size (MB)
        try:
            size_mb = os.path.getsize(self.filePath) / 1_048_576
            title += f"  {size_mb:.1f} MB"
        except OSError:
            pass

        title += "]"

        status = self.getImageStatus()
        if status == "modified":
            title += " [Modified]"
        elif status == "rejected":
            title += " [Rejected]"
        self.setWindowTitle(title)
        self.updateImageCounter()

    def updateScrollAreaBackground(self):
        """Update scroll area background color based on image status."""
        if (
            not hasattr(self, "scrollArea")
            or not hasattr(self, "stat_tracker")
            or not self.stat_tracker
        ):
            return
        if not self.filePath:
            return
        filename = self._main_filename()
        if not filename:
            return
        if self.stat_tracker.is_rejected(filename):
            color = "background-color: rgb(255, 180, 180);"
        elif self.stat_tracker.is_modified(filename):
            color = "background-color: rgb(255, 220, 150);"
        else:
            color = "background-color: rgb(240, 240, 240);"
        self.scrollArea.setStyleSheet(f"QScrollArea {{ {color} }}")

    def updateFileListItemColor(self, filename=None):
        """Update the background color of a file in the file list based on its status."""
        if not hasattr(self, "stat_tracker") or not self.stat_tracker:
            return
        if filename is None:
            filename = self._main_filename()
            if not filename:
                return
        for i in range(self.fileListWidget.count()):
            item = self.fileListWidget.item(i)
            if os.path.basename(item.text()) == filename:
                if self.stat_tracker.is_rejected(filename):
                    item.setBackground(QColor(255, 180, 180))
                elif self.stat_tracker.is_modified(filename):
                    item.setBackground(QColor(255, 220, 150))
                else:
                    item.setBackground(QColor(255, 255, 255))
                break

    def toggleRejected(self, _value=False):
        """Toggle the rejected status of the current image."""
        if not self.filePath:
            return
        filename = self._main_filename()
        if not filename:
            return
        if self.stat_tracker:
            is_rejected = self.stat_tracker.toggle_rejected(filename)
            if hasattr(self.actions, "toggleRejected"):
                self.actions.toggleRejected.setChecked(is_rejected)
            stats = self.stat_tracker.get_stats()
            self.statusBar().showMessage(
                f"Statistics - Total: {stats['total']}, Modified: {stats['modified']}, Rejected: {stats['rejected']}"
            )
            self.updateProgressWidget()
            if hasattr(self, "canvas"):
                self.canvas.updateBackgroundColor()
            self.updateScrollAreaBackground()
            self.updateFileListItemColor(filename)
            self.updateWindowTitle()
            if hasattr(self, "rejectedFilterCombo"):
                self.updateSingleFileVisibility(filename)

    def updateRejectedButtonState(self):
        """Update the rejected button's checked state based on current file status."""
        if not self.filePath or not hasattr(self, "stat_tracker") or not self.stat_tracker:
            return
        filename = self._main_filename()
        if not filename:
            return
        is_rejected = self.stat_tracker.is_rejected(filename)
        if hasattr(self.actions, "toggleRejected"):
            self.actions.toggleRejected.setChecked(is_rejected)
        if hasattr(self, "canvas"):
            self.canvas.updateBackgroundColor()
        self.updateScrollAreaBackground()
