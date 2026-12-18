#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog: Preliminary (automatic) segmentation using SAM2 – batch mode.

The user assembles a *batch* of passes (each with its own model, parameters
and class name).  All passes run on every raster and their masks are merged
into one .seg.txt per raster with different YOLO class indices.
A single classes.txt lists all classes in order of first appearance.

Workflow:
  1. Choose raster and output directories.
  2. In the editor panel (right), configure one pass: pick preset or set
     parameters manually, assign a class name.
  3. Click "Add pass" to append it to the batch table (left).
  4. Repeat steps 2-3 for every object type you want to detect.
  5. Click "Run batch".

Batch can be saved to / loaded from JSON.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# SAM2 model map  (kept in sync with labelEarth.py / action_manager)
# ---------------------------------------------------------------------------
_SAM2_MODEL_MAP: Dict[str, str] = {
    "tiny": "hiera_t",
    "small": "hiera_s",
    "base plus": "hiera_b+",
    "large": "hiera_l",
    "HQ-SAM B": "vit_b_hq",
    "HQ-SAM L": "vit_l_hq",
    "HQ-SAM H": "vit_h_hq",
    "HQ-SAM tiny": "vit_tiny_hq",
}
_MODEL_LABELS = list(_SAM2_MODEL_MAP.keys())


# ---------------------------------------------------------------------------
# Built-in presets
# ---------------------------------------------------------------------------
_PRESETS: Dict[str, dict] = {
    "Large areas (fields)": {
        "suggested_class": "field",
        "model_label": "base plus",
        "points_per_side": 12,
        "pred_iou_thresh": 0.82,
        "stability_score_thresh": 0.88,
        "box_nms_thresh": 0.50,
        "min_mask_area_pct": 1.0,
        "max_mask_area_pct": 90.0,
        "crop_n_layers": 0,
        "simplification": 1.5,
        "max_masks_per_image": 0,
    },
    "Buildings": {
        "suggested_class": "building",
        "model_label": "base plus",
        "points_per_side": 32,
        "pred_iou_thresh": 0.88,
        "stability_score_thresh": 0.95,
        "box_nms_thresh": 0.70,
        "min_mask_area_pct": 0.05,
        "max_mask_area_pct": 30.0,
        "crop_n_layers": 1,
        "simplification": 0.8,
        "max_masks_per_image": 0,
    },
    "Roads": {
        "suggested_class": "road",
        "model_label": "base plus",
        "points_per_side": 20,
        "pred_iou_thresh": 0.84,
        "stability_score_thresh": 0.90,
        "box_nms_thresh": 0.60,
        "min_mask_area_pct": 0.1,
        "max_mask_area_pct": 60.0,
        "crop_n_layers": 0,
        "simplification": 0.8,
        "max_masks_per_image": 0,
    },
    "Agricultural parcels": {
        "suggested_class": "parcel",
        "model_label": "base plus",
        "points_per_side": 20,
        "pred_iou_thresh": 0.80,
        "stability_score_thresh": 0.85,
        "box_nms_thresh": 0.45,
        "min_mask_area_pct": 0.2,
        "max_mask_area_pct": 60.0,
        "crop_n_layers": 0,
        "simplification": 1.0,
        "max_masks_per_image": 0,
    },
    "Crop strips": {
        "suggested_class": "crop_strip",
        "model_label": "base plus",
        "points_per_side": 24,
        "pred_iou_thresh": 0.78,
        "stability_score_thresh": 0.82,
        "box_nms_thresh": 0.40,
        "min_mask_area_pct": 0.05,
        "max_mask_area_pct": 40.0,
        "crop_n_layers": 1,
        "simplification": 0.7,
        "max_masks_per_image": 0,
    },
}


# ---------------------------------------------------------------------------
# Batch table column indices
# ---------------------------------------------------------------------------
_COL_CLASS = 0
_COL_MODEL = 1
_COL_DEVICE = 2
_COL_PTS = 3
_COL_IOU = 4
_COL_STAB = 5
_COL_NMS = 6
_COL_MINPCT = 7
_COL_MAXPCT = 8
_COL_CROP = 9
_COL_SIMPLIF = 10
_COL_MAXMASKS = 11

_COL_HEADERS = [
    "Class",
    "Model",
    "Device",
    "Pts/side",
    "IoU",
    "Stab.",
    "NMS",
    "Min%",
    "Max%",
    "Crop",
    "Simplif%",
    "MaxMasks",
]


