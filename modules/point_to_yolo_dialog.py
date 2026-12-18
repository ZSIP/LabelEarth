#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog: Convert point/multipoint vector data → YOLO segmentation labels.

Allows the user to pick:
  - raster directory (tif / png / jpg with georeferencing)
  - vector directory (gpkg / geojson / shp with point geometries and a class attribute)
  - output directory
  - default class name
  - class attribute (column interpreted as the label class, e.g. 'RODZAJ' for BDOT10k)
  - buffer radius (in CRS units, e.g. metres) — half-width, so diameter = 2 × radius
  - polygon shape: circle or square
  - optional per-feature radius attribute

Conversion runs in a background thread (TaskWorker) with a progress bar.
"""

import os

from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QToolButton,
    QRadioButton,
    QSizePolicy,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from modules.vector_attribute_scanner import VectorAttributeScanner
from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------


class PointToYoloDialog(QDialog):
    """Dialog for converting georeferenced point data to YOLO SEG labels."""

    def __init__(
        self,
        parent=None,
        raster_dir: str = "",
        vector_dir: str = "",
        output_dir: str = "",
    ):
        super().__init__(parent)
        self.setWindowTitle("Convert Points → YOLO Segmentation")
        self.setMinimumWidth(620)
        self._worker = None
        self._attribute_scanner = VectorAttributeScanner(self)
        self._build_ui(raster_dir, vector_dir, output_dir)
        self._attribute_scanner.result.connect(self._on_attribute_scan_result)
        self._attribute_scanner.log.connect(self._log.append)
        self._attribute_scanner.busy_changed.connect(self._update_run_enabled)
        if vector_dir:
            self._schedule_attribute_scan()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self, raster_dir, vector_dir, output_dir):
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # ── Directories ────────────────────────────────────────────────

        root.addWidget(QLabel("Raster directory (tif / png / jpg with georeferencing):"))
        raster_row = QHBoxLayout()
        self._raster_edit = QLineEdit(raster_dir)
        self._raster_edit.setPlaceholderText("Directory containing raster files")
        raster_row.addWidget(self._raster_edit, 1)
        btn_raster = QToolButton()
        btn_raster.setText("…")
        btn_raster.setFixedWidth(28)
        btn_raster.setToolTip("Browse raster directory")
        btn_raster.clicked.connect(self._browse_raster)
        raster_row.addWidget(btn_raster)
        root.addLayout(raster_row)
        self._raster_edit.textChanged.connect(self._update_run_enabled)

        root.addSpacing(10)
        root.addWidget(
            QLabel("Vector directory (gpkg / geojson / shp — points with a class attribute):")
        )
        vec_row = QHBoxLayout()
        self._vec_edit = QLineEdit(vector_dir)
        self._vec_edit.setPlaceholderText("Directory containing point vector files")
        vec_row.addWidget(self._vec_edit, 1)
        btn_vec = QToolButton()
        btn_vec.setText("…")
        btn_vec.setFixedWidth(28)
        btn_vec.setToolTip("Browse vector directory")
        btn_vec.clicked.connect(self._browse_vec)
        vec_row.addWidget(btn_vec)
        root.addLayout(vec_row)
        self._vec_edit.textChanged.connect(self._update_run_enabled)

        # ── Class attribute ───────────────────────────────────────────
        class_attr_row = QHBoxLayout()
        class_attr_row.setSpacing(10)
        class_attr_row.addWidget(QLabel("Class attribute (column used as label class):"))
        self._class_attr_combo = QComboBox()
        self._class_attr_combo.setEditable(True)
        self._class_attr_combo.addItem("class")
        self._class_attr_combo.setCurrentText("class")
        self._class_attr_combo.setMinimumWidth(160)
        self._class_attr_combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._class_attr_combo.setToolTip(
            "Vector attribute holding the class name for each feature.\n"
            "E.g. use 'RODZAJ' for BDOT10k data."
        )
        class_attr_row.addWidget(self._class_attr_combo, 1)
        class_attr_row.addSpacing(88)
        root.addLayout(class_attr_row)

        # ── Default class ─────────────────────────────────────────────
        cls_row = QHBoxLayout()
        cls_row.setSpacing(10)
        cls_row.addWidget(QLabel("Default class (when the class attribute is missing):"))
        self._default_class_edit = QLineEdit("unknown")
        self._default_class_edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        cls_row.addWidget(self._default_class_edit, 1)
        cls_row.addSpacing(88)
        root.addLayout(cls_row)

        root.addSpacing(10)
        root.addWidget(QLabel("Output directory (YOLO .seg.txt labels):"))
        out_row = QHBoxLayout()
        self._out_edit = QLineEdit(output_dir)
        self._out_edit.setPlaceholderText("Where to write output files and classes.txt")
        out_row.addWidget(self._out_edit, 1)
        btn_out = QToolButton()
        btn_out.setText("…")
        btn_out.setFixedWidth(28)
        btn_out.setToolTip("Browse output directory")
        btn_out.clicked.connect(self._browse_out)
        out_row.addWidget(btn_out)
        root.addLayout(out_row)
        self._out_edit.textChanged.connect(self._update_run_enabled)

        # ── Buffer settings ───────────────────────────────────────────
        buffer_group = QGroupBox("Buffer settings")
        buffer_layout = QVBoxLayout(buffer_group)
        buffer_layout.setSpacing(6)

        # Polygon shape (circle / square)
        shape_row = QHBoxLayout()
        shape_row.addWidget(QLabel("Polygon shape:"))
        self._circle_radio = QRadioButton("Circle")
        self._circle_radio.setChecked(True)
        self._square_radio = QRadioButton("Square (axis-aligned)")
        self._shape_group = QButtonGroup(self)
        self._shape_group.addButton(self._circle_radio, 0)
        self._shape_group.addButton(self._square_radio, 1)
        shape_row.addWidget(self._circle_radio)
        shape_row.addWidget(self._square_radio)
        shape_row.addStretch()
        buffer_layout.addLayout(shape_row)

        # Default radius
        radius_row = QHBoxLayout()
        radius_row.addWidget(QLabel("Default radius (CRS units, e.g. metres):"))
        self._default_radius_spin = QDoubleSpinBox()
        self._default_radius_spin.setRange(0.01, 100_000.0)
        self._default_radius_spin.setDecimals(2)
        self._default_radius_spin.setSingleStep(0.5)
        self._default_radius_spin.setValue(2.5)
        self._default_radius_spin.setFixedWidth(110)
        self._default_radius_spin.setToolTip(
            "Half-width of the buffer in CRS units.\n"
            "The resulting polygon will have a diameter of 2 × radius."
        )
        radius_row.addWidget(self._default_radius_spin)
        radius_row.addStretch()
        buffer_layout.addLayout(radius_row)

        # Per-feature radius attribute
        self._use_attr_cb = QCheckBox("Read radius from feature attribute")
        self._use_attr_cb.setChecked(False)
        self._use_attr_cb.toggled.connect(self._on_use_attr_toggled)
        buffer_layout.addWidget(self._use_attr_cb)

        attr_row = QHBoxLayout()
        self._attr_label = QLabel("Attribute:")
        attr_row.addWidget(self._attr_label)
        self._attr_combo = QComboBox()
        self._attr_combo.setMinimumWidth(180)
        self._attr_combo.setToolTip(
            "Numeric attribute to use as buffer radius (per feature).\n"
            "Falls back to default radius when the value is missing or invalid."
        )
        attr_row.addWidget(self._attr_combo)
        attr_row.addStretch()
        buffer_layout.addLayout(attr_row)

        self._set_attr_controls_enabled(False)

        root.addWidget(buffer_group)

        # ── Progress bar ──────────────────────────────────────────────
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        root.addWidget(self._progress)

        # ── Log area ──────────────────────────────────────────────────
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFixedHeight(130)
        self._log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        root.addWidget(self._log)

        # ── Buttons + threads ─────────────────────────────────────────
        thread_row = QHBoxLayout()
        thread_row.setSpacing(10)
        thread_row.addWidget(QLabel("Threads:"))
        self._workers_spin = QSpinBox()
        self._workers_spin.setRange(1, 64)
        self._workers_spin.setValue(min(os.cpu_count() or 1, 8))
        self._workers_spin.setToolTip("Number of parallel threads for raster processing")
        thread_row.addWidget(self._workers_spin)
        thread_row.addStretch()

        self._btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._run_btn = self._btn_box.button(QDialogButtonBox.Ok)
        self._run_btn.setText("Run")
        self._run_btn.setDefault(True)
        self._close_btn = self._btn_box.button(QDialogButtonBox.Close)
        self._btn_box.accepted.connect(self._run)
        self._btn_box.rejected.connect(self.reject)

        self._vec_edit.textChanged.connect(self._schedule_attribute_scan)
        thread_row.addWidget(self._btn_box)
        root.addLayout(thread_row)

        self._update_run_enabled()

    # ------------------------------------------------------------------
    # Attribute controls
    # ------------------------------------------------------------------

    def _set_attr_controls_enabled(self, enabled: bool):
        self._attr_label.setEnabled(enabled)
        self._attr_combo.setEnabled(enabled)

    def _on_use_attr_toggled(self, checked: bool):
        self._set_attr_controls_enabled(checked)

    def _schedule_attribute_scan(self):
        self._attribute_scanner.schedule(self._vec_edit.text())

    def _on_attribute_scan_result(self, vector_dir, attrs, class_attrs, error):
        if vector_dir != self._vec_edit.text().strip():
            return
        if error:
            self._log.append(f"Cannot read vector attributes: {error}")
            return

        self._attr_combo.clear()
        if attrs:
            self._attr_combo.addItems(attrs)

        current = self._class_attr_combo.currentText().strip() or "class"
        self._class_attr_combo.clear()
        if class_attrs:
            self._class_attr_combo.addItems(class_attrs)
            self._class_attr_combo.setCurrentText(
                current if current in class_attrs else class_attrs[0]
            )
        else:
            self._class_attr_combo.addItem(current)
        self._log.append("Vector attribute scan complete.")

    # ------------------------------------------------------------------
    # Browsing
    # ------------------------------------------------------------------

    def _browse(self, line_edit: QLineEdit, caption: str):
        start = line_edit.text() or "."
        path = QFileDialog.getExistingDirectory(
            self,
            caption,
            start,
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            line_edit.setText(path)

    def _browse_raster(self):
        self._browse(self._raster_edit, "Select raster directory")

    def _browse_vec(self):
        self._browse(self._vec_edit, "Select vector directory")

    def _browse_out(self):
        self._browse(self._out_edit, "Select output directory")

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def _update_run_enabled(self):
        """Enable Run once raster/vector directories exist and an output dir is set."""
        raster_dir = self._raster_edit.text().strip()
        vector_dir = self._vec_edit.text().strip()
        output_dir = self._out_edit.text().strip()
        raster_ok = bool(raster_dir) and os.path.isdir(raster_dir)
        vector_ok = bool(vector_dir) and os.path.isdir(vector_dir)
        self._run_btn.setEnabled(
            raster_ok and vector_ok and bool(output_dir)
            and not self._attribute_scanner.busy and self._worker is None
        )

    def _run(self):
        from libs.point_to_yolo import SHAPE_CIRCLE, SHAPE_SQUARE

        raster_dir = self._raster_edit.text().strip()
        vector_dir = self._vec_edit.text().strip()
        output_dir = self._out_edit.text().strip()
        default_class = self._default_class_edit.text().strip() or "unknown"
        class_attr = self._class_attr_combo.currentText().strip() or "class"
        default_radius = self._default_radius_spin.value()
        buffer_shape = SHAPE_CIRCLE if self._shape_group.checkedId() == 0 else SHAPE_SQUARE
        radius_attr = (
            self._attr_combo.currentText().strip()
            if self._use_attr_cb.isChecked() and self._attr_combo.currentText().strip()
            else None
        )

        if not raster_dir or not os.path.isdir(raster_dir):
            self._log.append("❌  Raster directory does not exist.")
            return
        if not vector_dir or not os.path.isdir(vector_dir):
            self._log.append("❌  Vector directory does not exist.")
            return
        if not output_dir:
            self._log.append("❌  Please specify an output directory.")
            return

        self._run_btn.setEnabled(False)
        self._close_btn.setText("Cancel")
        self._close_btn.clicked.disconnect()
        self._close_btn.clicked.connect(self._cancel_conversion)
        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._log.clear()

        radius_info = (
            f"radius from attribute '{radius_attr}' (fallback {default_radius} CRS units)"
            if radius_attr
            else f"radius = {default_radius} CRS units"
        )
        self._log.append(
            f"Starting conversion — shape: {buffer_shape}, class attribute: '{class_attr}', {radius_info}…"
        )

        from libs.point_to_yolo import point_to_yolo

        self._worker = TaskWorker(
            point_to_yolo,
            raster_dir,
            vector_dir,
            output_dir,
            default_class=default_class,
            class_attr=class_attr,
            default_radius=default_radius,
            radius_attr=radius_attr,
            buffer_shape=buffer_shape,
            n_workers=self._workers_spin.value(),
            with_log=True,
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.log.connect(self._log.append)
        self._worker.succeeded.connect(lambda result: self._on_finished(*result))
        self._worker.failed.connect(lambda msg: self._on_finished(0, [msg]))
        self._worker.start()

    def _on_progress(self, done: int, total: int, _name: str = ""):
        if total > 0:
            self._progress.setValue(int(done / total * 100))
            self._log.append(f"  {done} / {total} rasters processed…")

    def _cancel_conversion(self):
        """User clicked Cancel during conversion."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._log.append("\n⚠️  Cancelling conversion…")
            self._close_btn.setEnabled(False)

    def _on_finished(self, ok: int, errors: list):
        self._progress.setValue(100)
        self._worker = None
        self._update_run_enabled()
        self._close_btn.setText("Close")
        self._close_btn.setEnabled(True)
        self._close_btn.clicked.disconnect()
        self._close_btn.clicked.connect(self.reject)
        if errors:
            self._log.append(f"\n⚠️  Completed with {len(errors)} error(s):")
            for e in errors:
                self._log.append(f"  • {e}")
        else:
            self._log.append(f"\n✅  Done — {ok} raster(s) converted successfully.")
