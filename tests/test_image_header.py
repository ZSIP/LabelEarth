import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
import rasterio
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from rasterio.transform import from_origin

from gui import image_header
from gui.image_header import (
    MAX_IMAGE_PIXELS,
    ImageHeaderCache,
    exceeds_limit,
    make_too_large_placeholder,
    read_image_size,
)


@pytest.fixture(scope="module")
def qapp():
    # A QApplication, not a bare QGuiApplication: PySide6 keeps the first
    # application object for the whole session, and later tests create widgets.
    app = QApplication.instance() or QApplication([])
    yield app


def _write_tif(path, width, height):
    # Constant data + LZW keeps even a >limit raster tiny on disk.
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="uint8",
        transform=from_origin(0, 0, 1, 1),
        compress="lzw",
        tiled=True,
        blockxsize=256,
        blockysize=256,
    ) as ds:
        h, w = min(256, height), min(256, width)
        ds.write(np.zeros((1, h, w), dtype="uint8"), window=((0, h), (0, w)))


def test_limit_check():
    assert not exceeds_limit(None)
    assert not exceeds_limit((11000, 11000))
    assert exceeds_limit((11001, 11000))
    assert MAX_IMAGE_PIXELS == 11000 * 11000


def test_read_size_geotiff_and_png(tmp_path, qapp):
    tif = str(tmp_path / "a.tif")
    _write_tif(tif, 12000, 11000)
    assert read_image_size(tif) == (12000, 11000)

    png = str(tmp_path / "b.png")
    QImage(30, 20, QImage.Format_RGB32).save(png)
    assert read_image_size(png) == (30, 20)
    assert read_image_size(str(tmp_path / "missing.png")) is None


def test_cache_persists_and_invalidates(tmp_path, qapp):
    tif = str(tmp_path / "a.tif")
    _write_tif(tif, 12000, 12000)
    store = str(tmp_path / "cache.json")

    cache = ImageHeaderCache(store)
    assert cache.peek(tif) is None
    assert cache.is_too_large(tif)
    cache.save()

    again = ImageHeaderCache(store)
    assert again.peek(tif) == (12000, 12000)

    _write_tif(tif, 100, 100)  # file changed -> stale entry must be ignored
    assert again.peek(tif) is None
    assert not again.is_too_large(tif)


def test_prefetch_emits_and_fills_cache(tmp_path, qapp):
    paths = []
    for i in range(3):
        p = str(tmp_path / f"{i}.tif")
        _write_tif(p, 300 + i, 200)
        paths.append(p)
    cache = ImageHeaderCache(str(tmp_path / "cache.json"))
    cache.prefetch(paths)
    cache._thread.join(10)
    assert [cache.peek(p) for p in paths] == [(300, 200), (301, 200), (302, 200)]
    assert os.path.isfile(str(tmp_path / "cache.json"))


def test_placeholder(qapp):
    img = make_too_large_placeholder((12000, 6000))
    assert not img.isNull()
    assert (img.width(), img.height()) == (1600, 800)
    # corner pixel lies on a red diagonal; a point away from lines/text is grey
    assert img.pixelColor(1, 1).red() > 150 and img.pixelColor(1, 1).green() < 100
    assert img.pixelColor(img.width() // 2, 20).red() == 128
    assert image_header.too_large_message((12000, 6000)).startswith("Image too large")
