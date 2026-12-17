#!/usr/bin/env python3
"""Bangun ulang `src/` dari vanilla + patch di `scripts/patches/`.

Tanpa patch, `src/` berisi salinan identik file vanilla untuk target di
`scripts/targets.json`. Hasil selalu deterministik/idempotent.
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
        help="Terapkan patch sampai iterasi ini saja (mis. iter-001)",
    )
    args = parser.parse_args()
    try:
        patches = lib.load_patches(args.through)
        if patches:
            print("Patch aktif: " + ", ".join(data["id"] for _, data in patches))
        else:
            print("Patch aktif: (belum ada) — src akan berisi salinan vanilla.")
        lib.build_all(args.through)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
