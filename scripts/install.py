#!/usr/bin/env python3
"""Install files from `src/` into `mods/update/update.rpf` via openrage-cli put.

- Rebuilds `src/` first (unless --skip-build).
- Automatically creates a checkpoint at `~/gtav-checkpoints/pre-lucidv-install-<time>` before writing.
- Touches only targets in `scripts/targets.json`; never replaces the archive wholesale.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", metavar="ITER", help="Build and install the state through this iteration")
    parser.add_argument("--only", action="append", metavar="REL", help="Only install this relative target (repeatable)")
    parser.add_argument("--skip-build", action="store_true", help="Do not rebuild src before installing")
    parser.add_argument("--no-checkpoint", action="store_true", help="Skip the automatic checkpoint")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
        if not args.skip_build:
            print("== Build src ==")
            lib.build_all(args.through)

        if not args.no_checkpoint:
            dest = lib.create_checkpoint("install")
            print(f"Checkpoint: {dest}")

        print("== Install into mods ==")
        for target in targets:
            src = lib.src_path(target)
            if not src.exists():
                raise lib.LucidVError(f"Source file not built yet: {src} (run build_src.py)")
            src_hash = lib.sha256_file(src)
            is_new = target.get("new_file", False)
            if is_new:
                # New file - no vanilla to compare with, always install
                src_is_vanilla = False
            else:
                src_is_vanilla = src_hash == lib.sha256_file(lib.vanilla_path(target))
            if src_is_vanilla:
                data, _label, _msg = lib.extract_effective(target)
                if data is not None and lib.sha256_bytes(data) == src_hash:
                    print(f"- skip (already vanilla): {lib.virtual_path(target)}")
                    continue
            print(f"- {lib.virtual_path(target)}")
            out = lib.put_file(src, target)
            if out:
                print(f"  {out}")
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("== Verification ==")
    cmd = [sys.executable, str(lib.SCRIPTS / "verify.py")]
    for rel in args.only or []:
        cmd += ["--only", rel]
    import subprocess

    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
