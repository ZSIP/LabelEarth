"""Tile grid: fewest tiles, excess spread evenly, overlaps >= min_overlap."""

import os

import numpy as np
import pytest

import labelearth_core as lec
from libs.tile_exporter import _tile_starts


def _overlaps(starts, tile):
    return [tile - (b - a) for a, b in zip(starts, starts[1:])]


def test_example_from_spec():
    # 300 px image, 120 px tiles, no minimum overlap -> 3 tiles, 30 px overlaps
    assert _tile_starts(300, 120) == [0, 90, 180]


@pytest.mark.parametrize(
    "size, tile, min_overlap, expected",
    [
        (120, 120, 0, [0]),  # exactly one tile
        (100, 120, 0, [0]),  # smaller than a tile -> one (padded) tile
        (240, 120, 0, [0, 120]),  # divides evenly -> no overlap
        (241, 120, 0, [0, 61, 121]),  # 1 px too many -> third tile, overlaps 59 + 60
        (240, 120, 10, [0, 60, 120]),  # min overlap forces a third tile
        (300, 120, 30, [0, 90, 180]),  # min overlap met exactly
        (300, 120, 31, [0, 60, 120, 180]),
    ],
)
def test_tile_starts(size, tile, min_overlap, expected):
    assert _tile_starts(size, tile, min_overlap) == expected


@pytest.mark.parametrize("tile", [7, 64, 120, 512])
@pytest.mark.parametrize("min_overlap", [0, 1, 5, 6])
def test_grid_properties(tile, min_overlap):
    if min_overlap >= tile:
        pytest.skip("overlap must be smaller than the tile")
    for size in range(tile + 1, 6 * tile + 3):
        starts = _tile_starts(size, tile, min_overlap)
        assert starts[0] == 0 and starts[-1] == size - tile
        ov = _overlaps(starts, tile)
        assert min(ov) >= min_overlap
        assert max(ov) - min(ov) <= 1  # evenly spread
        # fewest tiles: one tile less could not cover the image with that overlap
        n = len(starts)
        assert n == 1 or (n - 2) * (tile - min_overlap) + tile < size


def test_invalid_overlap_is_rejected():
    with pytest.raises(ValueError):
        _tile_starts(300, 120, 120)


rasterio = pytest.importorskip("rasterio")
pytest.importorskip("cv2")


def _project(tmp_path, width, height):
    from rasterio.transform import from_origin

    rgb = tmp_path / "rgb"
    labels = tmp_path / "labels"
    rgb.mkdir()
    labels.mkdir()
    data = np.tile(np.arange(width, dtype=np.uint16) % 256, (height, 1)).astype(np.uint8)
    with rasterio.open(
        rgb / "a.tif", "w", driver="GTiff", width=width, height=height, count=1,
        dtype="uint8", crs="EPSG:2180", transform=from_origin(500000, 600000, 1.0, 1.0),
    ) as dst:
        dst.write(data[np.newaxis])
    p = lec.Project()
    p.label_type = "segmentation"
    p.classes = ["c0"]
    p.channels = [lec.Channel(name="rgb", path=str(rgb))]
    p.labels_dir = str(labels)
    return p


def test_export_tiles_uses_even_grid(tmp_path):
    project = _project(tmp_path, 300, 120)
    out = tmp_path / "tiles"
    lec.export_tiles(
        project, tile_size=120, fmt="png", output_dirs={"rgb": str(out)},
        mask_dir=str(tmp_path / "masks"), target_resolution=0,
    )
    names = sorted(f for f in os.listdir(out) if f.endswith(".png"))
    assert names == ["a_0_0.png", "a_0_1.png", "a_0_2.png"]
    # world files place the tiles at x = 0, 90, 180 px from the image origin
    xs = []
    for n in names:
        lines = (out / n.replace(".png", ".pgw")).read_text().split()
        xs.append(round(float(lines[4]) - 500000 - 0.5))
    assert xs == [0, 90, 180]


def test_export_tiles_rejects_bad_overlap(tmp_path):
    project = _project(tmp_path, 300, 120)
    with pytest.raises(lec.TileExportError, match="overlap"):
        lec.export_tiles(
            project, tile_size=120, fmt="png", output_dirs={},
            mask_dir=str(tmp_path / "masks"), target_resolution=0, min_overlap=120,
        )
