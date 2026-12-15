#!/usr/bin/env python3
# Author: Witold Maćków, West Pomeranian University of Technology in Szczecin
"""Download the SAM-HQ weights used by labelEarth in advance.

Every checkpoint is also downloaded automatically the first time its model is
used, so running this script is optional (useful before working offline).

Downloads to:
  weights/sam-hq/       — SAM-HQ checkpoints        (lkeab/hq-sam)
      vit_tiny_hq  sam_hq_vit_tiny.pth      43 MB
      vit_b_hq     sam_hq_vit_b.pth        379 MB
      vit_l_hq     sam_hq_vit_l.pth       1255 MB
      vit_h_hq     sam_hq_vit_h.pth       2571 MB

SAM 2.1 originals (hiera_t/s/b+/l) are fetched on first use by
SAM2ImagePredictor.from_pretrained() and cached in ~/.cache/huggingface/.

Usage
-----
    python download_weights.py              # all files above (~4.2 GB), skip present ones
    python download_weights.py --force      # re-download everything
    python download_weights.py --models vit_b_hq vit_tiny_hq  # selected models only
"""

from __future__ import annotations

import argparse
import os
import sys

# Make libs/ importable when run from project root or any working directory
_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _ROOT)

from libs.weight_downloader import (
    ensure_weight,
    HQ_SAM_WEIGHTS,
    _WEIGHTS_DIR,
)


def _fmt_size(path: str) -> str:
    try:
        mb = os.path.getsize(path) / (1024**2)
        return f"{mb:.0f} MB"
    except Exception:
        return "?"


def _download_group(
    group: dict,
    force: bool,
) -> list[str]:
    """Download all weights in *group*.  Returns list of error strings."""
    errors: list[str] = []
    total = len(group)
    for i, (model_type, (subdir, filename, repo_id)) in enumerate(group.items(), 1):
        local = _WEIGHTS_DIR / subdir / filename
        if local.exists() and not force:
            print(f"  [{i}/{total}] {filename}  — already present ({_fmt_size(str(local))})")
            continue
        print(f"  [{i}/{total}] {filename}  ← {repo_id} … ", end="", flush=True)
        try:
            path = ensure_weight(model_type, force=force)
            print(f"OK ({_fmt_size(path)})")
        except Exception as exc:
            print(f"FAILED\n    {exc}")
            errors.append(f"{filename}: {exc}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if files already exist locally.",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        metavar="MODEL",
        choices=list(HQ_SAM_WEIGHTS),
        help="Download only these model types (choices: %(choices)s).",
    )
    args = parser.parse_args()

    # Validate huggingface_hub is available before starting
    try:
        import huggingface_hub  # noqa: F401
    except ImportError:
        print("ERROR: huggingface_hub is not installed.")
        print('Install the SAM extra:  pip install -e ".[sam]"')
        return 1

    hq = HQ_SAM_WEIGHTS
    if args.models:
        hq = {k: v for k, v in hq.items() if k in args.models}

    print(f"\nSAM-HQ weights  ({len(hq)} files):")
    errors = _download_group(hq, args.force)

    print()
    if errors:
        print(f"Completed with {len(errors)} error(s):")
        for e in errors:
            print(f"  {e}")
        return 1
    else:
        print("All weights ready.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
