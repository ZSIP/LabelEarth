#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog: Export project images as tiles + class-index masks.

Only available for segmentation projects.
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from libs.geo_reader import get_geo_info
from libs.image_files import find_sample_image
from libs.tile_exporter import export_tiles, TileExportError
from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Dialog
# ---------------------------------------------------------------------------


class TileExportDialog(QDialog):
    """Configure and run a tile export."""

    def __init__(self, project, current_file_path=None, parent=None):
        super().__init__(parent)
        self._project = project
        self._current_file = current_file_path
        self._worker = None
        self._ch_dir_rows = {}  # channel_name → QLineEdit
        self._setup_ui()
        self._refresh_resolution()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _setup_ui(self):
        self.setWindowTitle("Export tiles")
        self.setMinimumWidth(660)
        main = QVBoxLayout(self)
        main.setSpacing(10)

        channels = self._project.channels if self._project else []

        # ── Tile settings ─────────────────────────────────────────────
        tile_group = QGroupBox("Tile settings")
        tile_lay = QFormLayout(tile_group)
        tile_lay.setLabelAlignment(Qt.AlignRight)

        # Tile size
        self._tile_spin = QSpinBox()
        self._tile_spin.setRange(32, 8192)
        self._tile_spin.setValue(512)
        self._tile_spin.setSingleStep(64)
        self._tile_spin.setSuffix("  px")
        tile_lay.addRow("Tile size (square):", self._tile_spin)

        # Minimum overlap of adjacent tiles; the excess over a whole number of
        # tiles is spread evenly, so actual overlaps are >= this value.
        self._overlap_spin = QSpinBox()
        self._overlap_spin.setRange(0, self._tile_spin.value() - 1)
        self._overlap_spin.setValue(0)
        self._overlap_spin.setSingleStep(8)
        self._overlap_spin.setSuffix("  px")
        self._overlap_spin.setToolTip(
            "Smallest overlap between adjacent tiles. The tiles always cover the\n"
            "whole image: the first starts at the image edge, the last ends at the\n"
            "opposite edge, and the remaining excess is spread evenly between all\n"
            "tiles, so the actual overlap can be larger than this value.\n"
            "Example: 300 px image, 120 px tiles, minimum 0 → 3 tiles, 30 px overlaps."
        )
        self._tile_spin.valueChanged.connect(
            lambda v: self._overlap_spin.setMaximum(max(0, v - 1))
        )
        tile_lay.addRow("Minimum overlap:", self._overlap_spin)

        # Output format for channels
        self._fmt_bg = QButtonGroup(self)
        fmt_row = QHBoxLayout()
        for idx, (lbl, val) in enumerate([("PNG", "png"), ("NumPy (.npy)", "npy")]):
            rb = QRadioButton(lbl)
            rb.setProperty("fmt_val", val)
            if idx == 0:
                rb.setChecked(True)
            self._fmt_bg.addButton(rb, idx)
            fmt_row.addWidget(rb)
        fmt_row.addStretch()
        tile_lay.addRow("Channel format:", fmt_row)

        from PySide6.QtWidgets import QCheckBox

        self._worldfile_cb = QCheckBox("Create world file (.pgw)")
        self._worldfile_cb.setChecked(True)
        self._worldfile_cb.setToolTip(
            "Write a georeferencing sidecar file next to each PNG channel\n"
            "and mask tile. Only available when the format is PNG."
        )
        tile_lay.addRow("", self._worldfile_cb)
        self._fmt_bg.buttonClicked.connect(self._on_fmt_changed)

        self._exclude_rejected_cb = QCheckBox("Skip images marked as \u201crejected\u201d")
        self._exclude_rejected_cb.setChecked(True)
        self._exclude_rejected_cb.setToolTip(
            "When checked, images/scenes marked as \u201crejected\u201d are excluded from\n"
            "the tile export. Uncheck to export tiles for all images/scenes."
        )
        tile_lay.addRow("", self._exclude_rejected_cb)

        main.addWidget(tile_group)

        # ── Channel selection ────────────────────────────────────────────
        ch_group = QGroupBox("Channels to export")
        ch_lay = QHBoxLayout(ch_group)
        self._ch_select_cb = {}  # channel_name → QCheckBox
        for ch in channels:
            cb = QCheckBox(ch.name)
            cb.setChecked(True)
            cb.setToolTip(
                f"Include channel '{ch.name}' in the tile export.\n"
                "Unchecking it excludes its tiles from the output."
            )
            cb.toggled.connect(self._on_channel_selection_changed)
            self._ch_select_cb[ch.name] = cb
            ch_lay.addWidget(cb)
        ch_lay.addStretch()
        main.addWidget(ch_group)

        # ── Resolution ────────────────────────────────────────────────
        res_group = QGroupBox("Target resolution (applied to all channels + mask)")
        res_lay = QFormLayout(res_group)
        res_lay.setLabelAlignment(Qt.AlignRight)

        self._ref_combo = _make_combo(channels)
        self._ref_combo.currentIndexChanged.connect(self._refresh_resolution)
        res_lay.addRow("Reference channel:", self._ref_combo)

        self._res_spin = QDoubleSpinBox()
        self._res_spin.setRange(0.001, 10000.0)
        self._res_spin.setDecimals(4)
        self._res_spin.setSingleStep(0.05)
        self._res_spin.setSuffix("  units/px")
        self._res_info = QLabel()
        self._res_info.setStyleSheet("color: #555; font-style: italic;")
        res_row = QHBoxLayout()
        res_row.addWidget(self._res_spin)
        res_row.addWidget(self._res_info)
        res_lay.addRow("Target resolution:", res_row)

        main.addWidget(res_group)

        # ── Output directories ─────────────────────────────────────────
        main.addWidget(QLabel("<b>Output directories — channels</b>"))

        # Scrollable area for per-channel rows
        scroll_w = QWidget()
        scroll_lay = QFormLayout(scroll_w)
        scroll_lay.setLabelAlignment(Qt.AlignRight)
        self._ch_dir_containers = {}  # channel_name → row QWidget (enabled/disabled with checkbox)
        for ch in channels:
            row_w, line_edit = self._make_dir_row(f"{ch.name}:", "")
            self._ch_dir_rows[ch.name] = line_edit
            self._ch_dir_containers[ch.name] = row_w
            line_edit.textChanged.connect(self._update_export_enabled)
            scroll_lay.addRow(row_w)

        if len(channels) > 4:
            scroll = QScrollArea()
            scroll.setWidget(scroll_w)
            scroll.setWidgetResizable(True)
            scroll.setMaximumHeight(160)
            main.addWidget(scroll)
        else:
            main.addWidget(scroll_w)

        # Mask output
        self._mask_label = QLabel()
        main.addWidget(self._mask_label)
        mask_row, self._mask_dir_edit = self._make_dir_row("Mask output:", "")
        self._mask_dir_edit.textChanged.connect(self._update_export_enabled)
        main.addWidget(mask_row)
        self._update_mask_label()

        main.addSpacing(12)

        # Threads (match the conversion dialogs: label/spin on the left, action buttons on the right)
        thread_row = QHBoxLayout()
        thread_row.addWidget(QLabel("Threads:"))
        self._workers_spin = QSpinBox()
        self._workers_spin.setRange(1, 64)
        self._workers_spin.setValue(min(os.cpu_count() or 1, 8))
        self._workers_spin.setToolTip("Number of parallel threads for tile processing")
        thread_row.addWidget(self._workers_spin)
        thread_row.addStretch()

        self._btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._btn_export = self._btn_box.button(QDialogButtonBox.Ok)
        self._btn_export.setText("Export")
        self._btn_cancel = self._btn_box.button(QDialogButtonBox.Close)
        self._btn_box.accepted.connect(self._on_export)
        self._btn_box.rejected.connect(self.reject)
        thread_row.addWidget(self._btn_box)

        main.addLayout(thread_row)

        # ── Progress ───────────────────────────────────────────────────
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.hide()
        self._progress_label = QLabel()
        self._progress_label.hide()
        main.addWidget(self._progress_bar)
        main.addWidget(self._progress_label)

        self._update_export_enabled()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _make_dir_row(self, label_text: str, default_path: str):
        from PySide6.QtWidgets import QLineEdit

        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label_text)
        lbl.setMinimumWidth(130)
        lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        line = QLineEdit(default_path)
        btn = QToolButton()
        btn.setText("…")
        btn.clicked.connect(lambda _, l=line: self._browse_dir(l))
        lay.addWidget(lbl)
        lay.addWidget(line, 1)
        lay.addWidget(btn)
        return container, line

    def _browse_dir(self, line_edit):
        path = QFileDialog.getExistingDirectory(
            self,
            "Select output directory",
            line_edit.text() or ".",
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if path:
            line_edit.setText(path)

    def _current_fmt(self) -> str:
        checked = self._fmt_bg.checkedButton()
        return checked.property("fmt_val") if checked else "png"

    def _on_channel_selection_changed(self, _checked=None):
        """Grey out the directory row of channels that are unchecked."""
        for name, cb in self._ch_select_cb.items():
            container = self._ch_dir_containers.get(name)
            if container is not None:
                container.setEnabled(cb.isChecked())
        self._update_export_enabled()

    def _update_export_enabled(self):
        """Enable Export once at least one selected channel dir or the mask dir is filled in."""
        selected = [name for name, cb in self._ch_select_cb.items() if cb.isChecked()]
        has_channel_dir = any(
            self._ch_dir_rows[name].text().strip()
            for name in selected
            if name in self._ch_dir_rows
        )
        has_mask_dir = bool(self._mask_dir_edit.text().strip())
        self._btn_export.setEnabled(has_channel_dir or has_mask_dir)

    def _on_fmt_changed(self, button):
        val = button.property("fmt_val")
        is_raster = val == "png"
        was_enabled = self._worldfile_cb.isEnabled()
        self._worldfile_cb.setEnabled(is_raster)
        if not is_raster:
            self._worldfile_cb.setChecked(False)
        elif not was_enabled:
            self._worldfile_cb.setChecked(True)
        self._update_mask_label()

    def _update_mask_label(self):
        fmt = self._current_fmt()
        self._mask_label.setText(f"<b>Output directory — mask (class-index, {fmt.upper()})</b>")

    def _refresh_resolution(self):
        if not self._project:
            return
        ch_name = self._ref_combo.currentData() if self._ref_combo else None
        ch = next(
            (c for c in self._project.channels if c.name == ch_name),
            self._project.channels[0] if self._project.channels else None,
        )
        if ch is None:
            return
        ref_name = os.path.basename(self._current_file) if self._current_file else None
        sample = find_sample_image(ch.path, ref_name)
        if sample:
            info = get_geo_info(sample)
            if info.get("has_geo") and info.get("pixel_width"):
                self._res_spin.setValue(info["pixel_width"])
                units = info.get("units") or "units"
                self._res_info.setText(f"native: {info['pixel_width']:.4g} {units}/px")
                return
        self._res_info.setText("(native resolution unknown)")

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _on_export(self):
        if not self._project:
            return

        selected_channels = [name for name, cb in self._ch_select_cb.items() if cb.isChecked()]

        output_dirs = {}
        for ch in self._project.channels:
            if ch.name not in selected_channels:
                continue
            d = self._ch_dir_rows.get(ch.name)
            if d:
                text = d.text().strip()
                if text:
                    output_dirs[ch.name] = text

        mask_dir = self._mask_dir_edit.text().strip()

        if not output_dirs and not mask_dir:
            QMessageBox.warning(
                self,
                "Missing directories",
                "Please specify at least one channel output directory or a mask directory.",
            )
            return

        tile_size = self._tile_spin.value()
        fmt = self._current_fmt()
        target_resolution = self._res_spin.value()

        # Lock UI
        self._btn_export.setEnabled(False)
        self._btn_cancel.setText("Cancel")
        self._btn_cancel.setEnabled(True)
        self._btn_cancel.clicked.disconnect()
        self._btn_cancel.clicked.connect(self._cancel_export)
        self._progress_bar.setValue(0)
        self._progress_bar.show()
        self._progress_label.setText("Starting…")
        self._progress_label.show()

        kwargs = dict(
            project=self._project,
            tile_size=tile_size,
            fmt=fmt,
            output_dirs=output_dirs,
            mask_dir=mask_dir,
            target_resolution=target_resolution,
            n_workers=self._workers_spin.value(),
            min_overlap=self._overlap_spin.value(),
            create_world_file=self._worldfile_cb.isChecked(),
            include_rejected=not self._exclude_rejected_cb.isChecked(),
            selected_channels=selected_channels,
        )
        self._worker = TaskWorker(
            export_tiles, expected_errors=(TileExportError,), parent=self, **kwargs
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(self._on_finished)
        self._worker.failed.connect(self._on_error)
        self._worker.start()

    def _on_progress(self, done: int, total: int, name: str):
        if total > 0:
            self._progress_bar.setRange(0, total)
            self._progress_bar.setValue(done)
        self._progress_label.setText(f"[{done}/{total}]  {name}")

    def _cancel_export(self):
        """User clicked Cancel during export."""
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._progress_label.setText("Cancelling…")
            self._btn_cancel.setEnabled(False)

    def _on_finished(self, _result=None):
        self._update_export_enabled()
        self._btn_cancel.setText("Close")
        self._btn_cancel.setEnabled(True)
        self._btn_cancel.clicked.disconnect()
        self._btn_cancel.clicked.connect(self.reject)
        self._progress_label.setText("Export complete.")
        QMessageBox.information(self, "Export tiles", "Tile export finished successfully.")

    def _on_error(self, msg: str):
        self._update_export_enabled()
        self._btn_cancel.setText("Close")
        self._btn_cancel.setEnabled(True)
        self._btn_cancel.clicked.disconnect()
        self._btn_cancel.clicked.connect(self.reject)
        self._progress_bar.hide()
        self._progress_label.hide()
        QMessageBox.critical(self, "Export error", msg)


# ---------------------------------------------------------------------------
# Module-level helpers
# ---------------------------------------------------------------------------


def _make_combo(channels):
    from PySide6.QtWidgets import QComboBox

    combo = QComboBox()
    for ch in channels:
        combo.addItem(ch.name, ch.name)
    return combo
