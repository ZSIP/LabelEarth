"""Statistics tracking for image annotation status.

The stat data lives in the ``Project.stat`` dict and is saved lazily with the
project file, so there is no disk I/O per annotation event.  Construct via
:meth:`StatTracker.for_project`.
"""

import json
import logging
import os
from datetime import datetime

from libs.image_files import scan_images

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# StatTracker
# ---------------------------------------------------------------------------


class StatTracker:
    """Tracks annotation status (modified / rejected / viewed) per image file.

    Entries are keyed by the basename of the main-channel image.  The summary
    counts (:meth:`get_stats`) cover only the images found in *main_dir*
    (subdirectories included, as in the GUI file list); entries of images that
    are no longer there stay in the project but are not counted.
    """

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def __init__(self, project, main_dir):
        """
        Args:
            project: ``Project`` whose ``stat`` dict holds the status data.
            main_dir (str): Directory of the main channel (scanned recursively).
        """
        self.main_dir = main_dir or ""
        self._project = project
        self._filenames = sorted({os.path.basename(p) for p in scan_images(self.main_dir)})
        self._ensure_files_in_stat()

    @classmethod
    def for_project(cls, project, main_dir: str) -> "StatTracker":
        """Create a tracker backed by *project*'s stat data."""
        return cls(project, main_dir)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _ensure_files_in_stat(self):
        """Add entries for image files in main_dir that are missing from project.stat."""
        for filename in self._filenames:
            self._project.stat_entry(filename)

    def _entry(self, filename: str) -> dict:
        """Return (creating if absent) the stat entry for *filename*."""
        return self._project.stat_entry(filename)

    def _mark_dirty(self):
        """Flag stat as needing a save with the project."""
        self._project._stat_dirty = True

    # ------------------------------------------------------------------
    # Public — status mutations
    # ------------------------------------------------------------------

    def mark_modified(self, filename: str):
        """Mark *filename* as modified and record the current timestamp."""
        entry = self._entry(filename)
        entry["modified"] = True
        entry["mod_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._mark_dirty()

    def toggle_rejected(self, filename: str) -> bool:
        """Toggle rejected status for *filename*.

        Returns:
            bool: ``True`` if the file is now rejected, ``False`` if unmarked.
        """
        entry = self._entry(filename)
        new_status = not entry.get("rejected", False)
        entry["rejected"] = new_status
        self._mark_dirty()
        return new_status

    def mark_viewed(self, filename: str):
        """Record that *filename* was viewed at the current time."""
        entry = self._entry(filename)
        entry["view_time"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self._mark_dirty()

    # ------------------------------------------------------------------
    # Public — status queries
    # ------------------------------------------------------------------

    def is_modified(self, filename: str) -> bool:
        return self._entry(filename).get("modified", False)

    def is_rejected(self, filename: str) -> bool:
        return self._entry(filename).get("rejected", False)

    def is_viewed(self, filename: str) -> bool:
        vt = self._entry(filename).get("view_time", "")
        return bool(vt and vt.strip())

    def get_stats(self) -> dict:
        """Return summary counts (total / modified / rejected / seen) over the
        images of the main channel directory."""
        entries = [self._entry(f) for f in self._filenames]
        return {
            "total": len(entries),
            "modified": sum(1 for e in entries if e.get("modified")),
            "rejected": sum(1 for e in entries if e.get("rejected")),
            "seen": sum(1 for e in entries if (e.get("view_time") or "").strip()),
        }

    # ------------------------------------------------------------------
    # Shape-level modification tracking
    # ------------------------------------------------------------------

    @staticmethod
    def _key_to_json(key):
        """Encode a shape key (label, tuple-of-pts) to a JSON-serialisable list."""
        label, pts = key
        return [label, [list(pt) for pt in pts]]

    @staticmethod
    def _json_to_key(data):
        """Decode a JSON list back to a shape key tuple."""
        label, pts = data
        return (label, tuple(tuple(pt) for pt in pts))

    def _read_shape_keys(self, filename: str) -> set:
        """Return the set of shape keys stored for *filename*."""
        val = self._entry(filename).get("modified_shapes", "")
        if not val or not isinstance(val, str) or not val.strip():
            return set()
        try:
            return {self._json_to_key(item) for item in json.loads(val)}
        except (ValueError, TypeError) as exc:
            logger.warning("Ignoring malformed modified_shapes of %s: %s", filename, exc)
            return set()

    def mark_shape_modified(self, filename: str, shape_key):
        """Add *shape_key* to the persisted set of modified shapes for *filename*."""
        keys = self._read_shape_keys(filename)
        keys.add(shape_key)
        json_str = json.dumps([self._key_to_json(k) for k in keys])
        self._entry(filename)["modified_shapes"] = json_str
        self._mark_dirty()

    def load_all_modified_shape_keys(self) -> dict:
        """Return ``{filename: set_of_shape_keys}`` for every file with entries."""
        data = self._project.stat
        result = {}
        for filename, entry in data.items():
            val = entry.get("modified_shapes", "")
            if not val or not isinstance(val, str) or not val.strip():
                continue
            try:
                keys = {self._json_to_key(item) for item in json.loads(val)}
            except (ValueError, TypeError) as exc:
                logger.warning("Ignoring malformed modified_shapes of %s: %s", filename, exc)
                continue
            if keys:
                result[filename] = keys
        return result
