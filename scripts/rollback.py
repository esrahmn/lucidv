#!/usr/bin/env python3
"""Balik cepat: kembalikan semua target (atau --only) ke file vanilla di mods/.

Untuk membandingkan antar iterasi tanpa balik ke vanilla:
- pasang state iterasi lama: python3 scripts/install.py --through iter-001
- kembali ke state terbaru:  python3 scripts/install.py
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", metavar="REL", help="Hanya target rel tertentu (bisa berulang)")
    parser.add_argument("--no-checkpoint", action="store_true", help="Lewati checkpoint otomatis")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
        if not args.no_checkpoint:
            dest = lib.create_checkpoint("rollback")
            print(f"Checkpoint: {dest}")
        print("== Rollback ke vanilla ==")
        for target in targets:
            vanilla = lib.vanilla_path(target)
            if not vanilla.exists():
                raise lib.LucidVError(f"File vanilla tidak ada: {vanilla}")
            print(f"- {lib.virtual_path(target)}")
            out = lib.put_file(vanilla, target)
            if out:
                print(f"  {out}")
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("== Verifikasi ==")
    cmd = [sys.executable, str(lib.SCRIPTS / "verify.py")]
    for rel in args.only or []:
        cmd += ["--only", rel]
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
