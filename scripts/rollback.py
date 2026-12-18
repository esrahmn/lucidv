#!/usr/bin/env python3
"""Quick rollback: restore all targets (or --only) to vanilla files in mods/.

To compare iterations without rolling back to vanilla:
- install an earlier iteration state: python3 scripts/install.py --through iter-001
- return to the latest state:       python3 scripts/install.py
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
    parser.add_argument("--only", action="append", metavar="REL", help="Only roll back this relative target (repeatable)")
    parser.add_argument("--no-checkpoint", action="store_true", help="Skip the automatic checkpoint")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
        if not args.no_checkpoint:
            dest = lib.create_checkpoint("rollback")
            print(f"Checkpoint: {dest}")
        print("== Roll back to vanilla ==")
        for target in targets:
            vanilla = lib.vanilla_path(target)
            if not vanilla.exists():
                raise lib.LucidVError(f"Vanilla file not found: {vanilla}")
            print(f"- {lib.virtual_path(target)}")
            out = lib.put_file(vanilla, target)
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
