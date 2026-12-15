import math
import os

from PyQt5.QtGui import *
from PyQt5.QtCore import *
from PyQt5.QtWidgets import *

from gui.shape import Shape, SegmentationShape
from gui.lib import distance, polygon_area_px, polyline_length, format_area_m2

CURSOR_DEFAULT = Qt.ArrowCursor
CURSOR_POINT = Qt.PointingHandCursor
CURSOR_DRAW = Qt.CrossCursor
CURSOR_MOVE = Qt.ClosedHandCursor
CURSOR_GRAB = Qt.OpenHandCursor
CURSOR_CROSS = Qt.CrossCursor

# class Canvas(QGLWidget):


class Canvas(QWidget):
    zoomRequest = pyqtSignal(int)
    scrollRequest = pyqtSignal(int, int)
    newShape = pyqtSignal()
    selectionChanged = pyqtSignal(bool)
    shapeMoved = pyqtSignal()
    drawingPolygon = pyqtSignal(bool)
    navigateLabel = pyqtSignal(int)  # -1 = previous, +1 = next
    measureValueChanged = pyqtSignal(str)  # live/finished measurement readout text

    CREATE, EDIT = list(range(2))

    epsilon = 11.0
    # Freehand sampling / simplification tuning
    _FREEHAND_MIN_DIST = 3.0  # min image-px gap between consecutive sampled points
    _FREEHAND_EPSILON = 4.0  # Ramer-Douglas-Peucker epsilon (image pixels)
    _FREEHAND_THRESHOLD = 5  # min sampled points to register as a drag (not a click)

    def __init__(self, *args, **kwargs):
        # Extract main_window reference if provided
        self.main_window = kwargs.pop("main_window", None)
        super(Canvas, self).__init__(*args, **kwargs)
        # Initialise local state.
        self.mode = self.EDIT
        self.shapes = []
        self.current = None
        self.selectedShape = None  # save the selected shape here
        self.selectedShapeCopy = None
        self.drawingLineColor = QColor(0, 0, 255)
        self.drawingRectColor = QColor(0, 0, 255)
        self.line = Shape(line_color=self.drawingLineColor)
        self.prevPoint = QPointF()
        self.offsets = QPointF(), QPointF()
        self.scale = 1.0
        self.pixmap = QPixmap()
        self.visible = {}
        self._hideBackround = False
        self.hideBackround = False
        self.hShape = None
        self.hVertex = None
        # Edge highlight for polygon add-vertex feedback (segmentation shapes only)
        self.hEdge = None  # edge index (first vertex of the edge)
        self.hEdgeShape = None  # shape that owns the highlighted edge
        self.hEdgePoint = None  # QPointF projected onto the edge
        self._painter = QPainter()
        self._cursor = CURSOR_DEFAULT
        # Menus:
        self.menus = (QMenu(), QMenu())
        # Set widget options.
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.WheelFocus)
        self.drawSquare = False
        # Edge drawing mode (Shift+click → click → click defines an OBB by edge + perpendicular)
        self.edgeDrawing = False  # True when two-step edge drawing is in progress
        self.edgeStep = 0  # 1 = dragging P2, 2 = dragging width
        self.edgeP1 = None  # First anchor point
        self.edgeP2 = None  # End of first edge
        # Drawing mode: 'obb' creates 4-corner boxes; 'segmentation' creates free polygons
        self.drawingMode = "obb"
        # Freehand segmentation drawing state
        self._freehandDrawing = False  # True while LMB is held in freehand seg mode
        self._freehandPoints = []  # Raw sampled image-space positions
        # Panning state
        self.panMode = False
        self.panStartPos = QPointF()
        # Brush segmentation tool state
        self._brushMask = None  # QImage (ARGB32) accumulating painted areas, or None
        self._brushSize = 20  # paint circle radius in image pixels
        self._brushEpsilon = 1.0  # approxPolyDP simplification (% of perimeter)
        self._brushDrawing = False  # True while LMB held in brush mode
        self._brushErasing = False  # True while RMB held in brush mode
        # General cursor tracking for tool overlays
        self._lastMousePos = QPointF()
        # Floating viewport overlay labels (lazy-created in _ensure_overlays)
        self._overlay_channel = None
        self._overlay_mode = None
        # Undo/redo: snapshot taken at the start of a drag so we can record
        # the full before→after when the mouse is released.
        self._dragBeforeSnapshot = None  # ShapeSnapshot | None
        # Select sub-mode: True = vertices interactive, False = object-only
        self.vertex_edit_mode = True
        # Tab-cycling through overlapping shapes.
        # Reset whenever the user clicks somewhere new; Tab advances the index.
        self._tabCyclePos = None  # QPointF image-coords of last LMB click
        self._tabCycleShapes = []  # ordered list of shapes under that point
        self._tabCycleIndex = -1  # which shape in the cycle is currently selected
        # Visual hint: all overlapping shapes at the click position get blue outline
        # (not just the selected one), so the user can see the full stack.
        self._overlappingShapes = set()  # shapes to render with select_line_color
        # Measure tool state — fully independent of shape drawing/editing.
        # While `measuring` is True, mouse/keyboard input is exclusively routed
        # to the measurement handlers (see setMeasuring()) and never reaches
        # shape selection, editing or creation code.
        self.measuring = False
        self.measureType = "length"  # 'length' (multiline) or 'area' (polygon)
        self._measurePoints = []  # in-progress measurement vertices (image coords)
        self._measurements = []  # finished measurements: {'type', 'points', 'value'}

    def setDrawingColor(self, qColor):
        self.drawingLineColor = qColor
        self.drawingRectColor = qColor

    # ------------------------------------------------------------------
    # Floating viewport overlay labels (channel name + annotation mode)
    # ------------------------------------------------------------------

    def _ensure_overlays(self):
        """Lazily create two floating QLabel overlays on the scroll-area viewport."""
        if self._overlay_channel is not None:
            return
        if not (self.main_window and hasattr(self.main_window, "scrollArea")):
            return

        vp = self.main_window.scrollArea.viewport()
        font = QFont()
        font.setBold(True)
        font.setPointSize(12)
        style = "background-color: rgba(0,0,0,180); color: white; " "padding: 4px 6px;"

        self._overlay_channel = QLabel(vp)
        self._overlay_channel.setFont(font)
        self._overlay_channel.setStyleSheet(style)
        self._overlay_channel.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._overlay_channel.raise_()
        self._overlay_channel.show()

        self._overlay_mode = QLabel(vp)
        self._overlay_mode.setFont(font)
        self._overlay_mode.setStyleSheet(style)
        self._overlay_mode.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._overlay_mode.raise_()
        self._overlay_mode.show()

        # Reposition on scroll or viewport resize
        sa = self.main_window.scrollArea
        sa.horizontalScrollBar().valueChanged.connect(self._reposition_overlays)
        sa.verticalScrollBar().valueChanged.connect(self._reposition_overlays)
        vp.installEventFilter(self)

    def eventFilter(self, obj, event):
        """Reposition overlay labels when the viewport is resized."""
        if event.type() == QEvent.Resize:
            if (
                self.main_window
                and hasattr(self.main_window, "scrollArea")
                and obj is self.main_window.scrollArea.viewport()
            ):
                self._reposition_overlays()
        return super().eventFilter(obj, event)

    def _reposition_overlays(self, *_):
        """Move overlay labels to their fixed corners of the viewport."""
        if self._overlay_channel is None or self._overlay_mode is None:
            return
        if not (self.main_window and hasattr(self.main_window, "scrollArea")):
            return
        vp = self.main_window.scrollArea.viewport()
        vp_h = vp.height()

        # Top-left: channel name
        self._overlay_channel.adjustSize()
        self._overlay_channel.move(10, 10)
        self._overlay_channel.raise_()

        # Bottom-left: annotation mode
        self._overlay_mode.adjustSize()
        self._overlay_mode.move(10, vp_h - self._overlay_mode.height() - 10)
        self._overlay_mode.raise_()

    def _update_overlays(self):
        """Refresh overlay label text and position."""
        self._ensure_overlays()
        if self._overlay_channel is None:
            return

        # Channel name (top-left) with image counter on second line
        ch_name = ""
        if self.main_window and hasattr(self.main_window, "getCurrentChannelName"):
            ch_name = self.main_window.getCurrentChannelName() or ""
        if ch_name:
            # Build image counter  "current / total"
            counter = ""
            if (
                self.main_window
                and hasattr(self.main_window, "mImgList")
                and hasattr(self.main_window, "filePath")
            ):
                img_list = self.main_window.mImgList
                fp = self.main_window.filePath
                if img_list and fp:
                    fp_base = os.path.basename(fp)
                    try:
                        # Match by basename so secondary-channel paths still resolve
                        idx = next(
                            i + 1 for i, p in enumerate(img_list) if os.path.basename(p) == fp_base
                        )
                    except StopIteration:
                        idx = 0
                    total = len(img_list)
                    counter = f"{idx}&nbsp;/&nbsp;{total}"
            if counter:
                html = (
                    f'<span style="font-size:13pt;font-weight:bold">{ch_name}</span>'
                    f'<br><span style="font-size:9pt;font-weight:normal">{counter}</span>'
                )
                self._overlay_channel.setTextFormat(Qt.RichText)
                self._overlay_channel.setText(html)
            else:
                self._overlay_channel.setTextFormat(Qt.PlainText)
                self._overlay_channel.setText(ch_name)
            self._overlay_channel.setVisible(True)
        else:
            self._overlay_channel.setVisible(False)

        # Mode label (bottom-left): shows OBB / SEG only when a project is open
        project_type = "OBB"
        proj = None
        if self.main_window:
            proj = getattr(self.main_window, "current_project", None)
            if proj and getattr(proj, "label_type", "obb") == "segmentation":
                project_type = "SEG"
        if proj is not None:
            self._overlay_mode.setText(project_type)
            self._overlay_mode.setVisible(True)
        else:
            self._overlay_mode.setVisible(False)

        self._reposition_overlays()

    def enterEvent(self, ev):
        self.overrideCursor(self._cursor)

    def leaveEvent(self, ev):
        self.restoreCursor()

    def focusOutEvent(self, ev):
        self.restoreCursor()

    def isVisible(self, shape):
        return self.visible.get(shape, True)

    def drawing(self):
        return self.mode == self.CREATE

    def editing(self):
        return self.mode == self.EDIT

    def setEditing(self, value=True):
        self.mode = self.EDIT if value else self.CREATE
        if not value:  # Create
            self.unHighlight()
            self.deSelectShape()
        else:  # Switching to edit mode — cancel any in-progress drawing
            self._freehandDrawing = False
            self._freehandPoints = []
            self._brushMask = None
            self._brushDrawing = False
            self._brushErasing = False
        self.prevPoint = QPointF()
        self.repaint()

    def setDrawingMode(self, mode):
        """Switch active drawing mode.

        Parameters
        ----------
        mode : str  – ``'obb'`` for 4-corner oriented boxes,
                      ``'segmentation'`` for free polygons (click-vertex or freehand drag),
                      ``'freehand'`` for freehand-only polygon drawing (drag only),
                      ``'brush'`` for brush-mask → polygon,
                      ``'grabcut'`` for rectangle → auto-segment.
        """
        assert mode in (
            "obb",
            "segmentation",
            "freehand",
            "brush",
            "grabcut",
            "sam2",
        ), f"Unknown drawing mode: {mode}"
        self.drawingMode = mode
        # Cancel any in-progress shape or tool state when the mode changes
        self._freehandDrawing = False
        self._freehandPoints = []
        self._brushMask = None
        self._brushDrawing = False
        self._brushErasing = False
        # Leaving the Measure tool for a real drawing/select mode discards it.
        if self.measuring:
            self.setMeasuring(False)
        if self.current is not None:
            self.current = None
            self.drawingPolygon.emit(False)
            self.update()

    def setMeasuring(self, enabled, measure_type="length"):
        """Enable/disable the standalone length/area Measure tool.

        While active, canvas input is handled exclusively by the
        ``_measure*`` methods — no shape selection, editing, panning or
        context menus are reachable (see the guards at the top of the mouse
        and keyboard event handlers).
        """
        self.measuring = enabled
        self._measurePoints = []
        if enabled:
            assert measure_type in ("length", "area")
            self.measureType = measure_type
            self.unHighlight()
            self.deSelectShape()
            self.panMode = False
        else:
            self._measurements = []
            self.measureValueChanged.emit("")
            self.restoreCursor()
        self.update()

    def setMeasureType(self, measure_type):
        """Switch between 'length' (multiline) and 'area' (polygon) while active."""
        assert measure_type in ("length", "area")
        self.measureType = measure_type
        self._measurePoints = []  # discard in-progress vertices; keep finished measurements
        self.measureValueChanged.emit("")
        self.update()

    def clearMeasurements(self):
        """Discard all finished measurements and any in-progress one."""
        self._measurePoints = []
        self._measurements = []
        self.measureValueChanged.emit("")
        self.update()

    def _measurePixelSize(self):
        """(pixel_width, pixel_height) in ground meters, or (None, None) if unknown."""
        if self.main_window and hasattr(self.main_window, "get_geo_pixel_size"):
            return self.main_window.get_geo_pixel_size()
        return None, None

    def _measureLengthValue(self, points):
        """Ground length in meters (or pixel length, when no geo info is available)."""
        pw, ph = self._measurePixelSize()
        if pw and ph:
            scaled = [QPointF(pt.x() * pw, pt.y() * ph) for pt in points]
            return polyline_length(scaled), True
        return polyline_length(points), False

    def _measureAreaValue(self, points):
        """Ground area in square meters (or pixel\u00b2 area, when no geo info is available)."""
        pw, ph = self._measurePixelSize()
        area_px = polygon_area_px(points)
        if pw and ph:
            return area_px * pw * ph, True
        return area_px, False

    @staticmethod
    def _formatMeasureLength(value, is_ground_units):
        if is_ground_units:
            if value >= 1000:
                return f"{value / 1000:.3f} km"
            return f"{value:.2f} m"
        return f"{value:.1f} px"

    @staticmethod
    def _formatMeasureArea(value, is_ground_units):
        if is_ground_units:
            return format_area_m2(value)
        return f"{round(value)} px\u00b2"

    def _measureLiveText(self, extra_point=None):
        """Readout text for the in-progress measurement, optionally including the
        current cursor position (*extra_point*) as if it were the next vertex."""
        pts = list(self._measurePoints)
        if extra_point is not None:
            pts.append(extra_point)
        if self.measureType == "length":
            if len(pts) < 2:
                return ""
            value, is_ground = self._measureLengthValue(pts)
            return self._formatMeasureLength(value, is_ground)
        else:
            if len(pts) < 3:
                return ""
            value, is_ground = self._measureAreaValue(pts)
            return self._formatMeasureArea(value, is_ground)

    def _finalizeMeasurement(self):
        """Commit the in-progress measurement (if valid) to the finished list."""
        pts = self._measurePoints
        min_points = 2 if self.measureType == "length" else 3
        if len(pts) >= min_points:
            if self.measureType == "length":
                value, is_ground = self._measureLengthValue(pts)
                text = self._formatMeasureLength(value, is_ground)
            else:
                value, is_ground = self._measureAreaValue(pts)
                text = self._formatMeasureArea(value, is_ground)
            self._measurements.append(
                {"type": self.measureType, "points": list(pts), "text": text}
            )
            self.measureValueChanged.emit(text)
        self._measurePoints = []
        self.update()

    def _measureMousePress(self, ev):
        if ev.button() == Qt.LeftButton:
            pos = self.transformPos(ev.pos())
            if self.pixmap is not None and self.outOfPixmap(pos):
                # Clamp to the image bounds (simpler/more robust here than
                # intersectionPoint(), which assumes a line actually crossing
                # the pixmap rectangle and can fail to find an edge otherwise).
                pos = QPointF(
                    min(max(pos.x(), 0.0), self.pixmap.width()),
                    min(max(pos.y(), 0.0), self.pixmap.height()),
                )
            if (
                self.measureType == "area"
                and len(self._measurePoints) > 2
                and self.closeEnough(pos, self._measurePoints[0])
            ):
                self._finalizeMeasurement()
                return
            self._measurePoints.append(pos)
            self.measureValueChanged.emit(self._measureLiveText())
            self.update()
        elif ev.button() == Qt.RightButton:
            # Cancel the in-progress measurement without leaving the tool
            self._measurePoints = []
            self.measureValueChanged.emit("")
            self.update()

    def _measureMouseMove(self, pos):
        if self._measurePoints:
            self.measureValueChanged.emit(self._measureLiveText(extra_point=pos))
        self.overrideCursor(CURSOR_DRAW)
        self.update()

    def _measureMouseDoubleClick(self):
        # The preceding mousePressEvent already appended a vertex at the
        # double-click position; drop it before finalising (same convention
        # used for closing freehand/segmentation polygons elsewhere).
        if len(self._measurePoints) > 1:
            self._measurePoints.pop()
        self._finalizeMeasurement()

    def _measureKeyPress(self, ev):
        key = ev.key()
        if key == Qt.Key_Escape:
            if self._measurePoints:
                self._measurePoints = []
                self.measureValueChanged.emit("")
                self.update()
            elif self.main_window:
                self.main_window.setEditMode()
        elif key == Qt.Key_Return:
            self._finalizeMeasurement()

    def _paintMeasurements(self, painter):
        """Render finished measurements and the in-progress one (multiline/polygon)."""
        measure_color = QColor(255, 140, 0)  # orange — visually distinct from annotation shapes
        vertex_r = max(3.0, 4.0 / self.scale)

        def _draw_label(text, anchor):
            if not text:
                return
            font = painter.font()
            font.setPixelSize(max(1, int(round(13 / self.scale))))
            font.setBold(True)
            painter.setFont(font)
            fm = painter.fontMetrics()
            br = fm.boundingRect(text)
            pad = max(2, int(round(3 / self.scale)))
            bg_rect = QRectF(
                anchor.x() - br.width() / 2 - pad,
                anchor.y() - br.height() - pad * 2,
                br.width() + pad * 2,
                br.height() + pad * 2,
            )
            painter.save()
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 140, 0, 210))
            painter.drawRoundedRect(bg_rect, 2, 2)
            painter.setPen(QColor(20, 20, 20))
            painter.drawText(int(bg_rect.x() + pad), int(bg_rect.y() + pad + fm.ascent()), text)
            painter.restore()

        def _draw_polyline(points, closed):
            if len(points) < 2:
                return
            path = QPainterPath()
            path.moveTo(points[0])
            for pt in points[1:]:
                path.lineTo(pt)
            if closed:
                path.lineTo(points[0])
            pen = QPen(measure_color)
            pen.setWidth(2)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawPath(path)
            vrtx_path = QPainterPath()
            for pt in points:
                vrtx_path.addEllipse(pt, vertex_r, vertex_r)
            painter.fillPath(vrtx_path, measure_color)

        # Finished measurements
        for m in self._measurements:
            pts = m["points"]
            closed = m["type"] == "area"
            _draw_polyline(pts, closed)
            if closed and len(pts) >= 3:
                fill = QColor(measure_color.red(), measure_color.green(), measure_color.blue(), 45)
                path = QPainterPath()
                path.moveTo(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                path.lineTo(pts[0])
                painter.fillPath(path, fill)
                anchor = QPointF(
                    sum(pt.x() for pt in pts) / len(pts), sum(pt.y() for pt in pts) / len(pts)
                )
            else:
                anchor = pts[len(pts) // 2]
            _draw_label(m["text"], anchor)

        # In-progress measurement
        if self.measuring and self._measurePoints:
            pts = list(self._measurePoints)
            _draw_polyline(pts, closed=False)
            cursor = self._lastMousePos
            if cursor is not None and not cursor.isNull():
                preview_pen = QPen(measure_color)
                preview_pen.setWidth(2)
                preview_pen.setStyle(Qt.DashLine)
                preview_pen.setCosmetic(True)
                painter.setPen(preview_pen)
                painter.drawLine(pts[-1], cursor)
                if self.measureType == "area" and len(pts) >= 2:
                    painter.drawLine(cursor, pts[0])
                live_text = self._measureLiveText(extra_point=cursor)
                if live_text:
                    _draw_label(live_text, cursor)

    def _isSegProject(self):
        """True when the open project's label type is segmentation (SEG)."""
        proj = getattr(self.main_window, "current_project", None) if self.main_window else None
        return bool(proj and getattr(proj, "label_type", "obb") == "segmentation")

    def _newRectShape(self):
        """New shape for a drawn rectangle — polygon for SEG projects, OBB otherwise."""
        return SegmentationShape() if self._isSegProject() else Shape()

    def unHighlight(self):
        if self.hShape:
            self.hShape.highlightClear()
        self.hVertex = self.hShape = None
        self.hEdge = self.hEdgeShape = self.hEdgePoint = None

    def selectedVertex(self):
        return self.hVertex is not None

    def transformPos(self, point):
        """Convert from widget-space coordinates to image-space coordinates."""
        return point / self.scale - self.offsetToCenter()

    def mouseMoveEvent(self, ev):
        """Update line with last point and current coordinates."""
        pos = self.transformPos(ev.pos())
        self._lastMousePos = pos  # used by brush cursor overlay

        # Update coordinates in status bar if image is opened
        window = self.parent().window()
        if window.filePath is not None:
            self.parent().window().labelCoordinates.setText("X: %d; Y: %d" % (pos.x(), pos.y()))

        if self.measuring:
            self._measureMouseMove(pos)
            return

        # Polygon drawing.
        if self.drawing():
            self.overrideCursor(CURSOR_DRAW)
            if self.edgeDrawing:
                self._updateEdgePreview(pos)
                return
            # Freehand collection: LMB held while in freehand seg drawing mode
            if self._freehandDrawing and (Qt.LeftButton & ev.buttons()):
                if not self.outOfPixmap(pos):
                    last = self._freehandPoints[-1] if self._freehandPoints else None
                    if last is None or distance(pos - last) >= self._FREEHAND_MIN_DIST:
                        self._freehandPoints.append(pos)
                self.repaint()
                return
            # Brush mode: paint or erase the mask on LMB/RMB drag
            if self.drawingMode == "brush":
                if self._brushDrawing and (Qt.LeftButton & ev.buttons()):
                    if not self.outOfPixmap(pos):
                        self._paintBrush(pos, erase=False)
                    return
                if self._brushErasing and (Qt.RightButton & ev.buttons()):
                    if not self.outOfPixmap(pos):
                        self._paintBrush(pos, erase=True)
                    return
                self.repaint()  # keep brush-cursor circle refreshed
                return
            if self.current:
                color = self.drawingLineColor
                if self.outOfPixmap(pos):
                    # Don't allow the user to draw outside the pixmap.
                    # Project the point to the pixmap's edges.
                    pos = self.intersectionPoint(self.current[-1], pos)
                elif len(self.current) > 1 and self.closeEnough(pos, self.current[0]):
                    # Attract line to starting point and colorise to alert the
                    # user:
                    pos = self.current[0]
                    color = self.current.line_color
                    self.overrideCursor(CURSOR_POINT)
                    self.current.highlightVertex(0, Shape.NEAR_VERTEX)

                if self.drawSquare:
                    initPos = self.current[0]
                    minX = initPos.x()
                    minY = initPos.y()
                    min_size = min(abs(pos.x() - minX), abs(pos.y() - minY))
                    directionX = -1 if pos.x() - minX < 0 else 1
                    directionY = -1 if pos.y() - minY < 0 else 1
                    self.line[1] = QPointF(
                        minX + directionX * min_size, minY + directionY * min_size
                    )
                else:
                    self.line[1] = pos

                self.line.line_color = color
                self.prevPoint = QPointF()
                self.current.highlightClear()
            else:
                self.prevPoint = pos
            self.repaint()
            return

        # Polygon/Vertex moving or rotation.
        if (
            Qt.LeftButton & ev.buttons()
        ):  # ev.buttons is mouse buttons mask (https://doc.qt.io/qt-5/qt.html#MouseButton-enum)
            # Handle panning mode (dragging background)
            if self.panMode:
                # Work in widget coordinates (screen pixels) not transformed coordinates
                delta = ev.pos() - self.panStartPos
                # For panning, we want direct 1:1 movement, so we directly adjust scrollbars
                # Dragging right should move view right (shows content to the left), so we subtract delta
                if self.main_window and (delta.x() != 0 or delta.y() != 0):
                    h_bar = self.main_window.scrollBars[Qt.Horizontal]
                    v_bar = self.main_window.scrollBars[Qt.Vertical]

                    # Update scrollbar values directly for smooth panning
                    h_bar.setValue(h_bar.value() - int(delta.x()))
                    v_bar.setValue(v_bar.value() - int(delta.y()))

                self.panStartPos = ev.pos()
                return
            elif self.selectedVertex():
                self.boundedMoveVertex(pos, ev.modifiers())
                self.shapeMoved.emit()
                self.repaint()
            elif self.selectedShape and self.prevPoint:
                self.overrideCursor(CURSOR_MOVE)
                self.boundedMoveShape(self.selectedShape, pos)
                self.shapeMoved.emit()
                self.repaint()
            return
        elif (
            Qt.RightButton & ev.buttons()
        ):  # ev.buttons is mouse buttons mask (https://doc.qt.io/qt-5/qt.html#MouseButton-enum)
            # Rotation is only available in Object sub-mode — Vertices sub-mode
            # reserves RMB for the add/delete-vertex context menu.
            if self.selectedVertex() and not self.vertex_edit_mode:
                self.overrideCursor(CURSOR_CROSS)
                self.rotateVertex(pos)
                self.shapeMoved.emit()
                self.repaint()
            return

        # Polygon copy moving.
        if Qt.RightButton & ev.buttons():
            if self.selectedShapeCopy and self.prevPoint:
                self.overrideCursor(CURSOR_MOVE)
                self.boundedMoveShape(self.selectedShapeCopy, pos)
                self.repaint()
            elif self.selectedShape:
                self.selectedShapeCopy = self.selectedShape.copy()
                self.repaint()
            return

        # Just hovering over the canvas, 2 posibilities:
        # - Highlight shapes
        # - Highlight vertex
        # Update shape/vertex fill and tooltip value accordingly.
        self.setToolTip("Image")

        # Scale epsilon by inverse of scale to maintain constant screen-space size
        # This ensures vertex hit detection works consistently at all zoom levels
        scaled_epsilon = self.epsilon / self.scale

        for shape in reversed([s for s in self.shapes if self.isVisible(s)]):
            # Look for a nearby vertex to highlight. If that fails,
            # check if we happen to be inside a shape.
            # Vertex detection runs in both sub-modes: Object mode uses the
            # grabbed vertex to scale/rotate the whole shape, Vertices mode
            # (segmentation only) uses it to reshape the polygon.
            index = shape.nearestVertex(pos, scaled_epsilon)
            if index is not None:
                if self.selectedVertex():
                    self.hShape.highlightClear()
                self.hVertex, self.hShape = index, shape
                self.hEdge = self.hEdgeShape = self.hEdgePoint = None
                shape.highlightVertex(index, shape.MOVE_VERTEX)
                self.overrideCursor(CURSOR_POINT)
                if self.vertex_edit_mode:
                    self.setToolTip("Left Click & Drag point to move. Right-click to delete.")
                else:
                    self.setToolTip(
                        "Left Click & Drag to scale (Ctrl: symmetric). "
                        "Right Click & Drag to rotate."
                    )
                self.setStatusTip(self.toolTip())
                self.update()
                break
            # Check edge proximity for segmentation shapes (add-vertex feedback)
            elif self.vertex_edit_mode and getattr(shape, "shape_type", "obb") == "segmentation":
                edge_idx, edge_pt = shape.nearestEdge(pos, scaled_epsilon)
                if edge_idx is not None:
                    if self.selectedVertex():
                        self.hShape.highlightClear()
                    self.hVertex, self.hShape = None, None
                    self.hEdge, self.hEdgeShape, self.hEdgePoint = edge_idx, shape, edge_pt
                    self.overrideCursor(CURSOR_POINT)
                    self.setToolTip("Right-click to add a vertex here.")
                    self.setStatusTip(self.toolTip())
                    self.update()
                    break
                elif shape.containsPoint(pos):
                    if self.selectedVertex():
                        self.hShape.highlightClear()
                    self.hVertex, self.hShape = None, shape
                    self.hEdge = self.hEdgeShape = self.hEdgePoint = None
                    self.setToolTip(
                        "Click & Drag to move shape '%s'. Right Click points to rotate."
                        % shape.label
                    )
                    self.setStatusTip(self.toolTip())
                    self.overrideCursor(CURSOR_GRAB)
                    self.update()
                    break
            elif shape.containsPoint(pos):
                if self.selectedVertex():
                    self.hShape.highlightClear()
                self.hVertex, self.hShape = None, shape
                self.hEdge = self.hEdgeShape = self.hEdgePoint = None
                self.setToolTip(
                    "Click & Drag to move shape '%s'. Right Click points to rotate." % shape.label
                )
                self.setStatusTip(self.toolTip())
                self.overrideCursor(CURSOR_GRAB)
                self.update()
                break
        else:  # Nothing found, clear highlights, reset state.
            if self.hShape:
                self.hShape.highlightClear()
                self.update()
            self.hVertex, self.hShape = None, None
            self.hEdge = self.hEdgeShape = self.hEdgePoint = None
            self.overrideCursor(CURSOR_DEFAULT)

    def mousePressEvent(self, ev):
        if self.measuring:
            self._measureMousePress(ev)
            return
        pos = self.transformPos(ev.pos())

        if ev.button() == Qt.LeftButton:
            if self.drawing():
                if (
                    ev.modifiers() & Qt.ShiftModifier
                    and not self.edgeDrawing
                    and self.current is None
                    and self.drawingMode in ("obb", "grabcut", "sam2")
                ):
                    self._startEdgeDrawing(pos)
                elif self.edgeDrawing:
                    self._handleEdgeClick(pos)
                elif self.drawingMode in ("segmentation", "freehand") and self.current is None:
                    # Start a freehand stroke; in 'segmentation' mode a short tap
                    # falls back to vertex click, in 'freehand' mode always commits
                    self._freehandDrawing = True
                    self._freehandPoints = [pos]
                    self.setHiding()
                    self.drawingPolygon.emit(True)
                    self.update()
                elif self.drawingMode == "brush":
                    self._startBrush(pos, erase=False)
                else:
                    self.handleDrawing(pos)
            else:
                # Check if clicking on a shape or background
                clicked_on_shape = False

                # Check if clicking on a vertex (Object mode: scale/rotate
                # handle; Vertices mode: drag point to reshape — segmentation only)
                if self.hVertex is not None:
                    clicked_on_shape = True
                else:
                    # Check if clicking inside a shape
                    for shape in reversed(self.shapes):
                        if self.isVisible(shape) and shape.containsPoint(pos):
                            clicked_on_shape = True
                            break

                # Check if clicking on a label badge → trigger edit
                if self.editing():
                    for shape in reversed(self.shapes):
                        if (
                            self.isVisible(shape)
                            and shape.paintLabel
                            and shape._label_bg_rect is not None
                            and shape._label_bg_rect.contains(pos)
                        ):
                            # Select shape first, then open edit dialog
                            self.selectShape(shape)
                            self.repaint()
                            if self.main_window:
                                self.main_window.editLabel()
                            return

                # If not clicking on a shape and in edit mode, deselect + start panning
                if not clicked_on_shape and self.editing():
                    self.deSelectShape()
                    self.panMode = True
                    self.panStartPos = ev.pos()  # Store screen position for panning
                    self.overrideCursor(CURSOR_MOVE)
                else:
                    # Capture before-state for undo right when drag starts
                    if self.editing():
                        target = self.hShape if self.hVertex is not None else None
                        if target is None:
                            for shape in reversed(self.shapes):
                                if self.isVisible(shape) and shape.containsPoint(pos):
                                    target = shape
                                    break
                        if target is not None:
                            from gui.history import ShapeSnapshot

                            self._dragBeforeSnapshot = ShapeSnapshot(target)
                        else:
                            self._dragBeforeSnapshot = None
                    # Normal shape selection
                    self.selectShapePoint(pos)
                    self.prevPoint = pos
                    self._resetTabCycle(pos)
                    self.repaint()
        elif ev.button() == Qt.RightButton and self.drawing() and self.drawingMode == "brush":
            self._startBrush(pos, erase=True)
        elif ev.button() == Qt.RightButton and self.editing():
            # Capture before-snapshot for RMB rotation drag (Object sub-mode).
            # Note: this also runs when RMB lands on a vertex (the normal case
            # for starting a rotation drag), unlike the old guard which only
            # fired for non-vertex clicks and silently dropped the undo snapshot.
            if self.hShape is not None:
                from gui.history import ShapeSnapshot

                self._dragBeforeSnapshot = ShapeSnapshot(self.hShape)
            self.selectShapePoint(pos)
            self.prevPoint = pos
            self.repaint()

    def mouseReleaseEvent(self, ev):
        if self.measuring:
            return
        # End panning mode
        if ev.button() == Qt.LeftButton and self.panMode:
            self.panMode = False
            self.restoreCursor()
            return

        # Brush mode: end stroke on LMB/RMB release
        if self.drawing() and self.drawingMode == "brush":
            if ev.button() == Qt.LeftButton and self._brushDrawing:
                self._brushDrawing = False
                return
            if ev.button() == Qt.RightButton and self._brushErasing:
                self._brushErasing = False
                return

        # Finalise (or discard as a single click) freehand segmentation drawing
        if ev.button() == Qt.LeftButton and self._freehandDrawing:
            self._finalizeFreehand(self.transformPos(ev.pos()))
            return

        if ev.button() == Qt.RightButton:
            # ── Overlapping shapes: show "Select shape" submenu first ──────
            if self.editing() and not self.selectedVertex():
                if self._showOverlapMenu(ev.pos()):
                    self._dragBeforeSnapshot = None
                    return
            # ── Segmentation vertex/edge editing (checked first, before the
            #    selectedVertex guard, because hovering on a seg vertex sets hVertex).
            #    Only available in Vertices sub-mode — Object mode reserves RMB
            #    for rotating the whole shape. ──
            if self.editing() and self.vertex_edit_mode and self._showSegEditMenu(ev.pos()):
                self._dragBeforeSnapshot = None
                return
            # ── Default context menu (shape copy / label actions) ──────────
            # Only show when not in the middle of an OBB vertex rotation drag.
            if not self.selectedVertex():
                menu = self.menus[bool(self.selectedShapeCopy)]
                self.restoreCursor()
                if not menu.exec_(self.mapToGlobal(ev.pos())) and self.selectedShapeCopy:
                    # Cancel the move by deleting the shadow copy.
                    self.selectedShapeCopy = None
                    self.repaint()
                self._dragBeforeSnapshot = None
            else:
                # RMB rotation drag ended — record undo command
                if self._dragBeforeSnapshot is not None and self.selectedShape is not None:
                    from gui.history import ShapeSnapshot, MoveShapeCommand

                    after = ShapeSnapshot(self.selectedShape)
                    if after.points != self._dragBeforeSnapshot.points:
                        cmd = MoveShapeCommand(self.selectedShape, self._dragBeforeSnapshot, after)
                        cmd.description = f"Rotate '{self.selectedShape.label}'"
                        if self.main_window and hasattr(self.main_window, "history"):
                            self.main_window.history.push(cmd, self.main_window)
                    self._dragBeforeSnapshot = None
        elif ev.button() == Qt.LeftButton and self.selectedShape:
            if self.selectedVertex():
                self.overrideCursor(CURSOR_POINT)
            else:
                self.overrideCursor(CURSOR_GRAB)
            # Record move command if the shape actually moved
            if self._dragBeforeSnapshot is not None and self.selectedShape is not None:
                from gui.history import ShapeSnapshot, MoveShapeCommand

                after = ShapeSnapshot(self.selectedShape)
                if after.points != self._dragBeforeSnapshot.points:
                    cmd = MoveShapeCommand(self.selectedShape, self._dragBeforeSnapshot, after)
                    if self.main_window and hasattr(self.main_window, "history"):
                        self.main_window.history.push(cmd, self.main_window)
                self._dragBeforeSnapshot = None

        elif ev.button() == Qt.LeftButton:
            pos = self.transformPos(ev.pos())
            # In segmentation/freehand mode each click is handled entirely via press;
            # the release must not add a duplicate vertex.
            if (
                self.drawing()
                and not self.edgeDrawing
                and self.drawingMode not in ("segmentation", "freehand")
            ):
                self.handleDrawing(pos)

    def endMove(self, copy=False):
        assert self.selectedShape and self.selectedShapeCopy
        shape = self.selectedShapeCopy
        # del shape.fill_color
        # del shape.line_color
        if copy:
            self.shapes.append(shape)
            self.selectedShape.selected = False
            self.selectedShape = shape
            self.repaint()
        else:
            self.selectedShape.points = [p for p in shape.points]
        self.selectedShapeCopy = None

    def handleDrawing(self, pos):
        if self.drawingMode == "segmentation":
            self._handleSegmentationDrawing(pos)
        else:
            self._handleOBBDrawing(pos)

    def _handleOBBDrawing(self, pos):
        if self.current and self.current.reachMaxPoints() is False:
            initPos = self.current[0]
            minX = initPos.x()
            minY = initPos.y()
            targetPos = self.line[1]
            maxX = targetPos.x()
            maxY = targetPos.y()

            if minX == maxX:
                maxX = maxX + 1
            if minY == maxY:
                maxY = maxY + 1

            self.current.addPoint(QPointF(maxX, minY))
            self.current.addPoint(targetPos)
            self.current.addPoint(QPointF(minX, maxY))
            self.finalise()
        elif not self.outOfPixmap(pos):
            self.current = self._newRectShape()
            self.current.addPoint(pos)
            self.line.points = [pos, pos]
            self.setHiding()
            self.drawingPolygon.emit(True)
            self.update()

    def _handleSegmentationDrawing(self, pos):
        """Click-by-click polygon drawing for segmentation mode.

        Each left-click press adds one vertex.  Enter / double-click closes
        the polygon via the existing ``keyPressEvent`` / ``mouseDoubleClickEvent``
        handlers (no changes needed there).
        """
        if self.current is not None:
            if self.outOfPixmap(pos):
                pos = self.intersectionPoint(self.current[-1], pos)
            self.current.addPoint(pos)
            # Anchor the rubber-band preview line at the newly added vertex
            self.line.points = [pos, pos]
        elif not self.outOfPixmap(pos):
            self.current = SegmentationShape()
            self.current.addPoint(pos)
            self.line.points = [pos, pos]
            self.setHiding()
            self.drawingPolygon.emit(True)
        self.update()

    def setHiding(self, enable=True):
        self._hideBackround = self.hideBackround if enable else False

    def canCloseShape(self):
        return self.drawing() and self.current and len(self.current) > 2

    def mouseDoubleClickEvent(self, ev):
        if self.measuring:
            self._measureMouseDoubleClick()
            return
        # We need at least 4 points here, since the mousePress handler
        # adds an extra one before this handler is called.
        if self.canCloseShape() and len(self.current) > 3:
            self.current.popPoint()
            self.finalise()

    def selectShape(self, shape):
        self.deSelectShape()
        shape.selected = True
        self.selectedShape = shape
        self.setHiding()

        # Move selected shape to the end of the list (draw on top)
        if shape in self.shapes:
            self.shapes.remove(shape)
            self.shapes.append(shape)

        self.selectionChanged.emit(True)
        self.update()

    def selectShapePoint(self, point):
        """Select the first shape created which contains this point."""
        self.deSelectShape()
        if self.selectedVertex():  # A vertex is marked for selection.
            index, shape = self.hVertex, self.hShape
            shape.highlightVertex(index, shape.MOVE_VERTEX)
            self.selectShape(shape)
            return
        for shape in reversed(self.shapes):
            if self.isVisible(shape) and shape.containsPoint(point):
                self.selectShape(shape)
                self.calculateOffsets(shape, point)
                return

    def calculateOffsets(self, shape, point):
        rect = shape.boundingRect()
        x1 = rect.x() - point.x()
        y1 = rect.y() - point.y()
        x2 = (rect.x() + rect.width()) - point.x()
        y2 = (rect.y() + rect.height()) - point.y()
        self.offsets = QPointF(x1, y1), QPointF(x2, y2)

    def boundedMoveVertex(self, pos, modifiers=Qt.NoModifier):
        index, shape = self.hVertex, self.hShape
        point = shape[index]
        if self.outOfPixmap(pos):
            pos = self.intersectionPoint(point, pos)

        # Vertices sub-mode (segmentation only): drag a single vertex,
        # reshaping the polygon. No scaling involved.
        if self.vertex_edit_mode and getattr(shape, "shape_type", "obb") == "segmentation":
            shape.moveVertexBy(index, pos - point)
            return

        # Object sub-mode: grabbing a vertex scales the whole shape uniformly
        # (a similarity transform — proportions are preserved), identically
        # for OBB and segmentation shapes. Ctrl anchors the scale at the
        # shape's center (symmetric); otherwise it anchors at the point
        # diagonally opposite the dragged vertex (reflected through center),
        # so that opposite point stays fixed while the shape resizes.
        center = shape.getCenter()
        if modifiers & Qt.ControlModifier:
            anchor = center
        else:
            anchor = QPointF(2 * center.x() - point.x(), 2 * center.y() - point.y())

        old_vec = QPointF(point.x() - anchor.x(), point.y() - anchor.y())
        new_vec = QPointF(pos.x() - anchor.x(), pos.y() - anchor.y())
        old_dist = math.hypot(old_vec.x(), old_vec.y())
        new_dist = math.hypot(new_vec.x(), new_vec.y())
        if old_dist <= 0.001:
            return
        scale_factor = new_dist / old_dist
        if scale_factor <= 0:
            return

        candidates = []
        for p in shape.points:
            v = QPointF(p.x() - anchor.x(), p.y() - anchor.y())
            candidates.append(
                QPointF(anchor.x() + v.x() * scale_factor, anchor.y() + v.y() * scale_factor)
            )

        # Only apply if every vertex stays within the image bounds.
        if any(self.outOfPixmap(p) for p in candidates):
            return

        for i, c in enumerate(candidates):
            shift = QPointF(c.x() - shape[i].x(), c.y() - shape[i].y())
            shape.moveVertexBy(i, shift)

    def rotateVertex(self, pos):
        if self.pixmap is None:
            return
        index, shape = self.hVertex, self.hShape
        point = shape[index]
        if self.outOfPixmap(pos):
            pos = self.intersectionPoint(point, pos)

        if not self.drawSquare:
            angle_target = math.atan2(pos.y() - shape.origin[1], pos.x() - shape.origin[0])
            angle_original = math.atan2(point.y() - shape.origin[1], point.x() - shape.origin[0])
            shape.rotateBy(
                angle_target - angle_original, self.pixmap.width(), self.pixmap.height()
            )  # Clock-wise

    def boundedMoveShape(self, shape, pos):
        if self.pixmap is None:
            return False
        if self.outOfPixmap(pos):
            return False  # No need to move
        o1 = pos + self.offsets[0]
        if self.outOfPixmap(o1):
            pos -= QPointF(min(0, o1.x()), min(0, o1.y()))
        o2 = pos + self.offsets[1]
        if self.outOfPixmap(o2):
            pos += QPointF(
                min(0, self.pixmap.width() - o2.x()),
                min(0, self.pixmap.height() - o2.y()),
            )
        # The next line tracks the new position of the cursor
        # relative to the shape, but also results in making it
        # a bit "shaky" when nearing the border and allows it to
        # go outside of the shape's area for some reason. XXX
        # self.calculateOffsets(self.selectedShape, pos)
        dp = pos - self.prevPoint
        if dp:
            shape.moveBy(dp)
            self.prevPoint = pos
            return True
        return False

    def deSelectShape(self):
        if self.selectedShape:
            self.selectedShape.selected = False
            self.selectedShape = None
            self.setHiding(False)
            self._overlappingShapes.clear()
            self.selectionChanged.emit(False)
            self.update()

    def deleteSelected(self):
        if self.selectedShape:
            shape = self.selectedShape
            self.shapes.remove(self.selectedShape)
            self.selectedShape = None
            self.update()
            return shape

    def copySelectedShape(self):
        if self.selectedShape:
            shape = self.selectedShape.copy()
            self.deSelectShape()
            self.shapes.append(shape)
            shape.selected = True
            self.selectedShape = shape
            self.boundedShiftShape(shape)
            return shape

    def boundedShiftShape(self, shape):
        # Try to move in one direction, and if it fails in another.
        # Give up if both fail.
        point = shape[0]
        offset = QPointF(2.0, 2.0)
        self.calculateOffsets(shape, point)
        self.prevPoint = point
        if not self.boundedMoveShape(shape, point - offset):
            self.boundedMoveShape(shape, point + offset)

    def paintEvent(self, event):
        if not self.pixmap:
            return super(Canvas, self).paintEvent(event)

        p = self._painter
        p.begin(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.HighQualityAntialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)

        # Draw status background before drawing the image
        self.drawStatusBackground(p)

        p.scale(self.scale, self.scale)
        p.translate(self.offsetToCenter())

        p.drawPixmap(0, 0, self.pixmap)
        Shape.scale = self.scale
        show_area_checkbox = getattr(self.main_window, "showAreaCheckbox", None)
        Shape.show_area_enabled = bool(show_area_checkbox and show_area_checkbox.isChecked())
        Shape.pixel_size_m = (
            self.main_window.get_geo_pixel_size()
            if (Shape.show_area_enabled and self.main_window)
            else (None, None)
        )

        # Compute the visible region in *image* coordinates so we can skip
        # shapes whose bounding rect lies entirely outside the viewport.
        # Transform: widget_pos = scale * (img_pos + offset)
        # => img_pos = widget_pos / scale - offset
        _offset = self.offsetToCenter()
        _upd = event.rect()
        _vis_rect = QRectF(
            _upd.left() / self.scale - _offset.x(),
            _upd.top() / self.scale - _offset.y(),
            _upd.width() / self.scale,
            _upd.height() / self.scale,
        )

        for shape in self.shapes:
            if (shape.selected or not self._hideBackround) and self.isVisible(shape):
                # Skip shapes whose bounding rect is entirely outside the
                # current update region (viewport frustum culling).
                if not _vis_rect.intersects(shape.boundingRect()):
                    continue
                shape.fill = shape.selected or shape == self.hShape
                shape.paint(p, self._overlappingShapes)
        if self.current:
            self.current.paint(p)
            # In edge step-2, the full OBB is already shown by self.current; skip the line
            if not self.edgeDrawing or self.edgeStep == 1:
                self.line.paint(p)
        if self.selectedShapeCopy:
            self.selectedShapeCopy.paint(p)

        # Brush mask overlay (semi-transparent red) and cursor circle
        if self.drawingMode == "brush" and self.drawing():
            if self._brushMask is not None:
                p.setOpacity(0.45)
                p.drawImage(0, 0, self._brushMask)
                p.setOpacity(1.0)
            if not self._lastMousePos.isNull() and self.pixmap is not None:
                pen = QPen(QColor(255, 80, 80))
                pen.setWidth(1)
                pen.setCosmetic(True)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                r = float(self._brushSize)
                p.drawEllipse(self._lastMousePos, r, r)

        # Draw freehand path preview (segmentation mode, LMB held)
        if self._freehandDrawing and len(self._freehandPoints) > 1:
            fh_path = QPainterPath()
            fh_path.moveTo(self._freehandPoints[0])
            for fhp in self._freehandPoints[1:]:
                fh_path.lineTo(fhp)
            fh_pen = QPen(self.drawingLineColor)
            fh_pen.setWidth(2)
            fh_pen.setCosmetic(True)
            p.setPen(fh_pen)
            p.drawPath(fh_path)

        # Measure tool: finished measurements + the in-progress one
        if self.measuring or self._measurements:
            self._paintMeasurements(p)

        # Draw add-vertex hint dot on hovered polygon edge
        if self.hEdgePoint is not None and self.editing():
            r = max(4.0, 5.0 / self.scale)
            ep = QPen(QColor(0, 180, 0))
            ep.setWidth(2)
            ep.setCosmetic(True)
            p.setPen(ep)
            p.setBrush(QColor(0, 220, 0, 160))
            p.drawEllipse(self.hEdgePoint, r, r)

        # Paint rect preview (suppressed in edge mode and segmentation mode)
        if (
            self.current is not None
            and len(self.line) == 2
            and not self.edgeDrawing
            and self.drawingMode != "segmentation"
        ):
            leftTop = self.line[0]
            rightBottom = self.line[1]
            rectWidth = rightBottom.x() - leftTop.x()
            rectHeight = rightBottom.y() - leftTop.y()
            p.setPen(self.drawingRectColor)
            brush = QBrush(Qt.BDiagPattern)
            p.setBrush(brush)
            p.drawRect(int(leftTop.x()), int(leftTop.y()), int(rectWidth), int(rectHeight))

        if (
            self.drawing()
            and not self.prevPoint.isNull()
            and not self.outOfPixmap(self.prevPoint)
            and self.pixmap is not None
        ):
            p.setPen(QColor(0, 0, 0))
            p.drawLine(
                int(self.prevPoint.x()),
                0,
                int(self.prevPoint.x()),
                self.pixmap.height(),
            )
            p.drawLine(0, int(self.prevPoint.y()), self.pixmap.width(), int(self.prevPoint.y()))

        # Draw SAM2 multiple-mode counter labels ("i/n" above the shape's bounding box)
        for shape in self.shapes:
            counter = getattr(shape, "_sam2_counter", None)
            if counter is None:
                continue
            idx, total = counter
            label_text = f"{idx}/{total}"
            pts = shape.points
            if pts:
                # Position label above the topmost point, horizontally centred on AABB
                min_x = min(pt.x() for pt in pts)
                max_x = max(pt.x() for pt in pts)
                min_y = min(pt.y() for pt in pts)
                font = p.font()
                font_size = max(8, int(14 / self.scale))
                font.setPointSize(font_size)
                font.setBold(True)
                p.setFont(font)
                fm = p.fontMetrics()
                tw = fm.horizontalAdvance(label_text)
                th = fm.height()
                margin = max(4, int(6 / self.scale))
                px = int((min_x + max_x) / 2) - tw // 2
                py = int(min_y) - th - margin
                # dark background for legibility
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(0, 0, 0, 140))
                p.drawRect(px - 2, py - 2, tw + 4, th + 4)
                # bright-green text
                p.setPen(QColor(0, 255, 60))
                p.setBrush(Qt.NoBrush)
                p.drawText(px, py + fm.ascent(), label_text)

        # Update floating viewport overlay labels (channel name + annotation mode)
        self._update_overlays()

        p.end()

    def offsetToCenter(self):
        s = self.scale
        area = super(Canvas, self).size()
        if self.pixmap is None:
            return QPointF(0, 0)
        w, h = self.pixmap.width() * s, self.pixmap.height() * s
        aw, ah = area.width(), area.height()
        x = (aw - w) / (2 * s) if aw > w else 0
        y = (ah - h) / (2 * s) if ah > h else 0
        return QPointF(x, y)

    def outOfPixmap(self, p):
        if self.pixmap is None:
            return True
        w, h = self.pixmap.width(), self.pixmap.height()
        return not (0 <= p.x() <= w and 0 <= p.y() <= h)

    def finalise(self):
        assert self.current
        if self.current.points[0] == self.current.points[-1]:
            self.current = None
            self.drawingPolygon.emit(False)
            self.update()
            return

        if self.drawingMode in ("grabcut", "sam2"):
            # Use the drawn rectangle's AABB as the segmentation region
            pts = self.current.points
            xs = [p.x() for p in pts]
            ys = [p.y() for p in pts]
            self.current = None
            self.setHiding(False)
            self.drawingPolygon.emit(False)
            self.update()
            x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
            if self.drawingMode == "sam2":
                # Show busy feedback
                QApplication.setOverrideCursor(Qt.WaitCursor)
                if self.main_window:
                    self.main_window.statusBar().showMessage("SAM2: running segmentation…")
                    self.main_window.statusBar().repaint()
                result = self._runSam2(x1, y1, x2, y2, obb_corners=pts if len(pts) == 4 else None)
                QApplication.restoreOverrideCursor()
                # _runSam2 returns a list (multiple) or single shape or None
                if isinstance(result, list):
                    shapes_to_add = result
                elif result is not None:
                    shapes_to_add = [result]
                else:
                    shapes_to_add = []
                if not shapes_to_add:
                    if self.main_window:
                        self.main_window.statusBar().showMessage(
                            "SAM2: no segment found in the selected area.", 5000
                        )
                else:
                    cnt = len(shapes_to_add)
                    if self.main_window:
                        self.main_window.statusBar().showMessage(
                            f"SAM2: {cnt} segment(s) found.", 3000
                        )
            else:
                # GrabCut
                QApplication.setOverrideCursor(Qt.WaitCursor)
                if self.main_window:
                    self.main_window.statusBar().showMessage("Auto Segment: running segmentation…")
                    self.main_window.statusBar().repaint()
                gc_shape = self._runGrabCut(x1, y1, x2, y2)
                QApplication.restoreOverrideCursor()
                shapes_to_add = [gc_shape] if gc_shape is not None else []
                if not shapes_to_add:
                    if self.main_window:
                        self.main_window.statusBar().showMessage(
                            "Auto Segment: no segment found in the selected area.", 5000
                        )
                else:
                    if self.main_window:
                        self.main_window.statusBar().showMessage(
                            "Auto Segment: segment found.", 3000
                        )
            max_index = max(
                [getattr(s, "original_order_index", -1) for s in self.shapes], default=-1
            )
            total_shapes = len([s for s in shapes_to_add if s is not None and len(s.points) >= 3])
            current_idx = 0
            for _shape in shapes_to_add:
                if _shape is not None and len(_shape.points) >= 3:
                    max_index += 1
                    current_idx += 1
                    _shape.original_order_index = max_index
                    _shape._sam2_counter = (current_idx, total_shapes)
                    self.shapes.append(_shape)
                    self.current = _shape
                    self.repaint()
                    self.newShape.emit()
                    self.current = None
                    _shape._sam2_counter = None
            self.update()
            return

        self.current.updateOBBInfo()
        self.current.close()
        # Assign original_order_index for new shapes (max existing index + 1)
        max_index = max([getattr(s, "original_order_index", -1) for s in self.shapes], default=-1)
        self.current.original_order_index = max_index + 1
        self.shapes.append(self.current)
        self.current = None
        self.setHiding(False)
        self.newShape.emit()
        self.update()

    # ------------------------------------------------------------------
    # Edge drawing mode helpers
    # ------------------------------------------------------------------

    def _startEdgeDrawing(self, pos):
        """Begin edge-mode OBB drawing on Shift+LMB (no shape in progress)."""
        self.edgeDrawing = True
        self.edgeStep = 1
        self.edgeP1 = pos
        self.current = Shape()
        self.current.addPoint(pos)
        self.line.points = [pos, pos]
        self.setHiding()
        self.drawingPolygon.emit(True)
        self.update()

    def _updateEdgePreview(self, pos):
        """Refresh the live OBB preview on mouse move during edge drawing."""
        if self.edgeStep == 1:
            if self.outOfPixmap(pos):
                pos = self.intersectionPoint(self.edgeP1, pos)
            self.line.points = [self.edgeP1, pos]
            self.prevPoint = QPointF()
        elif self.edgeStep == 2:
            if self.outOfPixmap(pos):
                pos = self.intersectionPoint(self.edgeP2, pos)
            corners = self._edgeOBBCorners(pos)
            if corners:
                self.current.points = list(corners)
                self.current._closed = True
        self.repaint()

    def _handleEdgeClick(self, pos):
        """Handle a click while edge drawing is in progress."""
        if self.edgeStep == 1:
            if self.outOfPixmap(pos):
                return
            dx = pos.x() - self.edgeP1.x()
            dy = pos.y() - self.edgeP1.y()
            if math.sqrt(dx * dx + dy * dy) < 2:
                return  # Ignore degenerate edge
            self.edgeP2 = pos
            self.edgeStep = 2
            self.update()
        elif self.edgeStep == 2:
            if self.outOfPixmap(pos):
                return
            self._finalizeEdge(pos)

    def _edgeOBBCorners(self, cursorPos):
        """Return 4 OBB corners given edgeP1, edgeP2, and a width cursor point."""
        p1, p2 = self.edgeP1, self.edgeP2
        dx = p2.x() - p1.x()
        dy = p2.y() - p1.y()
        edge_len = math.sqrt(dx * dx + dy * dy)
        if edge_len < 1:
            return None
        # Left-hand unit normal
        nx = -dy / edge_len
        ny = dx / edge_len
        # Signed perpendicular distance from P1 to cursor
        w = (cursorPos.x() - p1.x()) * nx + (cursorPos.y() - p1.y()) * ny
        return (
            QPointF(p1.x(), p1.y()),
            QPointF(p2.x(), p2.y()),
            QPointF(p2.x() + w * nx, p2.y() + w * ny),
            QPointF(p1.x() + w * nx, p1.y() + w * ny),
        )

    def _finalizeEdge(self, pos):
        """Finalize the edge-mode OBB with width defined by cursor position."""
        corners = self._edgeOBBCorners(pos)
        if corners is None:
            self._cancelEdge()
            return
        self.edgeDrawing = False
        self.edgeStep = 0
        self.edgeP1 = None
        self.edgeP2 = None
        self.current = self._newRectShape()
        for pt in corners:
            self.current.addPoint(pt)
        self.line.points = (
            []
        )  # clear preview line — prevents spurious hatched-rect during SAM2 repaint
        self.finalise()

    def _cancelEdge(self):
        """Cancel edge drawing mode and discard any in-progress shape."""
        self.edgeDrawing = False
        self.edgeStep = 0
        self.edgeP1 = None
        self.edgeP2 = None
        self.current = None
        self.drawingPolygon.emit(False)
        self.update()

    # ------------------------------------------------------------------
    # Freehand segmentation helpers
    # ------------------------------------------------------------------

    def _finalizeFreehand(self, release_pos):
        """Commit or discard freehand drawing on LMB release.

        If enough sampled points were collected the stroke is simplified
        with Ramer-Douglas-Peucker and stored as a new SegmentationShape.
        Otherwise the press+release is treated as a single vertex click,
        continuing (or starting) click-by-click polygon drawing.
        """
        pts = self._freehandPoints
        self._freehandDrawing = False
        self._freehandPoints = []

        if len(pts) >= self._FREEHAND_THRESHOLD or self.drawingMode == "freehand":
            simplified = Canvas._dpSimplify(pts, self._FREEHAND_EPSILON)
            if len(simplified) >= 3:
                self.current = SegmentationShape()
                for pt in simplified:
                    self.current.addPoint(pt)
                self.finalise()
                return
            # In freehand mode: not enough points after simplify → just clear
            if self.drawingMode == "freehand":
                self.drawingPolygon.emit(False)
                self.update()
                return

        # Not enough drag movement → treat as a plain vertex click (segmentation mode only)
        self._handleSegmentationDrawing(release_pos)

    @staticmethod
    def _pointLineDistance(p, a, b):
        """Perpendicular (clamped) distance from QPointF *p* to segment *a–b*."""
        dx = b.x() - a.x()
        dy = b.y() - a.y()
        seg_sq = dx * dx + dy * dy
        if seg_sq < 1e-10:
            ex, ey = p.x() - a.x(), p.y() - a.y()
            return math.sqrt(ex * ex + ey * ey)
        t = max(0.0, min(1.0, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / seg_sq))
        rx = a.x() + t * dx - p.x()
        ry = a.y() + t * dy - p.y()
        return math.sqrt(rx * rx + ry * ry)

    @staticmethod
    def _dpSimplify(points, epsilon):
        """Ramer-Douglas-Peucker polygon simplification.

        Returns a reduced list of QPointF preserving the overall shape
        within *epsilon* image-pixels of the original freehand stroke.
        """
        if len(points) < 3:
            return list(points)
        max_dist = 0.0
        max_idx = 1
        for i in range(1, len(points) - 1):
            d = Canvas._pointLineDistance(points[i], points[0], points[-1])
            if d > max_dist:
                max_dist = d
                max_idx = i
        if max_dist > epsilon:
            left = Canvas._dpSimplify(points[: max_idx + 1], epsilon)
            right = Canvas._dpSimplify(points[max_idx:], epsilon)
            return left[:-1] + right
        return [points[0], points[-1]]

    # ------------------------------------------------------------------
    # Brush segmentation tool helpers
    # ------------------------------------------------------------------

    def setBrushSize(self, size):
        """Set the brush paint radius in image pixels."""
        self._brushSize = max(3, min(200, int(size)))

    def setBrushEpsilon(self, epsilon):
        """Set the approxPolyDP simplification strength (% of contour perimeter)."""
        self._brushEpsilon = max(0.01, float(epsilon))

    def _startBrush(self, pos, erase=False):
        """Begin a brush stroke (or erase stroke) at *pos*."""
        if self._brushMask is None:
            if erase:
                return  # nothing painted yet
            if self.pixmap is None:
                return
            self._brushMask = QImage(
                self.pixmap.width(), self.pixmap.height(), QImage.Format_ARGB32
            )
            self._brushMask.fill(Qt.transparent)
            self.drawingPolygon.emit(True)
        if erase:
            self._brushErasing = True
            self._brushDrawing = False
        else:
            self._brushDrawing = True
            self._brushErasing = False
        self._paintBrush(pos, erase=erase)

    def _paintBrush(self, pos, erase=False):
        """Draw or erase a filled circle at *pos* on the brush mask."""
        if self._brushMask is None:
            return
        painter = QPainter(self._brushMask)
        r = float(self._brushSize)
        if erase:
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.setPen(Qt.NoPen)
            painter.setBrush(Qt.white)
        else:
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 60, 60, 210))
        painter.drawEllipse(QPointF(pos.x(), pos.y()), r, r)
        painter.end()
        self.repaint()

    def _commitBrush(self):
        """Convert the accumulated brush mask to a SegmentationShape."""
        if self._brushMask is None:
            return
        try:
            import numpy as np
            import cv2
        except ImportError:
            return

        img = self._brushMask.convertToFormat(QImage.Format_ARGB32)
        w, h = img.width(), img.height()
        ptr = img.bits()
        ptr.setsize(h * w * 4)
        # Qt ARGB32 on little-endian: byte order is [B, G, R, A]
        arr = np.frombuffer(ptr, np.uint8).copy().reshape((h, w, 4))
        alpha = arr[:, :, 3]
        mask = np.where(alpha > 127, 255, 0).astype(np.uint8)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            self._brushMask = None
            self._brushDrawing = False
            self._brushErasing = False
            self.drawingPolygon.emit(False)
            self.update()
            return

        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 9:
            self._brushMask = None
            self._brushDrawing = False
            self._brushErasing = False
            self.drawingPolygon.emit(False)
            self.update()
            return

        perimeter = cv2.arcLength(largest, True)
        eps = max(1.0, self._brushEpsilon * perimeter / 100.0)
        approx = cv2.approxPolyDP(largest, eps, True)

        self._brushMask = None
        self._brushDrawing = False
        self._brushErasing = False

        if len(approx) < 3:
            self.drawingPolygon.emit(False)
            self.update()
            return

        self.current = SegmentationShape()
        for pt in approx:
            x, y = float(pt[0][0]), float(pt[0][1])
            self.current.addPoint(QPointF(x, y))
        self.finalise()

    # ------------------------------------------------------------------
    # GrabCut / auto-segmentation helpers
    # ------------------------------------------------------------------

    def _runGrabCut(self, x1, y1, x2, y2):
        """Run GrabCut (RGB) or Otsu (grayscale) inside the given rect.

        Returns a SegmentationShape with the largest foreground contour,
        or *None* if segmentation fails.
        """
        try:
            import numpy as np
            import cv2
        except ImportError:
            return None

        if self.pixmap is None:
            return None

        qimg = self.pixmap.toImage().convertToFormat(QImage.Format_RGB888)
        w_img, h_img = qimg.width(), qimg.height()
        ptr = qimg.bits()
        ptr.setsize(h_img * w_img * 3)
        rgb = np.frombuffer(ptr, np.uint8).copy().reshape((h_img, w_img, 3))

        rx1 = max(0, min(int(round(min(x1, x2))), w_img - 1))
        ry1 = max(0, min(int(round(min(y1, y2))), h_img - 1))
        rx2 = max(0, min(int(round(max(x1, x2))), w_img - 1))
        ry2 = max(0, min(int(round(max(y1, y2))), h_img - 1))

        if rx2 - rx1 < 4 or ry2 - ry1 < 4:
            return None

        roi = rgb[ry1:ry2, rx1:rx2]
        is_gray = np.allclose(roi[:, :, 0], roi[:, :, 1]) and np.allclose(
            roi[:, :, 0], roi[:, :, 2]
        )

        fg_mask = np.zeros((h_img, w_img), dtype=np.uint8)
        if is_gray:
            roi_g = roi[:, :, 0]
            _, thresh_roi = cv2.threshold(roi_g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            # Use the minority class as foreground (smaller region = object)
            if np.sum(thresh_roi > 0) / thresh_roi.size > 0.5:
                thresh_roi = 255 - thresh_roi
            fg_mask[ry1:ry2, rx1:rx2] = thresh_roi
        else:
            bgd_model = np.zeros((1, 65), np.float64)
            fgd_model = np.zeros((1, 65), np.float64)
            gc_mask = np.zeros((h_img, w_img), np.uint8)
            gc_rect = (rx1, ry1, rx2 - rx1, ry2 - ry1)
            try:
                cv2.grabCut(rgb, gc_mask, gc_rect, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)
            except cv2.error:
                return None
            fg_mask = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(
                np.uint8
            )

        contours, _ = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None

        largest = max(contours, key=cv2.contourArea)
        if cv2.contourArea(largest) < 9:
            return None

        perimeter = cv2.arcLength(largest, True)
        eps = max(1.0, self._brushEpsilon * perimeter / 100.0)
        approx = cv2.approxPolyDP(largest, eps, True)

        if len(approx) < 3:
            return None

        shape = SegmentationShape()
        for pt in approx:
            x, y = float(pt[0][0]), float(pt[0][1])
            shape.addPoint(QPointF(x, y))
        return shape

    # ------------------------------------------------------------------
    # SAM2 auto-segmentation helper
    # ------------------------------------------------------------------

    def _sam2_seg_mode(self) -> str:
        """Return 'single' or 'multiple' from the main window's Mode combo."""
        if self.main_window and hasattr(self.main_window, "_sam2_seg_mode_combo"):
            return self.main_window._sam2_seg_mode_combo.currentText()
        return "single"

    def _runSam2(self, x1, y1, x2, y2, obb_corners=None):
        """Run SAM2 segmentation inside the given bounding box.

        Returns a SegmentationShape (single mode), a list of SegmentationShape
        (multiple mode), or None on failure.
        If *obb_corners* (4 QPointF) is provided the segmentation is performed
        on a rotation-corrected crop and the result polygon is un-rotated back
        to image coordinates.
        """
        try:
            from libs.sam2_predictor import SAM2Predictor
        except ImportError:
            if self.main_window:
                self.main_window.status("libs/sam2_predictor.py not found.")
            return None

        if self.pixmap is None:
            return None

        if not SAM2Predictor.is_configured():
            if self.main_window:
                self.main_window.status(
                    "SAM2: checkpoint not found. "
                    "Call SAM2Predictor.configure(checkpoint='path/to/model.pt') "
                    "or set SAM2_CHECKPOINT env variable."
                )
            return None

        from gui.qimage_utils import qimage_to_rgb_numpy

        img_np = qimage_to_rgb_numpy(self.pixmap.toImage())
        if img_np is None:
            return None

        # OBB-aware mode: rotate crop → segment → un-rotate result
        if obb_corners is not None and len(obb_corners) == 4:
            return self._runSam2_obb(img_np, obb_corners)

        h_img, w_img = img_np.shape[:2]
        rx1 = max(0, min(float(min(x1, x2)), w_img - 1))
        ry1 = max(0, min(float(min(y1, y2)), h_img - 1))
        rx2 = max(0, min(float(max(x1, x2)), w_img - 1))
        ry2 = max(0, min(float(max(y1, y2)), h_img - 1))

        if rx2 - rx1 < 4 or ry2 - ry1 < 4:
            return None

        eps = self._brushEpsilon / 100.0

        if self._sam2_seg_mode() == "multiple":
            polygons_list = SAM2Predictor.predict_bbox_multiple(
                img_np, rx1, ry1, rx2, ry2, epsilon_fraction=eps
            )
            shapes = []
            for pts in polygons_list:
                if pts and len(pts) >= 3:
                    s = SegmentationShape()
                    for x, y in pts:
                        s.addPoint(QPointF(x, y))
                    shapes.append(s)
            return shapes if shapes else None
        else:
            points = SAM2Predictor.predict_bbox(img_np, rx1, ry1, rx2, ry2, epsilon_fraction=eps)
            if points is None or len(points) < 3:
                return None
            shape = SegmentationShape()
            for x, y in points:
                shape.addPoint(QPointF(x, y))
            return shape

    def _runSam2_obb(self, img_np, obb_corners):
        """SAM2 on full image with white fill outside OBB, then clip result to OBB.

        Algorithm:
          1. Build an OBB mask; fill pixels outside the OBB with white (255)
             so SAM2 sees a clean context-free background beyond the selection.
          2. Run SAM2 on the full masked image using the AABB as the bbox
             prompt — preserving global scale and spatial context.
          3. Intersect the returned polygon(s) with the OBB mask so the final
             segmentation is clipped to the drawn OBB boundary.
        """
        import cv2
        import numpy as np
        from libs.sam2_predictor import SAM2Predictor

        h_img, w_img = img_np.shape[:2]
        eps = self._brushEpsilon / 100.0

        # Integer pixel coords of the OBB corners
        pts = [(float(c.x()), float(c.y())) for c in obb_corners]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]

        # AABB bbox for SAM2 prompt (clamped to image)
        ax1 = max(0.0, min(xs))
        ay1 = max(0.0, min(ys))
        ax2 = min(float(w_img - 1), max(xs))
        ay2 = min(float(h_img - 1), max(ys))
        if ax2 - ax1 < 4 or ay2 - ay1 < 4:
            return None

        # ── Step 1: white-fill outside OBB ───────────────────────────────────
        obb_poly = np.array([[int(round(x)), int(round(y))] for x, y in pts], dtype=np.int32)
        obb_mask = np.zeros((h_img, w_img), dtype=np.uint8)
        cv2.fillPoly(obb_mask, [obb_poly], 255)

        masked_img = img_np.copy()
        masked_img[obb_mask == 0] = 255  # white outside OBB

        # ── Step 2+3: SAM2 on masked image, clip result to OBB ──────────────
        def _clip_to_obb(points):
            """Intersect a SAM2 polygon ((x, y) list) with the OBB mask.

            Returns a new (x, y) list or the original if clipping fails.
            """
            if not points or len(points) < 3:
                return points
            sam_poly = np.array(
                [[int(round(x)), int(round(y))] for x, y in points],
                dtype=np.int32,
            )
            sam_mask = np.zeros((h_img, w_img), dtype=np.uint8)
            cv2.fillPoly(sam_mask, [sam_poly], 255)
            clipped = cv2.bitwise_and(sam_mask, obb_mask)
            contours, _ = cv2.findContours(clipped, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
            if not contours:
                return points  # fallback: unclipped
            largest = max(contours, key=cv2.contourArea)
            if cv2.contourArea(largest) < 4:
                return points
            perimeter = cv2.arcLength(largest, True)
            approx = cv2.approxPolyDP(largest, eps * perimeter, True)
            if len(approx) < 3:
                approx = largest
            return [(float(p[0][0]), float(p[0][1])) for p in approx]

        if self._sam2_seg_mode() == "multiple":
            polys = SAM2Predictor.predict_bbox_multiple(
                img_np, ax1, ay1, ax2, ay2, epsilon_fraction=eps
            )
            shapes = []
            for pp in polys:
                if pp and len(pp) >= 3:
                    clipped = _clip_to_obb(pp)
                    if clipped and len(clipped) >= 3:
                        s = SegmentationShape()
                        for x, y in clipped:
                            s.addPoint(QPointF(x, y))
                        shapes.append(s)
            return shapes or None
        else:
            pp = SAM2Predictor.predict_bbox(img_np, ax1, ay1, ax2, ay2, epsilon_fraction=eps)
            if pp is None or len(pp) < 3:
                return None
            clipped = _clip_to_obb(pp)
            if not clipped or len(clipped) < 3:
                return None
            s = SegmentationShape()
            for x, y in clipped:
                s.addPoint(QPointF(x, y))
            return s

    # ------------------------------------------------------------------
    # Segmentation polygon vertex/edge editing via context menu
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Overlapping-shape helpers (Option B + A)
    # ------------------------------------------------------------------

    def _shapes_at_pos(self, image_pos):
        """Return all visible shapes whose area contains *image_pos*.

        The list is ordered the same as self.shapes (bottom → top), so the
        last entry is the one currently drawn on top.
        """
        return [s for s in self.shapes if self.isVisible(s) and s.containsPoint(image_pos)]

    def _showOverlapMenu(self, widget_pos) -> bool:
        """Build and show the "Select shape…" context menu when multiple
        shapes overlap at the RMB click position.

        Returns True if the menu was shown (caller should suppress the
        default context menu), False otherwise (only 0 or 1 shape under
        cursor, caller continues normally).
        """
        image_pos = self.transformPos(widget_pos)
        candidates = self._shapes_at_pos(image_pos)

        # Only intercept when 2+ shapes overlap at this position.
        if len(candidates) < 2:
            return False

        # Build menu — list in top-to-bottom z-order (reversed so top first).
        menu = QMenu(self)
        menu.addSection("Select shape")
        actions = {}
        for shape in reversed(candidates):
            label_text = shape.label or "(no label)"
            act = menu.addAction(label_text)
            # Bold the currently selected shape so the user can orient.
            if shape is self.selectedShape:
                font = act.font()
                font.setBold(True)
                act.setFont(font)
            actions[act] = shape

        chosen = menu.exec_(self.mapToGlobal(widget_pos))
        if chosen is not None and chosen in actions:
            shape = actions[chosen]
            self.selectShape(shape)
            self.calculateOffsets(shape, image_pos)
            # Sync Tab-cycle state so Tab continues from this position.
            self._tabCyclePos = image_pos
            self._tabCycleShapes = list(reversed(candidates))  # top-first
            self._tabCycleIndex = self._tabCycleShapes.index(shape)
            # Highlight all overlapping shapes with blue outline.
            self._overlappingShapes = set(self._tabCycleShapes)
            self.repaint()
        return True

    def cycleOverlapSelection(self):
        """Advance selection to the next overlapping shape under the last
        click position (Tab key).  If no cycle state exists, does nothing.
        """
        if not self._tabCyclePos or not self._tabCycleShapes:
            return
        # Use the list captured at click time; only remove shapes that have
        # since been deleted.  Do NOT re-query _shapes_at_pos — selectShape()
        # reorders self.shapes (z-order), which would scramble the iteration.
        current_shapes = set(self.shapes)
        candidates = [s for s in self._tabCycleShapes if s in current_shapes]
        if not candidates:
            return
        self._tabCycleShapes = candidates
        if len(candidates) == 1:
            self.selectShape(candidates[0])
            self._tabCycleIndex = 0
            self._overlappingShapes = set(candidates)
            return
        # Clamp stale index then advance.
        self._tabCycleIndex = (self._tabCycleIndex + 1) % len(candidates)
        shape = candidates[self._tabCycleIndex]
        self.selectShape(shape)
        self.calculateOffsets(shape, self._tabCyclePos)
        self._overlappingShapes = set(candidates)

    def _resetTabCycle(self, image_pos):
        """Initialise Tab-cycle state after a plain left-click."""
        candidates = list(reversed(self._shapes_at_pos(image_pos)))  # top-first
        self._tabCyclePos = image_pos
        self._tabCycleShapes = candidates
        self._tabCycleIndex = 0  # topmost shape was just selected by the click
        # Highlight all overlapping shapes with blue outline.
        self._overlappingShapes = set(candidates)

    def _showSegEditMenu(self, widget_pos) -> bool:
        """Build and show the add/delete vertex context menu.

        Must be called from mouseReleaseEvent (RMB).  Returns True if the
        menu was shown (caller should stop further processing), False if
        conditions are not met (no seg shape nearby, caller continues with
        the default context menu).
        """
        # Priority 1: hovering over a vertex of a segmentation shape
        if (
            self.hVertex is not None
            and self.hShape is not None
            and getattr(self.hShape, "shape_type", "obb") == "segmentation"
        ):
            shape = self.hShape
            idx = self.hVertex
            n = len(shape.points)
            menu = QMenu(self)
            act_del = menu.addAction(f"Delete vertex  ({idx + 1}/{n})")
            act_del.setEnabled(n > 3)
            chosen = menu.exec_(self.mapToGlobal(widget_pos))
            if chosen == act_del and n > 3:
                from gui.history import ShapeSnapshot, VertexEditCommand

                before = ShapeSnapshot(shape)
                shape.deleteVertex(idx)
                shape.updateOBBInfo()
                after = ShapeSnapshot(shape)
                if self.main_window and hasattr(self.main_window, "history"):
                    cmd = VertexEditCommand(
                        shape, before, after, f"Delete vertex on '{shape.label}'"
                    )
                    self.main_window.history.push(cmd, self.main_window)
                self.hVertex = None
                self.hShape = None
                self.shapeMoved.emit()
                self.update()
            return True

        # Priority 2: hovering over an edge of a segmentation shape
        if (
            self.hEdgeShape is not None
            and self.hEdgePoint is not None
            and getattr(self.hEdgeShape, "shape_type", "obb") == "segmentation"
        ):
            shape = self.hEdgeShape
            edge_idx = self.hEdge
            pt = QPointF(self.hEdgePoint)  # snapshot before state changes
            menu = QMenu(self)
            act_add = menu.addAction("Add vertex here")
            chosen = menu.exec_(self.mapToGlobal(widget_pos))
            if chosen == act_add:
                from gui.history import ShapeSnapshot, VertexEditCommand

                before = ShapeSnapshot(shape)
                shape.insertVertex(edge_idx, pt)
                shape.updateOBBInfo()
                after = ShapeSnapshot(shape)
                if self.main_window and hasattr(self.main_window, "history"):
                    cmd = VertexEditCommand(shape, before, after, f"Add vertex on '{shape.label}'")
                    self.main_window.history.push(cmd, self.main_window)
                self.hEdge = self.hEdgeShape = self.hEdgePoint = None
                self.shapeMoved.emit()
                self.update()
            return True

        return False

    def closeEnough(self, p1, p2):
        # d = distance(p1 - p2)
        # m = (p1-p2).manhattanLength()
        # print "d %.2f, m %d, %.2f" % (d, m, d - m)
        return distance(p1 - p2) < self.epsilon

    def intersectionPoint(self, p1, p2):
        # Cycle through each image edge in clockwise fashion,
        # and find the one intersecting the current line segment.
        # http://paulbourke.net/geometry/lineline2d/
        size = self.pixmap.size()
        points = [
            (0, 0),
            (size.width(), 0),
            (size.width(), size.height()),
            (0, size.height()),
        ]
        x1, y1 = p1.x(), p1.y()
        x2, y2 = p2.x(), p2.y()
        d, i, (x, y) = min(self.intersectingEdges((x1, y1), (x2, y2), points))
        x3, y3 = points[i]
        x4, y4 = points[(i + 1) % 4]
        if (x, y) == (x1, y1):
            # Handle cases where previous point is on one of the edges.
            if x3 == x4:
                return QPointF(x3, min(max(0, y2), max(y3, y4)))
            else:  # y3 == y4
                return QPointF(min(max(0, x2), max(x3, x4)), y3)
        return QPointF(x, y)

    def intersectingEdges(self, x1y1, x2y2, points):
        """For each edge formed by `points', yield the intersection
        with the line segment `(x1,y1) - (x2,y2)`, if it exists.
        Also return the distance of `(x2,y2)' to the middle of the
        edge along with its index, so that the one closest can be chosen."""
        x1, y1 = x1y1
        x2, y2 = x2y2
        for i in range(4):
            x3, y3 = points[i]
            x4, y4 = points[(i + 1) % 4]
            denom = (y4 - y3) * (x2 - x1) - (x4 - x3) * (y2 - y1)
            nua = (x4 - x3) * (y1 - y3) - (y4 - y3) * (x1 - x3)
            nub = (x2 - x1) * (y1 - y3) - (y2 - y1) * (x1 - x3)
            if denom == 0:
                # This covers two cases:
                #   nua == nub == 0: Coincident
                #   otherwise: Parallel
                continue
            ua, ub = nua / denom, nub / denom
            if 0 <= ua <= 1 and 0 <= ub <= 1:
                x = x1 + ua * (x2 - x1)
                y = y1 + ua * (y2 - y1)
                m = QPointF((x3 + x4) / 2, (y3 + y4) / 2)
                d = distance(m - QPointF(x2, y2))
                yield d, i, (x, y)

    # These two, along with a call to adjustSize are required for the
    # scroll area.
    def sizeHint(self):
        return self.minimumSizeHint()

    def minimumSizeHint(self):
        if self.pixmap:
            return self.scale * self.pixmap.size()
        return super(Canvas, self).minimumSizeHint()

    def wheelEvent(self, ev):
        qt_version = 4 if hasattr(ev, "delta") else 5
        if qt_version == 4:
            if ev.orientation() == Qt.Vertical:
                v_delta = ev.delta()
                h_delta = 0
            else:
                h_delta = ev.delta()
                v_delta = 0
        else:
            delta = ev.angleDelta()
            h_delta = delta.x()
            v_delta = delta.y()

        mods = ev.modifiers()
        # Zoom by default, scroll when Shift is held
        if Qt.ShiftModifier == int(mods):
            # Scroll when Shift is held
            v_delta and self.scrollRequest.emit(v_delta, Qt.Vertical)
            h_delta and self.scrollRequest.emit(h_delta, Qt.Horizontal)
        elif v_delta:
            # Zoom by default (no modifier needed)
            self.zoomRequest.emit(v_delta)
        ev.accept()

    def keyPressEvent(self, ev):
        if self.measuring:
            self._measureKeyPress(ev)
            return
        key = ev.key()
        if key == Qt.Key_Escape:
            if self.edgeDrawing:
                self._cancelEdge()
            elif self._freehandDrawing:
                self._freehandDrawing = False
                self._freehandPoints = []
                self.drawingPolygon.emit(False)
                self.update()
            elif self.drawingMode == "brush" and (
                self._brushMask is not None or self._brushDrawing or self._brushErasing
            ):
                self._brushMask = None
                self._brushDrawing = False
                self._brushErasing = False
                self.drawingPolygon.emit(False)
                self.update()
            elif self.drawingMode in ("grabcut", "sam2") and self.current is not None:
                self.current = None
                self.drawingPolygon.emit(False)
                self.update()
            elif self.current:
                self.current = None
                self.drawingPolygon.emit(False)
                self.update()
            # Pressing Esc in any drawing mode → switch main window to Select Label (SL).
            if self.main_window:
                self.main_window.setEditMode()
        elif key == Qt.Key_Return:
            if self.drawingMode == "brush" and self._brushMask is not None:
                self._commitBrush()
            elif self.canCloseShape():
                self.finalise()
        elif key == Qt.Key_BracketRight and self.drawingMode == "brush":
            self._brushSize = min(200, self._brushSize + 5)
            self.update()
        elif key == Qt.Key_BracketLeft and self.drawingMode == "brush":
            self._brushSize = max(3, self._brushSize - 5)
            self.update()
        elif key == Qt.Key_Up:
            self.navigateLabel.emit(-1)
        elif key == Qt.Key_Down:
            self.navigateLabel.emit(1)
        elif key == Qt.Key_Tab and self.editing():
            self.cycleOverlapSelection()
            ev.accept()  # prevent Qt from cycling focus between widgets

    def setLastLabel(self, text, line_color=None, fill_color=None):
        assert text
        self.shapes[-1].label = text
        if line_color:
            self.shapes[-1].line_color = line_color

        if fill_color:
            self.shapes[-1].fill_color = fill_color

        return self.shapes[-1]

    def resetAllLines(self):
        assert self.shapes
        self.current = self.shapes.pop()
        self.current.setOpen()
        self.line.points = [self.current[-1], self.current[0]]
        self.drawingPolygon.emit(True)
        self.current = None
        self.drawingPolygon.emit(False)
        self.update()

    def loadPixmap(self, pixmap, keep_levels=False):
        # Measurement coordinates belong to the previous image — discard them.
        self._measurePoints = []
        self._measurements = []
        if pixmap is None:
            self.pixmap = QPixmap()
            if not keep_levels:
                self.shapes = []
            self.update()
            return

        current_pixmap = self.pixmap
        if (
            current_pixmap is not None
            and not current_pixmap.isNull()
            and current_pixmap.cacheKey() == pixmap.cacheKey()
            and current_pixmap.size() == pixmap.size()
        ):
            return

        self.pixmap = pixmap
        if not keep_levels:
            self.shapes = []
        self.update()

    def loadShapes(self, shapes):
        self.shapes = list(shapes)
        self.current = None
        # Assign original order index to each shape for preserving order on save
        for idx, s in enumerate(shapes):
            s.original_order_index = idx
            s.updateOBBInfo()
        self.repaint()

    def setShapeVisible(self, shape, value):
        self.visible[shape] = value
        self.repaint()

    def currentCursor(self):
        cursor = QApplication.overrideCursor()
        if cursor is not None:
            cursor = cursor.shape()
        return cursor

    def overrideCursor(self, cursor):
        self._cursor = cursor
        if self.currentCursor() is None:
            QApplication.setOverrideCursor(cursor)
        else:
            QApplication.changeOverrideCursor(cursor)

    def restoreCursor(self):
        QApplication.restoreOverrideCursor()

    def resetState(self):
        self.restoreCursor()
        self.pixmap = None
        self.update()

    def setDrawingShapeToSquare(self, status):
        self.drawSquare = status

    def updateBackgroundColor(self):
        """Update background color based on image status."""
        # Force a repaint to update the background color
        self.update()

    def drawStatusBackground(self, painter):
        """Draw a colored background for the entire canvas based on image status."""
        if not self.main_window or not hasattr(self.main_window, "getImageStatus"):
            return

        status = self.main_window.getImageStatus()

        if status == "rejected":
            color = QColor(255, 80, 80)  # Light red background
        elif status == "modified":
            color = QColor(255, 200, 120)  # Light orange background
        else:
            color = QColor(240, 240, 240)  # Light gray background

        # Fill the entire canvas with the status color
        painter.fillRect(self.rect(), color)
