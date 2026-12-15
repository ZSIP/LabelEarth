"""Background thread for the batch functions of the processing library.

All long-running dialogs (exports, conversions, preliminary segmentation) run
one library function that reports progress through ``progress_cb`` and polls
``should_cancel``; :class:`TaskWorker` runs such a function in a ``QThread``
and turns the callbacks into Qt signals.
"""

import traceback

from PyQt5.QtCore import QThread, pyqtSignal


class TaskWorker(QThread):
    """Run ``func(*args, **kwargs)`` in a background thread.

    The function is called with the extra keyword arguments ``progress_cb``
    and ``should_cancel`` (and ``log_cb`` when *with_log* is true).

    Signals:
        progress(done, total, name): ``progress_cb`` was called; *name* is ""
            when the function reports only the two counters.
        log(message): ``log_cb`` was called.
        succeeded(result): the function returned *result*.
        failed(message): the function raised. Exceptions listed in
            *expected_errors* give their own message, any other exception is
            reported as "Unexpected error" and its traceback is printed.
    """

    progress = pyqtSignal(int, int, str)
    log = pyqtSignal(str)
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, func, *args, with_log=False, expected_errors=(), parent=None, **kwargs):
        super().__init__(parent)
        self._func = func
        self._args = args
        self._kwargs = kwargs
        self._with_log = with_log
        self._expected_errors = tuple(expected_errors)
        self._cancelled = False

    def run(self):
        callbacks = {"progress_cb": self._report_progress, "should_cancel": self.is_cancelled}
        if self._with_log:
            callbacks["log_cb"] = self.log.emit
        try:
            result = self._func(*self._args, **self._kwargs, **callbacks)
        except self._expected_errors as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            traceback.print_exc()
            self.failed.emit(f"Unexpected error:\n{exc}")
        else:
            self.succeeded.emit(result)

    def _report_progress(self, done, total, name=""):
        self.progress.emit(done, total, name or "")

    def cancel(self):
        """Request cancellation; the function stops at its next check."""
        self._cancelled = True

    def is_cancelled(self):
        return self._cancelled
