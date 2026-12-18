#!/usr/bin/python
# -*- coding: utf-8 -*-

import math
import numpy as np


from PySide6.QtGui import *
from PySide6.QtCore import *

from gui.lib import distance, generateColorByText, polygon_area_px, format_area_m2

DEFAULT_LINE_COLOR = QColor(0, 255, 0, 128)
DEFAULT_FILL_COLOR = QColor(255, 0, 0, 128)
DEFAULT_SELECT_LINE_COLOR = QColor(0, 128, 255)
DEFAULT_SELECT_FILL_COLOR = QColor(0, 128, 255, 35)
DEFAULT_VERTEX_FILL_COLOR = QColor(0, 255, 0, 255)
DEFAULT_HVERTEX_FILL_COLOR = QColor(255, 0, 0)
# Class-name label badge size in actual on-screen pixels, kept constant regardless of
# zoom level or the underlying image's resolution (chosen to match prior appearance on
# a ~2000x2000px image viewed in fit-window mode).
LABEL_FONT_SCREEN_PX = 13
LABEL_PADDING_SCREEN_PX = 3


class Shape(object):
    P_SQUARE, P_ROUND = range(2)

    MOVE_VERTEX, NEAR_VERTEX = range(2)

    # The following class variables influence the drawing
    # of _all_ shape objects.
    line_color = DEFAULT_LINE_COLOR
    fill_color = DEFAULT_FILL_COLOR
    select_line_color = DEFAULT_SELECT_LINE_COLOR
    select_fill_color = DEFAULT_SELECT_FILL_COLOR
    vertex_fill_color = DEFAULT_VERTEX_FILL_COLOR
    hvertex_fill_color = DEFAULT_HVERTEX_FILL_COLOR

    point_type = P_ROUND
    point_size = 8
    scale = 1.0

    # Set once per paint cycle by Canvas.paintEvent() (mirrors the `scale`
    # class attribute above) — drives the optional "(123 m\u00b2)" suffix on
    # the class-name label badge when the Labels panel's "Show area"
    # checkbox is enabled.
    show_area_enabled = False
    pixel_size_m = (None, None)  # (pixel_width, pixel_height) in ground meters

    def __init__(self, label=None, line_color=None, paintLabel=False):
        self.label = label
        self.points = []
        self.origin = [0, 0]
        self.angle = 0
        self.height = 0
        self.width = 0
        self.fill = False
        self.selected = False
        self.paintLabel = paintLabel
        # Index into the .lblines.json sidecar (set when loaded from a line-converted seg file)
        self.sidecar_index = None

        self._label_bg_rect = None  # updated each paint(); used for click-to-edit

        self._highlightIndex = None
        self._highlightMode = self.NEAR_VERTEX
        self._highlightSettings = {
            self.NEAR_VERTEX: (4, self.P_ROUND),
            self.MOVE_VERTEX: (1.5, self.P_SQUARE),
        }

        self._closed = False
        self.modified = False

        if line_color is not None:
            # Override the class line_color attribute
            # with an object attribute. Currently this
            # is used for drawing the pending line a different color.
            self.line_color = line_color

    def close(self):
        self._closed = True

    def reachMaxPoints(self):
        if len(self.points) >= 4:
            return True
        return False

    def addPoint(self, point):
        if not self.reachMaxPoints():
            self.points.append(point)

    def popPoint(self):
        if self.points:
            return self.points.pop()
        return None

    def isClosed(self):
        return self._closed

    def setOpen(self):
        self._closed = False

    def paint(self, painter, overlapping_set=None):
        if self.points:
            # Outline color & style:
            # - selected: blue solid
            # - in overlapping set (not selected): blue dashed
            # - normal: default color, dashed (solid if modified)
            if overlapping_set is None:
                overlapping_set = set()

            if self.selected:
                color = self.select_line_color
                line_style = Qt.SolidLine
            elif self in overlapping_set:
                color = self.select_line_color
                line_style = Qt.DashLine
            else:
                color = self.line_color
                line_style = Qt.SolidLine if self.modified else Qt.DashLine

            pen = QPen(color)
            pen.setWidth(4 if self.modified else 2)  # Thicker outline for modified shapes
            pen.setStyle(line_style)
            pen.setCosmetic(True)  # Make pen width independent of painter scale
            painter.setPen(pen)

            line_path = QPainterPath()
            vrtx_path = QPainterPath()

            line_path.moveTo(self.points[0])
            for i, p in enumerate(self.points):
                line_path.lineTo(p)
                self.drawVertex(vrtx_path, i)

            if self.isClosed():
                line_path.lineTo(self.points[0])

            painter.drawPath(line_path)
            painter.drawPath(vrtx_path)
            painter.fillPath(vrtx_path, self.vertex_fill_color)

            # Draw red cross at origin
            self.drawOriginCross(painter)

            # Print debug info (optional, not shown)

            # Draw label above the topmost point of the shape
            if self.paintLabel:
                if self.label is None:
                    self.label = ""
                font = QFont()
                # Constant on-screen size regardless of zoom or image resolution (not image pixels)
                font.setPixelSize(max(1, int(round(LABEL_FONT_SCREEN_PX / self.scale))))
                font.setBold(True)
                painter.setFont(font)

                # Display text (no suffix for modification – indicated by border instead)
                display_text = self.label + self._area_label_suffix()

                # Measure text bounding rect for background pill
                fm = painter.fontMetrics()
                br = fm.boundingRect(display_text)
                pad = max(2, int(round(LABEL_PADDING_SCREEN_PX / self.scale)))

                # Position: centred on the topmost point, placed above it
                top_point = min(self.points, key=lambda p: p.y())
                anchor_x = top_point.x() - br.width() / 2 - br.x()
                anchor_y = top_point.y() - pad - abs(br.y()) - pad
                # Keep inside canvas (don't go above y=0)
                if anchor_y - br.height() - pad < 0:
                    anchor_y = top_point.y() + fm.ascent() + pad * 2

                bg_rect = QRectF(
                    anchor_x + br.x() - pad,
                    anchor_y + br.y() - pad,
                    br.width() + pad * 2,
                    br.height() + pad * 2,
                )
                self._label_bg_rect = bg_rect  # cache for hit-testing in canvas

                # Badge background: selection colour when selected, class colour otherwise
                if self.selected:
                    sel = self.select_line_color
                    bg_color = QColor(sel.red(), sel.green(), sel.blue(), 210)
                else:
                    base_color = generateColorByText(self.label or "")
                    bg_color = QColor(base_color.red(), base_color.green(), base_color.blue(), 180)
                painter.save()
                painter.setPen(Qt.NoPen)
                painter.setBrush(bg_color)
                painter.drawRoundedRect(bg_rect, 2, 2)
                painter.restore()

                # Text: white on blue selection badge, dark on class-colour badge
                painter.setPen(QColor(255, 255, 255) if self.selected else QColor(20, 20, 20))
                painter.drawText(int(anchor_x), int(anchor_y), display_text)

            if self.fill:
                color = self.select_fill_color if self.selected else self.fill_color
                painter.fillPath(line_path, color)

    def drawVertex(self, path, i):
        d = self.point_size / self.scale
        shape = self.point_type
        point = self.points[i]
        if i == self._highlightIndex:
            size, shape = self._highlightSettings[self._highlightMode]
            d *= size
        if self._highlightIndex is not None:
            self.vertex_fill_color = self.hvertex_fill_color
        else:
            self.vertex_fill_color = Shape.vertex_fill_color
        if shape == self.P_SQUARE:
            path.addRect(int(point.x() - d / 2), int(point.y() - d / 2), int(d), int(d))
        elif shape == self.P_ROUND:
            path.addEllipse(point, d / 2.0, d / 2.0)
        else:
            assert False, "unsupported vertex shape"

    def drawOriginCross(self, painter):
        """Draw a red cross (X) at the origin point"""
        cross_size = 6 / math.sqrt(self.scale)  # Size of the cross in pixels
        ox = int(self.origin[0])
        oy = int(self.origin[1])
        cs = int(cross_size)

        # Save current pen
        old_pen = painter.pen()

        # Set up red pen for the cross
        cross_pen = QPen(QColor(255, 0, 0))
        cross_pen.setWidth(1)  # Fixed width in device pixels
        cross_pen.setCosmetic(True)
        painter.setPen(cross_pen)

        # Draw X-shaped cross
        painter.drawLine(
            QPoint(ox - cs, oy - cs),
            QPoint(ox + cs, oy + cs),
        )
        painter.drawLine(
            QPoint(ox - cs, oy + cs),
            QPoint(ox + cs, oy - cs),
        )

        # Restore original pen
        painter.setPen(old_pen)

    def nearestVertex(self, point, epsilon):
        for i, p in enumerate(self.points):
            if distance(p - point) <= epsilon:
                return i
        return None

    def containsPoint(self, point):
        return self.makePath().contains(point)

    def makePath(self):
        path = QPainterPath(self.points[0])
        for p in self.points[1:]:
            path.lineTo(p)
        return path

    def boundingRect(self):
        return self.makePath().boundingRect()

    def moveBy(self, offset):
        self.points = [p + offset for p in self.points]
        self.updateOBBInfo()

    def moveVertexBy(self, i, offset):
        self.points[i] = self.points[i] + offset
        self.updateOBBInfo()

    def getCenter(self):
        """Return the center point of the shape"""
        if len(self.points) == 0:
            return QPointF(0, 0)
        sum_x = sum(p.x() for p in self.points)
        sum_y = sum(p.y() for p in self.points)
        return QPointF(sum_x / len(self.points), sum_y / len(self.points))

    def rotateBy(self, angle, pixmap_width, pixmap_height):  # Clock-wise
        # Generalised to an arbitrary vertex count so it works for both the
        # fixed 4-corner OBB and variable-vertex segmentation polygons.
        n = len(self.points)
        new_xs = []
        new_ys = []
        for i in range(n):
            point_x = self.points[i].x()
            point_y = self.points[i].y()
            new_xs.append(
                self.origin[0]
                + math.cos(angle) * (point_x - self.origin[0])
                - math.sin(angle) * (point_y - self.origin[1])
            )
            new_ys.append(
                self.origin[1]
                + math.sin(angle) * (point_x - self.origin[0])
                + math.cos(angle) * (point_y - self.origin[1])
            )
        if all(
            (0 <= new_xs[i] <= pixmap_width and 0 <= new_ys[i] <= pixmap_height) for i in range(n)
        ):
            for j in range(n):
                self.points[j].setX(new_xs[j])
                self.points[j].setY(new_ys[j])
            self.updateOBBInfo()

    def updateOBBInfo(self):
        if self.reachMaxPoints():
            # Update Origin (Centre info)
            minX = min([self.points[i].x() for i in range(4)])
            maxX = max([self.points[i].x() for i in range(4)])
            minY = min([self.points[i].y() for i in range(4)])
            maxY = max([self.points[i].y() for i in range(4)])
            self.origin[0] = minX + (maxX - minX) / 2.0
            self.origin[1] = minY + (maxY - minY) / 2.0

            val1 = math.sqrt(
                ((self.points[1].x() - self.points[0].x()) ** 2)
                + ((self.points[1].y() - self.points[0].y()) ** 2)
            )
            val2 = math.sqrt(
                ((self.points[2].x() - self.points[1].x()) ** 2)
                + ((self.points[2].y() - self.points[1].y()) ** 2)
            )
            self.height = max([val1, val2])
            self.width = min([val1, val2])
            if np.argmax([val1, val2]) == 0:  # Height is point[0] to point[1]
                self.angle = math.degrees(
                    math.atan2(
                        math.fabs(self.points[0].y() - self.points[1].y()),
                        math.fabs(self.points[0].x() - self.points[1].x()),
                    )
                )
                # Check if box is slanted like West-North to East-South
                larger_x_point_id = np.argmax([self.points[0].x(), self.points[1].x()])
                if (
                    self.points[larger_x_point_id].y()
                    > self.points[1 if (larger_x_point_id == 0) else 0].y()
                ):
                    self.angle = -self.angle
            else:  # Height is point[1] to point[2]
                self.angle = math.degrees(
                    math.atan2(
                        math.fabs(self.points[1].y() - self.points[2].y()),
                        math.fabs(self.points[1].x() - self.points[2].x()),
                    )
                )
                # Check if box is slanted like West-North to East-South
                larger_x_point_id = np.argmax([self.points[1].x(), self.points[2].x()]) + 1
                if (
                    self.points[larger_x_point_id].y()
                    > self.points[2 if (larger_x_point_id == 1) else 1].y()
                ):
                    self.angle = -self.angle

    def highlightVertex(self, i, action):
        self._highlightIndex = i
        self._highlightMode = action

    def highlightClear(self):
        self._highlightIndex = None

    def _area_label_suffix(self):
        """Return ' (123 m\u00b2)' when area display is enabled and computable, else ''."""
        if not Shape.show_area_enabled:
            return ""
        pixel_width, pixel_height = Shape.pixel_size_m
        if not pixel_width or not pixel_height or len(self.points) < 3:
            return ""
        area_m2 = polygon_area_px(self.points) * pixel_width * pixel_height
        return f" ({format_area_m2(area_m2)})"

    def copy(self):
        shape = Shape("%s" % self.label)
        # Deep copy of QPointF objects
        shape.points = [QPointF(p.x(), p.y()) for p in self.points]
        shape.origin = [p for p in self.origin]
        shape.fill = self.fill
        shape.selected = self.selected
        shape._closed = self._closed
        if self.line_color != Shape.line_color:
            shape.line_color = self.line_color
        if self.fill_color != Shape.fill_color:
            shape.fill_color = self.fill_color
        return shape

    def __len__(self):
        return len(self.points)

    def __getitem__(self, key):
        return self.points[key]

    def __setitem__(self, key, value):
        self.points[key] = value


