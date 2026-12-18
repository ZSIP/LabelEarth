import json
import os
import sqlite3
import threading
import time
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtWidgets import QApplication

from libs import vector_schema
from modules.line_to_yolo_dialog import LineToYoloDialog
from modules.point_to_yolo_dialog import PointToYoloDialog
from modules.vector_to_yolo_dialog import PolygonToYoloDialog


def wait_until(app, predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while not predicate():
        app.processEvents()
        assert time.monotonic() < deadline, "Timed out waiting for attribute scan"
        time.sleep(0.005)


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=[LineToYoloDialog, PointToYoloDialog, PolygonToYoloDialog])
def dialog_class(request):
    return request.param


@pytest.fixture
def dialog(app, dialog_class):
    widget = dialog_class()
    yield widget
    widget._attribute_scanner._timer.stop()
    wait_until(app, lambda: not widget._attribute_scanner.busy)
    widget.close()
    widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_choices_read_one_schema_and_sort_fields(tmp_path, monkeypatch):
    (tmp_path / "b.gpkg").touch()
    (tmp_path / "a.GPKG").touch()
    reader = Mock(
        return_value=(
            ["width", "name", "flag", "count", "date"],
            ["float64", "object", "bool", "uint32", "datetime64[ms]"],
        )
    )
    monkeypatch.setattr(vector_schema, "_read_vector_schema", reader)

    assert vector_schema.get_attribute_choices(str(tmp_path)) == (
        ["count", "flag", "width"],
        ["count", "date", "flag", "name", "width"],
    )
    reader.assert_called_once_with(str(tmp_path / "a.GPKG"))


def test_empty_directory_does_not_read_schema(tmp_path, monkeypatch):
    reader = Mock(side_effect=AssertionError("Unexpected read"))
    monkeypatch.setattr(vector_schema, "_read_vector_schema", reader)
    assert vector_schema.get_attribute_choices(str(tmp_path)) == ([], [])
    reader.assert_not_called()


@pytest.mark.parametrize(
    "reader, expected",
    [
        (vector_schema.get_available_numeric_attributes, ["width"]),
        (vector_schema.get_available_class_attributes, ["class", "width"]),
    ],
)
def test_converter_apis_use_shared_schema(reader, expected, tmp_path, monkeypatch):
    (tmp_path / "vectors.gpkg").touch()
    schema_reader = Mock(return_value=(["class", "width"], ["object", "float64"]))
    monkeypatch.setattr(vector_schema, "_read_vector_schema", schema_reader)
    assert reader(str(tmp_path)) == expected
    schema_reader.assert_called_once()


@pytest.mark.parametrize(
    "reader",
    [
        vector_schema.get_available_numeric_attributes,
        vector_schema.get_available_class_attributes,
    ],
)
def test_converter_api_logs_errors(reader, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(
        vector_schema, "get_attribute_choices", Mock(side_effect=OSError("bad dataset"))
    )
    assert reader(str(tmp_path)) == []
    assert "bad dataset" in caplog.text


def test_schema_read_error_is_not_hidden_by_fallback(monkeypatch):
    import pyogrio

    monkeypatch.setattr(pyogrio, "read_info", Mock(side_effect=OSError("bad dataset")))
    with pytest.raises(OSError, match="bad dataset"):
        vector_schema._read_vector_schema("broken.geojson")


@pytest.mark.parametrize(
    "geometry",
    [
        {"type": "Point", "coordinates": [0, 0]},
        {"type": "LineString", "coordinates": [[0, 0], [1, 1]]},
        {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
    ],
)
def test_geojson_schema_is_preserved(tmp_path, geometry):
    path = tmp_path / "vectors.geojson"
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": geometry,
            "properties": {"class": "road", "width": 2.5, "count": 3},
        }],
    }))
    assert vector_schema.get_attribute_choices(str(tmp_path)) == (
        ["count", "width"],
        ["class", "count", "width"],
    )


