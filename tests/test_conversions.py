"""End-to-end conversions between GIS vectors and YOLO labels, and between label formats.

The raster is 100 × 50 px at 1 m/px in EPSG:2180 with its top-left corner at
(500000, 600050), so a ground point (x, y) has normalised coordinates
((x − 500000) / 100, (600050 − y) / 50).
"""

import json
import math
import os

import numpy as np
import pytest

import labelearth_core as lec

rasterio = pytest.importorskip("rasterio")
gpd = pytest.importorskip("geopandas")
pytest.importorskip("cv2")
from shapely.geometry import LineString, Point, Polygon  # noqa: E402

LEFT, TOP, W, H = 500000.0, 600050.0, 100, 50


def _write_raster(directory, name="a.tif"):
    from rasterio.transform import from_origin

    os.makedirs(directory, exist_ok=True)
    with rasterio.open(
        os.path.join(directory, name), "w", driver="GTiff", width=W, height=H, count=1,
        dtype="uint8", crs="EPSG:2180", transform=from_origin(LEFT, TOP, 1.0, 1.0),
    ) as dst:
        dst.write(np.zeros((1, H, W), dtype=np.uint8))


def _write_vector(directory, features, **attrs):
    os.makedirs(directory, exist_ok=True)
    gdf = gpd.GeoDataFrame(
        {"class": [cls for cls, _ in features], **attrs},
        geometry=[geom for _, geom in features],
        crs="EPSG:2180",
    )
    gdf.to_file(os.path.join(directory, "v.geojson"), driver="GeoJSON")
    return str(directory)


