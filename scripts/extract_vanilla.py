#!/usr/bin/env python3
"""Extract LucidV vanilla target files from the ROOT game archives (not mods/).

Idempotent: running it again refreshes `vanilla/` with the original files from
the game's root archives.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_GTAV = Path.home() / ".local/share/Steam/steamapps/common/Grand Theft Auto V"

UPDATE_PATTERNS = [
    "common/data/visualsettings.dat",
    "common/data/timecycle/w_*.xml",
    "common/data/timecycle/timecycle_mods_*.xml",
    "common/data/levels/gta5/weather.xml",
    "x64/textures/graphics.ytd",
    "x64/data/metadata/cameras.ymt",
    "x64/data/metadata/pedpersonality.ymt",
    "common/data/ai/combatbehaviour.meta",
    "common/data/ai/loadouts.meta",
    "common/data/ai/weapons.meta",
    "common/data/action/results.meta",
    "common/data/action/definitions.meta",
    "common/data/levels/gta5/popcycle.dat",
]

X64A_PATTERNS = [
    "levels/gta5/scenario/davis.ymt",
]

COMMON_PATTERNS = [
    "data/visualsettings.dat",
    "data/clouds.xml",
    "data/levels/gta5/weather.xml",
    "data/levels/gta5/time.xml",
    "data/timecycle/w_*.xml",
    "data/timecycle/timecycle_mods_*.xml",
    "data/pedperception.meta",
    "data/pedhealth.meta",
    "data/materials/materials.dat",
    "data/naturalmotion/behaviours.xml",
    "data/naturalmotion/taskmessages.xml",
    "data/naturalmotion/fred.xml",
    "data/naturalmotion/fred_large.xml",
    "data/naturalmotion/wilma.xml",
    "data/naturalmotion/wilma_large.xml",
]


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def extract(archive: Path, patterns: list[str], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    run(["rage", "extract", str(archive), *patterns, "-o", str(out_dir)])


def main() -> int:
    gtav = Path(os.environ.get("GTAV_PATH", DEFAULT_GTAV))
    update_rpf = gtav / "update/update.rpf"
    common_rpf = gtav / "common.rpf"
    x64a_rpf = gtav / "x64a.rpf"
    for p in (update_rpf, common_rpf, x64a_rpf):
        if not p.is_file():
            print(f"ERROR: archive not found: {p}", file=sys.stderr)
            return 1

    extract(update_rpf, UPDATE_PATTERNS, REPO / "vanilla/update.rpf")
    extract(common_rpf, COMMON_PATTERNS, REPO / "vanilla/common.rpf")
    extract(x64a_rpf, X64A_PATTERNS, REPO / "vanilla/x64a.rpf")

    # Decode binary PSO physicstasks.ymt from root update.rpf to XML so patches are deterministic text edits.
    pt_dir = REPO / "vanilla/update.rpf/x64/data/tune"
    pt_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["openrage-cli", "extract", "--as", "xml", "-o", str(pt_dir), "update/update.rpf/x64/data/tune/physicstasks.ymt"],
        cwd=str(gtav),
        check=True,
    )
    decoded_xml = pt_dir / "physicstasks.ymt.xml"
    if decoded_xml.exists():
        decoded_xml.replace(pt_dir / "physicstasks.ymt")

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import lucidv_lib as lib

    for target in lib.load_targets():
        if target.get("base") != "overlay":
            continue
        dest = lib.base_path(target)
        if dest.exists():
            print(f"Baseline snapshot exists: {dest} (kept)")
            continue
        data, source_label, msg = lib.extract_effective(target)
        if data is None:
            print(f"ERROR: cannot snapshot baseline for {target['path']}: {msg}", file=sys.stderr)
            return 1
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        print(f"Baseline snapshot ({source_label}): {dest}")

    print("Done. Source: game root archives, not mods/ (baseline snapshots from overlay).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
