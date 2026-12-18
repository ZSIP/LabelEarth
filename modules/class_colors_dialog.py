#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Dialog for assigning custom display colors to label classes.
Colors are stored as a module-level dict in gui.lib._custom_class_colors
and persisted via the application Settings object.
"""
from functools import partial

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtGui import QColor
from PySide6.QtCore import Qt

from gui.lib import generateColorByText
import gui.lib as _lib


def _swatch_style(color: QColor) -> str:
    """CSS for a solid-color button (opaque swatch regardless of alpha)."""
    opaque = QColor(color.red(), color.green(), color.blue())
    return f"background-color: {opaque.name()}; " "border: 1px solid #555; border-radius: 3px;"


class ClassColorsDialog(QDialog):
    """Dialog to assign custom display colors to label classes.

    Changes are not applied until the user clicks OK.
    """

    def __init__(self, class_names, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Class Colors")
        self.setMinimumWidth(340)
        self.setMinimumHeight(300)

        # Working copy of overrides so we can cancel without side effects.
        self._overrides = dict(_lib._custom_class_colors)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Click a color swatch to change the display color for a class:"))

        # Scroll area listing all classes
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        form = QVBoxLayout(container)
        form.setSpacing(4)
        form.setContentsMargins(4, 4, 4, 4)

        self._row_widgets = {}  # label -> swatch QPushButton

        for name in class_names:
            row = QHBoxLayout()
            row.setSpacing(6)

            swatch = QPushButton()
            swatch.setFixedSize(28, 28)
            swatch.setToolTip(f"Click to choose color for '{name}'")
            self._refresh_swatch(swatch, name)
            swatch.clicked.connect(partial(self._pick_color, name, swatch))

            lbl = QLabel(name)
            lbl.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

            reset_btn = QToolButton()
            reset_btn.setText("Auto")
            reset_btn.setToolTip("Reset to automatically generated color")
            reset_btn.clicked.connect(partial(self._reset_color, name, swatch))

            row.addWidget(swatch)
            row.addWidget(lbl)
            row.addWidget(reset_btn)
            form.addLayout(row)

            self._row_widgets[name] = swatch

        form.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)

        # Bottom button bar
        bottom = QHBoxLayout()
        reset_all_btn = QPushButton("Reset All to Auto")
        reset_all_btn.setToolTip("Remove all custom color overrides")
        reset_all_btn.clicked.connect(self._reset_all)
        bottom.addWidget(reset_all_btn)
        bottom.addStretch()

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, Qt.Horizontal)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        bottom.addWidget(bb)
        layout.addLayout(bottom)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _current_color(self, name: str) -> QColor:
        if name in self._overrides:
            return self._overrides[name]
        return generateColorByText(name)

    def _refresh_swatch(self, btn: QPushButton, name: str):
        btn.setStyleSheet(_swatch_style(self._current_color(name)))

    def _pick_color(self, name: str, swatch: QPushButton):
        from PySide6.QtWidgets import QColorDialog

        current = self._current_color(name)
        chosen = QColorDialog.getColor(
            QColor(current.red(), current.green(), current.blue()),
            self,
            f"Color for class '{name}'",
        )
        if chosen.isValid():
            chosen.setAlpha(100)  # keep same transparency as the default system
            self._overrides[name] = chosen
            self._refresh_swatch(swatch, name)

    def _reset_color(self, name: str, swatch: QPushButton):
        self._overrides.pop(name, None)
        self._refresh_swatch(swatch, name)

    def _reset_all(self):
        self._overrides.clear()
        for name, swatch in self._row_widgets.items():
            self._refresh_swatch(swatch, name)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_overrides(self) -> dict:
        """Return {label: QColor} for all customised classes."""
        return dict(self._overrides)