# ---------------------------------------------------------------------------
# Item editor panel
# ---------------------------------------------------------------------------


class _ItemEditorPanel(QWidget):
    """Inline panel for configuring one batch pass."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(4)

        # Preset quick-fill
        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Fill from preset:"))
        self._preset_combo = QComboBox()
        self._preset_combo.addItem("— custom —")
        for name in _PRESETS:
            self._preset_combo.addItem(name)
        self._preset_combo.setFixedWidth(200)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_selected)
        preset_row.addWidget(self._preset_combo)
        preset_row.addStretch()
        root.addLayout(preset_row)

        form = QFormLayout()
        form.setSpacing(4)
        root.addLayout(form)

        # Class name
        self._class_edit = QLineEdit()
        self._class_edit.setPlaceholderText("e.g. building, field, road…")
        self._class_edit.setFixedWidth(180)
        form.addRow("Class name *:", self._class_edit)

        # Model
        self._model_combo = QComboBox()
        for label in _MODEL_LABELS:
            self._model_combo.addItem(label)
        self._model_combo.setCurrentText("base plus")
        self._model_combo.setFixedWidth(160)
        self._model_combo.currentIndexChanged.connect(self._on_model_changed)
        form.addRow("Model:", self._model_combo)

        # Weights source
        self._weights_combo = QComboBox()
        self._weights_combo.addItem("auto (HF Hub)")
        self._weights_combo.addItem("local file")
        self._weights_combo.setFixedWidth(130)
        self._weights_combo.currentIndexChanged.connect(self._on_weights_mode_changed)
        form.addRow("Weights:", self._weights_combo)

        # Checkpoint path (hidden when auto)
        self._ckpt_label = QLabel("Checkpoint:")
        self._ckpt_edit = QLineEdit()
        self._ckpt_edit.setPlaceholderText("path to .pt / .pth")
        self._ckpt_edit.setFixedWidth(240)
        self._ckpt_btn = QPushButton("…")
        self._ckpt_btn.setFixedWidth(28)
        self._ckpt_btn.clicked.connect(self._browse_ckpt)
        ckpt_row = QHBoxLayout()
        ckpt_row.addWidget(self._ckpt_edit)
        ckpt_row.addWidget(self._ckpt_btn)
        ckpt_row.addStretch()
        form.addRow(self._ckpt_label, self._ckpt_edit)
        # Note: browse button sits next to edit; add it manually
        self._ckpt_edit.setParent(self)  # ensure ownership

        # Device
        self._device_combo = QComboBox()
        for dev in ["auto", "cuda", "cpu"]:
            self._device_combo.addItem(dev)
        self._device_combo.setFixedWidth(90)
        form.addRow("Device:", self._device_combo)

        # Numeric parameters
        self._pts_spin = QSpinBox()
        self._pts_spin.setRange(4, 64)
        self._pts_spin.setValue(16)
        self._pts_spin.setToolTip("Grid density. Lower → fewer, larger masks.")
        form.addRow("Points per side:", self._pts_spin)

        self._iou_spin = _make_frac_spin(0.86, "IoU confidence threshold.")
        form.addRow("IoU threshold:", self._iou_spin)

        self._stab_spin = _make_frac_spin(0.92, "Mask stability threshold.")
        form.addRow("Stability threshold:", self._stab_spin)

        self._nms_spin = _make_frac_spin(
            0.70, "NMS overlap threshold. Lower → keep more adjacent masks."
        )
        form.addRow("NMS overlap:", self._nms_spin)

        self._min_area_spin = _make_pct_spin(0.5, 0.0, 50.0, "Min mask area as % of image pixels.")
        form.addRow("Min area (%):", self._min_area_spin)

        self._max_area_spin = _make_pct_spin(
            90.0, 0.0, 100.0, "Max mask area as % of image pixels."
        )
        form.addRow("Max area (%):", self._max_area_spin)

        self._crop_spin = QSpinBox()
        self._crop_spin.setRange(0, 3)
        self._crop_spin.setValue(0)
        self._crop_spin.setToolTip("0 = disabled. 1 helps with small/elongated shapes.")
        form.addRow("Crop layers:", self._crop_spin)

        self._simplif_spin = _make_pct_spin(
            1.0, 0.0, 20.0, "RDP simplification (% of perimeter). 0 = off."
        )
        form.addRow("Simplification (%):", self._simplif_spin)

        self._max_masks_spin = QSpinBox()
        self._max_masks_spin.setRange(0, 10000)
        self._max_masks_spin.setValue(0)
        self._max_masks_spin.setSpecialValueText("unlimited")
        form.addRow("Max masks/image:", self._max_masks_spin)

        root.addStretch()
        self._on_weights_mode_changed()

    # ------------------------------------------------------------------

    def _on_preset_selected(self, _idx: int):
        name = self._preset_combo.currentText()
        if name == "— custom —":
            return
        p = _PRESETS[name]
        self._class_edit.setText(p.get("suggested_class", ""))
        self._model_combo.setCurrentText(p.get("model_label", "base plus"))
        self._pts_spin.setValue(p["points_per_side"])
        self._iou_spin.setValue(p["pred_iou_thresh"])
        self._stab_spin.setValue(p["stability_score_thresh"])
        self._nms_spin.setValue(p["box_nms_thresh"])
        self._min_area_spin.setValue(p["min_mask_area_pct"])
        self._max_area_spin.setValue(p["max_mask_area_pct"])
        self._crop_spin.setValue(p["crop_n_layers"])
        self._simplif_spin.setValue(p.get("simplification", 1.0))
        self._max_masks_spin.setValue(p.get("max_masks_per_image", 0))

    def _on_model_changed(self):
        from libs.sam2_predictor import SAM2Predictor

        mt = _SAM2_MODEL_MAP.get(self._model_combo.currentText(), "")
        if mt in SAM2Predictor._HQ_TYPES:
            self._weights_combo.setCurrentIndex(1)
        else:
            self._on_weights_mode_changed()

    def _on_weights_mode_changed(self):
        local = self._weights_combo.currentIndex() == 1
        self._ckpt_label.setVisible(local)
        self._ckpt_edit.setVisible(local)
        self._ckpt_btn.setVisible(local)

    def _browse_ckpt(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select checkpoint",
            ".",
            "Checkpoint files (*.pt *.pth);;All files (*)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            self._ckpt_edit.setText(path)

    # ------------------------------------------------------------------
    # Data access
    # ------------------------------------------------------------------

    def get_item(self) -> Optional[dict]:
        """Return validated batch-item dict, or None if class name is empty."""
        class_name = self._class_edit.text().strip()
        if not class_name:
            return None
        local_mode = self._weights_combo.currentIndex() == 1
        checkpoint = self._ckpt_edit.text().strip() if local_mode else ""
        model_type = _SAM2_MODEL_MAP.get(
            self._model_combo.currentText(), self._model_combo.currentText()
        )
        return {
            "class_name": class_name,
            "model_type": model_type,
            "model_label": self._model_combo.currentText(),
            "checkpoint": checkpoint,
            "device": self._device_combo.currentText(),
            "points_per_side": self._pts_spin.value(),
            "pred_iou_thresh": self._iou_spin.value(),
            "stability_score_thresh": self._stab_spin.value(),
            "box_nms_thresh": self._nms_spin.value(),
            "min_mask_area_pct": self._min_area_spin.value(),
            "max_mask_area_pct": self._max_area_spin.value(),
            "crop_n_layers": self._crop_spin.value(),
            "simplification": self._simplif_spin.value() / 100.0,
            "max_masks_per_image": self._max_masks_spin.value(),
        }

    def set_item(self, item: dict):
        """Populate editor from a batch-item dict."""
        self._class_edit.setText(item.get("class_name", ""))
        self._model_combo.setCurrentText(item.get("model_label", "base plus"))
        ckpt = item.get("checkpoint", "")
        if ckpt:
            self._weights_combo.setCurrentIndex(1)
            self._ckpt_edit.setText(ckpt)
        else:
            self._weights_combo.setCurrentIndex(0)
        self._device_combo.setCurrentText(item.get("device", "auto"))
        self._pts_spin.setValue(item.get("points_per_side", 16))
        self._iou_spin.setValue(item.get("pred_iou_thresh", 0.86))
        self._stab_spin.setValue(item.get("stability_score_thresh", 0.92))
        self._nms_spin.setValue(item.get("box_nms_thresh", 0.70))
        self._min_area_spin.setValue(item.get("min_mask_area_pct", 0.5))
        self._max_area_spin.setValue(item.get("max_mask_area_pct", 90.0))
        self._crop_spin.setValue(item.get("crop_n_layers", 0))
        # simplification stored as fraction (0–1), displayed as %
        self._simplif_spin.setValue(item.get("simplification", 0.01) * 100.0)
        self._max_masks_spin.setValue(item.get("max_masks_per_image", 0))


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------


class PreliminarySegDialog(QDialog):
    """Dialog for batch preliminary SAM2 segmentation on a raster directory."""

    def __init__(self, parent=None, raster_dir: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Preliminary Segmentation – Batch (SAM2)")
        self.setMinimumSize(900, 680)
        self._worker: Optional[TaskWorker] = None
        self._batch: List[dict] = []
        self._build_ui(raster_dir)

    # ------------------------------------------------------------------

    def _build_ui(self, raster_dir: str):
        root = QVBoxLayout(self)
        root.setSpacing(8)

        # Directories
        dir_grp = QGroupBox("Directories")
        dir_form = QFormLayout(dir_grp)

        self._raster_edit = QLineEdit(raster_dir)
        self._raster_edit.setPlaceholderText("Directory containing raster files")
        rr = QHBoxLayout()
        rr.addWidget(self._raster_edit, 1)
        btn_r = QToolButton()
        btn_r.setText("…")
        btn_r.setFixedWidth(28)
        btn_r.setToolTip("Browse raster directory")
        btn_r.clicked.connect(
            lambda: self._browse_dir(self._raster_edit, "Select raster directory")
        )
        rr.addWidget(btn_r)
        dir_form.addRow("Raster directory:", rr)
        self._raster_edit.textChanged.connect(self._update_run_enabled)

        self._out_edit = QLineEdit()
        self._out_edit.setPlaceholderText("Output directory for .seg.txt and classes.txt")
        or_ = QHBoxLayout()
        or_.addWidget(self._out_edit, 1)
        btn_o = QToolButton()
        btn_o.setText("…")
        btn_o.setFixedWidth(28)
        btn_o.setToolTip("Browse output directory")
        btn_o.clicked.connect(lambda: self._browse_dir(self._out_edit, "Select output directory"))
        or_.addWidget(btn_o)
        dir_form.addRow("Output directory:", or_)
        self._out_edit.textChanged.connect(self._update_run_enabled)
        root.addWidget(dir_grp)

        # Splitter: batch table (left) + editor (right)
        splitter = QSplitter(Qt.Horizontal)

        # Left: batch table
        left_widget = QWidget()
        left_vbox = QVBoxLayout(left_widget)
        left_vbox.setContentsMargins(0, 0, 0, 0)
        left_vbox.setSpacing(4)

        batch_grp = QGroupBox("Batch (passes to run on each raster)")
        batch_vbox = QVBoxLayout(batch_grp)

        self._table = QTableWidget(0, len(_COL_HEADERS))
        self._table.setHorizontalHeaderLabels(_COL_HEADERS)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SingleSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.verticalHeader().setDefaultSectionSize(22)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        batch_vbox.addWidget(self._table)

        # Batch toolbar
        tbar = QHBoxLayout()
        self._btn_add = QPushButton("Add pass")
        self._btn_add.setToolTip("Add the pass configured in the editor to the batch")
        self._btn_add.clicked.connect(self._add_item)
        tbar.addWidget(self._btn_add)

        self._btn_update = QPushButton("Update selected")
        self._btn_update.setEnabled(False)
        self._btn_update.clicked.connect(self._update_item)
        tbar.addWidget(self._btn_update)

        self._btn_remove = QPushButton("Remove selected")
        self._btn_remove.setEnabled(False)
        self._btn_remove.clicked.connect(self._remove_item)
        tbar.addWidget(self._btn_remove)

        tbar.addStretch()

        self._btn_save_json = QPushButton("Save batch…")
        self._btn_save_json.clicked.connect(self._save_json)
        tbar.addWidget(self._btn_save_json)

        self._btn_load_json = QPushButton("Load batch…")
        self._btn_load_json.clicked.connect(self._load_json)
        tbar.addWidget(self._btn_load_json)

        batch_vbox.addLayout(tbar)
        left_vbox.addWidget(batch_grp)
        splitter.addWidget(left_widget)

        # Right: editor
        editor_grp = QGroupBox("Pass editor")
        editor_vbox = QVBoxLayout(editor_grp)
        self._editor = _ItemEditorPanel()
        editor_vbox.addWidget(self._editor)
        splitter.addWidget(editor_grp)

        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 1)
        root.addWidget(splitter, 1)

        # Progress bar + status label
        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setVisible(False)
        root.addWidget(self._progress)

        self._status_label = QLabel()
        self._status_label.setVisible(False)
        self._status_label.setStyleSheet("color: #555; font-size: 11px;")
        self._status_label.setWordWrap(False)
        root.addWidget(self._status_label)

        # Log
        self._log = QTextEdit()
        self._log.setReadOnly(True)
        self._log.setFixedHeight(110)
        self._log.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        root.addWidget(self._log)

        # Run / Close buttons
        # btn_box = QDialogButtonBox()
        # self._run_btn = btn_box.addButton("Run batch", QDialogButtonBox.ActionRole)
        # self._close_btn = btn_box.addButton("Close", QDialogButtonBox.RejectRole)
        # self._run_btn.clicked.connect(self._run)
        # self._close_btn.clicked.connect(self.reject)
        self._btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._run_btn = self._btn_box.button(QDialogButtonBox.Ok)
        self._run_btn.setText("Run batch")
        self._run_btn.setDefault(True)
        self._close_btn = self._btn_box.button(QDialogButtonBox.Close)
        self._btn_box.accepted.connect(self._run)
        self._btn_box.rejected.connect(self.reject)

        root.addWidget(self._btn_box)

        self._update_run_enabled()

    # ------------------------------------------------------------------
    # Batch table helpers
    # ------------------------------------------------------------------

    def _row_texts(self, item: dict) -> List[str]:
        simp_pct = item.get("simplification", 0.0) * 100.0
        max_m = item.get("max_masks_per_image", 0)
        return [
            item.get("class_name", ""),
            item.get("model_label", ""),
            item.get("device", "auto"),
            str(item.get("points_per_side", "")),
            f"{item.get('pred_iou_thresh', 0):.2f}",
            f"{item.get('stability_score_thresh', 0):.2f}",
            f"{item.get('box_nms_thresh', 0):.2f}",
            f"{item.get('min_mask_area_pct', 0):.2f}",
            f"{item.get('max_mask_area_pct', 0):.1f}",
            str(item.get("crop_n_layers", 0)),
            f"{simp_pct:.2f}",
            str(max_m) if max_m else "∞",
        ]

    def _fill_table_row(self, row: int, item: dict):
        for col, text in enumerate(self._row_texts(item)):
            cell = QTableWidgetItem(text)
            cell.setTextAlignment(Qt.AlignCenter)
            self._table.setItem(row, col, cell)

    def _selected_row(self) -> int:
        rows = self._table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def _on_selection_changed(self):
        row = self._selected_row()
        has = row >= 0
        self._btn_remove.setEnabled(has)
        self._btn_update.setEnabled(has)
        if has and row < len(self._batch):
            self._editor.set_item(self._batch[row])

    def _add_item(self):
        item = self._editor.get_item()
        if item is None:
            self._log.append("⚠️  Class name is required.")
            return
        self._batch.append(item)
        row = self._table.rowCount()
        self._table.insertRow(row)
        self._fill_table_row(row, item)
        self._log.append(f"Added pass: {item['class_name']} [{item['model_label']}]")
        self._update_run_enabled()

    def _update_item(self):
        row = self._selected_row()
        if row < 0:
            return
        item = self._editor.get_item()
        if item is None:
            self._log.append("⚠️  Class name is required.")
            return
        self._batch[row] = item
        self._fill_table_row(row, item)
        self._log.append(f"Updated row {row + 1}: {item['class_name']}")

    def _remove_item(self):
        row = self._selected_row()
        if row < 0:
            return
        name = self._batch[row].get("class_name", "")
        self._batch.pop(row)
        self._table.removeRow(row)
        self._log.append(f"Removed row {row + 1} ({name})")
        self._update_run_enabled()

    # ------------------------------------------------------------------
    # JSON I/O
    # ------------------------------------------------------------------

    def _save_json(self):
        if not self._batch:
            self._log.append("⚠️  Batch is empty.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save batch",
            "batch.json",
            "JSON files (*.json);;All files (*)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(self._batch, fh, indent=2)
            self._log.append(f"Batch saved: {path}")
        except Exception as exc:
            self._log.append(f"❌  Save failed: {exc}")

    def _load_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Load batch",
            ".",
            "JSON files (*.json);;All files (*)",
            options=QFileDialog.DontUseNativeDialog,
        )
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                items = json.load(fh)
            if not isinstance(items, list):
                raise ValueError("Expected a JSON array.")
        except Exception as exc:
            self._log.append(f"❌  Load failed: {exc}")
            return
        self._batch.clear()
        self._table.setRowCount(0)
        for item in items:
            self._batch.append(item)
            row = self._table.rowCount()
            self._table.insertRow(row)
            self._fill_table_row(row, item)
        self._log.append(f"Loaded {len(items)} pass(es) from: {path}")
        self._update_run_enabled()

    # ------------------------------------------------------------------
    # Directory browsing
    # ------------------------------------------------------------------

    def _browse_dir(self, line_edit: QLineEdit, caption: str):
        start = line_edit.text() or "."
        path = QFileDialog.getExistingDirectory(
            self,
            caption,
            start,
            options=QFileDialog.DontUseNativeDialog,
        )
        if path:
            line_edit.setText(path)

    # ------------------------------------------------------------------
    # Run
    # ------------------------------------------------------------------

    def _update_run_enabled(self):
        """Enable Run batch once a raster dir, output dir, and at least one pass are set."""
        raster_dir = self._raster_edit.text().strip()
        raster_ok = bool(raster_dir) and os.path.isdir(raster_dir)
        output_ok = bool(self._out_edit.text().strip())
        self._run_btn.setEnabled(raster_ok and output_ok and bool(self._batch))

    def _run(self):
        raster_dir = self._raster_edit.text().strip()
        output_dir = self._out_edit.text().strip()

        if not raster_dir or not os.path.isdir(raster_dir):
            self._log.append("❌  Raster directory does not exist.")
            return
        if not output_dir:
            self._log.append("❌  Please specify an output directory.")
            return
        if not self._batch:
            self._log.append("❌  Batch is empty — add at least one pass.")
            return
        from libs.sam2_predictor import TORCH_MISSING_MESSAGE, torch_available

        if not torch_available():
            self._log.append("❌  PyTorch is not installed — install the [sam] extra.")
            QMessageBox.warning(self, "SAM not available", TORCH_MISSING_MESSAGE)
            return

        self._run_btn.setEnabled(False)
        self._close_btn.setText("Cancel")
        self._close_btn.clicked.disconnect()
        self._close_btn.clicked.connect(self._cancel_run)
        self._progress.setVisible(True)
        self._progress.setValue(0)
        self._status_label.setVisible(True)
        self._status_label.setText("Initialising…")
        self._log.clear()
        classes = list(dict.fromkeys(i["class_name"] for i in self._batch))
        self._log.append(
            f"Starting batch segmentation…\n"
            f"  {len(self._batch)} pass(es), {len(classes)} class(es): "
            f"{', '.join(classes)}"
        )
        QApplication.setOverrideCursor(Qt.WaitCursor)

        from libs.preliminary_seg import preliminary_segment_batch

        self._worker = TaskWorker(
            preliminary_segment_batch,
            raster_dir=raster_dir,
            output_dir=output_dir,
            batch_items=list(self._batch),
            parent=self,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(lambda result: self._on_finished(*result))
        self._worker.failed.connect(lambda msg: self._on_finished(0, [msg]))
        self._worker.start()

    def _on_progress(self, done: int, total: int, label: str):
        if total > 0:
            self._progress.setValue(int(done / total * 100))
        self._status_label.setText(label)
        # Log only lines that contain a mask count or an error signal — keeps log readable
        if "masks" in label or "Skipped" in label or "Writing" in label:
            self._log.append(f"  {label}")
            # Auto-scroll to bottom
            sb = self._log.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _cancel_run(self):
        """User clicked Cancel during segmentation."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._status_label.setText("Cancelling…")
            self._log.append("\n⚠️  Cancelling segmentation…")
            self._close_btn.setEnabled(False)

    def _on_finished(self, ok: int, errors: list):
        QApplication.restoreOverrideCursor()
        self._progress.setValue(100)
        self._status_label.setText("Done.")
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
            self._log.append(f"\n✅  Done — {ok} raster(s) processed successfully.")


# ---------------------------------------------------------------------------
# Spin-box factories
# ---------------------------------------------------------------------------


def _make_frac_spin(default: float, tooltip: str = "") -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(0.50, 1.00)
    spin.setDecimals(2)
    spin.setSingleStep(0.01)
    spin.setValue(default)
    spin.setFixedWidth(90)
    if tooltip:
        spin.setToolTip(tooltip)
    return spin


def _make_pct_spin(
    default: float, min_val: float, max_val: float, tooltip: str = ""
) -> QDoubleSpinBox:
    spin = QDoubleSpinBox()
    spin.setRange(min_val, max_val)
    spin.setDecimals(2)
    spin.setSingleStep(0.5)
    spin.setValue(default)
    spin.setSuffix(" %")
    spin.setFixedWidth(100)
    if tooltip:
        spin.setToolTip(tooltip)
    return spin
