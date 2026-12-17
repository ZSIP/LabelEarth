"""Annotation export and tile export write class-index masks of the same type."""

import numpy as np
import pytest

import labelearth_core as lec
from libs.yolo_coords import class_mask_dtype

rasterio = pytest.importorskip("rasterio")
pytest.importorskip("cv2")
from PIL import Image  # noqa: E402


def _project(tmp_path, n_classes):
    from rasterio.transform import from_origin

    rgb = tmp_path / "rgb"
    labels = tmp_path / "labels"
    rgb.mkdir()
    labels.mkdir()
    with rasterio.open(
        rgb / "a.tif", "w", driver="GTiff", width=64, height=32, count=1, dtype="uint8",
        crs="EPSG:2180", transform=from_origin(500000, 600000, 1.0, 1.0),
    ) as dst:
        dst.write(np.zeros((1, 32, 64), dtype=np.uint8))
    last = n_classes - 1
    (labels / "a.seg.txt").write_text(f"{last} 0.0 0.0 0.5 0.0 0.5 1.0 0.0 1.0\n")

    p = lec.Project()
    p.label_type = "segmentation"
    p.classes = [f"c{i}" for i in range(n_classes)]
    p.channels = [lec.Channel(name="rgb", path=str(rgb))]
    p.labels_dir = str(labels)
    return p


def test_mask_dtype_rule():
    assert class_mask_dtype(1) == np.uint8
    assert class_mask_dtype(255) == np.uint8
    assert class_mask_dtype(256) == np.uint16
    with pytest.raises(ValueError):
        class_mask_dtype(70000)


@pytest.mark.parametrize("n_classes, dtype", [(3, np.uint8), (300, np.uint16)])
def test_annotation_and_tile_masks_match(tmp_path, n_classes, dtype):
    project = _project(tmp_path, n_classes)

    ok, errors = lec.export_annotations(project, str(tmp_path / "ann"), fmt="raster")
    assert (ok, errors) == (1, [])
    ann = np.array(Image.open(tmp_path / "ann" / "a.png"))

    lec.export_tiles(
        project, tile_size=64, fmt="png", output_dirs={},
        mask_dir=str(tmp_path / "tiles"), target_resolution=0,
    )
    # the tiles folder also holds world files (.pgw); pick the mask image only
    tile_png = sorted((tmp_path / "tiles").glob("*.png"))[0]
    tile = np.array(Image.open(tile_png))

    assert ann.dtype == tile.dtype == dtype
    # the last class keeps its value (index + 1) in both masks — no overflow
    assert ann.max() == tile.max() == n_classes
    assert np.array_equal(ann, tile[:32, :64])


def test_jpg_mask_tiles_reject_more_than_255_classes(tmp_path):
    project = _project(tmp_path, 300)
    with pytest.raises(lec.TileExportError, match="255"):
        lec.export_tiles(
            project, tile_size=64, fmt="jpg", output_dirs={},
            mask_dir=str(tmp_path / "tiles"), target_resolution=0,
        )


def test_obb_writer_requires_four_corners():
    w = lec.YOLOOBBWriter("file", imgSize=(10, 10, 3))
    with pytest.raises(ValueError):
        w.addShape("building", [(0, 0), (1, 0), (1, 1)])
