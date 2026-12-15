#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
I/O support for polygon / instance-segmentation annotations.

YOLO segmentation (.seg.txt)
    Each line: ``class_id  x1 y1  x2 y2  ...  xN yN``
    Coordinates are normalised floats [0, 1].
    At least 3 vertex pairs (6 values) are required per polygon.
"""

import logging
import codecs
import os

from libs.constants import DEFAULT_ENCODING
from libs.yolo_coords import image_shape, norm_to_pixel, pixel_to_norm

logger = logging.getLogger(__name__)

SEG_TXT_EXT = ".seg.txt"
ENCODE_METHOD = DEFAULT_ENCODING


# ===========================================================================
# YOLO segmentation format
# ===========================================================================


class YoloSegWriter:
    """Write annotations in YOLO segmentation format.

    Format per line::

        class_id  x1_norm y1_norm  x2_norm y2_norm  ...  xN_norm yN_norm

    where coordinates are normalised to [0, 1] with the same edge-case
    handling as the OBB writer (0→0.0, max→1.0).
    """

    def __init__(self, filename, imgSize):
        """
        Parameters
        ----------
        filename : str   – annotation file path without extension; used by
                           :meth:`save` when no *targetFile* is given
        imgSize  : tuple – (height, width[, channels]) of the annotated image
        """
        self.filename = filename
        self.imgSize = imgSize
        self._shapes = []  # list of {"name": str, "points": [(x,y),...]}

    # ------------------------------------------------------------------

    def addShape(self, label, points):
        """Register a polygon.

        Parameters
        ----------
        label  : str            – class label
        points : list[tuple]    – pixel-coordinate vertices [(x, y), ...]
        """
        self._shapes.append({"name": label, "points": list(points)})

    def save(self, classList=None, targetFile=None):
        """Serialise all registered polygons to *targetFile*.

        Parameters
        ----------
        classList  : list[str] | None  – ordered class list used to build indices
        targetFile : str | None        – explicit output path; defaults to
                                         ``self.filename + SEG_TXT_EXT``
        """
        if classList is None:
            classList = []

        out_path = targetFile if targetFile else (self.filename + SEG_TXT_EXT)
        img_h, img_w = self.imgSize[0], self.imgSize[1]

        # Build a local class→index map (may extend classList with new labels)
        local_cl = list(classList)
        cls_idx = {c: i for i, c in enumerate(local_cl)}
        for s in self._shapes:
            lbl = s["name"]
            if lbl not in cls_idx:
                cls_idx[lbl] = len(local_cl)
                local_cl.append(lbl)

        with codecs.open(out_path, "w", encoding=ENCODE_METHOD) as f:
            for s in self._shapes:
                idx = cls_idx[s["name"]]
                coords = " ".join(
                    f"{pixel_to_norm(x, img_w):.6f} {pixel_to_norm(y, img_h):.6f}" for x, y in s["points"]
                )
                f.write(f"{idx} {coords}\n")

        # Write / update classes.txt alongside the annotation file
        classes_path = os.path.join(os.path.dirname(os.path.abspath(out_path)), "classes.txt")
        with codecs.open(classes_path, "w", encoding=ENCODE_METHOD) as f:
            for c in local_cl:
                f.write(c + "\n")


class YoloSegReader:
    """Read YOLO segmentation format annotation files.

    Each line is parsed as::

        class_id  x1_norm y1_norm  ...  xN_norm yN_norm

    Lines with fewer than 7 values (class_id + 3 vertex pairs) are skipped.
    """

    def __init__(self, filepath, image, classListPath=None, current_classes=None):
        """
        Parameters
        ----------
        filepath        : str        – path to the .seg.txt file
        image           : QImage | tuple – the associated image, or its
                                       (height, width[, channels]) for headless use
        classListPath   : str | None – explicit classes.txt path
        current_classes : list | None – already-loaded class list (preferred)
        """
        self._shapes = []
        self.filepath = filepath

        # Resolve class list
        if current_classes:
            self.classes = list(current_classes)
        else:
            if classListPath is None:
                classListPath = os.path.join(
                    os.path.dirname(os.path.realpath(filepath)), "classes.txt"
                )
            try:
                with open(classListPath, "r") as fh:
                    self.classes = [ln.strip() for ln in fh if ln.strip()]
            except FileNotFoundError:
                logger.warning("classes.txt not found at %s", classListPath)
                self.classes = []

        # image: QImage (GUI) or (height, width[, channels]) tuple (headless use)
        self.imgSize = image_shape(image)
        self._parse()

    # ------------------------------------------------------------------

    def getShapes(self):
        """Return list of (label, [(x, y), ...], None, None) tuples."""
        return self._shapes

    # ------------------------------------------------------------------
    # Internal

    def _parse(self):
        img_h, img_w = self.imgSize[0], self.imgSize[1]
        n_classes = len(self.classes)

        try:
            with open(self.filepath, "r") as fh:
                lines = fh.readlines()
        except IOError as e:
            logger.warning("Cannot open %s: %s", self.filepath, e)
            return

        for line in lines:
            line = line.strip()
            if not line:
                continue
            vals = line.split()
            # Minimum: class_id + 3 vertex pairs = 7 tokens; coord count must be even
            if len(vals) < 7 or (len(vals) - 1) % 2 != 0:
                logger.warning("%s: skipping malformed line %r", self.filepath, line)
                continue
            try:
                cls_idx = int(vals[0])
                if cls_idx < 0 or cls_idx >= n_classes:
                    logger.warning(
                        "%s: invalid class index %d (%d classes)", self.filepath, cls_idx, n_classes
                    )
                    continue
                label = self.classes[cls_idx]
                coords = list(map(float, vals[1:]))
                points = [
                    (norm_to_pixel(coords[i], img_w), norm_to_pixel(coords[i + 1], img_h))
                    for i in range(0, len(coords), 2)
                ]
                self._shapes.append((label, points, None, None))
            except (ValueError, IndexError) as exc:
                logger.warning("%s: error on line %r: %s", self.filepath, line, exc)
