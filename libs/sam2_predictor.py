"""SAM2 / Segment Anything Model 2 — lazy-loading wrapper.

Usage
-----
The wrapper handles:
- Lazy model initialisation (first call to set_image / predict_*).
- Both the official Meta SAM2 library (``sam2`` package) and the
  older ``segment_anything`` package (SAM1) as a fallback.
- Mask → simplified polygon (OpenCV contour) conversion.

The caller only needs to:
1. Optionally call ``SAM2Predictor.configure(checkpoint=..., model_type=...)``
   before the first use (or set the SAM2_CHECKPOINT / SAM2_MODEL_TYPE env vars).
2. Call ``predict_bbox(img_np, x1, y1, x2, y2)``
   and receive a list of (x, y) pixel tuples forming the polygon, or None
   on failure.  The module does not need Qt.
"""

from __future__ import annotations

import os
import logging
import importlib.util
from typing import List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)

Polygon = List[Tuple[float, float]]

# Shown by the GUI when a SAM tool is chosen but PyTorch is missing.
TORCH_MISSING_MESSAGE = (
    "SAM2 / SAM-HQ segmentation needs PyTorch, which is not installed.\n\n"
    "Re-run the installer with --sam (Linux) / -Sam (Windows), or see\n"
    "\"Optional: AI-assisted segmentation\" in README.md for manual steps.\n\n"
    "GrabCut and the other drawing tools work without it."
)


def torch_available() -> bool:
    """Return True if PyTorch can be imported (checked without importing it)."""
    return importlib.util.find_spec("torch") is not None

# ---------------------------------------------------------------------------
# Default configuration  (override via env vars or SAM2Predictor.configure())
# ---------------------------------------------------------------------------
_DEFAULT_CHECKPOINT = os.environ.get("SAM2_CHECKPOINT", "sam2_hiera_large.pt")
_DEFAULT_MODEL_TYPE = os.environ.get("SAM2_MODEL_TYPE", "vit_b")  # vit_b / vit_l / vit_h
_DEFAULT_DEVICE = os.environ.get("SAM2_DEVICE", "cpu")  # "cuda" or "cpu"


def mask_to_polygon(mask: np.ndarray, epsilon_fraction: float = 0.01) -> Optional[Polygon]:
    """Convert a binary mask (H×W bool/uint8) to a simplified polygon.

    Parameters
    ----------
    mask:              Binary mask – non-zero pixels are foreground.
    epsilon_fraction:  Ramer-Douglas-Peucker epsilon = fraction × perimeter.

    Returns a list of (x, y) tuples (≥3 points), or None if no contour was found.
    """
    try:
        import cv2
    except ImportError:
        logger.error(
            "OpenCV is required for mask_to_polygon. Install with: pip install opencv-python"
        )
        return None

    fg = mask.astype(np.uint8) * 255
    contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < 9:
        return None

    perimeter = cv2.arcLength(largest, True)
    eps = max(1.0, epsilon_fraction * perimeter)
    approx = cv2.approxPolyDP(largest, eps, True)

    if len(approx) < 3:
        return None

    return [(float(pt[0][0]), float(pt[0][1])) for pt in approx]


# ---------------------------------------------------------------------------
# Predictor singleton wrapper
# ---------------------------------------------------------------------------


def build_sam_hq_model(registry_key: str, checkpoint: str, device):
    """Build an HQ-SAM model (``segment_anything_hq``) and load *checkpoint*.

    The published HQ-SAM checkpoints hold CUDA tensors and segment_anything_hq
    loads them with a bare ``torch.load()``, which fails on machines without
    CUDA.  The empty model is built here and the weights are loaded mapped to
    the CPU first (``strict=False``, as segment_anything_hq does), then the
    model is moved to *device*.

    *registry_key* is ``"vit_b"``, ``"vit_l"``, ``"vit_h"`` or ``"vit_tiny"``.
    """
    from segment_anything_hq import sam_model_registry
    import torch

    sam = sam_model_registry[registry_key](checkpoint=None)
    state_dict = torch.load(checkpoint, map_location="cpu", weights_only=True)
    info = sam.load_state_dict(state_dict, strict=False)
    if info.missing_keys or info.unexpected_keys:
        logger.debug(
            "HQ-SAM %s: %d missing, %d unexpected checkpoint keys",
            registry_key,
            len(info.missing_keys),
            len(info.unexpected_keys),
        )
    sam.to(device=torch.device(device))
    return sam


