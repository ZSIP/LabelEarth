"""Images in subdirectories of a channel are exported and converted like top-level ones.

Channels may organise the same scenes differently (here: main channel in
``rgb/2024/<area>/``, DSM channel flat); scenes are matched by file name stem.
"""

import os

import numpy as np
import pytest

import labelearth_core as lec

rasterio = pytest.importorskip("rasterio")
pytest.importorskip("cv2")
from PIL import Image  # noqa: E402


def _write_tif(path, value, width=32, height=16):
    from rasterio.transform import from_origin

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with rasterio.open(
        path, "w", driver="GTiff", width=width, height=height, count=1, dtype="uint8",
        crs="EPSG:2180", transform=from_origin(500000, 600000, 1.0, 1.0),
    ) as dst:
        dst.write(np.full((1, height, width), value, dtype=np.uint8))


@pytest.fixture
def project(tmp_path):
    rgb, dsm, labels = tmp_path / "rgb", tmp_path / "dsm", tmp_path / "labels"
    _write_tif(str(rgb / "a.tif"), 10)
    _write_tif(str(rgb / "2024" / "north" / "b.tif"), 20)
    _write_tif(str(dsm / "a.tif"), 30)
    _write_tif(str(dsm / "b.tif"), 40)
    labels.mkdir()
    for stem in ("a", "b"):
        (labels / f"{stem}.seg.txt").write_text("0 0.0 0.0 0.5 0.0 0.5 1.0 0.0 1.0\n")
    p = lec.Project()
    p.label_type = "segmentation"
    p.classes = ["c0"]
    p.channels = [lec.Channel(name="rgb", path=str(rgb)), lec.Channel(name="dsm", path=str(dsm))]
    p.labels_dir = str(labels)
    return p


def test_tile_export_includes_subdirectories(project, tmp_path):
    out = {"rgb": str(tmp_path / "t_rgb"), "dsm": str(tmp_path / "t_dsm")}
    lec.export_tiles(
        project, tile_size=32, fmt="png", output_dirs=out,
        mask_dir=str(tmp_path / "t_mask"), target_resolution=0,
    )
    for d in ("t_rgb", "t_dsm", "t_mask"):
        stems = {name.split("_")[0] for name in os.listdir(tmp_path / d) if name.endswith(".png")}
        assert stems == {"a", "b"}, d


def test_channel_export_includes_subdirectories(project, tmp_path):
    out = {"rgb": str(tmp_path / "e_rgb"), "dsm": str(tmp_path / "e_dsm")}
    lec.export_channels(
        project, fmt="png", output_dirs=out, output_dir_geotiff="",
        target_channel="rgb", target_resolution=0,
    )
    for d in ("e_rgb", "e_dsm"):
        assert sorted(n for n in os.listdir(tmp_path / d) if n.endswith(".png")) == ["a.png", "b.png"]


def test_raster_annotation_export_reads_size_from_subdirectory(project, tmp_path):
    ok, errors = lec.export_annotations(project, str(tmp_path / "ann"), fmt="raster")
    assert (ok, errors) == (2, [])
    # b.tif (32×16) lives in rgb/2024/north — without it the 1024×1024 fallback is used
    assert Image.open(tmp_path / "ann" / "b.png").size == (32, 16)


def test_seg_to_obb_reads_size_from_subdirectory(project, tmp_path):
    ok, errors = lec.convert_directory(
        project.labels_dir, str(tmp_path / "obb"), "seg2obb", project.classes,
        img_dir=project.channels[0].path,
    )
    assert (ok, errors) == (2, [])
    assert sorted(os.listdir(tmp_path / "obb")) == ["a.txt", "b.txt", "classes.txt"]
