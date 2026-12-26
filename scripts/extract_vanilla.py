#!/usr/bin/env python3
"""Extract LucidV vanilla target files from ROOT game archives (not mods/).

Driven directly by ``scripts/targets.json`` so adding a target never requires
maintaining separate hardcoded extraction lists. Idempotent: running it again
refreshes ``vanilla/`` from root archives and creates missing ``baseline/``
snapshots for ``"base": "overlay"`` targets without overwriting existing ones.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib

# Non-target reference files read by local analysis scripts (e.g. analyze_timecycle.py).
RESEARCH_FILES: dict[str, list[str]] = {
    "common.rpf": ["data/levels/gta5/time.xml"],
}


def parse_vanilla_source(target: dict[str, Any]) -> tuple[str, str]:
    """Return ``(root_archive_rel, internal_path)`` for a target's vanilla file."""
    vfrom = target.get("vanilla_from")
    if not vfrom:
        return target["archive"], target["path"]

    parts = Path(vfrom).parts
    rpf_idx = next((i for i, part in enumerate(parts) if part.endswith(".rpf")), None)
    if rpf_idx is None or rpf_idx == len(parts) - 1:
        raise lib.LucidVError(f"Invalid vanilla_from path (expected <archive>.rpf/<path>): {vfrom!r}")
    archive_part = Path(*parts[: rpf_idx + 1]).as_posix()
    internal_path = Path(*parts[rpf_idx + 1 :]).as_posix()
    if archive_part == "update.rpf":
        archive_part = "update/update.rpf"
    return archive_part, internal_path


def vanilla_extraction_plan(
    targets: list[dict[str, Any]], *, include_research: bool = True
) -> dict[str, list[str]]:
    """Build an ordered map of ``archive_rel -> sorted unique internal paths``."""
    plan: dict[str, set[str]] = {}
    for target in targets:
        archive, internal = parse_vanilla_source(target)
        plan.setdefault(archive, set()).add(internal)
    if include_research:
        for archive, paths in RESEARCH_FILES.items():
            plan.setdefault(archive, set()).update(paths)
    return {archive: sorted(paths) for archive, paths in plan.items()}


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def extract(archive: Path, patterns: list[str], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    run(["rage", "extract", str(archive), *patterns, "-o", str(out_dir)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--targets-only",
        action="store_true",
        help="Extract only files listed in scripts/targets.json (skip research files such as time.xml)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the manifest-driven extraction plan without writing any files",
    )
    args = parser.parse_args(argv)

    try:
        targets = lib.load_targets()
        plan = vanilla_extraction_plan(targets, include_research=not args.targets_only)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    gtav = Path(os.environ.get("GTAV_PATH", lib.DEFAULT_GAME)).expanduser()
    if args.dry_run:
        for archive_rel, patterns in plan.items():
            out_dir = lib.VANILLA / lib.archive_dir(archive_rel)
            print(f"{gtav / archive_rel} -> {out_dir} ({len(patterns)} file(s))")
            for p in patterns:
                print(f"  - {p}")
        return 0

    for archive_rel in plan:
        archive_path = gtav / archive_rel
        if not archive_path.is_file():
            print(f"ERROR: archive not found: {archive_path}", file=sys.stderr)
            return 1

    for archive_rel, patterns in plan.items():
        out_dir = lib.VANILLA / lib.archive_dir(archive_rel)
        extract(gtav / archive_rel, patterns, out_dir)

    for target in targets:
        if target.get("base") != "overlay":
            continue
        dest = lib.base_path(target)
        if dest.exists():
            print(f"Baseline snapshot exists: {dest} (kept)")
            continue
        data, source_label, msg = lib.extract_effective(target)
        if data is None:
            print(
                f"ERROR: cannot snapshot baseline for {lib.target_id(target)}: {msg}",
                file=sys.stderr,
            )
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"Baseline snapshot ({source_label}): {dest}")

    print("Done. Source: game root archives, not mods/ (baseline snapshots from overlay).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
