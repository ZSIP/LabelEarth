import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from modules.task_worker import TaskWorker


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _run(app, worker, timeout=5):
    events = {"progress": [], "log": [], "succeeded": [], "failed": []}
    worker.progress.connect(lambda *a: events["progress"].append(a))
    worker.log.connect(lambda m: events["log"].append(m))
    worker.succeeded.connect(lambda r: events["succeeded"].append(r))
    worker.failed.connect(lambda m: events["failed"].append(m))
    worker.start()
    deadline = time.monotonic() + timeout
    while worker.isRunning() or not (events["succeeded"] or events["failed"]):
        app.processEvents()
        assert time.monotonic() < deadline, "worker did not finish"
        time.sleep(0.005)
    app.processEvents()
    return events


def test_passes_arguments_and_reports_progress(app):
    def task(a, b, *, scale, progress_cb, should_cancel):
        progress_cb(1, 2)
        progress_cb(2, 2, "last")
        return (a + b) * scale, []

    events = _run(app, TaskWorker(task, 1, 2, scale=10))
    assert events["progress"] == [(1, 2, ""), (2, 2, "last")]
    assert events["succeeded"] == [(30, [])]
    assert events["failed"] == []


def test_log_callback_only_when_requested(app):
    def with_log(*, progress_cb, should_cancel, log_cb):
        log_cb("hello")

    def without_log(**kwargs):
        assert "log_cb" not in kwargs

    assert _run(app, TaskWorker(with_log, with_log=True))["log"] == ["hello"]
    assert _run(app, TaskWorker(without_log))["succeeded"] == [None]


def test_exceptions_become_failed_signal(app, capsys):
    class Expected(Exception):
        pass

    def raise_expected(**_):
        raise Expected("bad input")

    def raise_other(**_):
        raise RuntimeError("boom")

    assert _run(app, TaskWorker(raise_expected, expected_errors=(Expected,)))["failed"] == [
        "bad input"
    ]
    assert _run(app, TaskWorker(raise_other))["failed"] == ["Unexpected error:\nboom"]
    assert "RuntimeError: boom" in capsys.readouterr().err


def test_cancel_is_seen_by_task(app):
    def task(*, progress_cb, should_cancel):
        deadline = time.monotonic() + 5
        while not should_cancel():
            assert time.monotonic() < deadline
            time.sleep(0.001)
        return "cancelled"

    worker = TaskWorker(task)
    worker.started.connect(worker.cancel)
    assert _run(app, worker)["succeeded"] == ["cancelled"]
