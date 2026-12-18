"""Undo/Redo history for labelEarth.

Design
------
Commands operate on the *main window* (via a ``mw`` reference passed at
construction time).  Each command implements two methods:

    undo(mw)  – revert the effect of this command
    redo(mw)  – re-apply the effect of this command

``UndoStack`` owns a deque of commands and exposes ``push(cmd)``,
``undo()``, ``redo()`` and helpers to update action enabled-states.

Snapshot helpers
----------------
``ShapeSnapshot`` captures the mutable state of a Shape/SegmentationShape
object so it can be restored exactly later.
"""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF

if TYPE_CHECKING:
    pass  # avoid circular import; mw type is MainWindow


# ---------------------------------------------------------------------------
# Snapshot helpers
# ---------------------------------------------------------------------------


def _snapshot_points(points: list) -> list:
    """Return a plain list of (x, y) tuples from a list of QPointF."""
    return [(p.x(), p.y()) for p in points]


def _restore_points(tuples: list) -> list:
    """Return a list of QPointF from a list of (x, y) tuples."""
    return [QPointF(x, y) for x, y in tuples]


class ShapeSnapshot:
    """Minimal serialisable snapshot of a Shape's mutable state."""

    __slots__ = (
        "label",
        "points",
        "line_color_rgba",
        "fill_color_rgba",
        "shape_type",
        "original_order_index",
        "modified",
    )

    def __init__(self, shape):

        self.label = shape.label
        self.points = _snapshot_points(shape.points)
        self.line_color_rgba = shape.line_color.getRgb()
        self.fill_color_rgba = shape.fill_color.getRgb()
        self.shape_type = getattr(shape, "shape_type", "obb")
        self.original_order_index = getattr(shape, "original_order_index", 0)
        self.modified = getattr(shape, "modified", False)

    def apply_to(self, shape):
        """Restore mutable state back onto *shape*."""
        from PySide6.QtGui import QColor

        shape.label = self.label
        shape.points = _restore_points(self.points)
        shape.line_color = QColor(*self.line_color_rgba)
        shape.fill_color = QColor(*self.fill_color_rgba)
        shape.original_order_index = self.original_order_index
        shape.modified = self.modified
        # Invalidate the SegmentationShape outline cache so the next paintEvent
        # rebuilds _paint_path from the restored points instead of reusing the
        # stale path from before the undo/redo.
        if hasattr(shape, "_invalidate_path"):
            shape._invalidate_path()
        if hasattr(shape, "updateOBBInfo"):
            shape.updateOBBInfo()


# ---------------------------------------------------------------------------
# Base Command
# ---------------------------------------------------------------------------


class Command:
    """Abstract base class for all undoable commands."""

    description: str = "unknown"

    def undo(self, mw) -> None:
        raise NotImplementedError

    def redo(self, mw) -> None:
        raise NotImplementedError

    def __repr__(self):
        return f"<{self.__class__.__name__}: {self.description}>"


# ---------------------------------------------------------------------------
# Concrete Commands
# ---------------------------------------------------------------------------


class AddShapeCommand(Command):
    """Undo: remove the shape that was just added.  Redo: re-add it."""

    def __init__(self, shape):
        self.description = f"Add '{shape.label}'"
        self._snapshot = ShapeSnapshot(shape)
        self._shape_ref = shape  # keep reference; redo re-inserts the same object

    def undo(self, mw):
        shape = self._shape_ref
        if shape in mw.canvas.shapes:
            mw.canvas.shapes.remove(shape)
        if shape is mw.canvas.selectedShape:
            mw.canvas.deSelectShape()
        mw.remLabel(shape)
        mw.canvas.update()

    def redo(self, mw):
        shape = self._shape_ref
        self._snapshot.apply_to(shape)
        if shape not in mw.canvas.shapes:
            mw.canvas.shapes.append(shape)
        mw.addLabel(shape)
        mw.canvas.update()


class RemoveShapeCommand(Command):
    """Undo: re-insert the deleted shape.  Redo: delete it again."""

    def __init__(self, shape):
        self.description = f"Delete '{shape.label}'"
        self._snapshot = ShapeSnapshot(shape)
        self._shape_ref = shape

    def undo(self, mw):
        shape = self._shape_ref
        self._snapshot.apply_to(shape)
        if shape not in mw.canvas.shapes:
            mw.canvas.shapes.append(shape)
        mw.addLabel(shape)
        mw.canvas.update()

    def redo(self, mw):
        shape = self._shape_ref
        if shape in mw.canvas.shapes:
            mw.canvas.shapes.remove(shape)
        if shape is mw.canvas.selectedShape:
            mw.canvas.deSelectShape()
        mw.remLabel(shape)
        mw.canvas.update()


