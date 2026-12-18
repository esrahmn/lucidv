#!/usr/bin/env python3
"""Objective screenshot analysis for LucidV (issue indicators, not taste).

Metrics:
- Rec.709 luminance on 8-bit values (0-255)
- percentage of near-white pixels (whiteout indicator) and clipped channels
- percentage of near-black pixels (crushed shadows)
- mean RGB and HSV saturation
- mean luminance of the top third (sky) vs the bottom two thirds
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parent.parent


def analyze(path: Path) -> dict[str, float | int | str]:
    im = Image.open(path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32)
    h, w, _ = arr.shape
    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    sat = np.zeros_like(mx)
    np.divide(mx - mn, mx, out=sat, where=mx > 0)
    top = luma[: max(1, h // 3)]
    bottom = luma[max(1, h // 3) :]
    return {
        "file": str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path),
        "size": f"{w}x{h}",
        "mean_luma": float(luma.mean()),
        "std_luma": float(luma.std()),
        "p1": float(np.percentile(luma, 1)),
        "p5": float(np.percentile(luma, 5)),
        "p95": float(np.percentile(luma, 95)),
        "p99": float(np.percentile(luma, 99)),
        "whiteout_250": float((luma >= 250).mean() * 100),
        "whiteout_240": float((luma >= 240).mean() * 100),
        "all_white_250": float(((mn >= 250)).mean() * 100),
        "clip_any": float((mx >= 254).mean() * 100),
        "crushed_5": float((luma <= 5).mean() * 100),
        "mean_r": float(r.mean()),
        "mean_g": float(g.mean()),
        "mean_b": float(b.mean()),
        "warm_rb": float(r.mean() / b.mean()) if b.mean() > 0 else 0.0,
        "mean_sat": float(sat.mean() * 100),
        "p95_sat": float(np.percentile(sat, 95) * 100),
        "luma_top": float(top.mean()),
        "luma_bottom": float(bottom.mean()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="PNG files; default: all PNG files under screenshots/")
    args = parser.parse_args()
    if args.files:
        paths = [Path(f).resolve() for f in args.files]
    else:
        paths = sorted((REPO / "screenshots").rglob("*.png"))
    if not paths:
        print("No screenshots found.")
        return 1

    rows = []
    for path in paths:
        try:
            rows.append(analyze(path))
        except Exception as exc:  # noqa: BLE001
            print(f"Failed to read {path}: {exc}", file=sys.stderr)

    print("== Luminance and highlights (8-bit values 0-255) ==")
    print(
        f"{'file':58} {'mean':>6} {'std':>5} {'p1':>5} {'p5':>5} {'p95':>5} {'p99':>5} "
        f"{'>240%':>6} {'>250%':>6} {'clip%':>6} {'<5%':>5}"
    )
    print("-" * 124)
    for m in rows:
        print(
            f"{m['file']:58} {m['mean_luma']:6.1f} {m['std_luma']:5.1f} {m['p1']:5.1f} "
            f"{m['p5']:5.1f} {m['p95']:5.1f} {m['p99']:5.1f} {m['whiteout_240']:6.2f} "
            f"{m['whiteout_250']:6.2f} {m['clip_any']:6.2f} {m['crushed_5']:5.2f}"
        )

    print("\n== Color and lighting ==")
    print(
        f"{'file':58} {'R':>6} {'G':>6} {'B':>6} {'R/B':>5} {'sat%':>5} "
        f"{'sat95':>5} {'sky':>6} {'ground':>6}"
    )
    print("-" * 110)
    for m in rows:
        print(
            f"{m['file']:58} {m['mean_r']:6.1f} {m['mean_g']:6.1f} {m['mean_b']:6.1f} "
            f"{m['warm_rb']:5.2f} {m['mean_sat']:5.1f} {m['p95_sat']:5.1f} "
            f"{m['luma_top']:6.1f} {m['luma_bottom']:6.1f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
