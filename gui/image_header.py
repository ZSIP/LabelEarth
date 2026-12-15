#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Image header probing, size limit and "too large" placeholder.

Decoding very large rasters (especially orthophotos) makes the UI unusable, so
the application refuses to load images above ``MAX_IMAGE_PIXELS``.  Only the
file header is read to decide this; the result is cached per file (validated by
mtime + file size), optionally warmed up by a background thread and persisted
on disk so that the headers of a project are not re-read on every start.
"""

import json
import logging
import os
import tempfile
from threading import Lock, Thread
from typing import Iterable, Optional, Tuple

from PyQt5.QtCore import QObject, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QImage, QImageReader, QPainter, QPen

from libs.geo_reader import is_geo_file

logger = logging.getLogger(__name__)

MAX_IMAGE_WIDTH = 11000
MAX_IMAGE_HEIGHT = 11000
MAX_IMAGE_PIXELS = MAX_IMAGE_WIDTH * MAX_IMAGE_HEIGHT

_CACHE_VERSION = 1
_CACHE_PATH = os.path.join(os.path.expanduser("~"), ".labelEarthHeaders.json")

Size = Tuple[int, int]


def exceeds_limit(size: Optional[Size]) -> bool:
    """True if *size* (width, height) has more than ``MAX_IMAGE_PIXELS`` pixels."""
    return size is not None and size[0] * size[1] > MAX_IMAGE_PIXELS


def read_image_size(path: str) -> Optional[Size]:
    """Read (width, height) from the file header without decoding pixels.

    Returns None when the size cannot be determined.
    """
    if is_geo_file(path):
        try:
            import rasterio

            with rasterio.open(path) as ds:
                return int(ds.width), int(ds.height)
        except Exception:
            return None
    try:
        reader = QImageReader(path)
        reader.setAutoTransform(False)
        sz = reader.size()
        if sz.isValid():
            return sz.width(), sz.height()
    except Exception:
        pass
    # Formats Qt cannot parse (e.g. .jp2, .img) may still be readable by GDAL.
    try:
        import rasterio

        with rasterio.open(path) as ds:
            return int(ds.width), int(ds.height)
    except Exception:
        return None


class ImageHeaderCache(QObject):
    """Thread-safe cache of image dimensions with background prefetching."""

    # Emitted (from the worker thread, delivered queued to the GUI thread)
    # for every path whose header has been read by ``prefetch``.
    headerRead = pyqtSignal(str)

    def __init__(self, cache_path: Optional[str] = _CACHE_PATH):
        super().__init__()
        self._cache_path = cache_path
        self._lock = Lock()
        # path -> [mtime_ns, file_size, width, height]; width/height 0 = unreadable
        self._entries: dict = {}
        self._generation = 0
        self._thread: Optional[Thread] = None
        self._load()

    @staticmethod
    def _stat_key(path: str):
        try:
            st = os.stat(path)
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def _lookup(self, path: str, key) -> Optional[Size]:
        """Return the cached size (or (0, 0) for unreadable) when still valid."""
        with self._lock:
            entry = self._entries.get(path)
        if entry is not None and (entry[0], entry[1]) == key:
            return entry[2], entry[3]
        return None

    def peek(self, path: str) -> Optional[Size]:
        """Cached size only; never touches the file contents. None if unknown."""
        key = self._stat_key(path)
        if key is None:
            return None
        cached = self._lookup(path, key)
        if cached is None or cached == (0, 0):
            return None
        return cached

    def get_size(self, path: str) -> Optional[Size]:
        """Cached size, reading the header synchronously on a cache miss."""
        key = self._stat_key(path)
        if key is None:
            return None
        cached = self._lookup(path, key)
        if cached is not None:
            return None if cached == (0, 0) else cached
        size = read_image_size(path)
        with self._lock:
            self._entries[path] = [key[0], key[1], size[0] if size else 0, size[1] if size else 0]
        return size

    def is_too_large(self, path: str) -> bool:
        return exceeds_limit(self.get_size(path))

    def prefetch(self, paths: Iterable[str]) -> None:
        """Read the headers of *paths* in a background thread.

        A new call supersedes any prefetch still running (the older worker stops
        at its next file); already-cached files are skipped.
        """
        paths = list(paths)
        with self._lock:
            self._generation += 1
            generation = self._generation

        def _work():
            for path in paths:
                if generation != self._generation:
                    return
                key = self._stat_key(path)
                if key is None or self._lookup(path, key) is not None:
                    continue
                try:
                    self.get_size(path)
                except Exception:
                    continue
                self.headerRead.emit(path)
            if generation == self._generation:
                self.save()

        self._thread = Thread(target=_work, name="ImageHeaderPrefetch", daemon=True)
        self._thread.start()

    def cancel_prefetch(self) -> None:
        with self._lock:
            self._generation += 1

    def _load(self) -> None:
        if not self._cache_path or not os.path.isfile(self._cache_path):
            return
        try:
            with open(self._cache_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("version") != _CACHE_VERSION:
                return
            for path, entry in data.get("entries", {}).items():
                if isinstance(entry, list) and len(entry) == 4:
                    self._entries[path] = [int(v) for v in entry]
        except Exception as exc:
            logger.warning("Ignoring unreadable header cache %s: %s", self._cache_path, exc)
            self._entries = {}

    def save(self) -> None:
        if not self._cache_path:
            return
        with self._lock:
            snapshot = {p: e for p, e in self._entries.items() if os.path.exists(p)}
        try:
            fd, tmp = tempfile.mkstemp(
                dir=os.path.dirname(self._cache_path), prefix=".labelEarthHeaders."
            )
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"version": _CACHE_VERSION, "entries": snapshot}, f)
            os.replace(tmp, self._cache_path)
        except Exception as exc:
            logger.warning("Cannot save header cache: %s", exc)


header_cache = ImageHeaderCache()


def too_large_message(size: Size) -> str:
    return (
        f"Image too large: {size[0]} \u00d7 {size[1]} px "
        f"({size[0] * size[1] / 1e6:.0f} MP)\n"
        f"Maximum allowed: {MAX_IMAGE_WIDTH} \u00d7 {MAX_IMAGE_HEIGHT} px "
        f"({MAX_IMAGE_PIXELS / 1e6:.0f} MP)"
    )


def make_too_large_placeholder(size: Size, max_side: int = 1600) -> QImage:
    """Grey image crossed out with red diagonals and a size-limit notice.

    The placeholder keeps the aspect ratio of the real image (longest side
    ``max_side``) so the layout of the view resembles the original.
    """
    w, h = max(1, size[0]), max(1, size[1])
    scale = max_side / max(w, h)
    pw, ph = max(200, round(w * scale)), max(200, round(h * scale))

    image = QImage(pw, ph, QImage.Format_RGB32)
    image.fill(QColor(128, 128, 128))
    painter = QPainter(image)
    try:
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(210, 30, 30))
        pen.setWidth(max(4, pw // 150))
        painter.setPen(pen)
        painter.drawLine(QPointF(0, 0), QPointF(pw, ph))
        painter.drawLine(QPointF(0, ph), QPointF(pw, 0))

        # Shrink the font until the wrapped text fits inside the central area.
        text = too_large_message(size)
        flags = Qt.AlignCenter | Qt.TextWordWrap
        text_rect = QRectF(pw * 0.05, ph * 0.05, pw * 0.9, ph * 0.9)
        font = QFont()
        font.setBold(True)
        pixel_size = max(8, min(pw, ph) // 14)
        while True:
            font.setPixelSize(pixel_size)
            painter.setFont(font)
            bounds = painter.boundingRect(text_rect, flags, text)
            fits = bounds.width() <= pw * 0.8 and bounds.height() <= ph * 0.5
            if fits or pixel_size <= 8:
                break
            pixel_size -= 1
        painter.fillRect(bounds.adjusted(-10, -6, 10, 6), QColor(40, 40, 40, 220))
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(text_rect, flags, text)
    finally:
        painter.end()
    return image
