"""``libs`` and ``labelearth_core`` must import without Qt (headless use)."""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SCRIPT = r"""
import importlib, pkgutil, sys

_QT_PACKAGES = ("PySide6", "PyQt5", "PyQt6", "shiboken6")

class _BlockQt:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in _QT_PACKAGES:
            raise ImportError(name + " is blocked in this test")
        return None

sys.meta_path.insert(0, _BlockQt())

import libs
names = sorted(m.name for m in pkgutil.iter_modules(libs.__path__))
for name in names:
    if name == "resources":  # stale local build artefact, not in the repository
        continue
    importlib.import_module("libs." + name)
import labelearth_core
print("imported", len(names), "modules")
"""


def test_libs_and_core_import_without_qt():
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    assert "blocked" not in result.stderr