def test_gpkg_schema_uses_only_metadata(tmp_path, monkeypatch):
    path = tmp_path / "large # roads.GPKG"
    with sqlite3.connect(path) as db:
        db.executescript('''
            CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT);
            CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT);
            INSERT INTO gpkg_contents VALUES ('z"roads', 'features'), ('a_other', 'features');
            INSERT INTO gpkg_geometry_columns VALUES ('z"roads', 'shape');
            CREATE TABLE "z""roads" (
                fid INTEGER PRIMARY KEY, shape BLOB, class TEXT,
                width REAL, lanes SMALLINT, active BOOLEAN, stamp DATETIME
            );
            CREATE TABLE a_other (fid INTEGER PRIMARY KEY, other TEXT);
        ''')
    import pyogrio

    reader = Mock(side_effect=AssertionError("GDAL must not open the GPKG"))
    monkeypatch.setattr(pyogrio, "read_info", reader)
    before = path.read_bytes()
    assert vector_schema.get_attribute_choices(str(tmp_path)) == (
        ["active", "lanes", "width"],
        ["active", "class", "lanes", "stamp", "width"],
    )
    reader.assert_not_called()
    assert path.read_bytes() == before


def test_invalid_gpkg_error_is_reported(tmp_path):
    path = tmp_path / "broken.gpkg"
    path.write_text("not a database")
    with pytest.raises(sqlite3.DatabaseError):
        vector_schema.get_attribute_choices(str(tmp_path))


def test_missing_gpkg_is_not_created(tmp_path):
    path = tmp_path / "missing.gpkg"
    with pytest.raises(sqlite3.OperationalError):
        vector_schema._read_vector_schema(str(path))
    assert not path.exists()


def test_slow_scan_keeps_event_loop_responsive(app, dialog, tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    thread_ids = []

    def slow_scan(path):
        thread_ids.append(threading.get_ident())
        started.set()
        assert release.wait(3)
        return ["width"], ["RODZAJ", "width"]

    reader = Mock(side_effect=slow_scan)
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    ticks = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(True))
    timer.start()
    try:
        start = time.monotonic()
        dialog._vec_edit.setText(str(tmp_path))
        assert time.monotonic() - start < 0.2
        wait_until(app, started.is_set)
        ticks.clear()
        wait_until(app, lambda: len(ticks) >= 5)
        assert dialog._attribute_scanner.busy
        assert len(thread_ids) == 1
        assert thread_ids[0] != threading.get_ident()
    finally:
        release.set()
        timer.stop()
        wait_until(app, lambda: not dialog._attribute_scanner.busy)
    reader.assert_called_once_with(str(tmp_path))
    assert dialog._class_attr_combo.currentText() == "RODZAJ"
    if not isinstance(dialog, PolygonToYoloDialog):
        assert dialog._attr_combo.currentText() == "width"


def test_run_waits_for_scan(app, dialog, tmp_path, monkeypatch):
    reader = Mock(return_value=([], ["class"]))
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    dialog._raster_edit.setText(str(tmp_path))
    dialog._out_edit.setText(str(tmp_path / "output"))
    dialog._vec_edit.setText(str(tmp_path))
    assert not dialog._run_btn.isEnabled()
    wait_until(app, lambda: reader.called and not dialog._attribute_scanner.busy)
    assert dialog._run_btn.isEnabled()


def test_directory_typing_is_debounced(app, dialog, tmp_path, monkeypatch):
    reader = Mock(return_value=([], ["class"]))
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    for suffix in ("x", "xy", ""):
        dialog._vec_edit.setText(str(tmp_path) + suffix)
        app.processEvents()
    wait_until(app, lambda: reader.called and not dialog._attribute_scanner.busy)
    reader.assert_called_once_with(str(tmp_path))