def _read_seg(path):
    """[(class, {(x, y), …})] with coordinates rounded to 4 decimals."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            vals = line.split()
            coords = [round(float(v), 4) for v in vals[1:]]
            rows.append((int(vals[0]), set(zip(coords[0::2], coords[1::2]))))
    return rows


def _norm(x, y):
    return round((x - LEFT) / W, 4), round((TOP - y) / H, 4)


def _classes(directory):
    with open(os.path.join(directory, "classes.txt"), encoding="utf-8") as f:
        return f.read().split()


@pytest.fixture
def raster_dir(tmp_path):
    _write_raster(str(tmp_path / "rasters"))
    return str(tmp_path / "rasters")


# ---------------------------------------------------------------------------
# Vector → YOLO
# ---------------------------------------------------------------------------


def test_polygon_to_yolo(raster_dir, tmp_path):
    square = [(500010, 600020), (500030, 600020), (500030, 600040), (500010, 600040)]
    vectors = _write_vector(
        tmp_path / "vec",
        [("roof", Polygon(square)), ("tree", Polygon([(500200, 600020), (500230, 600020), (500230, 600040)]))],
    )
    out = str(tmp_path / "out")
    assert lec.polygon_to_yolo(raster_dir, vectors, out) == (1, [])

    assert _classes(out) == ["roof", "tree"]
    # the "tree" polygon lies outside the raster and is not written
    assert _read_seg(os.path.join(out, "a.seg.txt")) == [(0, {_norm(x, y) for x, y in square})]


def test_line_to_yolo_and_rebuffer(raster_dir, tmp_path):
    vectors = _write_vector(tmp_path / "vec", [("road", LineString([(500010, 600025), (500090, 600025)]))])
    out = str(tmp_path / "out")
    assert lec.line_to_yolo(raster_dir, vectors, out, default_width=10) == (1, [])

    # default_width is the full width of the strip: 5 m on each side of the centre line
    strip = {_norm(500010, 600030), _norm(500090, 600030), _norm(500090, 600020), _norm(500010, 600020)}
    seg_path = os.path.join(out, "a.seg.txt")
    assert _read_seg(seg_path) == [(0, strip)]

    sidecar = lec.read_sidecar(os.path.join(out, "a.lblines.json"))
    assert sidecar["crs"] == "EPSG:2180"
    assert [(s["label"], s["width"]) for s in sidecar["line_shapes"]] == [("road", 10)]
    # one sidecar entry per .seg.txt line, in the same order
    assert len(sidecar["line_shapes"]) == len(_read_seg(seg_path))

    # rebuffering from the stored centre line with a new width
    assert lec.rebuffer_from_sidecar(os.path.join(out, "a.lblines.json"), seg_path, 20) is None
    wide = {_norm(500010, 600035), _norm(500090, 600035), _norm(500090, 600015), _norm(500010, 600015)}
    assert _read_seg(seg_path) == [(0, wide)]


def test_line_width_attribute(raster_dir, tmp_path):
    vectors = _write_vector(
        tmp_path / "vec", [("road", LineString([(500010, 600025), (500090, 600025)]))], width=[4.0]
    )
    out = str(tmp_path / "out")
    assert lec.line_to_yolo(raster_dir, vectors, out, default_width=10, width_attr="width") == (1, [])
    ys = {y for _, pts in _read_seg(os.path.join(out, "a.seg.txt")) for _, y in pts}
    assert ys == {_norm(LEFT, 600027)[1], _norm(LEFT, 600023)[1]}  # 4 m wide, not 10 m


def test_point_to_yolo_square_and_circle(raster_dir, tmp_path):
    vectors = _write_vector(tmp_path / "vec", [("well", Point(500050, 600025))])

    out = str(tmp_path / "square")
    assert lec.point_to_yolo(raster_dir, vectors, out, default_radius=5, buffer_shape="square") == (1, [])
    square = {_norm(500045, 600030), _norm(500055, 600030), _norm(500055, 600020), _norm(500045, 600020)}
    assert _read_seg(os.path.join(out, "a.seg.txt")) == [(0, square)]
    assert _classes(out) == ["well"]

    out = str(tmp_path / "circle")
    assert lec.point_to_yolo(raster_dir, vectors, out, default_radius=5) == (1, [])
    [(cls, pts)] = _read_seg(os.path.join(out, "a.seg.txt"))
    assert cls == 0 and len(pts) > 16
    for nx, ny in pts:  # every vertex lies 5 m from the point
        assert math.isclose(math.hypot(nx * W - 50, ny * H - 25), 5.0, abs_tol=0.01)


# ---------------------------------------------------------------------------
# YOLO → vector
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fmt, ext", [(lec.FORMAT_GEOJSON, ".geojson"), (lec.FORMAT_GPKG, ".gpkg")])
def test_yolo_to_vector_round_trip(raster_dir, tmp_path, fmt, ext):
    square = Polygon([(500010, 600020), (500030, 600020), (500030, 600040), (500010, 600040)])
    labels = str(tmp_path / "labels")
    assert lec.polygon_to_yolo(raster_dir, _write_vector(tmp_path / "vec", [("roof", square)]), labels) == (1, [])

    out = str(tmp_path / ("back" + ext))
    assert lec.yolo_to_vector(labels, raster_dir, out, output_format=fmt) == (1, [])

    back = gpd.read_file(out)
    assert back.crs.to_epsg() == 2180
    assert list(back["class"]) == ["roof"]
    assert back.geometry.iloc[0].symmetric_difference(square).area < 1e-6


# ---------------------------------------------------------------------------
# OBB ↔ segmentation
# ---------------------------------------------------------------------------


def test_obb_seg_round_trip_on_non_square_image(raster_dir, tmp_path):
    labels, seg, obb = tmp_path / "labels", str(tmp_path / "seg"), str(tmp_path / "obb")
    labels.mkdir()
    # a rectangle rotated by 45° in pixel space of the 100 × 50 px image
    px = [(30, 25), (40, 15), (60, 35), (50, 45)]
    norm = [(x / W, y / H) for x, y in px]
    (labels / "a.txt").write_text("0 " + " ".join(f"{v:.6f}" for p in norm for v in p) + "\n")
    (labels / "b.txt").write_text("0 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2\n")

    assert lec.convert_directory(str(labels), seg, "obb2seg", ["c0"]) == (2, [])
    assert _read_seg(os.path.join(seg, "a.seg.txt")) == [(0, {(round(x, 4), round(y, 4)) for x, y in norm})]

    # seg → OBB needs the image aspect ratio; b has no image and uses the fallback size
    assert lec.convert_directory(seg, obb, "seg2obb", ["c0"], img_dir=raster_dir) == (2, [])
    [(cls, corners)] = _read_seg(os.path.join(obb, "a.txt"))
    assert cls == 0
    assert corners == {(round(x, 4), round(y, 4)) for x, y in norm}


# ---------------------------------------------------------------------------
# Project file
# ---------------------------------------------------------------------------


def test_project_save_load_round_trip(tmp_path):
    p = lec.Project()
    p.label_type = "segmentation"
    p.classes = ["budynek", "droga"]
    p.channels = [lec.Channel("rgb", str(tmp_path / "rgb")), lec.Channel("dsm", str(tmp_path / "dsm"))]
    p.labels_dir = str(tmp_path / "labels")
    p.stat_entry("a.png")["rejected"] = True
    p._stat_dirty = True

    path = str(tmp_path / "nested" / "p.lbproj")
    p.save(path)
    assert not p._stat_dirty
    with open(path, encoding="utf-8") as f:
        assert "budynek" in f.read()  # non-ASCII-safe JSON, written as UTF-8

    q = lec.Project.load(path)
    assert q.label_type == "segmentation"
    assert q.classes == ["budynek", "droga"]
    assert [(c.name, c.path) for c in q.channels] == [(c.name, c.path) for c in p.channels]
    assert q.labels_dir == p.labels_dir
    assert q.stat == p.stat
    assert q.rejected_stems() == {"a"}

