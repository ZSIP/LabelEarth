"""Parts of the labelEarth main window.

Mixins combined into ``labelEarth.MainWindow``:
``AnnotationManagerMixin``, ``DialogsMixin``, ``FileOperationsMixin``,
``ImageOperationsMixin``, ``LabelManagerMixin``, ``ProjectManagerMixin``,
``StatusManagerMixin``, ``ZoomViewMixin``, plus the ``UISetup`` builder.

Dialogs opened from the menus (``*_dialog.py``, ``project_dialogs.py``) and
the background workers they use (``task_worker``, ``vector_attribute_scanner``).

Import from the submodules, e.g. ``from modules.zoom_view import ZoomViewMixin``.
The package itself imports nothing, so importing one submodule does not load
every dialog.
"""