def test_run_stays_disabled_during_conversion(app, dialog, tmp_path, monkeypatch):
    reader = Mock(return_value=([], ["class"]))
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    dialog._raster_edit.setText(str(tmp_path))
    dialog._out_edit.setText(str(tmp_path / "output"))
    dialog._vec_edit.setText(str(tmp_path))
    wait_until(app, lambda: reader.called and not dialog._attribute_scanner.busy)
    dialog._worker = Mock()
    dialog._out_edit.setText(str(tmp_path / "other_output"))
    assert not dialog._run_btn.isEnabled()
    dialog._worker = None
    dialog._update_run_enabled()
    assert dialog._run_btn.isEnabled()


def test_directory_change_discards_stale_results(app, dialog, tmp_path, monkeypatch):
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()
    started = threading.Event()
    release = threading.Event()
    calls = []

    def scan(path):
        calls.append(path)
        if path == str(old_dir):
            started.set()
            assert release.wait(3)
            return ["stale_width"], ["stale_class"]
        return ["width"], ["class", "width"]

    monkeypatch.setattr(vector_schema, "get_attribute_choices", scan)
    results = []
    dialog._attribute_scanner.result.connect(lambda *args: results.append(args))
    try:
        dialog._vec_edit.setText(str(old_dir))
        wait_until(app, started.is_set)
        dialog._vec_edit.setText(str(new_dir))
        dialog._attribute_scanner._scan()
        dialog._on_attribute_scan_result(str(old_dir), [], ["stale_class"], "")
        assert dialog._class_attr_combo.currentText() == "class"
    finally:
        release.set()
        wait_until(app, lambda: not dialog._attribute_scanner.busy)
    assert len(results) == 1
    assert results[0][0] == str(new_dir)
    assert calls == [str(old_dir), str(new_dir)]
    if not isinstance(dialog, PolygonToYoloDialog):
        assert dialog._attr_combo.currentText() == "width"
    assert dialog._class_attr_combo.currentText() == "class"


def test_scan_failure_is_visible(app, dialog, tmp_path, monkeypatch):
    monkeypatch.setattr(
        vector_schema,
        "get_attribute_choices",
        Mock(side_effect=OSError("unreadable dataset")),
    )
    dialog._raster_edit.setText(str(tmp_path))
    dialog._out_edit.setText(str(tmp_path / "output"))
    dialog._vec_edit.setText(str(tmp_path))
    wait_until(app, lambda: "unreadable dataset" in dialog._log.toPlainText())
    wait_until(app, lambda: not dialog._attribute_scanner.busy)
    assert dialog._class_attr_combo.isEditable()
    assert dialog._run_btn.isEnabled()


def test_existing_class_selection_is_preserved(app, dialog, tmp_path, monkeypatch):
    dialog._class_attr_combo.setCurrentText("RODZAJ")
    reader = Mock(return_value=([], ["class", "RODZAJ"]))
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    dialog._vec_edit.setText(str(tmp_path))
    wait_until(app, lambda: reader.called and not dialog._attribute_scanner.busy)
    assert dialog._class_attr_combo.currentText() == "RODZAJ"


def test_initial_directory_is_scanned(app, dialog_class, tmp_path, monkeypatch):
    reader = Mock(return_value=(["width"], ["class", "width"]))
    monkeypatch.setattr(vector_schema, "get_attribute_choices", reader)
    widget = dialog_class(vector_dir=str(tmp_path))
    try:
        wait_until(app, lambda: widget._class_attr_combo.count() == 2)
        wait_until(app, lambda: not widget._attribute_scanner.busy)
        reader.assert_called_once_with(str(tmp_path))
    finally:
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def test_dialog_can_be_destroyed_during_scan(app, dialog_class, tmp_path, monkeypatch):
    started = threading.Event()
    release = threading.Event()
    finished = []

    def scan(path):
        started.set()
        assert release.wait(3)
        return [], ["class"]

    monkeypatch.setattr(vector_schema, "get_attribute_choices", scan)
    widget = dialog_class(vector_dir=str(tmp_path))
    try:
        wait_until(app, started.is_set)
        worker = widget._attribute_scanner._worker
        assert worker.parent() is app
        worker.finished.connect(lambda: finished.append(True))
        widget.close()
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    finally:
        release.set()
        wait_until(app, lambda: bool(finished))
