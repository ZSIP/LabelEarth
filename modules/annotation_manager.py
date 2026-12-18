#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Annotation Manager Module - Handles annotation loading, saving, and state management
"""

import logging
import os

from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

from libs.yolo_obb_io import YOLOOBBWriter
from libs.yolo_coords import image_shape
from libs.constants import TXT_EXT
from gui.lib import generateColorByText
from gui.shape import Shape, SegmentationShape
from libs.segmentation_io import YoloSegWriter, YoloSegReader, SEG_TXT_EXT

logger = logging.getLogger(__name__)


class AnnotationManagerMixin:
    """Mixin class for annotation-related operations"""

    def loadOBBLabels(self, shapes):
        """Load OBB (Oriented Bounding Box) labels"""
        s = []
        for label, points, line_color, fill_color in shapes:
            (x1, y1), (x2, y2), (x3, y3), (x4, y4) = points
            shape = Shape(label=label)

            # Check if all corner points are within boundaries
            if (
                self.canvas.pixmap is not None
                and all([0 <= x < self.canvas.pixmap.width() for x in [x1, x2, x3, x4]])
                and all([0 <= y < self.canvas.pixmap.height() for y in [y1, y2, y3, y4]])
            ):
                shape.addPoint(QPointF(x1, y1))
                shape.addPoint(QPointF(x2, y2))
                shape.addPoint(QPointF(x3, y3))
                shape.addPoint(QPointF(x4, y4))
                shape.close()
                s.append(shape)

            if line_color:
                shape.line_color = QColor(*line_color)
            else:
                shape.line_color = generateColorByText(label)

            if fill_color:
                shape.fill_color = QColor(*fill_color)
            else:
                shape.fill_color = generateColorByText(label)

            # Add label to list
            self.addLabel(shape)

        self.canvas.loadShapes(s)
        self._initialAnnotationsState = self.captureAnnotationsState()
        self._restoreModifiedFlags()

    def saveLabels(self, annotationFilePath):
        """Save labels to annotation file"""
        if getattr(self, "imageTooLarge", False):
            # Canvas only shows a placeholder; saving would overwrite real labels.
            return False
        if self.image is None or self.image.isNull():
            return False

        # Sort shapes by original order index to preserve order across saves
        sorted_shapes = sorted(
            self.canvas.shapes, key=lambda s: getattr(s, "original_order_index", 999999)
        )
        # Only OBB shapes go into the YOLO-OBB file
        obb_shapes = [s for s in sorted_shapes if getattr(s, "shape_type", "obb") != "segmentation"]
        try:
            if annotationFilePath[-4:].lower() != ".txt":
                annotationFilePath += TXT_EXT
            writer = YOLOOBBWriter(
                filename=os.path.splitext(annotationFilePath)[0],
                imgSize=image_shape(self.image),
            )
            for shape in obb_shapes:
                if len(shape.points) >= 4:
                    writer.addShape(shape.label, [(p.x(), p.y()) for p in shape.points[:4]])
            writer.save(classList=list(self.labelHist), targetFile=annotationFilePath)

            # Mark the scene as modified (stats are keyed by the main-channel image)
            filename = self._main_filename() if self.stat_tracker else None
            if filename:
                self.stat_tracker.mark_modified(filename)

                if hasattr(self, "canvas"):
                    self.canvas.updateBackgroundColor()
                self.updateScrollAreaBackground()
                self.updateFileListItemColor(filename)
                self.updateWindowTitle()
                self.updateProgressWidget()

            # Also persist any segmentation shapes to a parallel .seg.txt file
            seg_shapes = [
                s for s in sorted_shapes if getattr(s, "shape_type", "obb") == "segmentation"
            ]
            seg_path = os.path.splitext(annotationFilePath)[0] + SEG_TXT_EXT
            if seg_shapes:
                self.saveSegmentationLabels(seg_path, seg_shapes)
            elif os.path.isfile(seg_path):
                # All seg shapes were deleted — remove the stale file so they
                # don't reappear when the image is reloaded.
                try:
                    os.remove(seg_path)
                except OSError as exc:
                    logger.warning("Could not remove stale %s: %s", seg_path, exc)
                self._syncLineSidecar(seg_path, [])

            return True
        except OSError as e:
            self.errorMessage("Error saving label data", "<b>%s</b>" % e)
            return False

    def captureAnnotationsState(self):
        """Capture current state of all annotations for comparison"""
        state = []
        for shape in self.canvas.shapes:
            shape_data = {
                "label": shape.label,
                "shape_type": getattr(shape, "shape_type", "obb"),
                "points": [(p.x(), p.y()) for p in shape.points],
                "difficult": shape.difficult if hasattr(shape, "difficult") else False,
            }
            state.append(shape_data)
        return state

    def annotationsChanged(self):
        """Check if current annotations differ from initial state"""
        current_state = self.captureAnnotationsState()

        if self._initialAnnotationsState is None:
            return False

        if len(current_state) != len(self._initialAnnotationsState):
            return True

        for current, initial in zip(current_state, self._initialAnnotationsState):
            if current["label"] != initial["label"]:
                return True
            if current.get("shape_type", "obb") != initial.get("shape_type", "obb"):
                return True
            if current["difficult"] != initial["difficult"]:
                return True
            if len(current["points"]) != len(initial["points"]):
                return True
            for (cx, cy), (ix, iy) in zip(current["points"], initial["points"]):
                if abs(cx - ix) > 0.001 or abs(cy - iy) > 0.001:
                    return True

        return False

    def autoSave(self):
        """Automatically save annotations only if they differ from initial state"""
        if hasattr(self, "_autoSaving") and self._autoSaving:
            return

        if not self.annotationsChanged():
            return

        if self.oriented_bbox_dir and self.filePath:
            self._autoSaving = True
            try:
                imgFileName = os.path.basename(self.filePath)
                savedFileName = os.path.splitext(imgFileName)[0]
                savedPath = os.path.join(self.oriented_bbox_dir, savedFileName)
                if self.saveLabels(savedPath + TXT_EXT):
                    self._initialAnnotationsState = self.captureAnnotationsState()
            finally:
                self._autoSaving = False

    # ------------------------------------------------------------------
    # Segmentation load / save
    # ------------------------------------------------------------------

    def loadSegmentationTXT(self, segPath):
        """Load a YOLO-segmentation .seg.txt file and append polygons to canvas.

        Must be called *after* ``loadYOLOTOBBXTByFilename`` so that the canvas
        pixmap is already initialised and the OBB shapes are already present.
        """
        if self.image is None or self.image.isNull():
            return
        if not hasattr(self, "canvas") or self.canvas.pixmap is None:
            return

        # Defensive guard: segPath is derived from self.filePath by the caller
        # (loadFile) right before this method runs. If self.filePath has since
        # changed, loading these polygons now would attach them to a
        # different, already-displayed image. Should no longer be reachable
        # now that loadFile() is reentrancy-guarded; kept as defense-in-depth.
        if self.filePath:
            expected_stem = os.path.basename(segPath)
            if expected_stem.lower().endswith(SEG_TXT_EXT):
                expected_stem = expected_stem[: -len(SEG_TXT_EXT)]
            current_stem = os.path.splitext(os.path.basename(self.filePath))[0]
            if expected_stem != current_stem:
                logger.warning(
                    "Skipping stale segmentation load for %r; current image is now %r",
                    segPath,
                    self.filePath,
                )
                return

        try:
            reader = YoloSegReader(
                segPath,
                self.image,
                current_classes=self.labelHist if self.labelHist else None,
            )
            shapes = reader.getShapes()
        except Exception as exc:
            logger.warning("Could not read %s: %s", segPath, exc)
            return

        if not shapes:
            return

        # Check for a .lblines.json sidecar produced by line_to_yolo()
        from libs.line_to_yolo import SIDECAR_EXT, read_sidecar

        stem = os.path.splitext(segPath)[0]
        # segPath is e.g. /dir/image.seg.txt → stem = /dir/image.seg
        # the sidecar lives at /dir/image.lblines.json (replace .seg.txt with .lblines.json)
        sidecar_path = (
            stem[: -len(".seg")] + SIDECAR_EXT if stem.endswith(".seg") else stem + SIDECAR_EXT
        )
        sidecar = read_sidecar(sidecar_path)
        # Store the sidecar path so per-shape re-buffer can find it
        self._current_sidecar_path = sidecar_path if sidecar is not None else None

        w = self.canvas.pixmap.width()
        h = self.canvas.pixmap.height()
        new_shapes = []
        for seg_idx, (label, points, line_color, fill_color) in enumerate(shapes):
            shape = SegmentationShape(label=label)
            for x, y in points:
                x = max(0.0, min(float(x), float(w)))
                y = max(0.0, min(float(y), float(h)))
                shape.addPoint(QPointF(x, y))
            if len(shape.points) < 3:
                continue
            shape.close()
            shape.line_color = generateColorByText(label)
            shape.fill_color = generateColorByText(label)
            # Tag with sidecar index when a matching sidecar entry exists
            if sidecar is not None:
                line_shapes = sidecar.get("line_shapes", [])
                if seg_idx < len(line_shapes) and line_shapes[seg_idx]:
                    shape.sidecar_index = seg_idx
            new_shapes.append(shape)
            self.addLabel(shape)

        # Append to existing OBB shapes; reassign order indices
        offset = len(self.canvas.shapes)
        for idx, s in enumerate(new_shapes):
            s.original_order_index = offset + idx
        self.canvas.shapes.extend(new_shapes)
        self.canvas.update()
        self._initialAnnotationsState = self.captureAnnotationsState()
        self._restoreModifiedFlags()

    def saveSegmentationLabels(self, annotFilePath, seg_shapes):
        """Persist *seg_shapes* (SegmentationShape instances) to *annotFilePath*
        in YOLO segmentation format.

        Called automatically from :meth:`saveLabels` when seg shapes are present.
        """
        if not seg_shapes:
            return
        if self.image is None or self.image.isNull():
            return

        img_h = self.image.height()
        img_w = self.image.width()
        folder = os.path.dirname(annotFilePath)
        base = os.path.splitext(os.path.basename(annotFilePath))[0]
        # Strip a trailing .seg suffix so the base name is the plain image stem
        if base.endswith(".seg"):
            base = base[:-4]

        writer = YoloSegWriter(filename=os.path.join(folder, base), imgSize=(img_h, img_w))
        sorted_seg = sorted(seg_shapes, key=lambda s: getattr(s, "original_order_index", 999999))
        for s in sorted_seg:
            writer.addShape(s.label, [(p.x(), p.y()) for p in s.points])

        writer.save(classList=list(self.labelHist), targetFile=annotFilePath)
        self._syncLineSidecar(annotFilePath, sorted_seg)

    def _syncLineSidecar(self, segPath, savedShapes):
        """Keep the .lblines.json next to *segPath* aligned with the saved shapes.

        Entry *i* of the sidecar describes line *i* of the .seg.txt. After
        shapes were deleted, added or reordered the sidecar is rewritten in
        the new order (``null`` for shapes not created from a line) and every
        shape's ``sidecar_index`` is updated, so the Line width control keeps
        acting on the right shape.
        """
        from libs.line_to_yolo import SIDECAR_EXT, read_sidecar, realign_sidecar, write_sidecar

        if not segPath.lower().endswith(SEG_TXT_EXT):
            return
        sidecar_path = segPath[: -len(SEG_TXT_EXT)] + SIDECAR_EXT
        sidecar = read_sidecar(sidecar_path)
        if sidecar is None:
            return
        new = realign_sidecar(
            sidecar,
            [getattr(s, "sidecar_index", None) for s in savedShapes],
            [s.label for s in savedShapes],
            list(self.labelHist),
        )
        try:
            write_sidecar(sidecar_path, new)
        except OSError as exc:
            logger.warning("Could not update %s: %s", sidecar_path, exc)
            return
        for i, s in enumerate(savedShapes):
            s.sidecar_index = i if new["line_shapes"][i] else None
