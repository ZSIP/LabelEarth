#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
HistogramWidget — Qt widget for the Histogram tab.

Embedded as a tab inside mw.informationTabWidget by UISetup.

Public interface used by the rest of the application
------------------------------------------------------
widget = HistogramWidget(main_window)
widget.setImage(qimage, channel_key)
    Called after every image load.  channel_key is a string identifying
    the channel (e.g. "RGB", "NIR", "main").  Level settings are stored
    per-channel and survive image navigation for the entire app session.

widget.reset()
    Called to clear the widget when no image is loaded.
"""

import numpy as np

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from gui.histogram import compute_histogram, apply_levels

# ---------------------------------------------------------------------------
# Bar-chart painter
# ---------------------------------------------------------------------------


class _HistogramView(QWidget):
    """A simple bar chart that displays a 256-bin histogram."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._hist = None
        self._lo = 0
        self._hi = 255
        self._mid = 1.0
        self.setMinimumHeight(80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setStyleSheet("background: #1a1a1a;")

    def setHistogram(self, hist: np.ndarray):
        """hist: 256-element numpy array of counts, or None."""
        self._hist = hist
        self.update()

    def setLevels(self, lo: int, hi: int, mid: float):
        """Update the Lo/Mid/Hi cursor lines and repaint."""
        self._lo = lo
        self._hi = hi
        self._mid = mid
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, False)

        w, h = self.width(), self.height()
        painter.fillRect(0, 0, w, h, QColor(26, 26, 26))

        if self._hist is None or self._hist.sum() == 0:
            painter.setPen(QColor(90, 90, 90))
            painter.drawText(self.rect(), Qt.AlignCenter, "No image loaded")
            return

        peak = float(self._hist.max()) or 1.0
        bar_w = max(1, w / 256.0)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(130, 200, 130))

        for i, count in enumerate(self._hist):
            bar_h = int((count / peak) * (h - 2))
            x = int(i * bar_w)
            painter.drawRect(x, h - bar_h - 1, max(1, int(bar_w)), bar_h)

        # ── Vertical level lines ─────────────────────────────────────────
        # Lo  — red / Hi  — blue / Mid — yellow
        # Mid is shown as a fraction of the [Lo..Hi] range on the x axis
        def _x(val: float) -> int:
            return int(round(val / 255.0 * (w - 1)))

        lo_range = float(max(self._hi - self._lo, 1))
        mid_abs = self._lo + lo_range * (
            1.0 - (1.0 / max(self._mid, 0.05)) / (1.0 + 1.0 / max(self._mid, 0.05))
        )
        # Simpler visual: mid maps linearly within [lo, hi] via 0.5^(1/gamma) -> val
        mid_frac = pow(0.5, 1.0 / max(self._mid, 0.05))  # the normalised grey point
        mid_abs = self._lo + lo_range * mid_frac

        for val, color, label in [
            (float(self._lo), QColor(220, 60, 60), "Lo"),
            (mid_abs, QColor(220, 200, 40), "Mid"),
            (float(self._hi), QColor(60, 120, 220), "Hi"),
        ]:
            x = _x(val)
            pen = QPen(color)
            pen.setWidth(1)
            pen.setStyle(Qt.DashLine)
            painter.setPen(pen)
            painter.drawLine(x, 0, x, h)
            # tiny label at the top
            painter.setPen(color)
            painter.drawText(x + 2, 10, label)


# ---------------------------------------------------------------------------
# Main widget
# ---------------------------------------------------------------------------

_NEUTRAL = (0, 255, 1.0)  # lo, hi, mid  — "no adjustment"


