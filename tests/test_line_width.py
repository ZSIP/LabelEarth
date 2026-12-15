import json

from libs.line_to_yolo import get_shape_stored_width, rebuffer_from_sidecar


def _make_sidecar(path):
    sidecar = {
        "image_bounds": [0.0, 0.0, 100.0, 100.0],
        "line_shapes": [
            {"class_id": 0, "centerline": [[10, 10], [90, 10]], "width": 30.0},
            {"class_id": 0, "centerline": [[10, 80], [90, 80]], "width": 5.5},
        ],
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(sidecar, fh)
    return sidecar


def _polygon_ys(seg_line):
    values = [float(v) for v in seg_line.split()[1:]]
    return values[1::2]


def test_rebuffer_uses_stored_widths_per_shape(tmp_path):
    sidecar_path = str(tmp_path / "a.lblines.json")
    seg_path = str(tmp_path / "a.seg.txt")
    _make_sidecar(sidecar_path)

    assert rebuffer_from_sidecar(sidecar_path, seg_path, 1.0, use_stored_widths=True) is None

    lines = [ln for ln in open(seg_path, encoding="utf-8").read().splitlines() if ln]
    assert len(lines) == 2
    spans = [max(_polygon_ys(ln)) - min(_polygon_ys(ln)) for ln in lines]
    # First road stored at 30 wide, second at 5.5 — each keeps its own width.
    assert spans[0] > spans[1] * 3


def test_stored_width_read_back_from_sidecar(tmp_path):
    sidecar_path = str(tmp_path / "a.lblines.json")
    sidecar = _make_sidecar(sidecar_path)
    assert get_shape_stored_width(sidecar, 0) == 30.0
    assert get_shape_stored_width(sidecar, 1) == 5.5
