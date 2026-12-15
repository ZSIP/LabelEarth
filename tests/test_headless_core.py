"""``libs`` and ``labelearth_core`` must import without PyQt5 (headless use)."""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SCRIPT = r"""
import importlib, pkgutil, sys

class _BlockQt:
    def find_spec(self, name, path=None, target=None):
        if name == "PyQt5" or name.startswith("PyQt5."):
            raise ImportError("PyQt5 is blocked in this test")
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
    assert not any(m.startswith("PyQt5") for m in result.stdout.split())
