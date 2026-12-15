# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Model weight download helper for labelEarth.

Manages local copies of SAM-HQ checkpoints (lkeab/hq-sam on Hugging Face Hub).

SAM 2.1 originals (facebook/sam2.1-hiera-*) are handled separately by
``SAM2ImagePredictor.from_pretrained()``; they are cached by huggingface_hub
in ``~/.cache/huggingface/`` and are **not** managed here.

Public API
----------
ensure_weight(model_type, force=False) -> str
    Return the local path to the checkpoint for *model_type*, downloading if
    the file is absent (or if *force* is True).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Tuple

logger = logging.getLogger(__name__)

# Root weights directory (project_root/weights/)
_WEIGHTS_DIR = Path(__file__).resolve().parent.parent / "weights"

# ---------------------------------------------------------------------------
# Weight registry
# Each entry: model_type → (local_subdir, local_filename, hf_repo_id)
# ---------------------------------------------------------------------------

#: HQ-SAM checkpoints – require a local file for segment_anything_hq
HQ_SAM_WEIGHTS: dict[str, Tuple[str, str, str]] = {
    "vit_b_hq": ("sam-hq", "sam_hq_vit_b.pth", "lkeab/hq-sam"),
    "vit_l_hq": ("sam-hq", "sam_hq_vit_l.pth", "lkeab/hq-sam"),
    "vit_h_hq": ("sam-hq", "sam_hq_vit_h.pth", "lkeab/hq-sam"),
    "vit_tiny_hq": ("sam-hq", "sam_hq_vit_tiny.pth", "lkeab/hq-sam"),
}

_ALL_WEIGHTS: dict[str, Tuple[str, str, str]] = dict(HQ_SAM_WEIGHTS)


# ---------------------------------------------------------------------------
# Internal download helper
# ---------------------------------------------------------------------------


def _hf_download(repo_id: str, filename: str, local_dir: Path, force: bool = False) -> str:
    """Download *filename* from HF Hub *repo_id* into *local_dir*.

    Returns the absolute local path of the downloaded file.
    Raises ImportError when huggingface_hub is not installed.
    """
    try:
        from huggingface_hub import hf_hub_download
    except ImportError:
        raise ImportError(
            "huggingface_hub is required for automatic weight download.\n"
            "Install with:  pip install huggingface_hub"
        )
    local_dir.mkdir(parents=True, exist_ok=True)
    path = hf_hub_download(
        repo_id=repo_id,
        filename=filename,
        local_dir=str(local_dir),
        force_download=force,
    )
    return path


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def ensure_weight(model_type: str, force: bool = False) -> str:
    """Return the absolute local path to the checkpoint for *model_type*.

    If the file is not present locally (or *force* is True) it is downloaded
    from Hugging Face Hub.

    Parameters
    ----------
    model_type:
        One of the keys in :data:`HQ_SAM_WEIGHTS`, e.g. ``"vit_b_hq"``.
    force:
        Re-download even if the local file already exists.

    Returns
    -------
    str — absolute path to the local checkpoint file.

    Raises
    ------
    KeyError
        If *model_type* is not in the registry.
    ImportError
        If ``huggingface_hub`` is not installed.
    RuntimeError / OSError
        On network or I/O failure.
    """
    if model_type not in _ALL_WEIGHTS:
        raise KeyError(
            f"Unknown model type for weight download: {model_type!r}\n"
            f"Known types: {list(_ALL_WEIGHTS)}"
        )
    subdir, filename, repo_id = _ALL_WEIGHTS[model_type]
    local_path = _WEIGHTS_DIR / subdir / filename

    if local_path.exists() and not force:
        logger.debug("Weight already present: %s", local_path)
        return str(local_path)

    logger.info("Downloading %s from %s …", filename, repo_id)
    path = _hf_download(repo_id, filename, _WEIGHTS_DIR / subdir, force=force)
    logger.info("Saved to %s", path)
    return path


