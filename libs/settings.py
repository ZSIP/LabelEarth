import logging
import os
import pickle

logger = logging.getLogger(__name__)

# Qt bindings whose value types older versions pickled into the settings file
# (window size/position as QSize/QPoint, line/fill colours as QColor).
_QT_BINDINGS = ("PyQt5", "PyQt6", "PySide2", "PySide6")


def _qt_value_as_tuple(*args):
    """Stand-in for a pickled Qt value type: keep its constructor arguments.

    PyQt5 pickles ``QPoint(3, 4)`` as ``QPoint(*(3, 4))``, ``QSize`` and
    ``QColor`` (r, g, b, a) the same way, so the arguments are the value.
    """
    return tuple(args)


class _SettingsUnpickler(pickle.Unpickler):
    """Reads settings files without importing any Qt binding.

    Settings written by the PyQt5 version contain Qt objects; they are loaded
    as plain tuples, which the GUI converts back (see ``labelEarth.py``).
    """

    def find_class(self, module, name):
        if module.split(".")[0] in _QT_BINDINGS:
            return _qt_value_as_tuple
        return super().find_class(module, name)


class Settings(object):
    def __init__(self):
        # Be default, the home will be in the same folder as labelEarth
        home = os.path.expanduser("~")
        self.data = {}
        self.path = os.path.join(home, ".labelEarthSettings.pkl")

    def __setitem__(self, key, value):
        self.data[key] = value

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        if key in self.data:
            return self.data[key]
        return default

    def save(self):
        if self.path:
            with open(self.path, "wb") as f:
                pickle.dump(self.data, f, pickle.HIGHEST_PROTOCOL)
                return True
        return False

    def load(self):
        try:
            if os.path.exists(self.path):
                with open(self.path, "rb") as f:
                    self.data = _SettingsUnpickler(f).load()
                    return True
        except Exception as exc:
            logger.warning("Loading settings from %s failed: %s", self.path, exc)
        return False
