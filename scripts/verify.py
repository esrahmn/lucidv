#!/usr/bin/env python3
"""Verify effective file hashes in mods/root against `src/`, baseline, or vanilla."""

from __future__ import annotations

import argparse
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
        help="Only verify this target (archive/path, e.g. common.rpf/data/..., or unique internal path; repeatable)",
    )
    parser.add_argument(
        "--expect",
        choices=("src", "baseline", "vanilla"),
        default="src",
        help="Expected installed content: 'src' (default), 'baseline' (after rollback), or 'vanilla'",
    )
    parser.add_argument("--skip-archive-verify", action="store_true", help="Skip openrage-cli archive verification")
    parser.add_argument(
        "--changes",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Show target and visual changes from mods --changes --deep (use --no-changes to skip)",
    )
    args = parser.parse_args(argv)

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    failures = 0
    print(f"{'target':64} {'expected':14} {'installed':14} {'status'}")
    print("-" * 116)
    for target in targets:
        display = lib.src_rel_path(target)
        src = lib.src_path(target)
        base = lib.base_path(target)
        vanilla = lib.vanilla_path(target)
        is_overlay = target.get("base") == "overlay"

        if args.expect == "src":
            if not src.exists():
                print(f"{display:64} {'(missing)':14} {'-':14} ERROR src not built")
                failures += 1
                continue
            expected_hash = lib.sha256_file(src)
            vanilla_hash = lib.sha256_file(vanilla) if vanilla.exists() else None
            base_hash = lib.sha256_file(base) if base.exists() else None
            if expected_hash == vanilla_hash:
                expected_tag = "src=vanilla"
            elif is_overlay and expected_hash == base_hash:
                expected_tag = "src=baseline"
            else:
                expected_tag = "src"
        elif args.expect == "baseline":
            if not base.exists():
                print(f"{display:64} {'(missing)':14} {'-':14} ERROR baseline missing")
                failures += 1
                continue
            expected_hash = lib.sha256_file(base)
            vanilla_hash = lib.sha256_file(vanilla) if vanilla.exists() else None
            base_hash = expected_hash
            expected_tag = "baseline" if is_overlay else "vanilla"
        else:
            if not vanilla.exists():
                print(f"{display:64} {'(missing)':14} {'-':14} ERROR vanilla missing")
                failures += 1
                continue
            expected_hash = lib.sha256_file(vanilla)
            vanilla_hash = expected_hash
            base_hash = lib.sha256_file(base) if base.exists() else None
            expected_tag = "vanilla"

        src_hash = lib.sha256_file(src) if src.exists() else None
        data, source_label, _msg = lib.extract_effective(target)
        if data is None:
            print(f"{display:64} {expected_tag:14} {'-':14} MISSING ({source_label})")
            failures += 1
            continue

        installed_hash = lib.sha256_bytes(data)
        if installed_hash == expected_hash:
            status = f"OK (matches {args.expect})"
        elif args.expect == "src" and is_overlay and installed_hash == base_hash:
            status = "BASELINE (src not installed)"
            failures += 1
        elif args.expect == "src" and installed_hash == vanilla_hash:
            status = "VANILLA (src not installed)"
            failures += 1
        elif args.expect in ("baseline", "vanilla") and installed_hash == src_hash:
            status = f"STILL SRC (not {args.expect})"
            failures += 1
        else:
            status = "MISMATCH"
            failures += 1
        print(
            f"{display:64} {expected_tag:14} {installed_hash[:12] + '…':14} "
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

    if args.changes:
        changes = lib.list_deep_changes(targets)
        print("Target & visual content changes in mods (--changes --deep):")
        if changes:
            for line in changes:
                print("  " + line)
        else:
            print("  (no lines matched the target/visual filter)")

    if failures:
        print(f"RESULT: {failures} issue(s) found")
        return 1
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