class MoveShapeCommand(Command):
    """Undo/redo a shape translation or vertex move/rotation.

    The before-snapshot is taken at mousePress (drag start); the after-snapshot
    is taken at mouseRelease (drag end).
    """

    def __init__(self, shape, before: ShapeSnapshot, after: ShapeSnapshot):
        self.description = f"Move '{shape.label}'"
        self._shape_ref = shape
        self._before = before
        self._after = after

    def undo(self, mw):
        self._before.apply_to(self._shape_ref)
        mw.canvas.update()

    def redo(self, mw):
        self._after.apply_to(self._shape_ref)
        mw.canvas.update()


class ChangeClassCommand(Command):
    """Undo/redo a label (class) rename."""

    def __init__(self, shape, old_label: str, new_label: str):
        self.description = f"Change class '{old_label}' → '{new_label}'"
        self._shape_ref = shape
        self._old_label = old_label
        self._new_label = new_label

    def _apply(self, mw, label: str):
        from gui.lib import generateColorByText

        shape = self._shape_ref
        shape.label = label
        shape.line_color = generateColorByText(label)
        shape.fill_color = generateColorByText(label)
        item = mw.shapesToItems.get(shape)
        if item:
            item.setText(label)
            item.setBackground(generateColorByText(label))
        mw.canvas.update()

    def undo(self, mw):
        self._apply(mw, self._old_label)

    def redo(self, mw):
        self._apply(mw, self._new_label)


class VertexEditCommand(Command):
    """Undo/redo adding or deleting a vertex in a segmentation polygon."""

    def __init__(self, shape, before: ShapeSnapshot, after: ShapeSnapshot, desc: str):
        self.description = desc
        self._shape_ref = shape
        self._before = before
        self._after = after

    def undo(self, mw):
        self._before.apply_to(self._shape_ref)
        mw.canvas.update()

    def redo(self, mw):
        self._after.apply_to(self._shape_ref)
        mw.canvas.update()


# ---------------------------------------------------------------------------
# UndoStack
# ---------------------------------------------------------------------------


class UndoStack:
    """Fixed-depth undo/redo stack.

    Parameters
    ----------
    max_depth : int
        Maximum number of commands retained (default 20).
    """

    def __init__(self, max_depth: int = 20):
        self._max_depth = max_depth
        self._undo_stack: deque[Command] = deque()
        self._redo_stack: deque[Command] = deque()
        # Index of the stack state that matches the last saved file.
        # Tracked as net pushes minus net pops relative to clean point.
        self._clean_depth: int = 0  # 0 = clean (nothing undone/added since save)
        # Set by MainWindow after __init__ so UI actions can be toggled
        self._undo_action = None
        self._redo_action = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def clear(self):
        """Discard all history (called on image load)."""
        self._undo_stack.clear()
        self._redo_stack.clear()
        self._clean_depth = 0
        self._refresh_actions()

    def mark_clean(self):
        """Call after saving so we know this stack depth is 'clean'."""
        self._clean_depth = len(self._undo_stack)

    @property
    def is_clean(self) -> bool:
        """True when current state matches the last saved state."""
        return len(self._undo_stack) == self._clean_depth

    def push(self, cmd: Command, mw):
        """Push *cmd* onto the stack and execute its ``redo`` immediately."""
        self._undo_stack.append(cmd)
        if len(self._undo_stack) > self._max_depth:
            self._undo_stack.popleft()
            # If clean point was trimmed off the bottom, it's unreachable
            if self._clean_depth > 0:
                self._clean_depth -= 1
        self._redo_stack.clear()
        # Pushing always makes the state dirty
        if self._clean_depth != len(self._undo_stack):
            mw.setDirty()
        self._refresh_actions()

    def undo(self, mw) -> bool:
        if not self._undo_stack:
            return False
        cmd = self._undo_stack.pop()
        cmd.undo(mw)
        self._redo_stack.append(cmd)
        self._refresh_actions()
        if self.is_clean:
            mw.setClean()
        else:
            mw.setDirty()
        return True

    def redo(self, mw) -> bool:
        if not self._redo_stack:
            return False
        cmd = self._redo_stack.pop()
        cmd.redo(mw)
        self._undo_stack.append(cmd)
        self._refresh_actions()
        if self.is_clean:
            mw.setClean()
        else:
            mw.setDirty()
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def set_actions(self, undo_action, redo_action):
        self._undo_action = undo_action
        self._redo_action = redo_action
        self._refresh_actions()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _refresh_actions(self):
        if self._undo_action is not None:
            self._undo_action.setEnabled(self.can_undo)
        if self._redo_action is not None:
            self._redo_action.setEnabled(self.can_redo)
