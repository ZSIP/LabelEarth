#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Project creation/editing dialog for labelEarth."""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QButtonGroup,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from libs.annotation_converter import convert_directory, ensure_label_format
from libs.project import Channel, Project


class ProjectDialog(QDialog):
    """Create a new project or edit an existing one."""

    def __init__(self, parent=None, project: Project = None, project_path: str = None):
        super().__init__(parent)
        self._project = project  # None → creating a new project
        self._project_path = project_path
        self._result_project = None
        self._result_path = None
        self._setup_ui()
        if project is not None:
            self._populate(project, project_path)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _setup_ui(self):
        is_new = self._project is None
        self.setWindowTitle("New Project" if is_new else "Edit Project")
        self.setMinimumWidth(720)

        main = QVBoxLayout(self)
        main.setSpacing(8)

        # ── Label type ────────────────────────────────────────────────
        type_group = QGroupBox("Label type")
        type_layout = QHBoxLayout(type_group)
        self.radioOBB = QRadioButton("OBB  (Oriented Bounding Box)")
        self.radioSeg = QRadioButton("Segmentation  (polygon)")
        self.radioOBB.setChecked(True)
        self._typeGroup = QButtonGroup(self)
        self._typeGroup.addButton(self.radioOBB, 0)
        self._typeGroup.addButton(self.radioSeg, 1)
        type_layout.addWidget(self.radioOBB)
        type_layout.addWidget(self.radioSeg)
        type_layout.addStretch()
        main.addWidget(type_group)

        # ── Channels ──────────────────────────────────────────────────
        ch_group = QGroupBox("Image channels  (first entry = main channel used for the file list)")
        ch_vlayout = QVBoxLayout(ch_group)

        self.channelTable = QTableWidget(0, 3)
        self.channelTable.setHorizontalHeaderLabels(["Name", "Directory path", ""])
        self.channelTable.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.channelTable.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.channelTable.horizontalHeader().setSectionResizeMode(2, QHeaderView.Fixed)
        self.channelTable.setColumnWidth(2, 28)
        self.channelTable.verticalHeader().setVisible(False)
        self.channelTable.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.channelTable.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked
        )
        self.channelTable.itemChanged.connect(self._update_accept_enabled)
        ch_vlayout.addWidget(self.channelTable)

        ch_btn_row = QHBoxLayout()
        btn_add = QPushButton("Add channel")
        btn_add.clicked.connect(lambda: self._addChannelRow())
        self.btnRemoveCh = QPushButton("Remove selected")
        self.btnRemoveCh.clicked.connect(self._removeChannelRow)
        self.btnMoveUp = QPushButton("↑  Move up")
        self.btnMoveUp.clicked.connect(self._moveRowUp)
        self.btnMoveDown = QPushButton("↓  Move down")
        self.btnMoveDown.clicked.connect(self._moveRowDown)
        ch_btn_row.addWidget(btn_add)
        ch_btn_row.addWidget(self.btnRemoveCh)
        ch_btn_row.addSpacing(12)
        ch_btn_row.addWidget(self.btnMoveUp)
        ch_btn_row.addWidget(self.btnMoveDown)
        ch_btn_row.addStretch()
        ch_vlayout.addLayout(ch_btn_row)

        self.channelTable.itemSelectionChanged.connect(self._updateMoveButtons)
        self._updateMoveButtons()
        main.addWidget(ch_group)

        # ── Labels dir & stat file ────────────────────────────────────
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)

        self.labelsEdit = QLineEdit()
        self.labelsEdit.setPlaceholderText("Output directory for annotation .txt files")
        btn_labels = QToolButton()
        btn_labels.setText("…")
        btn_labels.clicked.connect(
            lambda: self._browseDir(self.labelsEdit, "Select labels output directory")
        )
        form.addRow("Labels directory:", self._packRow(self.labelsEdit, btn_labels))
        main.addLayout(form)
        self.labelsEdit.textChanged.connect(self._update_accept_enabled)

        # ── Classes ───────────────────────────────────────────────────
        cls_group = QGroupBox("Classes  (one per line)")
        cls_vlayout = QVBoxLayout(cls_group)
        self.classesEdit = QTextEdit()
        self.classesEdit.setPlaceholderText("vehicle\nbuilding\ntree\n…")
        self.classesEdit.setMaximumHeight(120)
        cls_vlayout.addWidget(self.classesEdit)
        self.classesEdit.textChanged.connect(self._update_accept_enabled)
        btn_import = QPushButton("Import from .txt file…")
        btn_import.clicked.connect(self._importClasses)
        cls_vlayout.addWidget(btn_import)
        main.addWidget(cls_group)

        # ── Save-as path (new projects only) ──────────────────────────
        if is_new:
            self.saveAsEdit = QLineEdit()
            self.saveAsEdit.setPlaceholderText("Where to save the .lbproj file")
            btn_saveas = QToolButton()
            btn_saveas.setText("…")
            btn_saveas.clicked.connect(self._browseSavePath)
            form_sa = QFormLayout()
            form_sa.setLabelAlignment(Qt.AlignRight)
            form_sa.addRow("Save project as:", self._packRow(self.saveAsEdit, btn_saveas))
            main.addLayout(form_sa)
            self.saveAsEdit.textChanged.connect(self._update_accept_enabled)
        else:
            self.saveAsEdit = None

        # ── Dialog buttons ────────────────────────────────────────────
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self._btn_ok = btn_box.button(QDialogButtonBox.Ok)
        self._btn_ok.setText("Create" if is_new else "Apply")
        btn_box.accepted.connect(self._onAccepted)
        btn_box.rejected.connect(self.reject)
        main.addWidget(btn_box)

        self._update_accept_enabled()

    @staticmethod
    def _packRow(edit, button):
        """Return a QWidget containing a QLineEdit and a tool button side by side."""
        w = QWidget()
        layout = QHBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(edit)
        layout.addWidget(button)
        return w

    # ------------------------------------------------------------------
    # Channel table helpers
    # ------------------------------------------------------------------

    def _addChannelRow(self, name: str = "", path: str = ""):
        row = self.channelTable.rowCount()
        self.channelTable.insertRow(row)
        self.channelTable.setItem(row, 0, QTableWidgetItem(name))
        self.channelTable.setItem(row, 1, QTableWidgetItem(path))
        self.channelTable.setCellWidget(row, 2, self._makeBrowseButton())
        self.channelTable.setRowHeight(row, 28)
        self._update_accept_enabled()

    def _makeBrowseButton(self) -> QPushButton:
        """Create a Browse button whose click handler finds its own row at call time."""
        btn = QToolButton()
        btn.setText("…")
        btn.setFixedWidth(28)
        btn.setToolTip("Select channel directory")

        def _browse():
            for r in range(self.channelTable.rowCount()):
                if self.channelTable.cellWidget(r, 2) is btn:
                    chosen = QFileDialog.getExistingDirectory(
                        self,
                        "Select channel directory",
                        "",
                        QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
                    )
                    if chosen:
                        self.channelTable.item(r, 1).setText(chosen)
                        if not self.channelTable.item(r, 0).text().strip():
                            self.channelTable.item(r, 0).setText(os.path.basename(chosen))
                    break

        btn.clicked.connect(_browse)
        return btn

    def _removeChannelRow(self):
        rows = sorted({idx.row() for idx in self.channelTable.selectedIndexes()}, reverse=True)
        for row in rows:
            self.channelTable.removeRow(row)
        self._updateMoveButtons()
        self._update_accept_enabled()

    def _swapRows(self, row_a: int, row_b: int):
        """Swap two adjacent rows (text columns + recreate Browse button)."""
        t = self.channelTable
        for col in (0, 1):
            item_a = t.item(row_a, col)
            item_b = t.item(row_b, col)
            text_a = item_a.text() if item_a else ""
            text_b = item_b.text() if item_b else ""
            t.setItem(row_a, col, QTableWidgetItem(text_b))
            t.setItem(row_b, col, QTableWidgetItem(text_a))
        # Browse buttons are cell widgets — re-create them both
        t.setCellWidget(row_a, 2, self._makeBrowseButton())
        t.setCellWidget(row_b, 2, self._makeBrowseButton())

    def _moveRowUp(self):
        rows = sorted({idx.row() for idx in self.channelTable.selectedIndexes()})
        if not rows or rows[0] == 0:
            return
        row = rows[0]
        self._swapRows(row - 1, row)
        self.channelTable.selectRow(row - 1)

    def _moveRowDown(self):
        rows = sorted({idx.row() for idx in self.channelTable.selectedIndexes()})
        if not rows or rows[-1] >= self.channelTable.rowCount() - 1:
            return
        row = rows[-1]
        self._swapRows(row, row + 1)
        self.channelTable.selectRow(row + 1)

    def _updateMoveButtons(self):
        rows = sorted({idx.row() for idx in self.channelTable.selectedIndexes()})
        n = self.channelTable.rowCount()
        has_sel = bool(rows)
        self.btnMoveUp.setEnabled(has_sel and rows[0] > 0)
        self.btnMoveDown.setEnabled(has_sel and rows[-1] < n - 1)

    def _update_accept_enabled(self):
        """Enable Create/Apply once the required fields (mirroring Project.validate) are filled."""
        main_path = ""
        if self.channelTable.rowCount() > 0:
            path_item = self.channelTable.item(0, 1)
            main_path = path_item.text().strip() if path_item else ""
        channels_ok = bool(main_path) and os.path.isdir(main_path)
        labels_ok = bool(self.labelsEdit.text().strip())
        classes_ok = bool(self.classesEdit.toPlainText().strip())
        save_ok = self.saveAsEdit is None or bool(self.saveAsEdit.text().strip())
        self._btn_ok.setEnabled(channels_ok and labels_ok and classes_ok and save_ok)

    # ------------------------------------------------------------------
    # Browse helpers
    # ------------------------------------------------------------------

    def _browseDir(self, edit: QLineEdit, caption: str):
        path = QFileDialog.getExistingDirectory(
            self,
            caption,
            edit.text(),
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if path:
            edit.setText(path)

    def _browseSavePath(self):
        start = self.saveAsEdit.text() or ""
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save project as",
            start,
            f"Project files (*{Project.SUFFIX})",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            if not path.endswith(Project.SUFFIX):
                path += Project.SUFFIX
            self.saveAsEdit.setText(path)

    def _importClasses(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import classes",
            "",
            "Text files (*.txt);;All files (*)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    lines = [line.strip() for line in f if line.strip()]
                self.classesEdit.setPlainText("\n".join(lines))
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not read file:\n{e}")

    # ------------------------------------------------------------------
    # Populate from existing project (edit mode)
    # ------------------------------------------------------------------

    def _populate(self, project: Project, project_path: str):
        # Label type
        if project.label_type == "segmentation":
            self.radioSeg.setChecked(True)
        else:
            self.radioOBB.setChecked(True)
        # Channels
        for ch in project.channels:
            self._addChannelRow(ch.name, ch.path)
        # Dirs
        self.labelsEdit.setText(project.labels_dir)
        # Classes
        self.classesEdit.setPlainText("\n".join(project.classes))
        self._update_accept_enabled()

    # ------------------------------------------------------------------
    # Validate and accept
    # ------------------------------------------------------------------

    def _onAccepted(self):
        # Collect channels
        channels = []
        for row in range(self.channelTable.rowCount()):
            name_item = self.channelTable.item(row, 0)
            path_item = self.channelTable.item(row, 1)
            name = name_item.text().strip() if name_item else ""
            path = path_item.text().strip() if path_item else ""
            if name or path:
                channels.append(Channel(name=name, path=path))

        # Collect classes
        classes = [
            line.strip() for line in self.classesEdit.toPlainText().splitlines() if line.strip()
        ]

        # Build project object
        project = Project()
        project.label_type = "obb" if self.radioOBB.isChecked() else "segmentation"
        project.channels = channels
        project.labels_dir = self.labelsEdit.text().strip()
        project.classes = classes
        # Editing an existing project must keep its per-image status
        # (rejected / viewed / modified); a fresh Project() starts empty.
        if self._project is not None:
            project.stat = self._project.stat

        # Validate
        valid, msg = project.validate()
        if not valid:
            QMessageBox.warning(self, "Validation error", msg)
            return

        # Resolve save path
        if self.saveAsEdit is not None:
            save_path = self.saveAsEdit.text().strip()
            if not save_path:
                QMessageBox.warning(
                    self, "Missing path", "Please specify where to save the project file."
                )
                return
            if not save_path.endswith(Project.SUFFIX):
                save_path += Project.SUFFIX
        else:
            save_path = self._project_path

        # Ensure labels dir exists
        if not os.path.exists(project.labels_dir):
            try:
                os.makedirs(project.labels_dir, exist_ok=True)
            except Exception as e:
                QMessageBox.warning(self, "Error", f"Could not create labels directory:\n{e}")
                return

        # Reconcile any pre-existing labels in the directory with the chosen
        # project type (OBB .txt vs segmentation .seg.txt side-by-side).
        if not self._reconcile_label_formats(project, channels):
            return

        # Save .lbproj file
        try:
            project.save(save_path)
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not save project file:\n{e}")
            return

        self._result_project = project
        self._result_path = save_path
        self.accept()

    def _reconcile_label_formats(self, project: Project, channels) -> bool:
        """Fill in / convert label files to match *project*'s label_type.

        - New project, or editing without a type change: only fills in a
          missing counterpart (OBB <-> segmentation) for each raster, never
          touching a label that already matches the project's type.
        - Editing with a type change: converts every label of the old type
          to the new type, overwriting any existing file of that name.

        Returns False (after showing an error) if conversion failed outright.
        """
        old_type = self._project.label_type if self._project is not None else None
        img_dir = channels[0].path if channels else None

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            if old_type is not None and old_type != project.label_type:
                mode = "obb2seg" if project.label_type == "segmentation" else "seg2obb"
                _ok, errors = convert_directory(
                    project.labels_dir, project.labels_dir, mode, project.classes, img_dir=img_dir
                )
            else:
                _ok, errors = ensure_label_format(
                    project.labels_dir, project.label_type, project.classes, img_dir=img_dir
                )
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Error", f"Could not convert existing labels:\n{e}")
            return False
        QApplication.restoreOverrideCursor()

        if errors:
            QMessageBox.warning(
                self,
                "Some labels could not be converted",
                "\n".join(errors[:20]) + ("\n…" if len(errors) > 20 else ""),
            )
        return True

    def getResult(self):
        """Return (Project, path_str) after accepted dialog."""
        return self._result_project, self._result_path


class ResolveMissingDirsDialog(QDialog):
    """Review/confirm new locations for channel/labels directories that
    couldn't be found on disk (e.g. the project folder was moved to a
    different computer or drive, so the absolute paths in the .lbproj no
    longer resolve).

    Rows are pre-filled with any match found by a recursive basename search
    under a user-chosen root directory; each row can still be adjusted or
    browsed individually. Leaving a row's "New path" blank skips that entry.
    """

    def __init__(self, parent=None, entries=None, found=None, search_root=""):
        """
        entries -- list of (kind, index, label, old_path), as returned by
                   Project.missing_dirs().
        found   -- dict basename -> auto-discovered path (may be partial).
        """
        super().__init__(parent)
        self._entries = entries or []
        self.setWindowTitle("Locate moved directories")
        self.setMinimumWidth(780)
        self._setup_ui(found or {}, search_root)

    def _setup_ui(self, found: dict, search_root: str):
        main = QVBoxLayout(self)

        info = QLabel(
            "The project references directories that could not be found — this can "
            "happen after moving the whole project folder to a different computer or "
            "drive. Review the new locations below (auto-filled where possible), adjust "
            "with “…” if needed, and click OK. Leave a row blank to skip it."
        )
        info.setWordWrap(True)
        main.addWidget(info)

        self.table = QTableWidget(len(self._entries), 4)
        self.table.setHorizontalHeaderLabels(["Item", "Old path", "New path", ""])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 28)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(
            QAbstractItemView.DoubleClicked | QAbstractItemView.SelectedClicked
        )

        for row, (_kind, _index, label, old_path) in enumerate(self._entries):
            item_label = QTableWidgetItem(label)
            item_label.setFlags(item_label.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 0, item_label)

            item_old = QTableWidgetItem(old_path)
            item_old.setFlags(item_old.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(row, 1, item_old)

            basename = os.path.basename(os.path.normpath(old_path)) if old_path else ""
            self.table.setItem(row, 2, QTableWidgetItem(found.get(basename, "")))

            self.table.setCellWidget(row, 3, self._makeBrowseButton(row, search_root))
            self.table.setRowHeight(row, 28)

        main.addWidget(self.table)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        main.addWidget(btn_box)

    def _makeBrowseButton(self, row: int, search_root: str) -> QToolButton:
        btn = QToolButton()
        btn.setText("…")
        btn.setFixedWidth(28)
        btn.setToolTip("Browse…")

        def _browse():
            current = self.table.item(row, 2).text().strip()
            start = current or search_root
            chosen = QFileDialog.getExistingDirectory(
                self,
                "Select directory",
                start,
                QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
            )
            if chosen:
                self.table.item(row, 2).setText(chosen)

        btn.clicked.connect(_browse)
        return btn

    def resolutions(self):
        """Return [(kind, index, new_path), ...] for rows left non-empty."""
        result = []
        for row, (kind, index, _label, _old_path) in enumerate(self._entries):
            new_item = self.table.item(row, 2)
            new_path = new_item.text().strip() if new_item else ""
            if new_path:
                result.append((kind, index, new_path))
        return result
