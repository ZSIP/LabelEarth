"""YOLO coordinate convention: one convention across writers, readers and exporters."""

import numpy as np
import pytest

from libs.yolo_coords import fill_polygons, image_shape, norm_to_pixel, pixel_to_norm


def test_standard_yolo_convention():
    assert pixel_to_norm(0, 1024) == 0.0
    assert pixel_to_norm(512, 1024) == 0.5
    assert pixel_to_norm(1024, 1024) == 1.0  # right edge of the last pixel
    assert pixel_to_norm(1023, 1024) == pytest.approx(1023 / 1024)
    assert norm_to_pixel(0.5, 1024) == 512.0
    assert norm_to_pixel(1.0, 1024) == 1024.0
    # clamped
    assert pixel_to_norm(-5, 100) == 0.0 and pixel_to_norm(150, 100) == 1.0


def test_round_trip_is_lossless():
    for px in (0.0, 0.5, 13.25, 511.0, 1023.0, 1024.0):
        assert norm_to_pixel(pixel_to_norm(px, 1024), 1024) == pytest.approx(px)


def test_mask_fill_covers_exact_pixels():
    # Square from 25 % to 75 % of a 100 × 50 mask → 50 × 25 pixels (12.5–37.5 in y)
    mask = np.zeros((50, 100), dtype=np.uint16)
    fill_polygons(mask, [([(0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)], 3)])
    ys, xs = np.nonzero(mask)
    assert (xs.min(), xs.max()) == (25, 74)
    assert int((mask == 3).sum()) == 50 * 25


def test_full_image_polygon_fills_whole_mask():
    mask = np.zeros((8, 10), dtype=np.uint8)
    fill_polygons(mask, [([(0, 0), (1, 0), (1, 1), (0, 1)], 1)])
    assert mask.all()


def test_later_polygons_paint_over_earlier_ones():
    mask = np.zeros((10, 10), dtype=np.uint8)
    full = [(0, 0), (1, 0), (1, 1), (0, 1)]
    fill_polygons(mask, [(full, 1), ([(0, 0), (0.5, 0), (0.5, 1), (0, 1)], 2)])
    assert (mask[:, :5] == 2).all() and (mask[:, 5:] == 1).all()


def test_image_shape_accepts_tuple_and_rejects_none():
    assert image_shape((100, 200)) == [100, 200, 3]
    assert image_shape((100, 200, 1)) == [100, 200, 1]
    with pytest.raises(ValueError):
        image_shape(None)
