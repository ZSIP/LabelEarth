import logging

import pytest

from libs.stat_tracker import StatTracker
from libs.project import Project
from libs.yolo_coords import read_label_lines


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return str(path)


def test_obb_lines_and_skipped_count(tmp_path, caplog):
    p = _write(
        tmp_path / "a.txt",
        "YOLO_OBB\n"
        "0 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2\n"
        "1 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2 0.99\n"  # extra value ignored
        "0 0.1 0.1\n"  # too short
        "x 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2\n"  # bad class
        "5 0.1 0.1 0.2 0.1 0.2 0.2 0.1 0.2\n"  # unknown class
        "\n",
    )
    with caplog.at_level(logging.WARNING):
        rows = read_label_lines(p, 2, obb=True)
    assert [c for c, _ in rows] == [0, 1]
    assert all(len(coords) == 8 for _, coords in rows)
    assert "Skipped 3 invalid label line(s)" in caplog.text


def test_seg_lines_require_whole_pairs(tmp_path, caplog):
    p = _write(
        tmp_path / "a.seg.txt",
        "0 0.1 0.1 0.2 0.1 0.2 0.2\n"
        "0 0.1 0.1 0.2 0.1 0.2\n"  # odd number of coordinates
        "7 0.1 0.1 0.2 0.1 0.2 0.2\n",
    )
    assert len(read_label_lines(p, 1, obb=False)) == 1
    assert len(read_label_lines(p, None, obb=False)) == 2  # any class accepted
    assert "Skipped 2 invalid" in caplog.text


def test_valid_file_logs_nothing(tmp_path, caplog):
    p = _write(tmp_path / "a.seg.txt", "0 0.1 0.1 0.2 0.1 0.2 0.2\n")
    with caplog.at_level(logging.WARNING):
        read_label_lines(p, 1, obb=False)
    assert caplog.text == ""


def test_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_label_lines(str(tmp_path / "missing.txt"), 1, obb=True)


def test_malformed_modified_shapes_are_reported(tmp_path, caplog):
    project = Project()
    project.stat["a.png"] = {"modified_shapes": "not json"}
    tracker = StatTracker.for_project(project, main_dir=str(tmp_path))
    with caplog.at_level(logging.WARNING):
        tracker.mark_shape_modified("a.png", ("car", ((1, 2), (3, 4))))
    assert "Ignoring malformed modified_shapes of a.png" in caplog.text
    assert '"car"' in project.stat["a.png"]["modified_shapes"]


def test_stats_count_only_images_of_main_dir(tmp_path):
    main = tmp_path / "rgb"
    (main / "sub").mkdir(parents=True)
    for name in ("a.png", "b.png", "sub/c.tif"):
        (main / name).write_bytes(b"x")
    project = Project()
    # left over from an older version: entry under a secondary-channel name
    project.stat["a.tif"] = {"modified": True, "rejected": True, "view_time": "2026-01-01 10:00:00"}
    tracker = StatTracker.for_project(project, main_dir=str(main))
    tracker.mark_modified("a.png")
    tracker.mark_viewed("c.tif")
    assert set(project.stat) == {"a.tif", "a.png", "b.png", "c.tif"}
    assert tracker.get_stats() == {"total": 3, "modified": 1, "rejected": 0, "seen": 1}
