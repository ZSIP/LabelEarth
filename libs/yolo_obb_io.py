#!/usr/bin/env python
# -*- coding: utf8 -*-
import codecs
import logging
import os

from libs.constants import DEFAULT_ENCODING, TXT_EXT
from libs.yolo_coords import image_shape, norm_to_pixel, pixel_to_norm

logger = logging.getLogger(__name__)

ENCODE_METHOD = DEFAULT_ENCODING


class YOLOOBBWriter:
    """Write YOLO OBB annotation files (one oriented box per line)."""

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
        self.boxlist = []

    def addShape(self, label, points):
        """Register an oriented box.

        Parameters
        ----------
        label  : str          – class label
        points : list[tuple]  – the 4 corners in pixel coordinates [(x, y), ...]
        """
        points = [(float(x), float(y)) for x, y in points]
        if len(points) != 4:
            raise ValueError(f"An oriented box needs 4 corners, got {len(points)}")
        self.boxlist.append({"name": label, "points": points})

    def save(self, classList=None, targetFile=None):
        """Save YOLO OBB format with optimized class indexing"""
        # Determine file paths
        if targetFile is None:
            out_filepath = self.filename + TXT_EXT
            classes_filepath = os.path.join(
                os.path.dirname(os.path.abspath(self.filename)), "classes.txt"
            )
        else:
            out_filepath = targetFile
            classes_filepath = os.path.join(
                os.path.dirname(os.path.abspath(targetFile)), "classes.txt"
            )

        # Create a local copy of classList to avoid modifying the original
        local_classList = list(classList or [])

        # Build class index map from the provided classList
        # This ensures class indices are consistent with the loaded classes
        class_to_index = {}
        for i, class_name in enumerate(local_classList):
            class_to_index[class_name] = i

        # Check if any boxes have classes not in the classList and add them
        for box in self.boxlist:
            boxName = box["name"]
            if boxName not in class_to_index:
                # Add new class to the end of the list
                class_to_index[boxName] = len(local_classList)
                local_classList.append(boxName)
                logger.warning("Adding new class %r with index %d", boxName, class_to_index[boxName])

        # Write annotation file
        with codecs.open(out_filepath, "w", encoding=ENCODE_METHOD) as out_file:
            # Save in corner format (class_id, x1, y1, x2, y2, x3, y3, x4, y4)
            for box in self.boxlist:
                classIndex = class_to_index[box["name"]]

                # Normalize coordinates (pixel edge / image size, see libs.yolo_coords)
                coords = " ".join(
                    f"{pixel_to_norm(x, self.imgSize[1]):.6f} {pixel_to_norm(y, self.imgSize[0]):.6f}"
                    for x, y in box["points"]
                )
                out_file.write(f"{classIndex} {coords}\n")

        # Write classes.txt
        with codecs.open(classes_filepath, "w", encoding=ENCODE_METHOD) as classes_file:
            for c in local_classList:
                classes_file.write(c + "\n")


class YoloOBBReader:

    def __init__(self, filepath, image, classListPath=None, current_classes=None):
        # shapes: (label, [(x1, y1), (x2, y2), (x3, y3), (x4, y4)], line_color, fill_color),
        # the same layout as YoloSegReader.getShapes()
        self.shapes = []
        self.filepath = filepath

        # Use current classes from application if provided, otherwise read from classes.txt file
        if current_classes is not None and len(current_classes) > 0:
            self.classes = current_classes
            self.classListPath = None  # Mark that we're using provided classes
        else:
            # Fallback to reading classes.txt from annotation directory
            if classListPath is None:
                dir_path = os.path.dirname(os.path.realpath(self.filepath))
                self.classListPath = os.path.join(dir_path, "classes.txt")
            else:
                self.classListPath = classListPath

            # Read classes file with proper file handling
            try:
                with open(self.classListPath, "r") as classesFile:
                    self.classes = classesFile.read().strip("\n").split("\n")
            except FileNotFoundError:
                logger.warning("classes.txt not found at %s", self.classListPath)
                self.classes = []  # Use empty classes list if file not found

        # image: QImage (GUI) or (height, width[, channels]) tuple (headless use)
        self.imgSize = image_shape(image)

        self.parseYoloOBBFormat()

    def getShapes(self):
        return self.shapes

    def _add_shape(self, label, points):
        """Store a parsed box as (label, [4 corners in pixels], line_color, fill_color)."""
        self.shapes.append((label, points, None, None))

    def parseYoloOBBFormat(self):
        """Parse YOLO OBB format - only corner format is supported"""
        with open(self.filepath, "r") as bndBoxFile:
            # Read all lines at once
            lines = bndBoxFile.readlines()

        # Skip header line if present
        start_idx = 1 if (lines and lines[0].strip() == "YOLO_OBB") else 0

        # Cache image dimensions for faster access
        img_height = self.imgSize[0]
        img_width = self.imgSize[1]
        num_classes = len(self.classes)

        # Process all lines
        for line in lines[start_idx:]:
            line = line.strip()
            if not line:
                continue

            values = line.split()

            # Format: class_id, x1, y1, x2, y2, x3, y3, x4, y4
            if len(values) >= 9:
                try:
                    classIndex = values[0].strip()
                    if not classIndex:
                        continue

                    classIdx = int(classIndex)
                    if classIdx < 0 or classIdx >= num_classes:
                        logger.warning(
                            "%s: skipping line with invalid class index %d (%d classes): %r",
                            self.filepath,
                            classIdx,
                            num_classes,
                            line,
                        )
                        continue

                    label = self.classes[classIdx]

                    # Convert normalized coordinates to pixel coordinates (optimized)
                    x1, y1, x2, y2, x3, y3, x4, y4 = map(float, values[1:9])

                    # Normalised → pixel edge coordinates (see libs.yolo_coords)
                    self._add_shape(
                        label,
                        [
                            (norm_to_pixel(x1, img_width), norm_to_pixel(y1, img_height)),
                            (norm_to_pixel(x2, img_width), norm_to_pixel(y2, img_height)),
                            (norm_to_pixel(x3, img_width), norm_to_pixel(y3, img_height)),
                            (norm_to_pixel(x4, img_width), norm_to_pixel(y4, img_height)),
                        ],
                    )
                except (ValueError, IndexError) as e:
                    logger.warning("%s: skipping malformed line %r: %s", self.filepath, line, e)
                    continue
            else:
                logger.warning(
                    "%s: skipping line with incorrect number of values: %r", self.filepath, line
                )
