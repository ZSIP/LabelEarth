#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog for converting annotation format:
  • OBB  → YOLO segmentation (.seg.txt)
  • Segmentation → OBB (.txt)
"""

import os

from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGroupBox,
    QRadioButton,
    QLabel,
    QLineEdit,
    QToolButton,
    QFileDialog,
    QProgressBar,
    QTextEdit,
    QDialogButtonBox,
)
from PySide6.QtGui import QFont

from libs.annotation_converter import convert_directory
from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------


class ConvertAnnotationsDialog(QDialog):
    """
    Parameters
    ----------
    parent       : QWidget | None
    labels_dir   : str | None   – pre-filled source directory
    img_dir      : str | None   – directory with image files (for per-file
                                  size lookup during seg→obb conversion)
    classes      : list[str]
    """

    def __init__(self, parent=None, labels_dir=None, img_dir=None, classes=None):
        super().__init__(parent)
        self._img_dir = img_dir or ""
        self._classes = classes or []
        self._worker = None

        self.setWindowTitle("Convert Labels")
        self.setMinimumWidth(560)
        self._build_ui(labels_dir)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self, labels_dir):
        root = QVBoxLayout(self)
        root.setSpacing(10)

        # ---- Conversion direction ------------------------------------
        dir_group = QGroupBox("Conversion direction")
        dir_layout = QVBoxLayout(dir_group)
        self._rb_obb2seg = QRadioButton("OBB  →  Segmentation polygon  (.seg.txt)")
        self._rb_seg2obb = QRadioButton("Segmentation polygon  →  OBB  (.txt)")
        self._rb_obb2seg.setChecked(True)
        dir_layout.addWidget(self._rb_obb2seg)
        dir_layout.addWidget(self._rb_seg2obb)
        root.addWidget(dir_group)

        # ---- Source directory ----------------------------------------
        src_row = QHBoxLayout()
        src_row.addWidget(QLabel("Source directory:"))
        self._src_edit = QLineEdit(labels_dir or "")
        self._src_edit.setPlaceholderText("Directory containing annotation files")
        src_row.addWidget(self._src_edit, 1)
        src_browse = QToolButton()
        src_browse.setText("…")
        src_browse.setFixedWidth(28)
        src_browse.setToolTip("Browse source directory")
        src_browse.clicked.connect(self._browse_src)
        src_row.addWidget(src_browse)
        root.addLayout(src_row)
        self._src_edit.textChanged.connect(self._update_run_enabled)

        # ---- Destination directory -----------------------------------
        dst_row = QHBoxLayout()
        dst_row.addWidget(QLabel("Output directory:"))
        self._dst_edit = QLineEdit()
        self._dst_edit.setPlaceholderText("Where to write converted files")
        dst_row.addWidget(self._dst_edit, 1)
        dst_browse = QToolButton()
        dst_browse.setText("…")
        dst_browse.setFixedWidth(28)
        dst_browse.setToolTip("Browse output directory")
        dst_browse.clicked.connect(self._browse_dst)
        dst_row.addWidget(dst_browse)
        root.addLayout(dst_row)
        self._dst_edit.textChanged.connect(self._update_run_enabled)

        # ---- Image directory (per-file size lookup) ------------------
        img_row = QHBoxLayout()
        img_row.addWidget(QLabel("Image directory:"))
        self._img_dir_edit = QLineEdit(self._img_dir)
        self._img_dir_edit.setPlaceholderText(
            "Optional — used to look up each image’s actual size (seg→obb)"
        )
        img_row.addWidget(self._img_dir_edit, 1)
        img_browse = QToolButton()
        img_browse.setText("…")
        img_browse.setFixedWidth(28)
        img_browse.setToolTip("Browse image directory")
        img_browse.clicked.connect(self._browse_img)
        img_row.addWidget(img_browse)
        root.addLayout(img_row)

        info_label = QLabel(
            "For seg → OBB conversion, each image’s actual pixel dimensions are "
            "looked up from the image directory.  Falls back to 10 000 × 10 000 "
            "if no image is found."
        )
        info_label.setWordWrap(True)
        info_label.setStyleSheet("color: #666; font-size: 11px;")
        root.addWidget(info_label)

        # ---- Progress -----------------------------------------------
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(True)
        self._progress.hide()
        root.addWidget(self._progress)

        # ---- Log area -----------------------------------------------
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFont(QFont("Monospace", 9))
        self._log.setFixedHeight(100)
        self._log.hide()
        root.addWidget(self._log)

        # ---- Buttons ------------------------------------------------
        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._btn_convert = btn_box.button(QDialogButtonBox.Ok)
        self._btn_convert.setText("Run")
        self._btn_convert.setDefault(True)
        self._btn_close = btn_box.button(QDialogButtonBox.Close)
        btn_box.accepted.connect(self._run_conversion)
        btn_box.rejected.connect(self.accept)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.addWidget(btn_box)
        root.addLayout(btn_row)

        self._update_run_enabled()

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _browse_src(self):
        d = QFileDialog.getExistingDirectory(
            self,
            "Select source directory",
            self._src_edit.text() or "",
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if d:
            self._src_edit.setText(d)

    def _browse_img(self):
        d = QFileDialog.getExistingDirectory(
            self,
            "Select image directory",
            self._img_dir_edit.text() or "",
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if d:
            self._img_dir_edit.setText(d)

    def _browse_dst(self):
        d = QFileDialog.getExistingDirectory(
            self,
            "Select output directory",
            self._dst_edit.text() or "",
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if d:
            self._dst_edit.setText(d)

    def _update_run_enabled(self):
        """Enable Run once a valid source directory and an output directory are set."""
        src = self._src_edit.text().strip()
        dst = self._dst_edit.text().strip()
        self._btn_convert.setEnabled(bool(src) and os.path.isdir(src) and bool(dst))

    def _run_conversion(self):
        src = self._src_edit.text().strip()
        dst = self._dst_edit.text().strip()

        if not src or not os.path.isdir(src):
            self._append_log("ERROR: source directory does not exist.")
            self._show_log()
            return
        if not dst:
            self._append_log("ERROR: please specify an output directory.")
            self._show_log()
            return

        mode = "obb2seg" if self._rb_obb2seg.isChecked() else "seg2obb"
        img_dir = self._img_dir_edit.text().strip() or None

        if mode == "seg2obb" and not img_dir:
            self._append_log(
                "WARNING: no image directory provided — falling back to 10 000 × 10 000 "
                "for all files.  For non-square images, OBB orientations may be "
                "slightly inaccurate."
            )
            self._show_log()

        self._log.clear()
        self._progress.setValue(0)
        self._progress.show()
        self._show_log()
        self._btn_convert.setEnabled(False)
        self._btn_close.setText("Cancel")
        self._btn_close.setEnabled(True)
        self._btn_close.clicked.disconnect()
        self._btn_close.clicked.connect(self._cancel_conversion)

        self._worker = TaskWorker(
            convert_directory, src, dst, mode, self._classes, img_dir=img_dir, parent=self
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(lambda result: self._on_finished(*result))
        self._worker.failed.connect(lambda msg: self._on_finished(0, [msg]))
        self._worker.start()

    def _on_progress(self, done, total, _name=""):
        if total:
            self._progress.setMaximum(total)
            self._progress.setValue(done)

    def _cancel_conversion(self):
        """User clicked Cancel during conversion."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._append_log("\nCancelling conversion…")
            self._btn_close.setEnabled(False)

    def _on_finished(self, ok, errors):
        self._update_run_enabled()
        self._btn_close.setText("Close")
        self._btn_close.setEnabled(True)
        self._btn_close.clicked.disconnect()
        self._btn_close.clicked.connect(self.reject)
        self._progress.hide()
        mode = "obb2seg" if self._rb_obb2seg.isChecked() else "seg2obb"
        src_ext = ".txt" if mode == "obb2seg" else ".seg.txt"
        dst_ext = ".seg.txt" if mode == "obb2seg" else ".txt"
        self._append_log(f"Done.  Converted {ok} file(s)  ({src_ext} → {dst_ext}).")
        if errors:
            self._append_log(f"\n{len(errors)} error(s):")
            for e in errors:
                self._append_log(f"  • {e}")

    def _append_log(self, text):
        self._log.append(text)

    def _show_log(self):
        if self._log.isHidden():
            self._log.show()
            self.adjustSize()

    def closeEvent(self, event):
        """Block closing while the worker thread is running."""
        if self._worker is not None and self._worker.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)
