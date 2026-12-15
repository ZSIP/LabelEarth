import logging
import os
import pickle

logger = logging.getLogger(__name__)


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
                    self.data = pickle.load(f)
                    return True
        except Exception as exc:
            logger.warning("Loading settings from %s failed: %s", self.path, exc)
        return False
