"""Debounced background attribute scanning for vector conversion dialogs."""

import os

from PyQt5.QtCore import QObject, QThread, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication


class _AttributeWorker(QThread):
    result = pyqtSignal(int, str, list, list, str)

    def __init__(self, vector_dir, revision, parent=None):
        super().__init__(parent)
        self.vector_dir = vector_dir
        self.revision = revision

    def run(self):
        try:
            from libs.vector_schema import get_attribute_choices

            numeric, fields = get_attribute_choices(self.vector_dir)
        except Exception as exc:
            self.result.emit(self.revision, self.vector_dir, [], [], str(exc))
        else:
            self.result.emit(self.revision, self.vector_dir, numeric, fields, "")


class VectorAttributeScanner(QObject):
    result = pyqtSignal(str, list, list, str)
    busy_changed = pyqtSignal()
    log = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._directory = ""
        self._revision = 0
        self._worker = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._scan)

    @property
    def busy(self):
        return self._worker is not None or self._timer.isActive()

    def schedule(self, directory):
        self._directory = directory.strip()
        self._revision += 1
        self._timer.start()
        self.busy_changed.emit()

    def _scan(self):
        if not self._directory or not os.path.isdir(self._directory):
            self.busy_changed.emit()
            return
        if self._worker is not None:
            return

        self.log.emit("Scanning vector attributes...")
        # A dialog can be destroyed while its scan is still running.
        app = QApplication.instance()
        worker = _AttributeWorker(self._directory, self._revision, parent=app)
        self._worker = worker
        app.aboutToQuit.connect(worker.wait)
        worker.result.connect(self._on_result)
        worker.finished.connect(self._on_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()
        self.busy_changed.emit()

    def _on_result(self, revision, directory, numeric, fields, error):
        if revision == self._revision:
            self.result.emit(directory, numeric, fields, error)

    def _on_finished(self):
        revision = self._worker.revision
        self._worker = None
        if revision != self._revision:
            self._timer.start()
        self.busy_changed.emit()
