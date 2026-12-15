"""Finding raster image files and their world files on disk (no Qt).

Every directory scan in labelEarth (GUI file list, channel matching, exporters
and converters) uses these helpers, so all of them accept the same formats
(:data:`libs.constants.IMAGE_EXTENSIONS`) and include subdirectories.

Within a project an image is identified by its file name stem: labels are
stored as ``<stem>.txt`` in one directory and the same scene has the same stem
in every channel (``a.png`` in the main channel, ``a.tif`` in a DSM channel),
whatever subdirectory it is in.
"""

import logging
import os
from typing import List, Optional, Tuple

from libs.constants import IMAGE_EXTENSIONS, WORLD_FILE_EXTENSIONS

logger = logging.getLogger(__name__)


def is_image_file(name: str) -> bool:
    """True when *name* has one of :data:`IMAGE_EXTENSIONS` (case-insensitive)."""
    return os.path.splitext(name)[1].lower() in IMAGE_EXTENSIONS


def list_images(directory: str) -> List[str]:
    """Sorted basenames of the image files directly inside *directory* (not recursive).

    Sidecar files (world files, ``.prj``, ``.aux.xml``…) are never listed.
    Returns ``[]`` when *directory* does not exist.
    """
    if not directory or not os.path.isdir(directory):
        return []
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return sorted(f for f in names if is_image_file(f))


def scan_images(directory: str) -> List[str]:
    """Absolute paths of all image files under *directory*, subdirectories included.

    This is the image list of a project (the GUI file list).  Sorted
    case-insensitively; ``[]`` when *directory* does not exist.
    """
    if not directory or not os.path.isdir(directory):
        return []
    images = [
        os.path.abspath(os.path.join(root, f))
        for root, _dirs, files in os.walk(directory)
        for f in files
        if is_image_file(f)
    ]
    images.sort(key=str.lower)
    return images


def _ext_rank(path: str) -> int:
    ext = os.path.splitext(path)[1].lower()
    return IMAGE_EXTENSIONS.index(ext) if ext in IMAGE_EXTENSIONS else len(IMAGE_EXTENSIONS)


class ImageIndex:
    """The images under a directory (subdirectories included), by name and stem.

    Built with one directory walk; use it when many images of one directory
    are looked up (exporters, converters, channel switching in the GUI).
    Names and stems should be unique under a directory.  If they are not, the
    image closest to the top (then in :data:`IMAGE_EXTENSIONS` order, then
    alphabetically) is used and a warning is logged.
    """

    def __init__(self, directory: str):
        self.directory = directory
        self.paths = scan_images(directory)
        ordered = sorted(
            self.paths,
            key=lambda p: (os.path.relpath(p, directory).count(os.sep), _ext_rank(p), p.lower()),
        )
        self._by_name = {}
        self._by_stem = {}
        duplicates = set()
        for path in ordered:
            name = os.path.basename(path)
            stem = os.path.splitext(name)[0]
            if stem in self._by_stem:
                duplicates.add(stem)
            self._by_name.setdefault(name, path)
            self._by_stem.setdefault(stem, path)
        if duplicates:
            example = ", ".join(sorted(duplicates)[:5])
            logger.warning(
                "%d image name(s) occur more than once under %s (e.g. %s); "
                "using the first match for each",
                len(duplicates),
                directory,
                example,
            )

    @property
    def names(self) -> List[str]:
        """Unique image basenames, in :attr:`paths` order."""
        seen = set()
        names = []
        for path in self.paths:
            name = os.path.basename(path)
            if name not in seen:
                seen.add(name)
                names.append(name)
        return names

    def find(self, reference_name: str) -> Optional[str]:
        """Image with the file name *reference_name*, else with the same stem."""
        if not reference_name:
            return None
        name = os.path.basename(reference_name)
        return self._by_name.get(name) or self._by_stem.get(os.path.splitext(name)[0])

    def find_stem(self, stem: str) -> Optional[str]:
        """Image named ``<stem>.<any image extension>``."""
        return self._by_stem.get(stem)