# ---------------------------------------------------------------------------
# Segmentation (instance segmentation) polygon shape
# ---------------------------------------------------------------------------


class SegmentationShape(Shape):
    """Variable-vertex closed polygon for instance segmentation annotation.

    Unlike ``Shape`` (fixed at 4 corners for OBB), a ``SegmentationShape``
    accepts an arbitrary number of vertices added by successive clicks.
    The polygon is closed explicitly by the user (Enter key or double-click).
    """

    shape_type = "segmentation"

    # Semi-transparent fill alphas (0-255)
    _FILL_ALPHA = 55
    _FILL_ALPHA_SEL = 100

    # ------------------------------------------------------------------
    # Overrides
    # ------------------------------------------------------------------

    def __init__(self, label=None, line_color=None, paintLabel=False):
        super().__init__(label, line_color, paintLabel)
        # Cached outline path – rebuilt only when self._path_dirty is True.
        # Eliminates O(K) QPainterPath construction on every paintEvent.
        self._paint_path = None
        self._path_dirty = True
        # Cached topmost point for label badge placement.
        self._top_point_cache = None

    # -- cache helpers --------------------------------------------------

    def _invalidate_path(self):
        self._path_dirty = True
        self._top_point_cache = None

    def _rebuild_paint_path(self):
        path = QPainterPath()
        if self.points:
            path.moveTo(self.points[0])
            for p in self.points:
                path.lineTo(p)
            if self.isClosed():
                path.lineTo(self.points[0])
        self._paint_path = path
        self._path_dirty = False

    def boundingRect(self):
        """Return the axis-aligned bounding rect of the polygon outline.

        Uses the cached path to avoid O(K) recomputation on every call.
        """
        if self._path_dirty or self._paint_path is None:
            self._rebuild_paint_path()
        return self._paint_path.boundingRect()

    # -- point-mutating overrides (all invalidate the cache) ------------

    def close(self):
        self._closed = True
        self._path_dirty = True

    def reachMaxPoints(self):
        """Segmentation polygons are never capped."""
        return False

    def addPoint(self, point):
        """Append a vertex unconditionally (no 4-point cap)."""
        self.points.append(point)
        self._invalidate_path()

    def popPoint(self):
        if self.points:
            result = self.points.pop()
            self._invalidate_path()
            return result
        return None

    def moveBy(self, offset):
        self.points = [p + offset for p in self.points]
        self._invalidate_path()
        self.updateOBBInfo()

    def moveVertexBy(self, i, offset):
        self.points[i] = self.points[i] + offset
        self._invalidate_path()
        self.updateOBBInfo()

    def rotateBy(self, angle, pixmap_width, pixmap_height):
        # Base Shape.rotateBy mutates self.points in place without going
        # through moveBy/moveVertexBy, so the cached outline/fill path must
        # be invalidated here too — otherwise only the vertex markers (drawn
        # straight from self.points) redraw during a rotate drag, while the
        # outline/fill stay stuck at the pre-rotation orientation until the
        # shape is reloaded (e.g. next/prev image).
        super().rotateBy(angle, pixmap_width, pixmap_height)
        self._invalidate_path()

    def nearestEdge(self, point, max_dist):
        """Return ``(edge_index, projected_point)`` for the closest polygon edge,
        or ``(None, None)`` when no edge is within *max_dist* image-pixels.

        *edge_index* is the index of the first vertex of the edge, so the edge
        runs from ``points[edge_index]`` to ``points[(edge_index+1) % n]``.
        *projected_point* is the closest point on that edge to *point*.
        """
        import math as _math

        n = len(self.points)
        if n < 2:
            return None, None
        best_dist = max_dist
        best_idx = None
        best_proj = None
        for i in range(n):
            a = self.points[i]
            b = self.points[(i + 1) % n]
            dx, dy = b.x() - a.x(), b.y() - a.y()
            seg_sq = dx * dx + dy * dy
            if seg_sq < 1e-10:
                continue
            t = max(0.0, min(1.0, ((point.x() - a.x()) * dx + (point.y() - a.y()) * dy) / seg_sq))
            proj = QPointF(a.x() + t * dx, a.y() + t * dy)
            ex, ey = point.x() - proj.x(), point.y() - proj.y()
            dist = _math.sqrt(ex * ex + ey * ey)
            if dist < best_dist:
                best_dist = dist
                best_idx = i
                best_proj = proj
        return best_idx, best_proj

    def insertVertex(self, edge_index, point):
        """Insert *point* between ``points[edge_index]`` and the next vertex."""
        self.points.insert(edge_index + 1, point)
        self._invalidate_path()
        self.updateOBBInfo()

    def deleteVertex(self, index):
        """Remove the vertex at *index*.  Raises ValueError when < 3 would remain."""
        if len(self.points) <= 3:
            raise ValueError("Cannot delete vertex: polygon must have at least 3 vertices.")
        del self.points[index]
        self._invalidate_path()
        self.updateOBBInfo()

    def updateOBBInfo(self):
        """Compute centroid as representative origin; skip OBB math."""
        if self.points:
            n = len(self.points)
            self.origin[0] = sum(p.x() for p in self.points) / n
            self.origin[1] = sum(p.y() for p in self.points) / n

    def copy(self):
        shape = SegmentationShape(self.label)
        shape.points = [QPointF(p.x(), p.y()) for p in self.points]
        shape.origin = list(self.origin)
        shape.fill = self.fill
        shape.selected = self.selected
        shape._closed = self._closed
        shape.modified = self.modified
        # _paint_path and cache fields are reset by __init__; will be rebuilt
        # on first paint() call for the copy.
        if self.line_color != Shape.line_color:
            shape.line_color = self.line_color
        if self.fill_color != Shape.fill_color:
            shape.fill_color = self.fill_color
        return shape

    def paint(self, painter, overlapping_set=None):
        if not self.points:
            return

        # --- Outline ---
        # Outline color & style:
        # - selected: blue solid
        # - in overlapping set (not selected): blue dashed
        # - normal: default color, solid
        if overlapping_set is None:
            overlapping_set = set()

        if self.selected:
            color = self.select_line_color
            line_style = Qt.SolidLine
        elif self in overlapping_set:
            color = self.select_line_color
            line_style = Qt.DashLine
        else:
            color = self.line_color
            line_style = Qt.SolidLine

        pen = QPen(color)
        pen.setWidth(2)
        pen.setStyle(line_style)
        pen.setCosmetic(True)
        painter.setPen(pen)

        # Reuse cached path – rebuild only when points have changed (O(1) common case).
        if self._path_dirty or self._paint_path is None:
            self._rebuild_paint_path()
        line_path = self._paint_path

        painter.drawPath(line_path)

        # Vertex markers are only drawn for the *selected* shape.
        # For complex polygons with hundreds/thousands of vertices drawing a
        # marker per vertex on every unselected shape would add thousands of
        # QPainterPath ellipses per frame.  Selection is the only state where
        # the user actually needs to see/interact with individual vertices.
        if self.selected:
            vrtx_path = QPainterPath()
            for i in range(len(self.points)):
                self.drawVertex(vrtx_path, i)
            painter.drawPath(vrtx_path)
            painter.fillPath(vrtx_path, self.vertex_fill_color)

        # --- Label badge ---
        if self.paintLabel and self.label:
            self._paintLabel(painter)

        # --- Semi-transparent fill (always visible for segmentation) ---
        base = self.select_fill_color if self.selected else self.fill_color
        alpha = self._FILL_ALPHA_SEL if self.selected else self._FILL_ALPHA
        fill = QColor(base.red(), base.green(), base.blue(), alpha)
        painter.fillPath(line_path, fill)

    def _paintLabel(self, painter):
        """Render the class-label badge above the polygon (same style as base Shape)."""
        font = QFont()
        # Constant on-screen size regardless of zoom or image resolution (not image pixels)
        font.setPixelSize(max(1, int(round(LABEL_FONT_SCREEN_PX / self.scale))))
        font.setBold(True)
        painter.setFont(font)

        display_text = self.label + self._area_label_suffix()
        fm = painter.fontMetrics()
        br = fm.boundingRect(display_text)
        pad = max(2, int(round(LABEL_PADDING_SCREEN_PX / self.scale)))

        # Topmost point cached; recomputed only when points change.
        if self._top_point_cache is None:
            self._top_point_cache = min(self.points, key=lambda p: p.y())
        top_point = self._top_point_cache
        anchor_x = top_point.x() - br.width() / 2 - br.x()
        anchor_y = top_point.y() - pad - abs(br.y()) - pad
        if anchor_y - br.height() - pad < 0:
            anchor_y = top_point.y() + fm.ascent() + pad * 2

        bg_rect = QRectF(
            anchor_x + br.x() - pad,
            anchor_y + br.y() - pad,
            br.width() + pad * 2,
            br.height() + pad * 2,
        )
        self._label_bg_rect = bg_rect  # cache for hit-testing in canvas
        if self.selected:
            sel = self.select_line_color
            bg_color = QColor(sel.red(), sel.green(), sel.blue(), 210)
        else:
            base_color = generateColorByText(self.label)
            bg_color = QColor(base_color.red(), base_color.green(), base_color.blue(), 180)
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(bg_color)
        painter.drawRoundedRect(bg_rect, 2, 2)
        painter.restore()
        painter.setPen(QColor(255, 255, 255) if self.selected else QColor(20, 20, 20))
        painter.drawText(int(anchor_x), int(anchor_y), display_text)
