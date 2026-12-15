#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Project manager mixin for MainWindow.

Provides newProjectDialog, openProjectDialog, openProject,
editProjectDialog, and _applyProject.
"""

import os

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QDialog, QFileDialog, QMessageBox, QPushButton

from gui.labelDialog import LabelDialog
from libs.project import Project


class ProjectManagerMixin:
    """Mixin added to MainWindow — all methods can use `self` freely."""

    @staticmethod
    def _strip_file_dialog_icons(dialog):
        """Clear icons from a Qt file dialog's action buttons when using the non-native dialog."""
        for button in dialog.findChildren(QPushButton):
            button.setIcon(QIcon())

    # ------------------------------------------------------------------
    # Public slots (connected to menu actions)
    # ------------------------------------------------------------------

    def newProjectDialog(self, _value=False):
        """Open the New Project wizard dialog."""
        from modules.project_dialogs import ProjectDialog

        # Persist unsaved status changes of the current project before the
        # dialog (which may overwrite a .lbproj file) runs.
        self._flush_stat_to_project()
        dlg = ProjectDialog(parent=self)
        if dlg.exec_() == QDialog.Accepted:
            project, project_path = dlg.getResult()
            self._applyProject(project, project_path)

    def openProjectDialog(self, _value=False):
        """Show a file-open dialog and load the chosen .lbproj file."""
        start_dir = ""
        if hasattr(self, "current_project_path") and self.current_project_path:
            start_dir = os.path.dirname(self.current_project_path)

        dialog = QFileDialog(self, "Open Project", start_dir)
        dialog.setFileMode(QFileDialog.ExistingFile)
        dialog.setNameFilter(f"Project files (*{Project.SUFFIX});;All files (*)")
        dialog.setOption(QFileDialog.DontUseNativeDialog, True)
        self._strip_file_dialog_icons(dialog)

        if dialog.exec_() == QDialog.Accepted:
            selected_files = dialog.selectedFiles()
            if selected_files:
                self.openProject(selected_files[0])

    def openProject(self, path: str):
        """Load a .lbproj file and apply it."""
        # Persist unsaved status changes of the project being replaced
        # (also makes re-opening the same file see the current state).
        self._flush_stat_to_project()
        try:
            project = Project.load(path)
        except Exception as e:
            self.errorMessage("Error loading project", str(e))
            return
        if not self._resolveMissingProjectDirs(project, path):
            return  # user cancelled while relocating a missing directory
        valid, msg = project.validate()
        if not valid:
            self.errorMessage("Invalid project", msg)
            return
        self._applyProject(project, path)
        self.addRecentFile(path)

    def _resolveMissingProjectDirs(self, project: Project, project_path: str) -> bool:
        """Locate channel/labels directories that can't be found.

        This typically happens when the whole project directory (channels,
        labels, and the .lbproj file) has been moved to a different computer
        or drive: the paths stored in the .lbproj file are absolute and no
        longer resolve. The user picks a root directory to search under;
        each missing directory is looked up recursively by its basename
        (first match wins), then presented in a review dialog for
        confirmation/adjustment before anything is applied. Returns False if
        the user cancels opening the project altogether, True otherwise.
        """
        from libs.project import find_dirs_by_basename
        from modules.project_dialogs import ResolveMissingDirsDialog

        missing = project.missing_dirs()
        if not missing:
            return True

        search_root = QFileDialog.getExistingDirectory(
            self,
            "Project directories not found — select a root directory to search for them",
            os.path.dirname(project_path),
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        found = {}
        if search_root:
            basenames = {os.path.basename(os.path.normpath(p)) for _, _, _, p in missing}
            found = find_dirs_by_basename(search_root, basenames)

        dlg = ResolveMissingDirsDialog(
            parent=self, entries=missing, found=found, search_root=search_root
        )
        if dlg.exec_() != QDialog.Accepted:
            return False

        resolved_any = False
        for kind, index, new_path in dlg.resolutions():
            if kind == "channel":
                project.channels[index].path = new_path
            else:
                project.labels_dir = new_path
            resolved_any = True

        if resolved_any:
            save = QMessageBox.question(
                self,
                "Save corrected paths?",
                "Save the updated directory paths to the project file now?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if save == QMessageBox.Yes:
                try:
                    project.save(project_path)
                except Exception as e:
                    self.errorMessage("Error", f"Could not save project:\n{e}")

        return True

    def editProjectDialog(self, _value=False):
        """Edit the currently open project."""
        if not getattr(self, "current_project", None):
            self.statusBar().showMessage("No project is currently open.", 3000)
            return
        from modules.project_dialogs import ProjectDialog

        dlg = ProjectDialog(
            parent=self,
            project=self.current_project,
            project_path=self.current_project_path,
        )
        if dlg.exec_() == QDialog.Accepted:
            project, project_path = dlg.getResult()
            self._applyProject(project, project_path)

    def openExportDialog(self, _value=False):
        """Open the channel export dialog."""
        from modules.export_dialog import ExportDialog

        project = getattr(self, "current_project", None)
        if not project:
            self.statusBar().showMessage("No project is currently open.", 3000)
            return
        dlg = ExportDialog(
            project=project,
            current_file_path=getattr(self, "filePath", None),
            parent=self,
        )
        dlg.exec_()

    def openConvertAnnotationsDialog(self, _value=False):
        """Open the annotation format converter dialog."""
        from modules.convert_annotations_dialog import ConvertAnnotationsDialog

        labels_dir = getattr(self, "oriented_bbox_dir", None)
        # Provide the image directory of the active channel for per-file size lookup
        img_dir = None
        project = getattr(self, "current_project", None)
        if project and project.channels:
            img_dir = project.channels[0].path
        classes = list(getattr(self, "labelHist", []))

        dlg = ConvertAnnotationsDialog(
            parent=self,
            labels_dir=labels_dir,
            img_dir=img_dir,
            classes=classes,
        )
        dlg.exec_()

    def openExportAnnotationsDialog(self, _value=False):
        """Open the annotation-results export dialog."""
        project = getattr(self, "current_project", None)
        if not project:
            self.statusBar().showMessage("No project is currently open.", 3000)
            return
        from modules.export_annotations_dialog import ExportAnnotationsDialog

        dlg = ExportAnnotationsDialog(project=project, parent=self)
        dlg.exec_()

    def exportStatCsv(self, _value=False):
        """Export current project stat data to a CSV file chosen by the user."""
        project = getattr(self, "current_project", None)
        if not project:
            self.statusBar().showMessage("No project is currently open.", 3000)
            return
        default_path = os.path.join(project.labels_dir, "stat.csv") if project.labels_dir else ""

        dialog = QFileDialog(self, "Export stat as CSV", default_path)
        dialog.setAcceptMode(QFileDialog.AcceptSave)
        dialog.setFileMode(QFileDialog.AnyFile)
        dialog.setNameFilter("CSV files (*.csv);;All files (*)")
        dialog.setDefaultSuffix("csv")
        dialog.setOption(QFileDialog.DontUseNativeDialog, True)
        self._strip_file_dialog_icons(dialog)

        if dialog.exec_() != QDialog.Accepted:
            return

        selected_files = dialog.selectedFiles()
        if not selected_files:
            return
        path = selected_files[0]
        try:
            project.export_csv(path)
            self.statusBar().showMessage(f"Stat exported: {os.path.basename(path)}", 4000)
        except Exception as e:
            self.errorMessage("Error", f"Could not export stat CSV:\n{e}")

    def openPolygonToYoloDialog(self, _value=False):
        """Open the vector-outlines → YOLO segmentation labels dialog."""
        from modules.vector_to_yolo_dialog import PolygonToYoloDialog

        # Pre-fill raster dir from the current project's main channel if available
        raster_dir = ""
        project = getattr(self, "current_project", None)
        if project and getattr(project, "channels", None):
            raster_dir = project.channels[0].path or ""

        dlg = PolygonToYoloDialog(parent=self, raster_dir=raster_dir)
        dlg.exec_()

    def openLineToYoloDialog(self, _value=False):
        """Open the line/multiline → YOLO segmentation labels dialog."""
        from modules.line_to_yolo_dialog import LineToYoloDialog

        raster_dir = ""
        project = getattr(self, "current_project", None)
        if project and getattr(project, "channels", None):
            raster_dir = project.channels[0].path or ""

        dlg = LineToYoloDialog(parent=self, raster_dir=raster_dir)
        dlg.exec_()

    def openPointToYoloDialog(self, _value=False):
        """Open the point/multipoint → YOLO segmentation labels dialog."""
        from modules.point_to_yolo_dialog import PointToYoloDialog

        raster_dir = ""
        project = getattr(self, "current_project", None)
        if project and getattr(project, "channels", None):
            raster_dir = project.channels[0].path or ""

        dlg = PointToYoloDialog(parent=self, raster_dir=raster_dir)
        dlg.exec_()

    def openYoloToVectorDialog(self, _value=False):
        """Open the YOLO labels → spatial polygons dialog."""
        from modules.yolo_to_vector_dialog import YoloToVectorDialog

        labels_dir = ""
        raster_dir = ""
        project = getattr(self, "current_project", None)
        if project:
            labels_dir = getattr(project, "labels_dir", "") or ""
            if getattr(project, "channels", None):
                raster_dir = project.channels[0].path or ""

        dlg = YoloToVectorDialog(parent=self, labels_dir=labels_dir, raster_dir=raster_dir)
        dlg.exec_()

    def openPreliminarySegmentationDialog(self, _value=False):
        """Open the SAM2 preliminary (automatic) segmentation dialog."""
        from modules.preliminary_seg_dialog import PreliminarySegDialog

        raster_dir = ""
        project = getattr(self, "current_project", None)
        if project and getattr(project, "channels", None):
            raster_dir = project.channels[0].path or ""

        dlg = PreliminarySegDialog(parent=self, raster_dir=raster_dir)
        dlg.exec_()

    def openTileExportDialog(self, _value=False):
        """Open the tile-export dialog (SEG projects only)."""
        project = getattr(self, "current_project", None)
        if not project:
            self.statusBar().showMessage("No project is currently open.", 3000)
            return
        if project.label_type != "segmentation":
            self.statusBar().showMessage(
                "Tile export is only available for segmentation projects.", 3000
            )
            return
        from modules.tile_export_dialog import TileExportDialog

        current_file = getattr(self, "filePath", None)
        dlg = TileExportDialog(project=project, current_file_path=current_file, parent=self)
        dlg.exec_()

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _applyProject(self, project: Project, project_path: str):
        """Apply a loaded Project to the main window state."""
        self.current_project = project
        self.current_project_path = project_path

        # Classes
        self.labelHist = list(project.classes)
        self.labelDialog = LabelDialog(parent=self, listItem=self.labelHist)

        # Label type — propagate to the canvas drawing mode
        if hasattr(self, "canvas"):
            self.canvas.setDrawingMode("obb" if project.label_type == "obb" else "segmentation")

        # Enable SEG-only actions
        is_seg = project.label_type == "segmentation"
        if hasattr(self, "actions") and hasattr(self.actions, "exportTiles"):
            self.actions.exportTiles.setEnabled(is_seg)

        # Update toolbar visibility for label type
        if hasattr(self, "_update_toolbar_for_label_type"):
            self._update_toolbar_for_label_type()

        # Load images from project channels
        self.importFromProject(project)

        # Refresh info panel
        if hasattr(self, "updateInfoWidget"):
            self.updateInfoWidget()

        # Persist last opened project path across restarts
        from libs.constants import SETTING_LAST_PROJECT

        self.settings[SETTING_LAST_PROJECT] = project_path
        self.settings.save()