class ImageIndexes(dict):
    """:class:`ImageIndex` per directory, built on first use.

    Meant for one export or conversion run, so each directory is walked once.
    """

    def __missing__(self, directory: str) -> ImageIndex:
        index = self[directory] = ImageIndex(directory)
        return index


def find_image(
    directory: str, reference_name: str, index: Optional[ImageIndex] = None
) -> Optional[str]:
    """Image under *directory* matching *reference_name* (a file name).

    The exact name is preferred; otherwise an image with the same stem and
    any image extension is returned (e.g. ``a.png`` in the main channel and
    ``a.tif`` in a DSM channel), closest to the top of *directory* — see
    :class:`ImageIndex`.  Pass an
    :class:`ImageIndex` of *directory* to avoid walking it on every call.
    """
    if not directory or not reference_name or not os.path.isdir(directory):
        return None
    exact = os.path.join(directory, reference_name)
    if os.path.isfile(exact):
        return exact
    return (index or ImageIndex(directory)).find(reference_name)


def find_sample_image(directory: str, reference_name: Optional[str] = None) -> Optional[str]:
    """A representative image of *directory* (subdirectories included).

    The image matching *reference_name* (see :func:`find_image`) if given and
    present, otherwise the alphabetically first image. ``None`` if the
    directory holds no images.
    """
    if reference_name:
        match = find_image(directory, reference_name)
        if match:
            return match
    names = list_images(directory)
    if names:
        return os.path.join(directory, names[0])
    images = scan_images(directory)
    return images[0] if images else None


def get_image_size(path: str) -> Optional[Tuple[int, int]]:
    """Return (width, height) of *path* without loading full pixel data.

    Tries rasterio first (handles GeoTIFF / ASC), then Pillow as fallback.
    Returns None if the file cannot be probed.
    """
    try:
        import rasterio

        with rasterio.open(path) as ds:
            return ds.width, ds.height
    except Exception:
        pass
    try:
        from PIL import Image

        with Image.open(path) as im:
            return im.size  # (width, height)
    except Exception:
        pass
    return None


def world_file_candidates(image_path: str) -> List[str]:
    """Possible world-file paths for *image_path*, in lookup order."""
    base, ext = os.path.splitext(image_path)
    return [base + ".wld"] + [base + wf for wf in WORLD_FILE_EXTENSIONS.get(ext.lower(), ())]


def read_world_file(image_path: str) -> Optional[list]:
    """Parse the world file accompanying *image_path*.

    World file format — 6 lines:
      A  pixel width  (ground units, X)
      D  rotation Y  (usually 0)
      B  rotation X  (usually 0)
      E  pixel height (ground units, negative → top-to-bottom)
      C  x coordinate of upper-left pixel centre
      F  y coordinate of upper-left pixel centre

    Returns the list of 6 floats ``[A, D, B, E, C, F]`` or ``None``.
    """
    for wf_path in world_file_candidates(image_path):
        if not os.path.isfile(wf_path):
            continue
        try:
            with open(wf_path, "r") as f:
                nums = [float(ln.strip()) for ln in f if ln.strip()]
        except (OSError, ValueError):
            continue
        if len(nums) >= 6:
            return nums[:6]
    return None


def read_prj_crs(raster_path: str):
    """CRS from the ``.prj`` sidecar of *raster_path* as a ``pyproj.CRS``.

    Returns ``None`` when there is no sidecar; an unreadable or invalid one
    is reported as a warning and also gives ``None``.
    """
    prj_path = os.path.splitext(raster_path)[0] + ".prj"
    if not os.path.isfile(prj_path):
        return None
    try:
        from pyproj import CRS

        with open(prj_path, encoding="utf-8") as f:
            return CRS.from_wkt(f.read())
    except Exception as exc:
        logger.warning("Ignoring invalid CRS in %s: %s", prj_path, exc)
        return None
