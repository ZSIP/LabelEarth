"""The .lblines.json sidecar stays aligned with the .seg.txt lines (line i ↔ entry i)."""

import json
from types import SimpleNamespace

import pytest

from libs.line_to_yolo import (
    get_shape_stored_width,
    read_sidecar,
    realign_sidecar,
    rebuffer_from_sidecar,
    rebuffer_single_shape_points,
)


def _sidecar():
    return {
        "version": 1,
        "image_bounds": [0.0, 0.0, 100.0, 100.0],
        "line_shapes": [
            {"label": "road", "class_id": 0, "width": 4.0, "centerline": [[10, 10], [90, 10]]},
            {"label": "road", "class_id": 0, "width": 6.0, "centerline": [[10, 50], [90, 50]]},
            {"label": "path", "class_id": 1, "width": 2.0, "centerline": [[10, 90], [90, 90]]},
        ],
    }


def test_realign_after_delete_add_and_class_change():
    # saved file: old shape 2 (class changed to "road"), a hand-drawn shape, old shape 1;
    # old shape 0 was deleted
    new = realign_sidecar(_sidecar(), [2, None, 1], ["road", "building", "road"], ["road", "path", "building"])
    shapes = new["line_shapes"]
    assert len(shapes) == 3
    assert shapes[0]["centerline"] == [[10, 90], [90, 90]]
    assert (shapes[0]["label"], shapes[0]["class_id"], shapes[0]["width"]) == ("road", 0, 2.0)
    assert shapes[1] is None
    assert shapes[2]["centerline"] == [[10, 50], [90, 50]]
    assert new["image_bounds"] == [0.0, 0.0, 100.0, 100.0]


def test_realign_ignores_out_of_range_indices():
    new = realign_sidecar(_sidecar(), [7, -1], ["road", "road"], ["road"])
    assert new["line_shapes"] == [None, None]


def test_null_entries_are_skipped(tmp_path):
    sc = realign_sidecar(_sidecar(), [None, 1], ["building", "road"], ["road", "building"])
    assert get_shape_stored_width(sc, 0) is None
    assert get_shape_stored_width(sc, 1) == 6.0
    assert rebuffer_single_shape_points(sc, 0, 5.0, 100, 100) is None
    assert rebuffer_single_shape_points(sc, 1, 5.0, 100, 100) is not None

    path = tmp_path / "a.lblines.json"
    path.write_text(json.dumps(sc), encoding="utf-8")
    seg = tmp_path / "a.seg.txt"
    assert rebuffer_from_sidecar(str(path), str(seg), 5.0) is None
    assert len(seg.read_text().splitlines()) == 1


pytest.importorskip("PySide6")


def test_gui_save_realigns_sidecar(tmp_path):
    """AnnotationManagerMixin._syncLineSidecar: delete the first road, save, indices follow."""
    from modules.annotation_manager import AnnotationManagerMixin

    seg_path = tmp_path / "a.seg.txt"
    (tmp_path / "a.lblines.json").write_text(json.dumps(_sidecar()), encoding="utf-8")

    window = SimpleNamespace(labelHist=["road", "path"])
    second = SimpleNamespace(label="road", sidecar_index=1)
    third = SimpleNamespace(label="path", sidecar_index=2)
    drawn = SimpleNamespace(label="path", sidecar_index=None)

    AnnotationManagerMixin._syncLineSidecar(window, str(seg_path), [second, third, drawn])

    sc = read_sidecar(str(tmp_path / "a.lblines.json"))
    assert [s and s["centerline"][0] for s in sc["line_shapes"]] == [[10, 50], [10, 90], None]
    assert (second.sidecar_index, third.sidecar_index, drawn.sidecar_index) == (0, 1, None)

    # all shapes deleted -> empty list, nothing points into the sidecar any more
    AnnotationManagerMixin._syncLineSidecar(window, str(seg_path), [])
    assert read_sidecar(str(tmp_path / "a.lblines.json"))["line_shapes"] == []
