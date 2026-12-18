#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Zoom and View Module - Handles zoom, scroll, and view adjustment functionality
"""

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *


class ZoomViewMixin:
    """Mixin class for zoom and view operations"""

    # Zoom mode constants
    FIT_WINDOW, FIT_WIDTH, MANUAL_ZOOM = list(range(3))

    def initZoomView(self):
        """Initialize zoom and view settings"""
        self.zoomMode = self.FIT_WINDOW
        self.scalers = {
            self.FIT_WINDOW: self.scaleFitWindow,
            self.FIT_WIDTH: self.scaleFitWidth,
            self.MANUAL_ZOOM: lambda: 1,
        }

    def setZoom(self, value):
        """Set zoom to specific value"""
        if hasattr(self, "actions"):
            self.actions.fitWidth.setChecked(False)
            self.actions.fitWindow.setChecked(False)
        self.zoomMode = self.MANUAL_ZOOM
        self.zoomWidget.setValue(int(value))

    def addZoom(self, increment=10):
        """Add zoom increment"""
        self.setZoom(self.zoomWidget.value() + increment)

    def zoomRequest(self, delta):
        """Handle zoom request from mouse wheel"""
        h_bar = self.scrollBars[Qt.Horizontal]
        v_bar = self.scrollBars[Qt.Vertical]

        # Get current maximum values
        h_bar_max = h_bar.maximum()
        v_bar_max = v_bar.maximum()

        # Get cursor position relative to widget
        cursor = QCursor()
        pos = cursor.pos()
        relative_pos = QWidget.mapFromGlobal(self, pos)

        cursor_x = relative_pos.x()
        cursor_y = relative_pos.y()

        w = self.scrollArea.width()
        h = self.scrollArea.height()

        # Calculate movement from 0 to 1
        margin = 0.1
        move_x = (cursor_x - margin * w) / (w - 2 * margin * w)
        move_y = (cursor_y - margin * h) / (h - 2 * margin * h)

        # Clamp values
        move_x = min(max(move_x, 0), 1)
        move_y = min(max(move_y, 0), 1)

        # Zoom in/out
        units = delta / (8 * 15)
        scale = 10
        self.addZoom(scale * units)

        # Adjust scrollbar positions
        d_h_bar_max = h_bar.maximum() - h_bar_max
        d_v_bar_max = v_bar.maximum() - v_bar_max

        new_h_bar_value = h_bar.value() + move_x * d_h_bar_max
        new_v_bar_value = v_bar.value() + move_y * d_v_bar_max

        h_bar.setValue(int(new_h_bar_value))
        v_bar.setValue(int(new_v_bar_value))

    def setFitWindow(self, value=True):
        """Set fit window mode"""
        if value and hasattr(self, "actions"):
            self.actions.fitWidth.setChecked(False)
        self.zoomMode = self.FIT_WINDOW if value else self.MANUAL_ZOOM
        self.adjustScale()

    def setFitWidth(self, value=True):
        """Set fit width mode"""
        if value and hasattr(self, "actions"):
            self.actions.fitWindow.setChecked(False)
        self.zoomMode = self.FIT_WIDTH if value else self.MANUAL_ZOOM
        self.adjustScale()

    def paintCanvas(self):
        """Paint canvas with current zoom"""
        if not hasattr(self, "image") or self.image is None or self.image.isNull():
            return
        self.canvas.scale = 0.01 * self.zoomWidget.value()
        self.canvas.adjustSize()
        self.canvas.update()

    def adjustScale(self, initial=False):
        """Adjust scale based on zoom mode"""
        if not hasattr(self, "canvas") or self.canvas is None:
            return
        if self.canvas.pixmap is None or self.canvas.pixmap.isNull():
            return
        value = self.scalers[self.FIT_WINDOW if initial else self.zoomMode]()
        self.zoomWidget.setValue(int(100 * value))

    def scaleFitWindow(self):
        """Calculate scale to fit window"""
        if not hasattr(self, "canvas") or self.canvas is None:
            return 1.0
        if self.canvas.pixmap is None or self.canvas.pixmap.isNull():
            return 1.0

        e = 2.0
        w1 = self.centralWidget().width() - e
        h1 = self.centralWidget().height() - e
        a1 = w1 / h1

        w2 = self.canvas.pixmap.width() - 0.0
        h2 = self.canvas.pixmap.height() - 0.0
        a2 = w2 / h2
        return w1 / w2 if a2 >= a1 else h1 / h2

    def scaleFitWidth(self):
        """Calculate scale to fit width"""
        if not hasattr(self, "canvas") or self.canvas is None:
            return 1.0
        if self.canvas.pixmap is None or self.canvas.pixmap.isNull():
            return 1.0

        w = self.centralWidget().width() - 2.0
        return w / self.canvas.pixmap.width()

    def scrollRequest(self, delta, orientation):
        """Handle scroll request"""
        units = -delta / (8 * 15)
        bar = self.scrollBars[orientation]
        bar.setValue(int(bar.value() + bar.singleStep() * units))

    def centerOnShape(self):
        """Center the view on the selected shape's bounding box"""
        if not self.canvas.editing():
            return

        item = self.currentItem()
        if not item or item not in self.itemsToShapes:
            return

        shape = self.itemsToShapes[item]
        center = shape.getCenter()
        scale = self.canvas.scale

        scroll_width = self.scrollArea.viewport().width()
        scroll_height = self.scrollArea.viewport().height()

        if not self.canvas.pixmap:
            return

        offset = self.canvas.offsetToCenter()
        center_x_canvas = (center.x() + offset.x()) * scale
        center_y_canvas = (center.y() + offset.y()) * scale

        target_scroll_x = center_x_canvas - scroll_width / 2
        target_scroll_y = center_y_canvas - scroll_height / 2

        h_bar = self.scrollBars[Qt.Horizontal]
        v_bar = self.scrollBars[Qt.Vertical]

        h_bar.setValue(int(target_scroll_x))
        v_bar.setValue(int(target_scroll_y))

        self.canvas.update()

    def onScrollAreaResize(self):
        """Handle resize of scroll area"""
        if (
            hasattr(self, "canvas")
            and self.canvas
            and hasattr(self, "image")
            and not self.image.isNull()
        ):
            if self.zoomMode != self.MANUAL_ZOOM:
                QTimer.singleShot(50, self.adjustScale)
                QTimer.singleShot(100, self.paintCanvas)

    def onCentralWidgetResize(self):
        """Handle resize of central widget"""
        if (
            hasattr(self, "canvas")
            and self.canvas
            and hasattr(self, "image")
            and not self.image.isNull()
        ):
            if self.zoomMode != self.MANUAL_ZOOM:
                QTimer.singleShot(50, self.adjustScale)
                QTimer.singleShot(100, self.paintCanvas)

    def onDockResize(self):
        """Handle resize of dock widgets"""
        if (
            hasattr(self, "canvas")
            and self.canvas
            and hasattr(self, "image")
            and not self.image.isNull()
        ):
            if self.zoomMode != self.MANUAL_ZOOM:
                QTimer.singleShot(50, self.adjustScale)
                QTimer.singleShot(100, self.paintCanvas)
