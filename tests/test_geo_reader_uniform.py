import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
import rasterio
from PyQt5.QtGui import QGuiApplication
from rasterio.transform import from_origin

from gui.qimage_utils import load_as_qimage


@pytest.fixture(scope="module")
def qapp():
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app


def _write_uniform_rgb_tif(path, value):
    data = np.full((3, 16, 16), value, dtype="uint8")
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=16,
        height=16,
        count=3,
        dtype="uint8",
        transform=from_origin(0, 0, 1, 1),
    ) as ds:
        ds.write(data)


@pytest.mark.parametrize("value", [255, 200, 128])
def test_uniform_uint8_orthophoto_keeps_its_colour(tmp_path, qapp, value):
    tif = str(tmp_path / "uniform.tif")
    _write_uniform_rgb_tif(tif, value)

    qi = load_as_qimage(tif)
    assert qi is not None and not qi.isNull()

    px = qi.pixelColor(8, 8)
    assert (px.red(), px.green(), px.blue(), px.alpha()) == (value, value, value, 255)
