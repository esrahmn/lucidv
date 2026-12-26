#!/usr/bin/env python3
"""Install files from `src/` into target archives under `mods/` via openrage-cli put.

- Rebuilds `src/` first (unless --skip-build).
- Automatically creates a checkpoint at `~/gtav-checkpoints/pre-lucidv-install-<time>` before writing.
- Touches only targets in `scripts/targets.json`; never replaces archives wholesale.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--through", metavar="ITER", help="Build and install the state through this iteration")
    parser.add_argument(
        "--only",
        action="append",
        metavar="TARGET",
        help="Only install this target (archive/path or unique internal path; repeatable)",
    )
    parser.add_argument("--skip-build", action="store_true", help="Do not rebuild src before installing")
    parser.add_argument("--no-checkpoint", action="store_true", help="Skip the automatic checkpoint")
    parser.add_argument("--force", action="store_true", help="Always put targets even if installed hash matches src")
    args = parser.parse_args(argv)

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
            if not args.force:
                data, source_label, _msg = lib.extract_effective(target)
                if data is not None and lib.sha256_bytes(data) == src_hash:
                    reason = "already vanilla" if source_label == "root (no overlay)" else "already matches src"
                    print(f"- skip ({reason}): {lib.virtual_path(target)}")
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

    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
