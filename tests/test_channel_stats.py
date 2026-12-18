"""Edits made while a secondary channel is shown are recorded for the main image.

Statistics, the file list and the modified-shape cache are keyed by the
main-channel image; a secondary channel may store the same scene under another
extension (here: main ``.png``, secondary ``.tif``) and in another
subdirectory (here: main ``rgb/2024/``, secondary flat).

The GUI runs in a subprocess with its own HOME, so the user's settings and
header cache are never touched.
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SCRIPT = r"""
import os, sys, time
root = sys.argv[1]
sys.path.insert(0, os.getcwd())

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

main_dir = os.path.join(root, "rgb")
dsm_dir = os.path.join(root, "dsm")
labels = os.path.join(root, "labels")
main_sub = os.path.join(main_dir, "2024")
for d in (main_sub, dsm_dir, labels):
    os.makedirs(d)
for d, ext in ((main_sub, ".png"), (dsm_dir, ".tif")):
    im = QImage(64, 48, QImage.Format_RGB32)
    im.fill(QColor("gray"))
    assert im.save(os.path.join(d, "scene" + ext))

from libs.project import Channel, Project
p = Project()
p.channels = [Channel(name="rgb", path=main_dir), Channel(name="dsm", path=dsm_dir)]
p.labels_dir = labels
p.classes = ["car"]
proj = os.path.join(root, "t.lbproj")
p.save(proj)

import labelEarth
app, win = labelEarth.get_main_app(["labelEarth", proj])
for _ in range(50):
    app.processEvents()
    time.sleep(0.02)
main_png = os.path.join(main_sub, "scene.png")
assert win.filePath == main_png, win.filePath

win.switchChannel("dsm")
app.processEvents()
assert win.filePath == os.path.join(dsm_dir, "scene.tif"), win.filePath

from gui.shape import Shape
s = Shape(label="car")
for x, y in ((5, 5), (20, 5), (20, 15), (5, 15)):
    s.addPoint(QPointF(x, y))
s.close()
win.canvas.shapes.append(s)
win.addLabel(s)
win.markShapeModified(s)
win.setDirty()
win.saveFile()

stat = win.current_project.stat
assert "scene.tif" not in stat, sorted(stat)
assert stat["scene.png"]["modified"] is True, stat
assert '"car"' in stat["scene.png"]["modified_shapes"], stat
assert set(win._session_modified_keys) == {main_png}, win._session_modified_keys
assert os.path.isfile(os.path.join(labels, "scene.txt"))

# The modified flag is restored on the main channel as well.
win.switchChannel("main")
app.processEvents()
assert win.filePath == main_png
assert any(sh.modified for sh in win.canvas.shapes)
win.close()
print("OK")
"""


def test_edits_on_secondary_channel_are_recorded_for_main_image(tmp_path):
    env = dict(os.environ, HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT, str(tmp_path)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "OK" in result.stdout
