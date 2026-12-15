# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Project data model for labelEarth.

A project (*.lbproj, JSON) stores everything needed to work on a dataset:
  - label_type  : "obb" or "segmentation"
  - classes     : list of class names
  - channels    : list of Channel objects (first = main/primary image channel)
  - labels_dir  : absolute output directory for annotation files
  - stat        : dict mapping filename → {modified, rejected, mod_time, view_time,
                  modified_shapes}
"""

import logging
import csv
import json
import os
import unicodedata
from typing import Dict, List, Optional, Set

logger = logging.getLogger(__name__)


def stem_key(name: str, suffix: Optional[str] = None) -> str:
    """Return a comparable key for the stem of file *name*.

    Used to match image / annotation files against ``Project.stat`` entries
    (e.g. to skip rejected images on export).  The key is robust to
    differences that appear when a project is moved between computers:

      * *suffix* (e.g. ``".seg.txt"``) is stripped as a whole when present;
        otherwise only the last extension is removed.  A plain
        ``os.path.splitext("a.seg.txt")`` would leave ``"a.seg"``.
      * Unicode is normalised to NFC — macOS / some network shares and
        archivers store names like ``Lubaczów`` decomposed (NFD), which
        does not compare equal to the composed form.
      * Case is folded — Windows file systems are case-insensitive, so
        ``Tile.PNG`` and ``tile.png`` refer to the same image.
    """
    base = os.path.basename(name)
    if suffix and base.lower().endswith(suffix.lower()):
        base = base[: -len(suffix)]
    else:
        base = os.path.splitext(base)[0]
    return unicodedata.normalize("NFC", base).casefold()


def _truthy(value) -> bool:
    """Interpret a stat flag that may be a bool or a string (\"True\"/\"1\")."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes")
    return bool(value)


class Channel:
    """Represents one image channel (e.g. ortho, dsm, dtm)."""

    def __init__(self, name: str, path: str):
        self.name = name
        self.path = path

    def to_dict(self) -> dict:
        return {"name": self.name, "path": self.path}

    @classmethod
    def from_dict(cls, d: dict) -> "Channel":
        return cls(name=d.get("name", ""), path=d.get("path", ""))

    def __repr__(self):
        return f"Channel(name={self.name!r}, path={self.path!r})"


class Project:
    """labelEarth project model.  Serialises to / from a .lbproj JSON file."""

    SUFFIX = ".lbproj"

    def __init__(self):
        self.label_type: str = "obb"  # "obb" or "segmentation"
        self.classes: List[str] = []
        self.channels: List[Channel] = []
        self.labels_dir: str = ""
        # stat: filename → {modified, rejected, mod_time, view_time, modified_shapes}
        self.stat: Dict[str, dict] = {}
        # Set to True when stat data has been mutated but not yet saved to disk.
        self._stat_dirty: bool = False

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, path: str) -> "Project":
        """Load a project from a .lbproj JSON file."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        proj = cls()
        proj.label_type = data.get("label_type", "obb")
        proj.classes = data.get("classes", [])
        proj.channels = [Channel.from_dict(ch) for ch in data.get("channels", [])]
        proj.labels_dir = data.get("labels_dir", "")
        proj.stat = data.get("stat", {})
        return proj

    def save(self, path: str):
        """Save the project to a .lbproj JSON file."""
        data = {
            "label_type": self.label_type,
            "classes": self.classes,
            "channels": [ch.to_dict() for ch in self.channels],
            "labels_dir": self.labels_dir,
            "stat": self.stat,
        }
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        self._stat_dirty = False

    def save_if_stat_dirty(self, path: str):
        """Save only when stat has uncommitted changes. No-op otherwise."""
        if self._stat_dirty and path:
            self.save(path)

    # ------------------------------------------------------------------
    # Stat helpers
    # ------------------------------------------------------------------

    def _default_entry(self) -> dict:
        return {
            "modified": False,
            "rejected": False,
            "mod_time": "",
            "view_time": "",
            "modified_shapes": "",
        }

    def stat_entry(self, filename: str) -> dict:
        """Return (creating if absent) the stat entry for *filename*."""
        if filename not in self.stat:
            self.stat[filename] = self._default_entry()
        return self.stat[filename]

    def rejected_stems(self) -> Set[str]:
        """Return :func:`stem_key` of every image marked as rejected."""
        return {
            stem_key(fname)
            for fname, e in (self.stat or {}).items()
            if isinstance(e, dict) and _truthy(e.get("rejected"))
        }

    def export_csv(self, csv_path: str):
        """Write current stat data to a CSV file (for external analysis)."""
        rows = []
        for filename, e in sorted(self.stat.items()):
            rows.append(
                {
                    "File": filename,
                    "Modified": e.get("modified", False),
                    "Rejected": e.get("rejected", False),
                    "Modification_time": e.get("mod_time", ""),
                    "View_time": e.get("view_time", ""),
                    "Modified_shapes": e.get("modified_shapes", ""),
                }
            )
        fieldnames = [
            "File",
            "Modified",
            "Rejected",
            "Modification_time",
            "View_time",
            "Modified_shapes",
        ]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def validate(self):
        """Return (is_valid: bool, error_message: str)."""
        if not self.channels:
            return False, "At least one channel (main data directory) is required."
        if not self.channels[0].path:
            return False, "Main channel path is empty."
        if not os.path.isdir(self.channels[0].path):
            return False, f"Main channel directory does not exist:\n{self.channels[0].path}"
        if not self.labels_dir:
            return False, "Labels output directory is required."
        if not self.classes:
            return False, "At least one class is required."
        return True, ""

    def missing_dirs(self):
        """Return channel/labels directories stored in the project that no
        longer exist on disk.

        Since channel and label paths are stored as absolute paths, this
        commonly happens after the whole project directory (channels,
        labels, and the .lbproj file) is copied to a different computer or
        drive. Each entry is a tuple ``(kind, index, label, path)`` where
        *kind* is ``"channel"`` (with *index* into ``self.channels``) or
        ``"labels_dir"`` (with *index* ``None``), *label* is a human-
        readable description, and *path* is the missing absolute path.
        """
        missing = []
        for i, ch in enumerate(self.channels):
            if ch.path and not os.path.isdir(ch.path):
                missing.append(("channel", i, f"Channel '{ch.name}'", ch.path))
        if self.labels_dir and not os.path.isdir(self.labels_dir):
            missing.append(("labels_dir", None, "Labels directory", self.labels_dir))
        return missing

    def __repr__(self):
        return (
            f"Project(label_type={self.label_type!r}, "
            f"channels={self.channels!r}, "
            f"labels_dir={self.labels_dir!r})"
        )


def find_dirs_by_basename(root: str, basenames) -> Dict[str, str]:
    """Recursively search *root* for directories whose basename matches one
    of *basenames*.

    Useful to relocate a project's channel/labels directories in bulk after
    the whole project folder was copied to a different computer or drive
    (so the absolute paths stored in the .lbproj no longer resolve): point
    this at the new project root and it finds each directory by name.

    The search is breadth-first (level by level, entries sorted by name
    within each level), so for a requested name the *shallowest* match wins;
    if there are multiple equally shallow matches, the alphabetically first
    one wins. This keeps results deterministic and favours directories close
    to *root*, which is where a moved project's channel/labels folders
    normally live.

    Returns a dict ``{basename: absolute_path}``; basenames with no match
    are omitted.
    """
    remaining = {b for b in basenames if b}
    found: Dict[str, str] = {}
    if not remaining or not root or not os.path.isdir(root):
        return found

    level = [root]
    while level and remaining:
        next_level = []
        for current_dir in level:
            try:
                subdirs = sorted(
                    e.name for e in os.scandir(current_dir) if e.is_dir(follow_symlinks=False)
                )
            except OSError:
                continue
            for name in subdirs:
                full_path = os.path.join(current_dir, name)
                if name in remaining:
                    found[name] = full_path
                    remaining.discard(name)
                next_level.append(full_path)
            if not remaining:
                break
        level = next_level
    return found
