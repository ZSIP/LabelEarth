#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog: Convert YOLO segmentation labels to spatial vector polygons.

The dialog lets the user pick:
  - a YOLO labels directory  (.seg.txt / .txt files)
  - a raster directory       (used to read the affine transform and CRS)
  - output format            GeoPackage or GeoJSON
  - output file path

Before allowing conversion, the raster directory is probed to determine the
georeferencing situation:

    Case 1 – full georeferencing (CRS + transform)  →  Run enabled
    Case 2 – transform present, no CRS              →  user must enter CRS; Run enabled when filled
    Case 3 – no spatial reference                   →  Run disabled

Conversion runs in a background thread (TaskWorker).
"""

import os

from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QRadioButton,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
)

from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------

_CASE_STYLE = {
    1: "color: #1a6b1a; font-weight: bold;",  # green  – full georef
    2: "color: #a05000; font-weight: bold;",  # orange – needs CRS
    3: "color: #b00000; font-weight: bold;",  # red    – no georef
}
_CASE_ICON = {1: "✓", 2: "⚠", 3: "✗"}


class YoloToVectorDialog(QDialog):
    """Dialog for converting YOLO labels to georeferenced spatial polygons."""

    def __init__(self, parent=None, labels_dir: str = "", raster_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Convert YOLO Labels to Spatial Polygons")
        self.setMinimumWidth(660)
        self._worker = None
        self._probe_result = None
        self._build_ui(labels_dir, raster_dir)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self, labels_dir: str, raster_dir: str):
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # ── Labels directory ──────────────────────────────────────────
        root.addWidget(QLabel("YOLO labels directory (.seg.txt / .txt files):"))
        lbl_row = QHBoxLayout()
        self._labels_edit = QLineEdit(labels_dir)
        self._labels_edit.setPlaceholderText("Directory containing label files")
        lbl_row.addWidget(self._labels_edit, 1)
        btn_lbl = QToolButton()
        btn_lbl.setText("…")
        btn_lbl.setFixedWidth(28)
        btn_lbl.setToolTip("Browse labels directory")
        btn_lbl.clicked.connect(self._browse_labels)
        lbl_row.addWidget(btn_lbl)
        root.addLayout(lbl_row)

        # ── Raster directory ──────────────────────────────────────────
        root.addWidget(QLabel("Raster directory (used to read georeferencing):"))
        rst_row = QHBoxLayout()
        self._raster_edit = QLineEdit(raster_dir)
        self._raster_edit.setPlaceholderText("Directory containing raster files (e.g. ortho/)")
        rst_row.addWidget(self._raster_edit, 1)
        btn_rst = QToolButton()
        btn_rst.setText("…")
        btn_rst.setFixedWidth(28)
        btn_rst.setToolTip("Browse raster directory")
        btn_rst.clicked.connect(self._browse_raster)
        rst_row.addWidget(btn_rst)
        root.addLayout(rst_row)
        self._raster_edit.editingFinished.connect(self._probe_raster_dir)

        # ── Georef status ─────────────────────────────────────────────
        status_box = QGroupBox("Georeferencing status")
        sl = QVBoxLayout(status_box)
        self._status_label = QLabel("Select a raster directory to check georeferencing.")
        self._status_label.setWordWrap(True)
        sl.addWidget(self._status_label)
        root.addWidget(status_box)

        # ── CRS input (only needed for case 2) ────────────────────────
        crs_row = QHBoxLayout()
        crs_row.addWidget(QLabel("CRS (e.g. EPSG:2180):"))
        self._crs_edit = QLineEdit()
        self._crs_edit.setPlaceholderText("e.g. EPSG:2180  or  EPSG:4326")
        self._crs_edit.setEnabled(False)
        self._crs_edit.textChanged.connect(self._check_run_state)
        crs_row.addWidget(self._crs_edit)
        root.addLayout(crs_row)

        # ── Output format ─────────────────────────────────────────────
        fmt_box = QGroupBox("Output format")
        fmt_layout = QHBoxLayout(fmt_box)
        self._fmt_gpkg = QRadioButton("GeoPackage (.gpkg)")
        self._fmt_geojson = QRadioButton("GeoJSON (.geojson)")
        self._fmt_gpkg.setChecked(True)
        self._fmt_group = QButtonGroup(self)
        self._fmt_group.addButton(self._fmt_gpkg)
        self._fmt_group.addButton(self._fmt_geojson)
        fmt_layout.addWidget(self._fmt_gpkg)
        fmt_layout.addWidget(self._fmt_geojson)
        fmt_layout.addStretch()
        root.addWidget(fmt_box)
        self._fmt_gpkg.toggled.connect(self._on_format_changed)

        # ── Output file ───────────────────────────────────────────────
        root.addWidget(QLabel("Output file:"))
        out_row = QHBoxLayout()
        self._out_edit = QLineEdit()
        self._out_edit.setPlaceholderText("Path to output .gpkg or .geojson file")
        self._out_edit.textChanged.connect(self._check_run_state)
        out_row.addWidget(self._out_edit, 1)
        btn_out = QToolButton()
        btn_out.setText("…")
        btn_out.setFixedWidth(28)
        btn_out.setToolTip("Browse output file")
        btn_out.clicked.connect(self._browse_out)
        out_row.addWidget(btn_out)
        root.addLayout(out_row)

        # ── Progress & log ────────────────────────────────────────────
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        root.addWidget(self._progress)

        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFixedHeight(130)
        self._log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        root.addWidget(self._log)

        # ── Buttons ────────────────────────────────────────────────────
        self._btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._run_btn = self._btn_box.button(QDialogButtonBox.Ok)
        self._run_btn.setText("Run")
        self._run_btn.setDefault(True)
        self._close_btn = self._btn_box.button(QDialogButtonBox.Close)
        self._btn_box.accepted.connect(self._run)
        self._btn_box.rejected.connect(self.reject)

        root.addWidget(self._btn_box)

        # Connect labels dir changes to suggestion updater
        self._labels_edit.textChanged.connect(self._update_output_suggestion)
        self._labels_edit.textChanged.connect(self._check_run_state)

        # Pre-fill if directories were passed in
        if labels_dir:
            self._update_output_suggestion()
        if raster_dir:
            self._probe_raster_dir()

    # ------------------------------------------------------------------
    # Browsing
    # ------------------------------------------------------------------

    def _browse_dir(self, edit: QLineEdit, caption: str):
        start = edit.text() or "."
        path = QFileDialog.getExistingDirectory(
            self, caption, start, options=QFileDialog.DontUseNativeDialog
        )
        if path:
            edit.setText(path)

    def _browse_labels(self):
        self._browse_dir(self._labels_edit, "Select YOLO labels directory")
        self._update_output_suggestion()

    def _browse_raster(self):
        self._browse_dir(self._raster_edit, "Select raster directory")
        self._probe_raster_dir()

    def _browse_out(self):
        ext = ".gpkg" if self._fmt_gpkg.isChecked() else ".geojson"
        filter_str = "GeoPackage (*.gpkg)" if ext == ".gpkg" else "GeoJSON (*.geojson)"
        start = os.path.dirname(self._out_edit.text()) or "."
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save output file",
            start,
            filter_str,
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            if not path.lower().endswith(ext):
                path += ext
            self._out_edit.setText(path)

    # ------------------------------------------------------------------
    # Georef probe
    # ------------------------------------------------------------------

    def _probe_raster_dir(self):
        raster_dir = self._raster_edit.text().strip()
        if not raster_dir or not os.path.isdir(raster_dir):
            self._probe_result = None
            self._status_label.setText("Select a raster directory to check georeferencing.")
            self._status_label.setStyleSheet("")
            self._crs_edit.setEnabled(False)
            self._check_run_state()
            return

        from libs.yolo_to_vector import probe_georef

        self._probe_result = probe_georef(raster_dir)
        case = self._probe_result["case"]
        icon = _CASE_ICON[case]
        self._status_label.setText(f"{icon}  {self._probe_result['message']}")
        self._status_label.setStyleSheet(_CASE_STYLE[case])

        self._crs_edit.setEnabled(case == 2)
        if case != 2:
            self._crs_edit.clear()

        self._check_run_state()

    # ------------------------------------------------------------------
    # State management
    # ------------------------------------------------------------------

    def _check_run_state(self):
        labels_dir = self._labels_edit.text().strip()
        out_path = self._out_edit.text().strip()
        labels_ok = bool(labels_dir and os.path.isdir(labels_dir))
        out_ok = bool(out_path)

        enabled = False
        if labels_ok and out_ok and self._probe_result:
            case = self._probe_result["case"]
            if case == 1:
                enabled = True
            elif case == 2 and self._crs_edit.text().strip():
                enabled = True

        self._run_btn.setEnabled(enabled)

    def _update_output_suggestion(self):
        labels_dir = self._labels_edit.text().strip()
        if not labels_dir:
            return
        ext = ".gpkg" if self._fmt_gpkg.isChecked() else ".geojson"
        parent = os.path.dirname(os.path.normpath(labels_dir))
        name = os.path.basename(os.path.normpath(labels_dir))
        self._out_edit.setText(os.path.join(parent, name + "_spatial" + ext))

    def _on_format_changed(self):
        path = self._out_edit.text().strip()
        if path:
            base, _ = os.path.splitext(path)
            ext = ".gpkg" if self._fmt_gpkg.isChecked() else ".geojson"
            self._out_edit.setText(base + ext)

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def _run(self):
        labels_dir = self._labels_edit.text().strip()
        raster_dir = self._raster_edit.text().strip()
        output_path = self._out_edit.text().strip()
        crs_str = self._crs_edit.text().strip() or None
        fmt = "gpkg" if self._fmt_gpkg.isChecked() else "geojson"

        if not os.path.isdir(labels_dir):
            self._log.append("❌  Labels directory does not exist.")
            return
        if not os.path.isdir(raster_dir):
            self._log.append("❌  Raster directory does not exist.")
            return
        if not output_path:
            self._log.append("❌  Please specify an output file.")
            return

        self._run_btn.setEnabled(False)
        self._close_btn.setText("Cancel")
        self._close_btn.clicked.disconnect()
        self._close_btn.clicked.connect(self._cancel_conversion)
        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._log.clear()
        self._log.append("Starting conversion…")

        from libs.yolo_to_vector import yolo_to_vector, FORMAT_GEOJSON, FORMAT_GPKG

        self._worker = TaskWorker(
            yolo_to_vector,
            labels_dir,
            raster_dir,
            output_path,
            output_format=FORMAT_GPKG if fmt == "gpkg" else FORMAT_GEOJSON,
            crs_str=crs_str or None,
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(lambda result: self._on_finished(*result))
        self._worker.failed.connect(lambda msg: self._on_finished(0, [msg]))
        self._worker.start()

    def _on_progress(self, done: int, total: int, _name: str = ""):
        if total > 0:
            self._progress.setValue(int(done / total * 100))
            self._log.append(f"  {done} / {total} label files processed…")

    def _cancel_conversion(self):
        """User clicked Cancel during conversion."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._log.append("\n⚠️  Cancelling conversion…")
            self._close_btn.setEnabled(False)

    def _on_finished(self, ok: int, errors: list):
        self._progress.setValue(100)
        self._run_btn.setEnabled(True)
        self._close_btn.setText("Close")
        self._close_btn.setEnabled(True)
        self._close_btn.clicked.disconnect()
        self._close_btn.clicked.connect(self.reject)
        self._worker = None

        if errors:
            self._log.append("\n⚠️  Issues:")
            for e in errors:
                self._log.append(f"  • {e}")

        output_path = self._out_edit.text().strip()
        self._log.append(f"\n✅  Done — {ok} label file(s) processed.\n   Output: {output_path}")

    def closeEvent(self, event):
        if self._worker and self._worker.isRunning():
            event.ignore()
        else:
            event.accept()
