#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Export dialog for labelEarth.

Three export modes:
  • PNG / JPG  — one file per tile per channel, resampled to chosen resolution
  • NPY        — same but as numpy float32 arrays
  • GeoTIFF    — multi-band GeoTIFF (all channels = bands), requires main-channel CRS
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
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
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from libs.image_exporter import export_channels, ExportError
from libs.geo_reader import get_geo_info
from libs.image_files import find_sample_image
from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------


class ExportDialog(QDialog):
    """Configure and run an image-channel export."""

    def __init__(self, project, current_file_path=None, parent=None):
        super().__init__(parent)
        self._project = project
        self._current_file = current_file_path
        self._worker = None
        self._setup_ui()
        self._refresh_resolution()
        self._refresh_crs()

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _setup_ui(self):
        self.setWindowTitle("Export channels")
        self.setMinimumWidth(640)
        main = QVBoxLayout(self)
        main.setSpacing(10)

        channels = self._project.channels if self._project else []

        # ── Mode ─────────────────────────────────────────────────────
        mode_group = QGroupBox("Export format")
        mode_lay = QHBoxLayout(mode_group)
        self._mode_bg = QButtonGroup(self)
        for idx, (label, val) in enumerate(
            [
                ("PNG images", "png"),
                ("JPG images", "jpg"),
                ("NumPy arrays (.npy)", "npy"),
                ("Multi-band GeoTIFF", "geotiff"),
            ]
        ):
            rb = QRadioButton(label)
            rb.setProperty("mode_val", val)
            if idx == 0:
                rb.setChecked(True)
            self._mode_bg.addButton(rb, idx)
            mode_lay.addWidget(rb)
        mode_lay.addStretch()
        main.addWidget(mode_group)

        from PySide6.QtWidgets import QCheckBox

        self._worldfile_cb = QCheckBox("Create world file (.pgw / .jgw)")
        self._worldfile_cb.setChecked(True)
        self._worldfile_cb.setToolTip(
            "Write a georeferencing sidecar file next to each exported PNG/JPG.\n"
            "Only available for PNG and JPG (NumPy and GeoTIFF carry georeferencing differently)."
        )
        main.addWidget(self._worldfile_cb)

        self._exclude_rejected_cb = QCheckBox("Skip images marked as \u201crejected\u201d")
        self._exclude_rejected_cb.setChecked(True)
        self._exclude_rejected_cb.setToolTip(
            "When checked, images/scenes marked as \u201crejected\u201d are excluded from the export.\n"
            "Uncheck to export all images/scenes, including rejected ones."
        )
        main.addWidget(self._exclude_rejected_cb)

        self._mode_bg.buttonClicked.connect(self._on_mode_changed)

        # ── Channel selection ──────────────────────────────────────────
        ch_group = QGroupBox("Channels to export")
        ch_lay = QHBoxLayout(ch_group)
        self._ch_select_cb = {}  # channel_name → QCheckBox
        for ch in channels:
            cb = QCheckBox(ch.name)
            cb.setChecked(True)
            cb.setToolTip(
                f"Include channel '{ch.name}' in the export.\n"
                "Unchecking it excludes its images (PNG/JPG/NumPy) or its band (GeoTIFF)."
            )
            cb.toggled.connect(self._on_channel_selection_changed)
            self._ch_select_cb[ch.name] = cb
            ch_lay.addWidget(cb)
        ch_lay.addStretch()
        main.addWidget(ch_group)

        # ── Output directories ───────────────────────────────────────
        # Stacked widget: page 0 = per-channel dirs, page 1 = single dir
        self._stack = QStackedWidget()

        # Page 0: per-channel output dirs
        page0 = QWidget()
        p0_lay = QVBoxLayout(page0)
        p0_lay.setContentsMargins(0, 0, 0, 0)
        self._ch_dir_rows = {}  # channel_name → QLineEdit
        self._ch_dir_containers = {}  # channel_name → row QWidget (enabled/disabled with checkbox)

        form0 = QFormLayout()
        form0.setLabelAlignment(Qt.AlignRight)
        for ch in channels:
            row_widget, line_edit = self._make_dir_row(f"Output for  {ch.name}:", ch.path)
            self._ch_dir_rows[ch.name] = line_edit
            self._ch_dir_containers[ch.name] = row_widget
            line_edit.textChanged.connect(self._update_export_enabled)
            form0.addRow(row_widget)
        p0_lay.addLayout(form0)
        self._stack.addWidget(page0)

        # Page 1: single GeoTIFF output dir
        page1 = QWidget()
        p1_lay = QVBoxLayout(page1)
        p1_lay.setContentsMargins(0, 0, 0, 0)
        form1 = QFormLayout()
        form1.setLabelAlignment(Qt.AlignRight)
        geotiff_row, self._geotiff_dir_edit = self._make_dir_row("Output directory:", "")
        self._geotiff_dir_edit.textChanged.connect(self._update_export_enabled)
        form1.addRow(geotiff_row)
        self._geotiff_crs_label = QLabel()
        self._geotiff_crs_label.setStyleSheet("color: #555; font-style: italic;")
        form1.addRow("  ", self._geotiff_crs_label)
        p1_lay.addLayout(form1)
        self._stack.addWidget(page1)

        main.addWidget(QLabel("<b>Output directories</b>"))
        main.addWidget(self._stack)

        # ── Resolution & CRS ──────────────────────────────────────────────────
        res_group = QGroupBox("Spatial settings")
        res_lay = QFormLayout(res_group)
        res_lay.setLabelAlignment(Qt.AlignRight)

        # Reference channel combo
        self._ref_combo = QComboBox()
        for ch in channels:
            self._ref_combo.addItem(ch.name, ch.name)
        self._ref_combo.currentIndexChanged.connect(self._refresh_resolution)
        res_lay.addRow("Reference channel:", self._ref_combo)

        # Resolution spin
        self._res_spin = QDoubleSpinBox()
        self._res_spin.setRange(0.001, 1000.0)
        self._res_spin.setDecimals(4)
        self._res_spin.setSingleStep(0.05)
        self._res_spin.setSuffix("  units/px")
        self._res_info = QLabel()
        self._res_info.setStyleSheet("color: #555; font-style: italic;")
        res_row = QHBoxLayout()
        res_row.addWidget(self._res_spin)
        res_row.addWidget(self._res_info)
        res_lay.addRow("Target resolution:", res_row)

        # CRS row
        from PySide6.QtWidgets import QLineEdit

        self._crs_edit = QLineEdit()
        self._crs_edit.setPlaceholderText("e.g. EPSG:2180")
        self._crs_edit.setMaximumWidth(160)
        self._crs_status = QLabel()
        self._crs_status.setStyleSheet("color: #555; font-style: italic;")
        crs_row = QHBoxLayout()
        crs_row.addWidget(self._crs_edit)
        crs_row.addWidget(self._crs_status)
        crs_row.addStretch()
        res_lay.addRow("CRS  (GeoTIFF):", crs_row)

        main.addWidget(res_group)

        # ── Progress ──────────────────────────────────────────────────
        self._progress_bar = QProgressBar()
        self._progress_bar.setRange(0, 100)
        self._progress_bar.hide()
        self._progress_label = QLabel()
        self._progress_label.hide()
        main.addWidget(self._progress_bar)
        main.addWidget(self._progress_label)

        # ── Buttons ───────────────────────────────────────────────────
        _btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Close)
        self._btn_export = _btn_box.button(QDialogButtonBox.Ok)
        self._btn_export.setText("Export")
        self._btn_cancel = _btn_box.button(QDialogButtonBox.Close)
        _btn_box.accepted.connect(self._on_export)
        _btn_box.rejected.connect(self.reject)
        main.addWidget(_btn_box)

        # Populate GeoTIFF CRS hint
        self._update_geotiff_hint()
        self._update_export_enabled()

    # ── Helper: directory row widget ───────────────────────────────────

    def _make_dir_row(self, label_text: str, default_path: str):
        """Return (QWidget row, QLineEdit) for a directory picker."""
        from PySide6.QtWidgets import QLineEdit

        container = QWidget()
        lay = QHBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel(label_text)
        lbl.setMinimumWidth(170)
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
            line_edit.text(),
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if path:
            line_edit.setText(path)

    # ── Slots ──────────────────────────────────────────────────────────

    def _on_mode_changed(self, button):
        val = button.property("mode_val")
        self._stack.setCurrentIndex(1 if val == "geotiff" else 0)
        is_raster = val in ("png", "jpg")
        was_enabled = self._worldfile_cb.isEnabled()
        self._worldfile_cb.setEnabled(is_raster)
        if not is_raster:
            self._worldfile_cb.setChecked(False)
        elif not was_enabled:
            self._worldfile_cb.setChecked(True)
        self._update_geotiff_hint()
        self._update_export_enabled()

    def _current_mode(self) -> str:
        checked = self._mode_bg.checkedButton()
        return checked.property("mode_val") if checked else "png"

    def _on_channel_selection_changed(self, _checked=None):
        """Grey out the directory row of channels that are unchecked."""
        for name, cb in self._ch_select_cb.items():
            container = self._ch_dir_containers.get(name)
            if container is not None:
                container.setEnabled(cb.isChecked())
        self._update_export_enabled()

    def _refresh_resolution(self):
        """Read native resolution from a sample file of the selected reference channel."""
        if not self._project:
            return
        ch_name = self._ref_combo.currentData()
        ch = next((c for c in self._project.channels if c.name == ch_name), None)
        if ch is None:
            return

        ref_name = os.path.basename(self._current_file) if self._current_file else None
        sample = find_sample_image(ch.path, ref_name)
        if sample:
            info = get_geo_info(sample)
            if info["has_geo"] and info["pixel_width"]:
                self._res_spin.setValue(info["pixel_width"])
                units = info.get("units") or "units"
                self._res_info.setText(f"native: {info['pixel_width']:.4g} {units}/px")
                return
        self._res_info.setText("(native resolution unknown)")

    def _refresh_crs(self):
        """Read CRS from main channel; pre-fill the CRS edit and update status label."""
        if not self._project or not self._project.channels:
            return
        main_ch = self._project.channels[0]
        ref_name = os.path.basename(self._current_file) if self._current_file else None
        sample = find_sample_image(main_ch.path, ref_name)
        if sample:
            info = get_geo_info(sample)
            crs = info.get("crs") if info.get("has_geo") else None
            if crs:
                self._crs_edit.setText(crs)
                self._crs_status.setText("detected from main channel")
                self._crs_status.setStyleSheet("color: #080; font-style: italic;")
                return
        self._crs_edit.clear()
        self._crs_status.setText("not detected — enter manually (required for GeoTIFF)")
        self._crs_status.setStyleSheet("color: #b60; font-style: italic;")

    def _update_geotiff_hint(self):
        """Show CRS status for the main channel."""
        if not self._project or not self._project.channels:
            return
        main_ch = self._project.channels[0]
        ref_name = os.path.basename(self._current_file) if self._current_file else None
        sample = find_sample_image(main_ch.path, ref_name)
        if sample:
            info = get_geo_info(sample)
            crs = info.get("crs") if info.get("has_geo") else None
            if crs:
                # Full geo info with a parseable CRS
                self._geotiff_crs_label.setText(f"✓ CRS detected: {crs}")
                self._geotiff_crs_label.setStyleSheet("color: #080; font-style: italic;")
            elif info.get("has_geo"):
                # Geo transform present (e.g. world file) but no CRS
                self._geotiff_crs_label.setText(
                    "⚠ Geo transform found but no CRS — enter CRS manually below"
                )
                self._geotiff_crs_label.setStyleSheet("color: #b60; font-style: italic;")
            else:
                self._geotiff_crs_label.setText(
                    "⚠ No georeferencing found — enter CRS manually below"
                )
                self._geotiff_crs_label.setStyleSheet("color: #c00; font-style: italic;")
        else:
            self._geotiff_crs_label.setText("(no sample file found for main channel)")

    def _update_export_enabled(self):
        """Enable Export only once at least one selected channel has a required output path."""
        selected = [name for name, cb in self._ch_select_cb.items() if cb.isChecked()]
        if not selected:
            self._btn_export.setEnabled(False)
            return
        if self._current_mode() == "geotiff":
            enabled = bool(self._geotiff_dir_edit.text().strip())
        else:
            enabled = any(
                self._ch_dir_rows[name].text().strip()
                for name in selected
                if name in self._ch_dir_rows
            )
        self._btn_export.setEnabled(enabled)


    # ── Export ─────────────────────────────────────────────────────────

    def _on_export(self):
        mode = self._current_mode()

        selected_channels = [name for name, cb in self._ch_select_cb.items() if cb.isChecked()]
        if not selected_channels:
            QMessageBox.warning(
                self, "No channels selected", "Please select at least one channel to export."
            )
            return

        # Validate
        output_dirs = {}
        output_dir_geotiff = ""
        if mode == "geotiff":
            output_dir_geotiff = self._geotiff_dir_edit.text().strip()
            if not output_dir_geotiff:
                QMessageBox.warning(
                    self,
                    "Missing directory",
                    "Please specify an output directory for GeoTIFF files.",
                )
                return
        else:
            for ch in self._project.channels:
                if ch.name not in selected_channels:
                    continue
                d = self._ch_dir_rows[ch.name].text().strip()
                if d:
                    output_dirs[ch.name] = d
            if not output_dirs:
                QMessageBox.warning(
                    self,
                    "Missing directories",
                    "Please specify at least one output directory for a selected channel.",
                )
                return

        target_channel = self._ref_combo.currentData() or self._project.channels[0].name
        target_resolution = self._res_spin.value()
        target_crs = self._crs_edit.text().strip()

        # Warn if GeoTIFF selected but no CRS provided
        if mode == "geotiff" and not target_crs:
            QMessageBox.warning(
                self,
                "CRS required",
                "A CRS is required for GeoTIFF export.\n"
                "Please enter a CRS (e.g. EPSG:2180) in the Spatial settings section.",
            )
            return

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
            fmt=mode,
            output_dirs=output_dirs,
            output_dir_geotiff=output_dir_geotiff,
            target_channel=target_channel,
            target_resolution=target_resolution,
            target_crs=target_crs,
            create_world_file=self._worldfile_cb.isChecked(),
            include_rejected=not self._exclude_rejected_cb.isChecked(),
            selected_channels=selected_channels,
        )
        self._worker = TaskWorker(
            export_channels, expected_errors=(ExportError,), parent=self, **kwargs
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
        QMessageBox.information(self, "Export", "Export finished successfully.")

    def _on_error(self, msg: str):
        self._update_export_enabled()
        self._btn_cancel.setText("Close")
        self._btn_cancel.setEnabled(True)
        self._btn_cancel.clicked.disconnect()
        self._btn_cancel.clicked.connect(self.reject)
        self._progress_bar.hide()
        self._progress_label.hide()
        QMessageBox.critical(self, "Export error", msg)
