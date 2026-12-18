#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Export annotations dialog for labelEarth.

Lets the user choose:
  • output directory (annotation files are written directly there)
  • target pixel resolution W × H  (suggested from main channel)
  • mask type: OBB (.txt) | Polygon (.seg.txt) | Raster mask (class-index PNG,
    uint8 for up to 255 classes, uint16 above)
"""

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QDoubleSpinBox,
    QToolButton,
    QVBoxLayout,
    QLineEdit,
)

from libs.annotation_exporter import export_annotations
from libs.image_files import find_sample_image
from modules.task_worker import TaskWorker


# ---------------------------------------------------------------------------
# Main dialog
# ---------------------------------------------------------------------------


class ExportAnnotationsDialog(QDialog):
    """Configure and run the annotation export."""

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self._project = project
        self._worker = None
        self._setup_ui()
        self._auto_detect_resolution()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _setup_ui(self):
        self.setWindowTitle("Export annotation results")
        self.setMinimumWidth(560)
        main = QVBoxLayout(self)
        main.setSpacing(10)

        channels = self._project.channels if self._project else []

        # ── Output directory ─────────────────────────────────────────
        dir_group = QGroupBox("Output directory")
        dir_lay = QVBoxLayout(dir_group)

        row = QHBoxLayout()
        self._out_dir_edit = QLineEdit()
        self._out_dir_edit.setPlaceholderText("Choose a directory…")
        btn_browse = QToolButton()
        btn_browse.setText("…")
        btn_browse.clicked.connect(self._browse_output_dir)
        row.addWidget(self._out_dir_edit, 1)
        row.addWidget(btn_browse)
        dir_lay.addLayout(row)
        self._out_dir_edit.textChanged.connect(self._update_export_enabled)

        note = QLabel(
            "Annotation files (and classes.txt) are written directly into this directory."
        )
        note.setStyleSheet("color: #666; font-size: 11px;")
        note.setWordWrap(True)
        dir_lay.addWidget(note)

        from PySide6.QtWidgets import QCheckBox

        self._exclude_rejected_cb = QCheckBox("Skip images marked as \u201crejected\u201d")
        self._exclude_rejected_cb.setChecked(True)
        self._exclude_rejected_cb.setToolTip(
            "When checked, annotations belonging to images/scenes marked as\n"
            "\u201crejected\u201d are excluded from the export. Uncheck to export all."
        )
        dir_lay.addWidget(self._exclude_rejected_cb)
        main.addWidget(dir_group)

        # ── Spatial resolution (raster mask only) ──────────────────────
        self._res_group = QGroupBox("Spatial resolution — raster mask only")
        res_lay = QFormLayout(self._res_group)
        res_lay.setLabelAlignment(Qt.AlignRight)

        # Reference channel selector (used for auto-detect from GeoTIFF)
        self._ref_combo = QComboBox()
        for ch in channels:
            self._ref_combo.addItem(ch.name, ch.name)
        self._ref_combo.currentIndexChanged.connect(self._auto_detect_resolution)
        res_lay.addRow("Reference channel:", self._ref_combo)

        # Target resolution in ground units/px
        res_row = QHBoxLayout()
        self._res_spin = QDoubleSpinBox()
        self._res_spin.setRange(0.0001, 100000.0)
        self._res_spin.setDecimals(4)
        self._res_spin.setValue(1.0)
        self._res_spin.setSuffix("  units/px")
        self._res_spin.setMaximumWidth(180)
        btn_detect = QPushButton("Detect from GeoTIFF")
        btn_detect.setMaximumWidth(160)
        btn_detect.clicked.connect(self._auto_detect_resolution)
        res_row.addWidget(self._res_spin)
        res_row.addSpacing(10)
        res_row.addWidget(btn_detect)
        res_row.addStretch()
        res_lay.addRow("Resolution:", res_row)

        self._res_note = QLabel("")
        self._res_note.setStyleSheet("color: #555; font-style: italic;")
        res_lay.addRow("", self._res_note)

        note_raster = QLabel(
            "OBB and polygon exports use normalised coordinates [0\u20131] \u2014 "
            "they are scale-invariant and independent of spatial resolution."
        )
        note_raster.setWordWrap(True)
        note_raster.setStyleSheet("color: #888; font-size: 11px;")
        res_lay.addRow("", note_raster)

        from PySide6.QtWidgets import QCheckBox

        self._worldfile_cb = QCheckBox("Create world file (.pgw)")
        self._worldfile_cb.setChecked(True)
        self._worldfile_cb.setToolTip(
            "Write a georeferencing sidecar file next to each raster mask PNG\n"
            "(only when the source imagery is georeferenced)."
        )
        res_lay.addRow("", self._worldfile_cb)

        main.addWidget(self._res_group)

        # ── Mask type ─────────────────────────────────────────────────
        fmt_group = QGroupBox("Output format / mask type")
        fmt_lay = QVBoxLayout(fmt_group)
        self._fmt_bg = QButtonGroup(self)

        label_type = self._project.label_type if self._project else "obb"

        options = [
            (
                "OBB — YOLO oriented bounding box  (.txt)",
                "obb",
                "Exports annotations as rotated bounding boxes (4 corners), "
                "YOLO OBB format.  Polygons are converted to their minimum "
                "enclosing rotated rectangle if needed.",
            ),
            (
                "Polygon — YOLO segmentation  (.seg.txt)",
                "polygon",
                "Exports annotations as arbitrary polygons, YOLO segmentation "
                "format.  OBB corners are written as 4-point polygons.",
            ),
            (
                "Raster mask — class-index PNG",
                "raster",
                "Renders a pixel mask at the chosen resolution.  "
                "Background = 0,  pixel value = class index + 1 "
                "(uint8 PNG for up to 255 classes, uint16 above).",
            ),
        ]

        # Pre-select the closest format to the project's label_type
        default_mask = "obb" if label_type == "obb" else "polygon"

        for label, val, tip in options:
            rb = QRadioButton(label)
            rb.setProperty("fmt_val", val)
            rb.setToolTip(tip)
            if val == default_mask:
                rb.setChecked(True)
            rb.toggled.connect(self._on_fmt_changed)
            self._fmt_bg.addButton(rb)
            fmt_lay.addWidget(rb)

        main.addWidget(fmt_group)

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
        self._btn_close = _btn_box.button(QDialogButtonBox.Close)
        _btn_box.accepted.connect(self._on_export)
        _btn_box.rejected.connect(self.reject)
        main.addWidget(_btn_box)

        # Initialise enable-state based on the default format selection
        self._on_fmt_changed()
        self._update_export_enabled()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _current_fmt(self) -> str:
        btn = self._fmt_bg.checkedButton()
        return btn.property("fmt_val") if btn else "raster"

    def _update_export_enabled(self):
        """Enable Export only once an output base directory has been specified."""
        self._btn_export.setEnabled(bool(self._out_dir_edit.text().strip()))

    def _on_fmt_changed(self):
        """Enable the resolution group only when raster mask is selected."""
        is_raster = self._current_fmt() == "raster"
        was_enabled = self._res_group.isEnabled()
        self._res_group.setEnabled(is_raster)
        if not is_raster:
            self._worldfile_cb.setChecked(False)
        elif not was_enabled:
            self._worldfile_cb.setChecked(True)

    def _browse_output_dir(self):
        path = QFileDialog.getExistingDirectory(
            self,
            "Select output base directory",
            self._out_dir_edit.text(),
            QFileDialog.ShowDirsOnly | QFileDialog.DontUseNativeDialog,
        )
        if path:
            self._out_dir_edit.setText(path)

    def _auto_detect_resolution(self):
        """Try to read the native resolution (ground units/px) from a sample image."""
        if not self._project:
            return
        ch_name = self._ref_combo.currentData()
        ch = next((c for c in self._project.channels if c.name == ch_name), None)
        if ch is None:
            ch = self._project.channels[0] if self._project.channels else None
        if ch is None:
            return
        sample = find_sample_image(ch.path)
        if sample:
            try:
                import rasterio

                with rasterio.open(sample) as ds:
                    res_m = float(ds.res[0])  # (height_res, width_res) in CRS units
                    self._res_spin.setValue(round(res_m, 6))
                    self._res_note.setText(
                        f"Detected: {res_m:.6g}\u00a0units/px  ({os.path.basename(sample)})"
                    )
                    self._res_note.setStyleSheet("color: #060; font-style: italic;")
                    return
            except ImportError:
                self._res_note.setText("rasterio not available \u2014 set resolution manually.")
                self._res_note.setStyleSheet("color: #b60; font-style: italic;")
                return
            except Exception as exc:
                self._res_note.setText(f"Could not detect resolution ({exc}) \u2014 set manually.")
                self._res_note.setStyleSheet("color: #b60; font-style: italic;")
                return
        self._res_note.setText("Could not detect resolution \u2014 set manually.")
        self._res_note.setStyleSheet("color: #b60; font-style: italic;")

    # ------------------------------------------------------------------
    # Export
    # ------------------------------------------------------------------

    def _on_export(self):
        output_dir = self._out_dir_edit.text().strip()
        if not output_dir:
            QMessageBox.warning(
                self, "Missing directory", "Please specify an output base directory."
            )
            return

        target_resolution = self._res_spin.value()
        fmt = self._current_fmt()

        # Lock UI
        self._btn_export.setEnabled(False)
        self._btn_close.setText("Cancel")
        self._btn_close.setEnabled(True)
        self._btn_close.clicked.disconnect()
        self._btn_close.clicked.connect(self._cancel_export)
        self._progress_bar.setValue(0)
        self._progress_bar.show()
        self._progress_label.setText("Starting…")
        self._progress_label.show()

        kwargs = dict(
            project=self._project,
            output_dir=output_dir,
            target_resolution=target_resolution,
            fmt=fmt,
            create_world_file=self._worldfile_cb.isChecked(),
            include_rejected=not self._exclude_rejected_cb.isChecked(),
        )
        self._worker = TaskWorker(export_annotations, parent=self, **kwargs)
        self._worker.progress.connect(self._on_progress)
        self._worker.succeeded.connect(lambda result: self._on_finished(*result))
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
            self._btn_close.setEnabled(False)

    def _on_finished(self, ok: int, errors: list):
        self._update_export_enabled()
        self._btn_close.setText("Close")
        self._btn_close.setEnabled(True)
        self._btn_close.clicked.disconnect()
        self._btn_close.clicked.connect(self.reject)

        if errors:
            err_lines = "\n".join(f"  • {e}" for e in errors[:20])
            suffix = f"\n… and {len(errors) - 20} more." if len(errors) > 20 else ""
            msg = (
                f"Export completed with {ok} file(s) OK and {len(errors)} error(s):\n\n"
                + err_lines
                + suffix
            )
            QMessageBox.warning(self, "Export finished with errors", msg)
        else:
            self._progress_label.setText(f"Export complete — {ok} file(s) written.")
            QMessageBox.information(
                self, "Export", f"Export finished successfully.\n{ok} file(s) written."
            )

    def _on_error(self, msg: str):
        self._update_export_enabled()
        self._btn_close.setText("Close")
        self._btn_close.setEnabled(True)
        self._btn_close.clicked.disconnect()
        self._btn_close.clicked.connect(self.reject)
        self._progress_bar.hide()
        self._progress_label.hide()
        QMessageBox.critical(self, "Export error", msg)

    def closeEvent(self, event):
        """Block closing while the worker thread is running."""
        if self._worker is not None and self._worker.isRunning():
            event.ignore()
        else:
            super().closeEvent(event)
