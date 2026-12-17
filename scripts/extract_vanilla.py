#!/usr/bin/env python3
"""Ekstrak file vanilla target LucidV dari archive ROOT (bukan dari mods/).

Idempotent: menjalankan ulang akan menimpa hasil ekstraksi di vanilla/ dengan
salinan asli dari archive root game.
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
]

COMMON_PATTERNS = [
    "data/visualsettings.dat",
    "data/clouds.xml",
    "data/levels/gta5/weather.xml",
    "data/levels/gta5/time.xml",
    "data/timecycle/w_*.xml",
    "data/timecycle/timecycle_mods_*.xml",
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
    for p in (update_rpf, common_rpf):
        if not p.is_file():
            print(f"ERROR: archive tidak ditemukan: {p}", file=sys.stderr)
            return 1

    extract(update_rpf, UPDATE_PATTERNS, REPO / "vanilla/update.rpf")
    extract(common_rpf, COMMON_PATTERNS, REPO / "vanilla/common.rpf")
    print("Selesai. Sumber: archive ROOT game, bukan mods/.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
