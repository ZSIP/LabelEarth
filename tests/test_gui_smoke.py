"""GUI smoke test: drive the real application the way a user does.

``labelEarth.main()`` runs in a subprocess (own HOME, offscreen Qt).  Once the
window is up, the canvas gets synthetic mouse / wheel / key events for every
drawing mode, shapes are edited and saved, the channel is switched and every
dialog of the menus is opened.  Then the window is closed, so ``app.exec()``
returns and the process exits through the normal path.

The test fails on any exception raised in Qt event handlers, on a missing
shape or label file, and on an unclean process exit.
"""

import ast
import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_SCRIPT = r"""
import os, sys, traceback
root, label_type = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.getcwd())

import numpy as np
import rasterio
from rasterio.transform import from_origin

ERRORS = []
sys.excepthook = lambda c, e, tb: ERRORS.append("".join(traceback.format_exception(c, e, tb)))

# -- data: odd width (padded RGB888 scanlines) + a float DSM channel
rgb, dsm, labels = (os.path.join(root, d) for d in ("rgb", "dsm", "labels"))
for d in (rgb, dsm, labels):
    os.makedirs(d)
rng = np.random.default_rng(0)
tr = from_origin(500000, 6000000, 0.25, 0.25)
for name, (w, h) in {"a": (203, 151), "b": (160, 120)}.items():
    arr = (rng.random((3, h, w)) * 255).astype("uint8")
    arr[:, 40:80, 50:110] = 200
    with rasterio.open(os.path.join(rgb, name + ".tif"), "w", driver="GTiff", width=w, height=h,
                       count=3, dtype="uint8", crs="EPSG:2180", transform=tr) as ds:
        ds.write(arr)
    with rasterio.open(os.path.join(dsm, name + ".tif"), "w", driver="GTiff", width=w, height=h,
                       count=1, dtype="float32", crs="EPSG:2180", transform=tr) as ds:
        ds.write((rng.random((1, h, w)) * 30).astype("float32"))

from libs.project import Channel, Project
p = Project()
p.label_type = label_type
p.channels = [Channel(name="rgb", path=rgb), Channel(name="dsm", path=dsm)]
p.labels_dir = labels
p.classes = ["car", "house"]
proj = os.path.join(root, "t.lbproj")
p.save(proj)

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QKeyEvent, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QMessageBox

# -- modal stubs: label choice, message boxes; menus/dialogs are closed by a timer
import gui.labelDialog
gui.labelDialog.LabelDialog.popUp = lambda self, text=None, move=True: "car"
for _k in ("question", "warning", "information", "critical"):
    setattr(QMessageBox, _k, staticmethod(lambda *a, **k: QMessageBox.Yes))

OPENED = []


def close_popups():
    w = QApplication.activePopupWidget()
    if w is not None:
        OPENED.append(type(w).__name__)
        w.close()
    m = QApplication.activeModalWidget()
    if m is not None and m.isVisible():
        OPENED.append(type(m).__name__)
        m.grab()
        m.reject()


def pump():
    for _ in range(3):
        QApplication.processEvents()


import labelEarth


def run(win):
    c = win.canvas

    def at(x, y):
        off = c.offsetToCenter()
        return QPointF((x + off.x()) * c.scale, (y + off.y()) * c.scale)

    def mouse(kind, x, y, button=Qt.LeftButton, buttons=None, mods=Qt.NoModifier):
        t = {"press": QEvent.MouseButtonPress, "release": QEvent.MouseButtonRelease,
             "move": QEvent.MouseMove, "dbl": QEvent.MouseButtonDblClick}[kind]
        if buttons is None:
            buttons = Qt.NoButton if kind == "release" else button
        pos = at(x, y)
        ev = QMouseEvent(t, pos, QPointF(c.mapToGlobal(pos.toPoint())),
                         Qt.NoButton if kind == "move" else button, buttons, mods)
        QApplication.sendEvent(c, ev)

    def click(x, y, button=Qt.LeftButton):
        mouse("move", x, y, buttons=Qt.NoButton)
        mouse("press", x, y, button)
        mouse("release", x, y, button)

    def drag(pts, button=Qt.LeftButton):
        mouse("move", *pts[0], buttons=Qt.NoButton)
        mouse("press", *pts[0], button)
        for x, y in pts[1:]:
            mouse("move", x, y, button, buttons=button)
        mouse("release", *pts[-1], button)

    def key(k):
        QApplication.sendEvent(c, QKeyEvent(QEvent.KeyPress, k, Qt.NoModifier))

    def wheel(dy, mods=Qt.NoModifier):
        pos = QPointF(c.width() / 2, c.height() / 2)
        QApplication.sendEvent(c, QWheelEvent(pos, QPointF(c.mapToGlobal(pos.toPoint())), QPoint(),
                                              QPoint(0, dy), Qt.NoButton, mods, Qt.NoScrollPhase, False))

    counts = {}
    for a in ("zoomIn", "zoomOut", "zoomOrg", "fitWidth", "fitWindow"):
        getattr(win.actions, a).trigger()
        c.grab()
    wheel(120); wheel(-120); wheel(-120, Qt.ShiftModifier)
    win.actions.fitWindow.trigger()
    pump()

    if label_type == "obb":
        win.setRectDrawMode()
        drag([(20, 20), (40, 35), (60, 50)])  # press starts the box, release closes it
        counts["obb"] = len(c.shapes)
    else:
        win.setSegPolygonMode()
        for x, y in ((20, 20), (70, 22), (75, 60), (25, 65)):
            click(x, y)
        key(Qt.Key_Return)
        counts["polygon"] = len(c.shapes)
        win.setFreehandMode()
        drag([(100, 20), (130, 25), (140, 50), (120, 70), (100, 60), (98, 30)])
        counts["freehand"] = len(c.shapes)
        win.setBrushMode()
        drag([(30, 90), (40, 95), (55, 100), (60, 110)])
        drag([(55, 100), (57, 102)], Qt.RightButton)
        c.grab()
        key(Qt.Key_Return)
        counts["brush"] = len(c.shapes)
        win.setGrabcutMode()
        drag([(45, 35), (80, 60), (115, 85)])
        counts["grabcut"] = len(c.shapes)
        win.setMeasureMode()
        click(10, 10); mouse("move", 50, 50, buttons=Qt.NoButton); click(50, 50)
        c.grab()
        mouse("dbl", 50, 50); key(Qt.Key_Escape)
    pump()

    win.setEditMode()
    click(45, 30)
    counts["selected"] = c.selectedShape is not None
    c.grab()
    drag([(45, 30), (50, 34), (55, 38)])
    click(55, 38, Qt.RightButton)  # context menu (closed by the timer)
    n = len(c.shapes)
    if c.selectedShape is not None:
        win.deleteSelectedShape()
        counts["deleted"] = n - len(c.shapes)
        win.undoAction()
        counts["undone"] = len(c.shapes) == n
    win.saveFile()
    counts["labels"] = sorted(os.listdir(labels))

    win.switchChannel("dsm"); c.grab()
    win.switchChannel("main")
    win.openNextImg(); c.grab()
    win.openPrevImg()
    pump()

    for a in ("editProject", "exportChannels", "convertAnnotations", "exportAnnotations", "exportTiles",
              "polygonToYolo", "lineToYolo", "pointToYolo", "yoloToVector", "preliminarySegmentation"):
        act = getattr(win.actions, a, None)
        if act is not None and act.isEnabled():
            act.trigger()
            pump()
    win.openClassColorsDialog()
    pump()

    print("COUNTS", counts)
    print("OPENED", len(OPENED))
    print("ERRORS", len(ERRORS))
    for e in ERRORS:
        print(e)
    sys.stdout.flush()
    win.setDirty = lambda *a, **k: None
    win.dirty = False
    win.close()


_get_main_app = labelEarth.get_main_app


def get_main_app(argv=None):
    app, win = _get_main_app(argv)
    win.resize(1200, 800)
    closer = QTimer(win)
    closer.setInterval(50)
    closer.timeout.connect(close_popups)
    closer.start()

    def guarded():
        try:
            run(win)
        except Exception:
            print("FAILED", traceback.format_exc())
            sys.stdout.flush()
            win.close()

    QTimer.singleShot(1000, guarded)
    return app, win


labelEarth.get_main_app = get_main_app
sys.argv = [labelEarth.__file__, proj]
sys.exit(labelEarth.main())
"""


@pytest.mark.parametrize("label_type", ["segmentation", "obb"])
def test_gui_smoke(tmp_path, label_type):
    env = dict(os.environ, HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    result = subprocess.run(
        [sys.executable, "-c", _SCRIPT, str(tmp_path), label_type],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    out = result.stdout
    assert "FAILED" not in out, out + result.stderr
    assert "ERRORS 0" in out, out + result.stderr
    assert result.returncode == 0, f"exit code {result.returncode}\n" + out + result.stderr

    counts = ast.literal_eval(out.split("COUNTS ", 1)[1].splitlines()[0])
    if label_type == "obb":
        assert counts["obb"] == 1
        assert "a.txt" in counts["labels"]
    else:
        # every drawing mode adds one shape
        assert [counts[m] for m in ("polygon", "freehand", "brush", "grabcut")] == [1, 2, 3, 4]
        assert "a.seg.txt" in counts["labels"]
    assert counts["selected"]
    assert counts["deleted"] == 1 and counts["undone"]
    assert int(out.split("OPENED ", 1)[1].split()[0]) >= 10  # context menu + menu dialogs
