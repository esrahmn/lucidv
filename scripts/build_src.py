#!/usr/bin/env python3
"""Rebuild `src/` from each target's declared base plus active patches.

Targets normally use root-archive vanilla files. Targets marked
``base: "overlay"`` use a saved local overlay baseline instead. Output is
deterministic and idempotent.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--through",
        metavar="ITER",
        help="Apply patches only through this iteration (for example iter-001)",
    )
    args = parser.parse_args()
    try:
        patches = lib.load_patches(args.through)
        if patches:
            print("Active patches: " + ", ".join(data["id"] for _, data in patches))
        else:
            print("Active patches: (none) — src will contain copies of each target's declared base.")
        lib.build_all(args.through)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
