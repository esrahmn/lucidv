#!/usr/bin/env python3
"""Quick rollback: restore all targets (or --only) to baseline (vanilla or overlay snapshot) in mods/.

To compare iterations without rolling back to baseline:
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        action="append",
        metavar="TARGET",
        help="Only roll back this target (archive/path or unique internal path; repeatable)",
    )
    parser.add_argument("--no-checkpoint", action="store_true", help="Skip the automatic checkpoint")
    args = parser.parse_args(argv)

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
        if not args.no_checkpoint:
            dest = lib.create_checkpoint("rollback")
            print(f"Checkpoint: {dest}")
        print("== Roll back to baseline ==")
        for target in targets:
            source = lib.base_path(target)
            if not source.exists():
                raise lib.LucidVError(f"Baseline file not found: {source}")
            print(f"- {lib.virtual_path(target)}")
            out = lib.put_file(source, target)
            if out:
                print(f"  {out}")
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("== Verification ==")
    cmd = [sys.executable, str(lib.SCRIPTS / "verify.py"), "--expect", "baseline"]
    for rel in args.only or []:
        cmd += ["--only", rel]
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    raise SystemExit(main())
