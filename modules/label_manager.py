"""Label management module for labelEarth application.

This module handles label-related operations including:
- Adding/removing labels
- Label list management
- Shape-to-label mapping
"""

from PySide6.QtCore import Qt

from gui.hashableQListWidgetItem import HashableQListWidgetItem
from gui.lib import generateColorByText, polygon_area_px, format_area_m2


class LabelManagerMixin:
    """Mixin class providing label management methods for MainWindow."""

    def addLabel(self, shape):
        if shape.label is None:
            shape.label = ""

        shape.paintLabel = True
        item = HashableQListWidgetItem(shape.label)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked)
        item.setBackground(generateColorByText(shape.label))
        self.itemsToShapes[item] = shape
        self.shapesToItems[shape] = item
        self.labelList.addItem(item)
        self._refreshLabelItemArea(shape)

        # Add label to history if not already there
        if shape.label not in self.labelHist:
            self.labelHist.append(shape.label)

        # Update label dialog
        for action in self.actions.onShapesPresent:
            action.setEnabled(True)

    def remLabel(self, shape):
        if shape is None:
            return

        item = self.shapesToItems.get(shape)
        if item:
            self.labelList.takeItem(self.labelList.row(item))
            del self.shapesToItems[shape]
            del self.itemsToShapes[item]

    # ------------------------------------------------------------------
    # Georeferenced area (square meters) — "Show area" checkbox support
    # ------------------------------------------------------------------

    def get_geo_pixel_size(self):
        """Return (pixel_width, pixel_height) in ground meters for the current
        main image, or (None, None) when unavailable / non-georeferenced.

        Cached per image path since reading geo metadata opens the raster file.
        """
        main_fp = self._main_file_path()
        if not main_fp:
            return None, None
        cache = getattr(self, "_geo_pixel_size_cache", None)
        if cache is None:
            cache = {}
            self._geo_pixel_size_cache = cache
        if main_fp in cache:
            return cache[main_fp]
        try:
            from libs.geo_reader import get_geo_info

            info = get_geo_info(main_fp)
        except Exception:
            info = {}
        pixel_width = info.get("pixel_width") if info.get("has_geo") else None
        pixel_height = info.get("pixel_height") if info.get("has_geo") else None
        cache[main_fp] = (pixel_width, pixel_height)
        return cache[main_fp]

    def shape_area_m2(self, shape):
        """Ground area (square meters) of *shape*, or None when unavailable
        (non-georeferenced image, or fewer than 3 vertices)."""
        pixel_width, pixel_height = self.get_geo_pixel_size()
        if not pixel_width or not pixel_height or len(shape.points) < 3:
            return None
        return polygon_area_px(shape.points) * pixel_width * pixel_height

    def _refreshLabelItemArea(self, shape):
        """Set/clear the area column text of *shape*'s Labels-list item."""
        item = self.shapesToItems.get(shape)
        if item is None:
            return
        show_area = bool(
            getattr(self, "showAreaCheckbox", None) and self.showAreaCheckbox.isChecked()
        )
        if show_area:
            area_m2 = self.shape_area_m2(shape)
            text = f"({format_area_m2(area_m2)})" if area_m2 is not None else ""
        else:
            text = ""
        # setAreaText() triggers QTreeWidget.itemChanged, which labelItemChanged()
        # would otherwise (harmlessly, but wastefully) reinterpret as a visibility
        # toggle for every single refreshed item — silence it here.
        was_blocked = self.labelList.blockSignals(True)
        try:
            item.setAreaText(text)
        finally:
            self.labelList.blockSignals(was_blocked)

    def _refreshAllLabelAreas(self):
        """Recompute the area column for every shape currently listed."""
        for shape in list(self.shapesToItems.keys()):
            self._refreshLabelItemArea(shape)

    def onShowAreaToggled(self, checked):
        """Slot for the Labels panel's 'Show area' checkbox."""
        self._refreshAllLabelAreas()
        if hasattr(self, "canvas"):
            self.canvas.update()
