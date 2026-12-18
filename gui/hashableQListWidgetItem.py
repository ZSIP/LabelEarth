#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""HashableQListWidgetItem – a QTreeWidgetItem subclass used as shape items.

It subclasses QTreeWidgetItem (so it can live inside LabelTreeWidget) but
exposes a QListWidgetItem-compatible API so that the rest of the codebase
can call text(), setText(), setCheckState(state), checkState(),
setBackground(color), setSelected(selected) without passing column indices.
"""

from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QTreeWidgetItem


class HashableQListWidgetItem(QTreeWidgetItem):
    """Hashable QTreeWidgetItem with a QListWidgetItem-compatible API."""

    def __init__(self, text_or_none=None):
        if isinstance(text_or_none, str):
            super().__init__([text_or_none])
        elif text_or_none is None:
            super().__init__()
        else:
            # Fallback: try to pass through (legacy callers)
            super().__init__([str(text_or_none)])

    def __hash__(self):
        return hash(id(self))

    # ------------------------------------------------------------------
    # QListWidgetItem-compatible column-0 shims
    # ------------------------------------------------------------------

    def text(self) -> str:  # type: ignore[override]
        return super().text(0)

    def setText(self, text: str) -> None:  # type: ignore[override]
        super().setText(0, text)

    def setCheckState(self, state) -> None:  # type: ignore[override]
        super().setCheckState(0, state)

    def checkState(self):  # type: ignore[override]
        return super().checkState(0)

    def setBackground(self, color_or_brush) -> None:  # type: ignore[override]
        if isinstance(color_or_brush, QColor):
            super().setBackground(0, QBrush(color_or_brush))
        else:
            super().setBackground(0, color_or_brush)

    def background(self):  # type: ignore[override]
        return super().background(0).color()

    def setAreaText(self, text: str) -> None:
        """Set the secondary-column text used for the optional area readout
        (e.g. "(123 m²)"). Kept separate from text()/setText() so the class
        name in column 0 — used for grouping and rename detection — is
        never altered by this purely cosmetic annotation."""
        super().setText(1, text)

    def setSelected(self, selected: bool) -> None:  # type: ignore[override]
        tree = self.treeWidget()
        if tree is not None:
            if selected:
                tree.setCurrentItem(self)
            else:
                tree.clearSelection()