class SAM2Predictor:
    """Thin wrapper around either the ``sam2`` or ``segment_anything`` predictor.

    Use the class-level :meth:`configure` method to set the checkpoint path,
    model type and device before the first segmentation call.

    The underlying model is loaded lazily on the first :meth:`set_image` call.
    """

    _checkpoint: str = _DEFAULT_CHECKPOINT
    _model_type: str = _DEFAULT_MODEL_TYPE
    _device: str = _DEFAULT_DEVICE
    _predictor = None  # underlying predictor instance
    _current_img_np: Optional[np.ndarray] = None

    # ------------------------------------------------------------------
    # Class-level configuration
    # ------------------------------------------------------------------

    @classmethod
    def configure(cls, checkpoint: str = None, model_type: str = None, device: str = None):
        """Set model parameters.  Call before the first segmentation.

        Parameters
        ----------
        checkpoint:  Path to the SAM2 / SAM model checkpoint file.
        model_type:  Model architecture key, e.g. ``"vit_b"``, ``"vit_l"``,
                     ``"vit_h"`` (SAM1) or ``"hiera_b+"``, ``"hiera_l"`` (SAM2).
        device:      PyTorch device string, e.g. ``"cpu"`` or ``"cuda"``.
        """
        if checkpoint is not None:
            cls._checkpoint = checkpoint
        if model_type is not None:
            cls._model_type = model_type
        if device is not None:
            cls._device = device
        # Force reload on next use
        cls._predictor = None
        cls._current_img_np = None

    @classmethod
    def is_configured(cls) -> bool:
        """Return True if a checkpoint exists on disk OR if a HF Hub model type is selected.

        - Local file: checkpoint path must be a readable file.
        - HuggingFace Hub: checkpoint can be empty/missing when model_type is one of
          the hiera_* keys (downloaded from Meta HF repos automatically).
        - Auto-download types: HQ-SAM models download on first use.
        """
        if os.path.isfile(cls._checkpoint):
            return True
        # HF Hub mode: no local file needed
        hf_types = {"hiera_t", "hiera_s", "hiera_b+", "hiera_l"}
        if cls._model_type in hf_types:
            return True
        # HQ-SAM types auto-download on first use
        if cls._model_type in cls._HQ_TYPES:
            return True
        return False

    # ------------------------------------------------------------------
    # Internal – model loading
    # ------------------------------------------------------------------

    # HQ-SAM model type keys (use segment_anything_hq package)
    _HQ_TYPES = {"vit_b_hq", "vit_l_hq", "vit_h_hq", "vit_tiny_hq"}

    @classmethod
    def _load(cls):
        """Attempt to load the model.  Raises ImportError / FileNotFoundError."""
        hf_types = {"hiera_t", "hiera_s", "hiera_b+", "hiera_l"}
        # Types that manage their own checkpoint (auto-download or local)
        auto_types = hf_types | cls._HQ_TYPES
        needs_file = cls._model_type not in auto_types
        if needs_file and not os.path.isfile(cls._checkpoint):
            raise FileNotFoundError(
                f"SAM checkpoint not found: {cls._checkpoint}\n"
                "Set the path with SAM2Predictor.configure(checkpoint=...) or the\n"
                "SAM2_CHECKPOINT environment variable.\n"
                "Tip: for hiera_* model types leave the checkpoint empty — "
                "the model is downloaded from HuggingFace Hub automatically.\n"
                "Tip: for HQ-SAM (vit_*_hq) models the checkpoint is "
                "downloaded automatically on first use."
            )

        # HQ-SAM: route directly to the HQ loader (auto-downloads if needed).
        if cls._model_type in cls._HQ_TYPES:
            try:
                cls._predictor = cls._load_sam_hq()
                return
            except ImportError:
                raise ImportError(
                    "segment-anything-hq is not installed.\n"
                    "Install with:\n"
                    "  pip install segment-anything-hq"
                )

        # Try Meta SAM2 (sam2 package) first, then fall back to segment_anything (SAM1).
        try:
            cls._predictor = cls._load_sam2()
            return
        except ImportError:
            pass

        try:
            cls._predictor = cls._load_sam1()
            return
        except ImportError:
            pass

        raise ImportError(
            "Neither the 'sam2' nor the 'segment_anything' package is installed.\n"
            "Install one with:\n"
            "  pip install git+https://github.com/facebookresearch/sam2.git\n"
            "  # or (SAM1):\n"
            "  pip install git+https://github.com/facebookresearch/segment-anything.git"
        )

    @classmethod
    def _load_sam2(cls):
        """Load Meta SAM2 (sam2 package).

        Tries three strategies in order:
        1. SAM2ImagePredictor.from_pretrained()  — works when HF Hub is available
           or the model was cached; no config path needed.
        2. build_sam2 with an absolute path to the bundled YAML  — avoids Hydra
           config-search-path issues entirely.
        3. build_sam2 with the bare config name  — original behaviour (may fail if
           Hydra can't find the file).
        """
        from sam2.sam2_image_predictor import SAM2ImagePredictor
        import torch

        device = torch.device(cls._device)

        # --- Strategy 1: from_pretrained (SAM2.1 HuggingFace Hub IDs) ----------
        hf_id_map = {
            "hiera_t": "facebook/sam2.1-hiera-tiny",
            "hiera_s": "facebook/sam2.1-hiera-small",
            "hiera_b+": "facebook/sam2.1-hiera-base-plus",
            "hiera_l": "facebook/sam2.1-hiera-large",
        }
        # Only use HF if the checkpoint looks like a local file path with the
        # right model type; otherwise skip to local build.
        hf_id = hf_id_map.get(cls._model_type)
        if hf_id and not os.path.isfile(cls._checkpoint):
            try:
                predictor = SAM2ImagePredictor.from_pretrained(hf_id, device=device)
                logger.info("Loaded SAM2 via HuggingFace Hub: %s on %s", hf_id, device)
                return predictor
            except Exception as exc:
                logger.debug("SAM2 from_pretrained failed (%s), trying local build.", exc)

        # --- Strategy 2: build_sam2 with relative config names ---------------
        # build_sam2 uses hydra.compose(config_name=...) with search path
        # pkg://sam2, so config names must be RELATIVE to the sam2 package root.
        # Ordered from most specific (sam2.1 subfolder) to broadest (root-level).
        from sam2.build_sam import build_sam2

        relative_cfg_map = {
            "hiera_t": [
                "configs/sam2.1/sam2.1_hiera_t.yaml",
                "configs/sam2/sam2_hiera_t.yaml",
                "sam2_hiera_t.yaml",
            ],
            "hiera_s": [
                "configs/sam2.1/sam2.1_hiera_s.yaml",
                "configs/sam2/sam2_hiera_s.yaml",
                "sam2_hiera_s.yaml",
            ],
            "hiera_b+": [
                "configs/sam2.1/sam2.1_hiera_b+.yaml",
                "configs/sam2/sam2_hiera_b+.yaml",
                "sam2_hiera_b+.yaml",
            ],
            "hiera_l": [
                "configs/sam2.1/sam2.1_hiera_l.yaml",
                "configs/sam2/sam2_hiera_l.yaml",
                "sam2_hiera_l.yaml",
            ],
        }
        candidates = relative_cfg_map.get(
            cls._model_type,
            ["configs/sam2.1/sam2.1_hiera_l.yaml", "sam2_hiera_l.yaml"],
        )

        last_exc = None
        for cfg_name in candidates:
            try:
                sam2_model = build_sam2(cfg_name, cls._checkpoint, device=device)
                predictor = SAM2ImagePredictor(sam2_model)
                logger.info("Loaded SAM2 model: %s on %s", cfg_name, device)
                return predictor
            except Exception as exc:
                last_exc = exc
                logger.debug("build_sam2(%s) failed: %s", cfg_name, exc)

        raise RuntimeError(
            f"Could not load SAM2 model. Last error: {last_exc}\n"
            "Tip: Install SAM2 from source and make sure the configs directory is bundled:\n"
            "  pip install git+https://github.com/facebookresearch/sam2.git\n"
            "Or use the HuggingFace Hub model ID by leaving the checkpoint field empty and\n"
            "selecting the model type (e.g. hiera_l)."
        )

    @classmethod
    def _load_sam1(cls):
        """Load SAM1 (segment_anything package) as fallback."""
        from segment_anything import SamPredictor, sam_model_registry
        import torch

        device = torch.device(cls._device)
        model_type = cls._model_type  # e.g. "vit_b", "vit_l", "vit_h"
        sam = sam_model_registry[model_type](checkpoint=cls._checkpoint)
        sam.to(device=device)
        predictor = SamPredictor(sam)
        logger.info("Loaded SAM1 model: %s on %s", model_type, device)
        return predictor

    @classmethod
    def _load_sam_hq(cls):
        """Load HQ-SAM (segment_anything_hq package).

        Model types: ``vit_b_hq``, ``vit_l_hq``, ``vit_h_hq``, ``vit_tiny_hq``.
        Checkpoints auto-downloaded from https://huggingface.co/lkeab/hq-sam
        if not already present in ``weights/sam-hq/``.
        """
        from segment_anything_hq import SamPredictor
        import torch

        device = torch.device(cls._device)

        # Resolve checkpoint: use configured path if it exists, else auto-download.
        ckpt = cls._checkpoint
        if not ckpt or not os.path.isfile(ckpt):
            try:
                from libs.weight_downloader import ensure_weight

                ckpt = ensure_weight(cls._model_type)
                cls._checkpoint = ckpt
            except Exception as exc:
                raise FileNotFoundError(
                    f"HQ-SAM checkpoint not found and auto-download failed: {exc}\n"
                    "Download manually from https://huggingface.co/lkeab/hq-sam\n"
                    "and place the file in weights/sam-hq/"
                ) from exc

        registry_key = cls._model_type[:-3]  # "vit_b_hq" → "vit_b"
        sam = build_sam_hq_model(registry_key, ckpt, device)
        predictor = SamPredictor(sam)
        logger.info("Loaded HQ-SAM model: %s (%s) on %s", cls._model_type, registry_key, device)
        return predictor

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @classmethod
    def set_image(cls, img_np: np.ndarray):
        """Register a new image for subsequent predict calls.

        The model is loaded lazily on the first call.
        """
        if cls._predictor is None:
            cls._load()
        cls._current_img_np = img_np
        cls._predictor.set_image(img_np)

    @classmethod
    def predict_bbox(
        cls,
        img_np: np.ndarray,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        epsilon_fraction: float = 0.01,
    ) -> Optional[Polygon]:
        """Segment inside the given bounding box.

        Returns a simplified polygon as a list of (x, y) tuples, or None on failure.
        """
        try:
            if cls._predictor is None or id(cls._current_img_np) != id(img_np):
                cls.set_image(img_np)

            import numpy as np_

            box = np_.array([x1, y1, x2, y2])
            masks, scores, _ = cls._predictor.predict(
                point_coords=None,
                point_labels=None,
                box=box[None, :],
                multimask_output=False,
            )
            best_mask = masks[np_.argmax(scores)]
            return mask_to_polygon(best_mask.astype(np.uint8), epsilon_fraction)
        except Exception as exc:
            logger.error("SAM2 predict_bbox failed: %s", exc)
            return None

    @classmethod
    def predict_bbox_multiple(
        cls,
        img_np: np.ndarray,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        epsilon_fraction: float = 0.01,
    ) -> List[Polygon]:
        """Segment multiple objects inside the given bounding box.

        Uses a grid of point prompts within the box to find distinct objects.
        Returns a list of polygon point-lists; may be empty on failure.
        """
        try:
            if cls._predictor is None or id(cls._current_img_np) != id(img_np):
                cls.set_image(img_np)

            import numpy as np_

            # Generate a grid of foreground point prompts within the bbox
            nx, ny = 3, 3
            xs = np_.linspace(x1 + (x2 - x1) / (2 * nx), x2 - (x2 - x1) / (2 * nx), nx)
            ys = np_.linspace(y1 + (y2 - y1) / (2 * ny), y2 - (y2 - y1) / (2 * ny), ny)
            grid_pts = [[float(gx), float(gy)] for gy in ys for gx in xs]

            # Use the bbox as a constraint and each grid point as a separate prompt
            box = np_.array([x1, y1, x2, y2])
            seen_masks = []  # list of binary np arrays already collected
            results: List[Polygon] = []

            for pt in grid_pts:
                try:
                    point_coords = np_.array([[pt[0], pt[1]]])
                    point_labels = np_.array([1])
                    masks, scores, _ = cls._predictor.predict(
                        point_coords=point_coords,
                        point_labels=point_labels,
                        box=box[None, :],
                        multimask_output=False,
                    )
                    if masks is None or len(masks) == 0:
                        continue
                    best_mask = masks[np_.argmax(scores)].astype(np_.uint8)
                    # Skip masks that are mostly outside the bbox
                    roi = best_mask[int(y1) : int(y2) + 1, int(x1) : int(x2) + 1]
                    if roi.size == 0 or roi.sum() < 9:
                        continue
                    # Deduplicate: IoU > 0.7 with any already-found mask → skip
                    duplicate = False
                    for prev in seen_masks:
                        intersection = np_.logical_and(best_mask, prev).sum()
                        union = np_.logical_or(best_mask, prev).sum()
                        if union > 0 and intersection / union > 0.7:
                            duplicate = True
                            break
                    if duplicate:
                        continue
                    poly = mask_to_polygon(best_mask, epsilon_fraction)
                    if poly is not None:
                        seen_masks.append(best_mask)
                        results.append(poly)
                except Exception as exc:
                    logger.debug("SAM2 prompt at %s failed: %s", pt, exc)
                    continue
            return results
        except Exception as exc:
            logger.error("SAM2 predict_bbox_multiple failed: %s", exc)
            return []
