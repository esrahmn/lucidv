#!/usr/bin/env python3
"""Verify effective file hashes in mods/root against `src/` and vanilla."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", metavar="REL", help="Only verify this relative target (repeatable)")
    parser.add_argument("--skip-archive-verify", action="store_true", help="Skip openrage-cli archive verification")
    parser.add_argument("--changes", action="store_true", default=True, help="Show visual changes from mods --changes --deep")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    failures = 0
    print(f"{'target':58} {'src':14} {'installed':14} {'status'}")
    print("-" * 110)
    for target in targets:
        src = lib.src_path(target)
        vanilla = lib.vanilla_path(target)
        if not src.exists():
            print(f"{target['path']:58} {'(missing)':14} {'-':14} ERROR src not built")
            failures += 1
            continue
        src_hash = lib.sha256_file(src)
        vanilla_hash = lib.sha256_file(vanilla)
        data, source_label, _msg = lib.extract_effective(target)
        src_tag = "src" if src_hash != vanilla_hash else "src=vanilla"
        if data is None:
            print(f"{target['path']:58} {src_tag:14} {'-':14} MISSING ({source_label})")
            failures += 1
            continue
        installed_hash = lib.sha256_bytes(data)
        if installed_hash == src_hash:
            status = "OK (matches src)"
        elif installed_hash == vanilla_hash:
            status = "VANILLA (src not installed)"
        else:
            status = "MISMATCH"
            failures += 1
        print(
            f"{target['path']:58} {src_tag:14} {installed_hash[:12] + '…':14} "
            f"{status} [{source_label}]"
        )

    if not args.skip_archive_verify:
        archives: list[str] = []
        for target in targets:
            if target["archive"] not in archives:
                archives.append(target["archive"])
        checked = 0
        for archive in archives:
            rpf = lib.game_dir() / "mods" / archive
            if not rpf.exists():
                print(f"Archive verification skipped: {rpf} not found")
                continue
            checked += 1
            proc = lib.run(
                ["openrage-cli", "verify", str(rpf)],
                check=False,
                timeout=180,
            )
            tail = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
            if proc.returncode != 0:
                failures += 1
                print(f"Archive verification FAILED ({archive}):")
                print("\n".join(tail[-5:]))
                print((proc.stderr or "").strip())
            else:
                print(f"Archive verification ({archive}): " + (tail[-1] if tail else "OK"))
        if not checked:
            print("Archive verification skipped: no target archives found under mods/")

    changes = lib.list_deep_changes()
    print("Visual content changes in mods (--changes --deep):")
    if changes:
        for line in changes:
            print("  " + line)
    else:
        print("  (no lines matched the visual filter)")

    if failures:
        print(f"RESULT: {failures} issue(s) found")
        return 1
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