class HistogramWidget(QWidget):
    """
    Full Histogram tab:
      - bar chart
      - Lo / Hi / Mid (gamma) sliders + spin-boxes
      - Apply / Reset buttons

    Level settings are stored per-channel and persist for the application
    lifetime.  Switching images or channels restores the settings that were
    last used for that channel.
    """

    def __init__(self, main_window, parent=None):
        super().__init__(parent)
        self._mw = main_window
        self._source_image = None  # QImage of the currently displayed image
        self._current_channel = None

        # Per-channel level memory: channel_key -> (lo, hi, mid)
        self._channel_levels: dict = {}

        self._build_ui()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        # Channel label
        self._channel_label = QLabel("")
        self._channel_label.setAlignment(Qt.AlignCenter)
        self._channel_label.setStyleSheet("color: #aaa; font-size: 10px;")
        layout.addWidget(self._channel_label)

        # Histogram chart
        self._view = _HistogramView()
        layout.addWidget(self._view, 1)

        # Controls grid
        grid = QGridLayout()
        grid.setSpacing(3)

        # Lo ----------------------------------------------------------------
        grid.addWidget(QLabel("Lo:"), 0, 0)
        self._lo_slider = QSlider(Qt.Horizontal)
        self._lo_slider.setRange(0, 254)
        self._lo_slider.setValue(0)
        grid.addWidget(self._lo_slider, 0, 1)
        self._lo_spin = QSpinBox()
        self._lo_spin.setRange(0, 254)
        self._lo_spin.setValue(0)
        self._lo_spin.setFixedWidth(52)
        grid.addWidget(self._lo_spin, 0, 2)

        # Hi ----------------------------------------------------------------
        grid.addWidget(QLabel("Hi:"), 1, 0)
        self._hi_slider = QSlider(Qt.Horizontal)
        self._hi_slider.setRange(1, 255)
        self._hi_slider.setValue(255)
        grid.addWidget(self._hi_slider, 1, 1)
        self._hi_spin = QSpinBox()
        self._hi_spin.setRange(1, 255)
        self._hi_spin.setValue(255)
        self._hi_spin.setFixedWidth(52)
        grid.addWidget(self._hi_spin, 1, 2)

        # Mid (gamma) -------------------------------------------------------
        grid.addWidget(QLabel("Mid:"), 2, 0)
        self._mid_slider = QSlider(Qt.Horizontal)
        # Store gamma * 100 as integers: range 5..999  (0.05 .. 9.99)
        self._mid_slider.setRange(5, 999)
        self._mid_slider.setValue(100)
        grid.addWidget(self._mid_slider, 2, 1)
        self._mid_spin = QDoubleSpinBox()
        self._mid_spin.setRange(0.05, 9.99)
        self._mid_spin.setSingleStep(0.05)
        self._mid_spin.setDecimals(2)
        self._mid_spin.setValue(1.0)
        self._mid_spin.setFixedWidth(60)
        grid.addWidget(self._mid_spin, 2, 2)

        layout.addLayout(grid)

        # Buttons -----------------------------------------------------------
        btn_row = QHBoxLayout()
        self._auto_btn = QPushButton("Auto")
        self._apply_btn = QPushButton("Apply")
        self._reset_btn = QPushButton("Reset")
        btn_row.addWidget(self._auto_btn)
        btn_row.addWidget(self._apply_btn)
        btn_row.addWidget(self._reset_btn)
        layout.addLayout(btn_row)

        # Wire up signals ---------------------------------------------------
        self._lo_slider.valueChanged.connect(self._on_lo_slider)
        self._lo_spin.valueChanged.connect(self._on_lo_spin)
        self._hi_slider.valueChanged.connect(self._on_hi_slider)
        self._hi_spin.valueChanged.connect(self._on_hi_spin)
        self._mid_slider.valueChanged.connect(self._on_mid_slider)
        self._mid_spin.valueChanged.connect(self._on_mid_spin)
        self._apply_btn.clicked.connect(self._apply_levels)
        self._reset_btn.clicked.connect(self._reset_levels)
        self._auto_btn.clicked.connect(self._auto_levels)

        # Connect all level controls to refresh the histogram lines
        for sig in (
            self._lo_slider.valueChanged,
            self._hi_slider.valueChanged,
        ):
            sig.connect(self._refresh_view_lines)
        self._mid_spin.valueChanged.connect(self._refresh_view_lines)

    # ------------------------------------------------------------------
    # Two-way slider ↔ spinbox sync (blockSignals prevents feedback loops)
    # ------------------------------------------------------------------

    def _on_lo_slider(self, v):
        self._lo_spin.blockSignals(True)
        self._lo_spin.setValue(v)
        self._lo_spin.blockSignals(False)
        if v >= self._hi_spin.value():
            self._hi_slider.setValue(min(v + 1, 255))
        self._refresh_view_lines()

    def _on_lo_spin(self, v):
        self._lo_slider.blockSignals(True)
        self._lo_slider.setValue(v)
        self._lo_slider.blockSignals(False)
        if v >= self._hi_spin.value():
            self._hi_spin.setValue(min(v + 1, 255))

    def _on_hi_slider(self, v):
        self._hi_spin.blockSignals(True)
        self._hi_spin.setValue(v)
        self._hi_spin.blockSignals(False)
        if v <= self._lo_spin.value():
            self._lo_slider.setValue(max(v - 1, 0))
        self._refresh_view_lines()

    def _on_hi_spin(self, v):
        self._hi_slider.blockSignals(True)
        self._hi_slider.setValue(v)
        self._hi_slider.blockSignals(False)
        if v <= self._lo_spin.value():
            self._lo_spin.setValue(max(v - 1, 0))

    def _on_mid_slider(self, v):
        self._mid_spin.blockSignals(True)
        self._mid_spin.setValue(v / 100.0)
        self._mid_spin.blockSignals(False)
        self._refresh_view_lines()

    def _on_mid_spin(self, v):
        self._mid_slider.blockSignals(True)
        self._mid_slider.setValue(int(round(v * 100)))
        self._mid_slider.blockSignals(False)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh_view_lines(self, *_):
        """Push current Lo/Mid/Hi into the histogram view for live lines."""
        self._view.setLevels(
            self._lo_spin.value(),
            self._hi_spin.value(),
            self._mid_spin.value(),
        )

    def _current_controls(self):
        """Return (lo, hi, mid) from current UI state."""
        return (self._lo_spin.value(), self._hi_spin.value(), self._mid_spin.value())

    def _load_controls(self, lo, hi, mid):
        """Push values into sliders/spinboxes without firing apply."""
        for widget in (
            self._lo_slider,
            self._lo_spin,
            self._hi_slider,
            self._hi_spin,
            self._mid_slider,
            self._mid_spin,
        ):
            widget.blockSignals(True)
        self._lo_slider.setValue(lo)
        self._lo_spin.setValue(lo)
        self._hi_slider.setValue(hi)
        self._hi_spin.setValue(hi)
        self._mid_slider.setValue(int(round(mid * 100)))
        self._mid_spin.setValue(mid)
        for widget in (
            self._lo_slider,
            self._lo_spin,
            self._hi_slider,
            self._hi_spin,
            self._mid_slider,
            self._mid_spin,
        ):
            widget.blockSignals(False)
        self._refresh_view_lines()

    def _save_current_channel_levels(self):
        """Persist current UI state into the per-channel dict."""
        if self._current_channel is not None:
            self._channel_levels[self._current_channel] = self._current_controls()

    def _push_levels_to_canvas(self):
        """Apply the current control values to the canvas pixmap."""
        if self._source_image is None:
            return
        lo, hi, mid = self._current_controls()
        if lo == 0 and hi == 255 and abs(mid - 1.0) < 1e-6:
            return
        src_pixmap = QPixmap.fromImage(self._source_image)
        remapped = apply_levels(src_pixmap, lo, hi, mid)
        self._mw.canvas.loadPixmap(remapped, keep_levels=True)
        self._mw.canvas.update()

    # ------------------------------------------------------------------
    # Apply / Reset / Auto buttons
    # ------------------------------------------------------------------

    def _apply_levels(self):
        self._save_current_channel_levels()
        self._push_levels_to_canvas()

    def _reset_levels(self):
        self._load_controls(*_NEUTRAL)
        self._save_current_channel_levels()
        self._push_levels_to_canvas()

    def _auto_levels(self):
        """Set Lo/Hi to 2%/98% percentile clip of the current histogram.

        Mid (gamma) is reset to 1.0 — the user can tweak it manually.
        """
        if self._view._hist is None or self._view._hist.sum() == 0:
            return

        hist = self._view._hist.astype(np.float64)
        total = hist.sum()
        cumsum = np.cumsum(hist)

        lo_thresh = total * 0.02
        hi_thresh = total * 0.98

        lo = int(np.searchsorted(cumsum, lo_thresh, side="left"))
        hi = int(np.searchsorted(cumsum, hi_thresh, side="right") - 1)
        lo = max(0, min(lo, 254))
        hi = max(lo + 1, min(hi, 255))

        self._load_controls(lo, hi, 1.0)
        self._save_current_channel_levels()
        self._push_levels_to_canvas()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def setImage(self, qimage: QImage, channel_key: str):
        """
        Called after every image load.

        Saves the current channel's levels, then switches to channel_key:
        restores its previously saved levels (or neutral if first visit),
        updates the histogram bar chart, and applies the levels to the canvas.
        """
        # 1. Save previous channel's controls before switching
        self._save_current_channel_levels()

        # 2. Switch channel
        self._current_channel = channel_key
        self._source_image = qimage

        # 3. Restore levels for the new channel (neutral if not seen before)
        lo, hi, mid = self._channel_levels.get(channel_key, _NEUTRAL)
        self._load_controls(lo, hi, mid)

        # 4. Update label and histogram chart. Large rasters are histogrammed with
        # a downsampled path to keep UI responsive while preserving intensity stats.
        self._channel_label.setText(f"Channel: {channel_key}")
        hist = compute_histogram(qimage, max_pixels=8_000_000)
        self._view.setHistogram(hist)
        self._refresh_view_lines()

        # 5. Apply the (possibly non-neutral) levels immediately, but skip the
        # no-op neutral pass entirely for large rasters.
        self._push_levels_to_canvas()

    def reset(self):
        """Clear the widget (no image loaded)."""
        self._save_current_channel_levels()
        self._source_image = None
        self._current_channel = None
        self._channel_label.setText("")
        self._view.setHistogram(None)
        self._load_controls(*_NEUTRAL)
