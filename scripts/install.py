#!/usr/bin/env python3
"""Pasang file `src/` ke `mods/update/update.rpf` lewat openrage-cli put.

- Build ulang `src/` dulu (kecuali --skip-build).
- Checkpoint otomatis `~/gtav-checkpoints/pre-lucidv-install-<waktu>` sebelum menulis.
- Hanya menyentuh target di `scripts/targets.json`; archive tidak ditimpa utuh.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", metavar="ITER", help="Build & pasang state sampai iterasi ini")
    parser.add_argument("--only", action="append", metavar="REL", help="Hanya target rel tertentu (bisa berulang)")
    parser.add_argument("--skip-build", action="store_true", help="Jangan build ulang src sebelum pasang")
    parser.add_argument("--no-checkpoint", action="store_true", help="Lewati checkpoint otomatis")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
        if not args.skip_build:
            print("== Build src ==")
            lib.build_all(args.through)

        if not args.no_checkpoint:
            dest = lib.create_checkpoint("install")
            print(f"Checkpoint: {dest}")

        print("== Pasang ke mods ==")
        for target in targets:
            src = lib.src_path(target)
            if not src.exists():
                raise lib.LucidVError(f"File src belum ada: {src} (jalankan build_src.py)")
            src_hash = lib.sha256_file(src)
            src_is_vanilla = src_hash == lib.sha256_file(lib.vanilla_path(target))
            if src_is_vanilla:
                data, _label, _msg = lib.extract_effective(target)
                if data is not None and lib.sha256_bytes(data) == src_hash:
                    print(f"- skip (sudah vanilla): {lib.virtual_path(target)}")
                    continue
            print(f"- {lib.virtual_path(target)}")
            out = lib.put_file(src, target)
            if out:
                print(f"  {out}")
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("== Verifikasi ==")
    cmd = [sys.executable, str(lib.SCRIPTS / "verify.py")]
    for rel in args.only or []:
        cmd += ["--only", rel]
    import subprocess

    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
