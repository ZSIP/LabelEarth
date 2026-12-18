import hashlib
import logging
from math import sqrt
from PySide6.QtGui import *
from PySide6.QtCore import *
from PySide6.QtWidgets import *

# Register compiled Qt resources (builds resources.py on first start if missing)
from gui import qt_resources

qt_resources.load()

logger = logging.getLogger(__name__)


def newIcon(icon):
    return QIcon(":/" + icon)


def newAction(
    parent,
    text,
    slot=None,
    shortcut=None,
    icon=None,
    tip=None,
    checkable=False,
    enabled=True,
):
    """Create a new action and assign callbacks, shortcuts, etc."""
    a = QAction(text, parent)
    if icon is not None:
        a.setIcon(newIcon(icon))
    if shortcut is not None:
        if isinstance(shortcut, (list, tuple)):
            a.setShortcuts(shortcut)
        else:
            a.setShortcut(shortcut)
    if tip is not None:
        a.setToolTip(tip)
        a.setStatusTip(tip)
    if slot is not None:
        a.triggered.connect(slot)
    if checkable:
        a.setCheckable(True)
    a.setEnabled(enabled)
    return a


def addActions(widget, actions):
    for action in actions:
        if action is None:
            widget.addSeparator()
        elif isinstance(action, QMenu):
            widget.addMenu(action)
        else:
            widget.addAction(action)


def labelValidator():
    return QRegularExpressionValidator(QRegularExpression(r"^[^ \t].+"), None)


class struct(object):

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def distance(p):
    return sqrt(p.x() * p.x() + p.y() * p.y())


def polygon_area_px(points):
    """Unsigned polygon area in squared point-units via the shoelace formula."""
    n = len(points)
    if n < 3:
        return 0.0
    area = 0.0
    for i in range(n):
        x1, y1 = points[i].x(), points[i].y()
        x2, y2 = points[(i + 1) % n].x(), points[(i + 1) % n].y()
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def polyline_length(points):
    """Total length of the open polyline defined by consecutive *points*."""
    total = 0.0
    for i in range(len(points) - 1):
        total += distance(points[i + 1] - points[i])
    return total


def format_area_m2(area_m2):
    """Format a square-meter area rounded to the nearest whole number, e.g. '123 m\u00b2'."""
    return f"{round(area_m2)} m\u00b2"


def fmtShortcut(text):
    mod, key = text.split("+", 1)
    return "<b>%s</b>+<b>%s</b>" % (mod, key)


# Module-level dict: label -> QColor, used to override auto-generated colors.
_custom_class_colors = {}


def generateColorByText(text):
    if text in _custom_class_colors:
        return _custom_class_colors[text]
    hashCode = int(hashlib.sha256(text.encode("utf-8")).hexdigest(), 16)
    r = int((hashCode / 255) % 255)
    g = int((hashCode / 65025) % 255)
    b = int((hashCode / 16581375) % 255)
    return QColor(r, g, b, 100)


def load_class_colors(data):
    """Populate _custom_class_colors from a persisted {label: [r,g,b,a]} dict."""
    _custom_class_colors.clear()
    for label, rgba in (data or {}).items():
        try:
            _custom_class_colors[label] = QColor(*rgba)
        except TypeError:
            logger.warning("Ignoring invalid saved colour %r for class %r", rgba, label)


def dump_class_colors():
    """Return a JSON-safe {label: [r,g,b,a]} dict of all custom colors."""
    return {
        label: [c.red(), c.green(), c.blue(), c.alpha()]
        for label, c in _custom_class_colors.items()
    }
