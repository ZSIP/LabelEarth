# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Load the compiled Qt resources (icons, UI strings) of the GUI.

``resources.py`` is generated from ``resources.qrc`` and is not stored in the
repository.  The installer scripts build it with ``pyrcc5``; for a manual
installation :func:`load` builds it on first start, so ``python labelEarth.py``
works right after ``pip install -e ".[gui]"``.
"""

import logging
import importlib
import os
import sys

logger = logging.getLogger(__name__)

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_QRC = os.path.join(_ROOT, "resources.qrc")
_OUT = os.path.join(_ROOT, "resources.py")

_loaded = False


def _compile() -> bool:
    """Compile resources.qrc → resources.py with PyQt5's bundled pyrcc."""
    if not os.path.isfile(_QRC):
        return False
    try:
        from PyQt5.pyrcc_main import processResourceFile
    except ImportError:
        return False
    logger.warning("Compiling Qt resources (%s → %s)…", _QRC, _OUT)
    try:
        return bool(processResourceFile([_QRC], _OUT, False))
    except Exception as exc:  # e.g. read-only installation directory
        logger.error("Could not compile Qt resources: %s", exc)
        return False


def load() -> bool:
    """Import ``resources`` (registering it with Qt), compiling it if missing.

    Returns True when the resources are available.
    """
    global _loaded
    if _loaded:
        return True
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    if _import_compiled() is None:
        if not _compile():
            logger.error(
                "Qt resources are missing — icons and UI strings will not load. "
                "Build them with:  pyrcc5 -o resources.py resources.qrc"
            )
            return False
        importlib.invalidate_caches()
        if _import_compiled() is None:
            return False
    _loaded = True
    return True


def _import_compiled():
    """Import the generated ``resources`` module (registering it with Qt).

    Without ``resources.py``, ``import resources`` does not fail: it silently
    imports the ``resources/`` directory as an empty namespace package.  Only a
    module that defines ``qInitResources`` is the compiled one.
    """
    sys.modules.pop("resources", None)
    try:
        module = importlib.import_module("resources")
    except ImportError:
        return None
    if not hasattr(module, "qInitResources"):
        sys.modules.pop("resources", None)
        return None
    return module
