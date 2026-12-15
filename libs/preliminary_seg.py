#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Preliminary (automatic) segmentation using SAM2 / SAM automatic mask generator.

Batch mode: for every raster in *raster_dir*, each "batch item" (a dict describing
one model + parameter set + class name) is run in sequence.  All masks from all
items are written into ONE .seg.txt per raster, with different class indices.
A single classes.txt is written containing all classes in order of first appearance.

Each batch item dict keys:
  class_name            str   – YOLO class label for this pass
  model_type            str   – SAM2/SAM model type key
  checkpoint            str   – path to .pt / .pth, or "" for HF Hub
  device                str   – "auto" / "cuda" / "cpu"
  points_per_side       int
  pred_iou_thresh       float
  stability_score_thresh float
  box_nms_thresh        float
  min_mask_area_pct     float
  max_mask_area_pct     float
  crop_n_layers         int
  simplification        float – RDP epsilon fraction (0 = off)
  max_masks_per_image   int   – hard cap (0 = unlimited)

Dependencies
------------
  rasterio, numpy, sam2 (or segment_anything / segment_anything_hq), opencv-python
"""

from __future__ import annotations

import logging
import os
from typing import Callable, List, Optional, Tuple

import numpy as np

from libs.image_files import ImageIndex

logger = logging.getLogger(__name__)

SEG_EXT = ".seg.txt"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def preliminary_segment_batch(
    raster_dir: str,
    output_dir: str,
    batch_items: List[dict],
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> Tuple[int, List[str]]:
    """Run SAM automatic mask generation for a batch of presets on all rasters.

    Parameters
    ----------
    raster_dir  : directory with raster files
    output_dir  : directory for .seg.txt + classes.txt output
    batch_items : list of dicts, each describing one model+params+class pass.
                  Required keys: class_name, model_type, checkpoint, device,
                  points_per_side, pred_iou_thresh, stability_score_thresh,
                  box_nms_thresh, min_mask_area_pct, max_mask_area_pct,
                  crop_n_layers, simplification, max_masks_per_image.
    progress_cb : optional callback(done_rasters, total_rasters, current_step_label)
    should_cancel: optional callable returning True to abort

    Returns
    -------
    (ok_count, errors)  — ok_count = number of rasters that produced output without error
    """
    try:
        import rasterio  # noqa: F401
    except ImportError:
        return 0, ["rasterio is required.  Install with: pip install rasterio"]

    if not batch_items:
        return 0, ["Batch is empty — add at least one preset/pass."]

    errors: List[str] = []
    os.makedirs(output_dir, exist_ok=True)

    # Build ordered class list (preserving first-appearance order)
    class_names: List[str] = []
    for item in batch_items:
        name = item.get("class_name", "object")
        if name not in class_names:
            class_names.append(name)
    class_index = {name: idx for idx, name in enumerate(class_names)}

    # Gather raster files
    raster_files = ImageIndex(raster_dir).paths  # warns about duplicate stems
    if not raster_files:
        return 0, [f"No raster files found in '{raster_dir}'"]


    # Build generators – group items by (model_type, checkpoint, device, sam_params)
    # so we can reuse generators across items that share those keys.
    _gen_cache: dict = {}

    def _get_generator(item: dict):
        cache_key = (
            item["model_type"],
            item.get("checkpoint", ""),
            item["device"],
            item["points_per_side"],
            item["pred_iou_thresh"],
            item["stability_score_thresh"],
            item["box_nms_thresh"],
            item["crop_n_layers"],
        )
        if cache_key not in _gen_cache:
            resolved = _resolve_device(item["device"])
            _gen_cache[cache_key] = _build_generator(
                model_type=item["model_type"],
                checkpoint=item.get("checkpoint", ""),
                device=resolved,
                points_per_side=item["points_per_side"],
                pred_iou_thresh=item["pred_iou_thresh"],
                stability_score_thresh=item["stability_score_thresh"],
                box_nms_thresh=item["box_nms_thresh"],
                crop_n_layers=item["crop_n_layers"],
            )
        return _gen_cache[cache_key]

    # Pre-load all generators so we fail fast before touching any rasters
    generators: List = []
    n_passes = len(batch_items)
    for idx, item in enumerate(batch_items):
        class_label = item.get("class_name", f"item {idx}")
        if progress_cb:
            progress_cb(0, 1, f"Loading model for '{class_label}'…")
        try:
            gen = _get_generator(item)
            generators.append(gen)
        except Exception as exc:
            return 0, [f"Failed to load SAM model for '{class_label}': {exc}"]

    # total steps = n_rasters × n_passes (each pass on each raster = 1 step)
    total_steps = len(raster_files) * n_passes
    ok_count = 0
    step = 0  # completed pass-steps so far

    for r_idx, raster_path in enumerate(raster_files):
        if should_cancel and should_cancel():
            errors.append("Segmentation cancelled by user.")
            break
        filename = os.path.basename(raster_path)

        if progress_cb:
            progress_cb(
                step, total_steps, f"Loading raster {r_idx + 1}/{len(raster_files)}: {filename}"
            )

        result = _load_raster_as_rgb(raster_path)
        if result is None:
            errors.append(f"Cannot load raster '{raster_path}'")
            step += n_passes
            if progress_cb:
                progress_cb(step, total_steps, f"Skipped (load error): {filename}")
            continue
        img_np, img_w, img_h = result

        stem = os.path.splitext(filename)[0]
        out_path = os.path.join(output_dir, stem + SEG_EXT)

        all_seg_lines: List[str] = []
        raster_error = False

        for p_idx, (item, gen) in enumerate(zip(batch_items, generators)):
            class_name = item.get("class_name", "object")
            if progress_cb:
                progress_cb(
                    step,
                    total_steps,
                    f"[{r_idx + 1}/{len(raster_files)}] pass {p_idx + 1}/{n_passes} "
                    f"({class_name}): {filename}",
                )

            cid = class_index[class_name]
            lines, err = _generate_masks_for_item(
                img_np=img_np,
                img_w=img_w,
                img_h=img_h,
                generator=gen,
                class_id=cid,
                min_mask_area_pct=item["min_mask_area_pct"],
                max_mask_area_pct=item["max_mask_area_pct"],
                simplification=item["simplification"],
                max_masks_per_image=item.get("max_masks_per_image", 0),
            )
            step += 1
            if err:
                errors.append(f"{filename} [{class_name}]: {err}")
                raster_error = True
            else:
                all_seg_lines.extend(lines)
                if progress_cb:
                    progress_cb(
                        step,
                        total_steps,
                        f"[{r_idx + 1}/{len(raster_files)}] pass {p_idx + 1}/{n_passes} "
                        f"({class_name}): {len(lines)} masks — {filename}",
                    )

        if progress_cb:
            progress_cb(step, total_steps, f"Writing output: {filename}")
        try:
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(all_seg_lines))
                if all_seg_lines:
                    fh.write("\n")
        except Exception as exc:
            errors.append(f"Cannot write '{out_path}': {exc}")
            raster_error = True

        if not raster_error:
            ok_count += 1

    # Write classes.txt
    classes_path = os.path.join(output_dir, "classes.txt")
    try:
        with open(classes_path, "w", encoding="utf-8") as fh:
            for name in class_names:
                fh.write(name + "\n")
    except Exception as exc:
        errors.append(f"Cannot write classes.txt: {exc}")

    return ok_count, errors


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _resolve_device(device: str) -> str:
    if device == "auto":
        try:
            import torch

            return "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            return "cpu"
    return device


def _load_raster_as_rgb(raster_path: str) -> Optional[Tuple[np.ndarray, int, int]]:
    """Load a raster as uint8 (H, W, 3) RGB array.

    Returns (img_np, width, height) or None on failure.
    Handles multi-band (≥4 bands → first 3 used), 16-bit (rescaled), grayscale.
    """
    try:
        import rasterio

        with rasterio.open(raster_path) as ds:
            n = ds.count
            bands = []
            for i in range(1, min(n + 1, 4)):  # up to 3 bands
                bands.append(ds.read(i).astype(np.float32))

            # Grayscale → replicate to RGB
            if len(bands) == 1:
                bands = bands * 3
            elif len(bands) == 2:
                bands = [bands[0], bands[1], bands[0]]

            def _to_uint8(arr: np.ndarray) -> np.ndarray:
                mn, mx = float(arr.min()), float(arr.max())
                if mx == mn:
                    return np.zeros(arr.shape, dtype=np.uint8)
                return ((arr - mn) / (mx - mn) * 255.0).astype(np.uint8)

            r, g, b = (_to_uint8(a) for a in bands[:3])
            img = np.stack([r, g, b], axis=2)  # (H, W, 3)
            h, w = img.shape[:2]
            return img, w, h

    except Exception as exc:
        logger.error("Cannot load raster '%s': %s", raster_path, exc)
        return None


def _build_generator(
    model_type: str,
    checkpoint: str,
    device: str,
    points_per_side: int,
    pred_iou_thresh: float,
    stability_score_thresh: float,
    box_nms_thresh: float,
    crop_n_layers: int,
):
    """Build a SAM automatic mask generator.  Tries backends in priority order:
    1. Meta SAM2   (sam2 package)
    2. SAM1        (segment_anything)
    3. HQ-SAM      (segment_anything_hq)
    """
    from libs.sam2_predictor import SAM2Predictor

    hq_types = SAM2Predictor._HQ_TYPES
    hf_types = {"hiera_t", "hiera_s", "hiera_b+", "hiera_l"}
    sam1_types = {"vit_b", "vit_l", "vit_h"}

    # --- HQ-SAM ---
    if model_type in hq_types:
        return _build_hq_generator(
            model_type,
            checkpoint,
            device,
            points_per_side,
            pred_iou_thresh,
            stability_score_thresh,
            box_nms_thresh,
            crop_n_layers,
        )

    # --- SAM1 ---
    if model_type in sam1_types:
        return _build_sam1_generator(
            model_type,
            checkpoint,
            device,
            points_per_side,
            pred_iou_thresh,
            stability_score_thresh,
            box_nms_thresh,
            crop_n_layers,
        )

    # --- SAM2 (hiera_*) ---
    return _build_sam2_generator(
        model_type,
        checkpoint,
        device,
        points_per_side,
        pred_iou_thresh,
        stability_score_thresh,
        box_nms_thresh,
        crop_n_layers,
        hf_types=hf_types,
    )


def _build_sam2_generator(
    model_type,
    checkpoint,
    device,
    points_per_side,
    pred_iou_thresh,
    stability_score_thresh,
    box_nms_thresh,
    crop_n_layers,
    hf_types,
):
    """Load a SAM2 model and wrap it in SAM2AutomaticMaskGenerator."""
    try:
        from sam2.automatic_mask_generator import SAM2AutomaticMaskGenerator
    except ImportError:
        raise ImportError(
            "The 'sam2' package is required for SAM2 automatic segmentation.\n"
            "Install with:\n"
            "  pip install git+https://github.com/facebookresearch/sam2.git"
        )

    import torch

    dev = torch.device(device)

    # --- HF Hub types: from_pretrained ---
    hf_id_map = {
        "hiera_t": "facebook/sam2.1-hiera-tiny",
        "hiera_s": "facebook/sam2.1-hiera-small",
        "hiera_b+": "facebook/sam2.1-hiera-base-plus",
        "hiera_l": "facebook/sam2.1-hiera-large",
    }
    hf_id = hf_id_map.get(model_type)
    if hf_id and not (checkpoint and os.path.isfile(checkpoint)):
        try:
            model = SAM2AutomaticMaskGenerator.from_pretrained(
                hf_id,
                device_map=device,
                points_per_side=points_per_side,
                pred_iou_thresh=pred_iou_thresh,
                stability_score_thresh=stability_score_thresh,
                box_nms_thresh=box_nms_thresh,
                crop_n_layers=crop_n_layers,
            )
            logger.info("Loaded SAM2 AutoMaskGenerator via HF Hub: %s", hf_id)
            return model
        except Exception as exc:
            logger.debug(
                "SAM2AutomaticMaskGenerator.from_pretrained failed (%s), trying local build.", exc
            )

    # --- Local build ---
    model = _build_sam2_model(model_type, checkpoint, dev)
    return SAM2AutomaticMaskGenerator(
        model=model,
        points_per_side=points_per_side,
        pred_iou_thresh=pred_iou_thresh,
        stability_score_thresh=stability_score_thresh,
        box_nms_thresh=box_nms_thresh,
        crop_n_layers=crop_n_layers,
    )


def _build_sam2_model(model_type: str, checkpoint: str, device):
    """Build a raw SAM2 model object from a local checkpoint."""
    from sam2.build_sam import build_sam2

    cfg_candidates = {
        "hiera_t": ["configs/sam2.1/sam2.1_hiera_t.yaml", "configs/sam2/sam2_hiera_t.yaml"],
        "hiera_s": ["configs/sam2.1/sam2.1_hiera_s.yaml", "configs/sam2/sam2_hiera_s.yaml"],
        "hiera_b+": ["configs/sam2.1/sam2.1_hiera_b+.yaml", "configs/sam2/sam2_hiera_b+.yaml"],
        "hiera_l": ["configs/sam2.1/sam2.1_hiera_l.yaml", "configs/sam2/sam2_hiera_l.yaml"],
    }
    candidates = cfg_candidates.get(model_type, cfg_candidates["hiera_b+"])

    last_exc: Optional[Exception] = None
    for cfg in candidates:
        try:
            m = build_sam2(cfg, checkpoint, device=device)
            logger.info("Built SAM2 model: %s / %s", cfg, checkpoint)
            return m
        except Exception as exc:
            last_exc = exc
            logger.debug("build_sam2(%s) failed: %s", cfg, exc)

    raise RuntimeError(f"Cannot build SAM2 model '{model_type}': {last_exc}")


def _build_sam1_generator(
    model_type,
    checkpoint,
    device,
    points_per_side,
    pred_iou_thresh,
    stability_score_thresh,
    box_nms_thresh,
    crop_n_layers,
):
    try:
        from segment_anything import SamAutomaticMaskGenerator, sam_model_registry
    except ImportError:
        raise ImportError(
            "The 'segment_anything' package is required for SAM1 models.\n"
            "Install with:\n"
            "  pip install git+https://github.com/facebookresearch/segment-anything.git"
        )
    import torch

    sam = sam_model_registry[model_type](checkpoint=checkpoint)
    sam.to(device=torch.device(device))
    return SamAutomaticMaskGenerator(
        model=sam,
        points_per_side=points_per_side,
        pred_iou_thresh=pred_iou_thresh,
        stability_score_thresh=stability_score_thresh,
        box_nms_thresh=box_nms_thresh,
        crop_n_layers=crop_n_layers,
    )


def _build_hq_generator(
    model_type,
    checkpoint,
    device,
    points_per_side,
    pred_iou_thresh,
    stability_score_thresh,
    box_nms_thresh,
    crop_n_layers,
):
    try:
        from segment_anything_hq import SamAutomaticMaskGenerator
    except ImportError:
        raise ImportError(
            "The 'segment-anything-hq' package is required for HQ-SAM models.\n"
            "Install with:\n"
            "  pip install segment-anything-hq"
        )
    from libs.sam2_predictor import build_sam_hq_model
    from libs.weight_downloader import ensure_weight

    ckpt = checkpoint if (checkpoint and os.path.isfile(checkpoint)) else ensure_weight(model_type)
    registry_key = model_type[:-3]  # "vit_b_hq" → "vit_b"
    sam = build_sam_hq_model(registry_key, ckpt, device)
    return SamAutomaticMaskGenerator(
        model=sam,
        points_per_side=points_per_side,
        pred_iou_thresh=pred_iou_thresh,
        stability_score_thresh=stability_score_thresh,
        box_nms_thresh=box_nms_thresh,
        crop_n_layers=crop_n_layers,
    )


def _generate_masks_for_item(
    img_np: np.ndarray,
    img_w: int,
    img_h: int,
    generator,
    class_id: int,
    min_mask_area_pct: float,
    max_mask_area_pct: float,
    simplification: float,
    max_masks_per_image: int,
) -> Tuple[List[str], Optional[str]]:
    """Run one generator pass on a pre-loaded image.

    Returns (seg_lines, error_string_or_None).
    """
    total_pixels = img_w * img_h
    min_area_px = int(total_pixels * min_mask_area_pct / 100.0)
    max_area_px = int(total_pixels * max_mask_area_pct / 100.0)

    try:
        masks = generator.generate(img_np)
    except Exception as exc:
        return [], f"SAM generation failed: {exc}"

    masks = sorted(masks, key=lambda m: int(m.get("area", 0)), reverse=True)
    if max_masks_per_image and len(masks) > max_masks_per_image:
        masks = masks[:max_masks_per_image]

    from libs.sam2_predictor import mask_to_polygon
    from libs.yolo_coords import pixel_to_norm

    seg_lines: List[str] = []
    for m in masks:
        area = int(m.get("area", 0))
        if area < min_area_px:
            continue
        if max_area_px and area > max_area_px:
            continue

        pts = mask_to_polygon(m["segmentation"], epsilon_fraction=simplification)
        if pts is None or len(pts) < 3:
            continue

        coords = []
        for pt in pts:
            nx = pixel_to_norm(pt[0], img_w)
            ny = pixel_to_norm(pt[1], img_h)
            coords.append(f"{nx:.6f} {ny:.6f}")

        seg_lines.append(f"{class_id} " + " ".join(coords))

    return seg_lines, None


