#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""LabelTreeWidget – a QTreeWidget that groups shape items by class name.

It exposes a QListWidget-compatible API (count, item, row, addItem, takeItem,
currentItem, currentRow, setCurrentRow, selectedItems, clearSelection, clear)
so that the rest of the codebase can keep using the same attribute names
with minimal change.

Tree structure
--------------
  Root
  ├── <ClassName A>   ← top-level class node (checkable, bold, coloured)
  │   ├── <item>      ← HashableQListWidgetItem (shape item, child)
  │   └── <item>
  └── <ClassName B>
      └── <item>

Checking/unchecking a class node propagates the state to all its children
and updates canvas shape visibility.  The main window's ``labelItemChanged``
slot is responsible for the actual visibility update (it receives class nodes
too and handles them by iterating children).
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QFont
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTreeWidget, QTreeWidgetItem

from gui.lib import generateColorByText


class LabelTreeWidget(QTreeWidget):
    """QTreeWidget that groups shape items by class with a compatible API."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setRootIsDecorated(True)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        # Column 0: class name (identity — used for grouping/rename detection).
        # Column 1: optional "(123 m²)" area readout, purely cosmetic (see
        # HashableQListWidgetItem.setAreaText), shown only when the Labels
        # panel's "Show area" checkbox is enabled.
        self.setColumnCount(2)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        # Map class_name -> top-level QTreeWidgetItem (class node)
        self._class_nodes: dict = {}
        # Create root "All" node
        self._all_root = QTreeWidgetItem(self, ["All"])
        self._all_root.setFlags(self._all_root.flags() | Qt.ItemIsUserCheckable)
        self._all_root.setCheckState(0, Qt.Checked)
        self._all_root.setExpanded(True)

    def all_root(self):
        """Return the root 'All' item."""
        return self._all_root

    # ------------------------------------------------------------------
    # Class-node management (internal)
    # ------------------------------------------------------------------

    def _get_or_create_class_node(self, class_name: str) -> QTreeWidgetItem:
        """Return (or create) a class node under the All root."""
        if class_name not in self._class_nodes:
            # Creating the node (and its initial default Unchecked state)
            # emits a transient itemChanged; silence it so it can't be
            # mistaken for a real user toggle before we set the real state.
            was_blocked = self.blockSignals(True)
            try:
                node = QTreeWidgetItem(self._all_root, [class_name])
                node.setFlags(node.flags() | Qt.ItemIsUserCheckable)
                node.setCheckState(0, Qt.Checked)
                node.setExpanded(True)
                font = QFont()
                font.setBold(True)
                node.setFont(0, font)
                color = generateColorByText(class_name)
                node.setBackground(0, QBrush(color))
            finally:
                self.blockSignals(was_blocked)
            self._class_nodes[class_name] = node
            self._update_all_root_from_classes()
        return self._class_nodes[class_name]

    # ------------------------------------------------------------------
    # QListWidget-compatible API  (shape items only)
    # ------------------------------------------------------------------

    def _all_shape_items(self) -> list:
        """Return a flat ordered list of all shape (child) items."""
        result = []
        for i in range(self._all_root.childCount()):
            class_node = self._all_root.child(i)
            for j in range(class_node.childCount()):
                result.append(class_node.child(j))
        return result

    def count(self) -> int:
        """Number of shape items (children across all class nodes)."""
        return len(self._all_shape_items())

    def item(self, row: int):
        """Return the shape item at flat index *row*, or None."""
        items = self._all_shape_items()
        if 0 <= row < len(items):
            return items[row]
        return None

    def row(self, shape_item) -> int:
        """Return the flat index of *shape_item*, or -1."""
        items = self._all_shape_items()
        try:
            return items.index(shape_item)
        except ValueError:
            return -1

    def addItem(self, shape_item):
        """Add *shape_item* under its class-name group node."""
        class_name = shape_item.text()
        class_node = self._get_or_create_class_node(class_name)
        class_node.addChild(shape_item)

    def takeItem(self, row: int):
        """Remove and return the shape item at flat index *row*."""
        shape_item = self.item(row)
        if shape_item is None:
            return None
        class_node = shape_item.parent()
        if class_node is not None:
            class_node.removeChild(shape_item)
            if class_node.childCount() == 0:
                self._all_root.removeChild(class_node)
                class_name = class_node.text(0)
                self._class_nodes.pop(class_name, None)
        return shape_item

    def currentItem(self):
        """Return the currently selected *shape* item, or None.

        Returns None when the selection is on the All node or a class node,
        or when nothing is selected, so callers that assume the item is in
        itemsToShapes are always safe.
        """
        item = super().currentItem()
        if item is None or item.parent() is None or item.parent() is self._all_root:
            return None
        return item

    def currentRow(self) -> int:
        """Flat index of the currently selected shape item, or -1."""
        item = self.currentItem()
        if item is None:
            return -1
        return self.row(item)

    def setCurrentRow(self, row: int):
        """Select the shape item at flat index *row*."""
        shape_item = self.item(row)
        if shape_item is not None:
            self.setCurrentItem(shape_item)

    def selectedItems(self):
        """Return a list of selected *shape* items (All and class nodes excluded)."""
        return [
            i
            for i in super().selectedItems()
            if i.parent() is not None and i.parent() is not self._all_root
        ]

    def _update_class_node_from_shapes(self, class_node):
        """Sync a class node's state based on its shape children.

        This is a derived/aggregate recalculation, never a user action, so
        it must not emit itemChanged (that would reentrantly be mistaken
        for a real toggle and cascade back down onto the children).
        """
        child_count = class_node.childCount()
        if child_count == 0:
            return
        checked_count = 0
        for i in range(child_count):
            shape_item = class_node.child(i)
            # Shape items are HashableQListWidgetItem with no-arg checkState()
            if shape_item.checkState() == Qt.Checked:
                checked_count += 1
        if checked_count == child_count:
            new_state = Qt.Checked
        elif checked_count == 0:
            new_state = Qt.Unchecked
        else:
            new_state = Qt.PartiallyChecked
        was_blocked = self.blockSignals(True)
        try:
            class_node.setCheckState(0, new_state)
        finally:
            self.blockSignals(was_blocked)

    def _update_all_root_from_classes(self):
        """Sync the 'All' root state based on class node states.

        Derived/aggregate recalculation only — see docstring on
        ``_update_class_node_from_shapes`` for why signals are silenced.
        """
        class_count = self._all_root.childCount()
        if class_count == 0:
            return
        checked_count = 0
        for i in range(class_count):
            class_node = self._all_root.child(i)
            if class_node.checkState(0) == Qt.Checked:
                checked_count += 1
        if checked_count == class_count:
            new_state = Qt.Checked
        elif checked_count == 0:
            new_state = Qt.Unchecked
        else:
            new_state = Qt.PartiallyChecked
        was_blocked = self.blockSignals(True)
        try:
            self._all_root.setCheckState(0, new_state)
        finally:
            self.blockSignals(was_blocked)

    def clear(self):
        """Clear all items and reset internal state."""
        self._class_nodes.clear()
        self._all_root.takeChildren()
        self._all_root.setCheckState(0, Qt.Checked)
