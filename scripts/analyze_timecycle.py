#!/usr/bin/env python3
"""Cek struktur timecycle vanilla + petakan indeks sampel ke jam dari time.xml."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
VANILLA = REPO / "vanilla"


def parse_samples():
    p = VANILLA / "common.rpf/data/levels/gta5/time.xml"
    root = ET.parse(p).getroot()
    return [
        (s.get("name"), float(s.get("hour")), float(s.get("duration")))
        for s in root.findall("sample")
    ]


def parse_cycle(path: Path):
    root = ET.parse(path).getroot()
    out = []
    for cycle in root.findall("cycle"):
        for region in cycle.findall("region"):
            params = region.findall("./*")
            lengths = sorted({len(el.text.split()) for el in params})
            differing = [
                (el.tag, el.text.split()[0], el.text.split()[-1])
                for el in params
                if el.text.split()[0] != el.text.split()[-1]
            ]
            out.append((cycle.get("name"), region.get("name"), len(params), lengths, differing))
    return out


def main() -> int:
    samples = parse_samples()
    print(f"time.xml: {len(samples)} sampel")
    print("index | name  | hour | duration")
    for i, (name, hour, duration) in enumerate(samples):
        print(f"{i:5} | {name:5} | {hour:4g} | {duration:g}")

    print("\nw_extrasunny.xml:")
    for src in [
        VANILLA / "update.rpf/common/data/timecycle/w_extrasunny.xml",
        VANILLA / "common.rpf/data/timecycle/w_extrasunny.xml",
    ]:
        for cycle, region, count, lengths, differing in parse_cycle(src):
            print(f"- {src.relative_to(REPO)} [{cycle}/{region}]: {count} parameter, panjang nilai={lengths}")
            print(f"  nilai ke-13 == ke-1: {count - len(differing)}; berbeda: {len(differing)}")
            for tag, first, last in differing[:10]:
                print(f"    {tag}: first={first} last={last}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
