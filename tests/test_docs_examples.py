"""The headless API examples from README.md / docs must run as documented."""

import os

import numpy as np
import pytest

import labelearth_core as lec


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "labels").mkdir()
    return tmp_path


def test_obb_write_read_round_trip(workdir):
    w = lec.YOLOOBBWriter(filename="tile_001", imgSize=(1024, 1024, 3))
    w.addShape(label="building", points=[(100, 50), (300, 50), (300, 200), (100, 200)])
    w.save(targetFile="labels/tile_001.txt", classList=["building", "road"])

    reader = lec.YoloOBBReader("labels/tile_001.txt", image=(1024, 1024, 3))
    (label, points, *_), = reader.getShapes()
    assert label == "building"
    assert np.allclose(points, [(100, 50), (300, 50), (300, 200), (100, 200)], atol=1e-3)


def test_seg_write_read_round_trip(workdir):
    w = lec.YoloSegWriter(filename="tile_001", imgSize=(1024, 1024, 3))
    w.addShape(label="building", points=[(100, 50), (300, 50), (300, 200), (100, 200)])
    w.save(targetFile="labels/tile_001.seg.txt", classList=["building"])

    reader = lec.YoloSegReader("labels/tile_001.seg.txt", image=(1024, 1024, 3))
    (label, points, *_), = reader.getShapes()
    assert label == "building"
    assert np.allclose(points, [(100, 50), (300, 50), (300, 200), (100, 200)], atol=1e-3)


def _geo_project(tmp_path):
    rasterio = pytest.importorskip("rasterio")
    pytest.importorskip("cv2")
    from rasterio.transform import from_origin

    rgb = tmp_path / "rgb"
    labels = tmp_path / "labels"
    rgb.mkdir()
    labels.mkdir(exist_ok=True)
    with rasterio.open(
        rgb / "a.tif", "w", driver="GTiff", width=200, height=100, count=3, dtype="uint8",
        crs="EPSG:2180", transform=from_origin(500000, 600000, 0.5, 0.5),
    ) as dst:
        dst.write(np.zeros((3, 100, 200), dtype=np.uint8))
    (labels / "a.seg.txt").write_text("0 0.25 0.25 0.75 0.25 0.75 0.75 0.25 0.75\n")
    (labels / "classes.txt").write_text("building\n")

    p = lec.Project()
    p.label_type = "segmentation"
    p.classes = ["building"]
    p.channels = [lec.Channel(name="rgb", path=str(rgb))]
    p.labels_dir = str(labels)
    return p


def test_export_annotations_as_documented(tmp_path):
    from PIL import Image

    project = _geo_project(tmp_path)
    ok, errors = lec.export_annotations(
        project=project,
        output_dir=str(tmp_path / "export"),
        target_resolution=1.0,
        fmt="raster",
    )
    assert (ok, errors) == (1, [])
    mask = np.array(Image.open(tmp_path / "export" / "a.png"))
    assert mask.shape == (50, 100)  # 0.5 m/px source resampled to 1 m/px
    assert int((mask == 1).sum()) == 50 * 25  # class index + 1, exact area


def test_export_tiles_as_documented(tmp_path):
    project = _geo_project(tmp_path)
    lec.export_tiles(
        project=project,
        tile_size=64,
        fmt="png",
        output_dirs={"rgb": str(tmp_path / "tiles" / "rgb")},
        mask_dir=str(tmp_path / "tiles" / "masks"),
        target_resolution=0,
    )
    assert "a_0_0.png" in os.listdir(tmp_path / "tiles" / "masks")


def test_stat_tracker_keys_as_documented(tmp_path):
    tracker = lec.StatTracker.for_project(lec.Project(), main_dir=str(tmp_path))
    assert set(tracker.get_stats()) == {"total", "modified", "rejected", "seen"}
