#!/usr/bin/env python3
"""Create a temporary w_extrasunny.xml test file to verify index-to-hour mapping.

Test: three indices whose hours differ between vanilla time.xml and old VisualV
notes are given extreme colors in postfx_correct_col_* (GLOBAL & URBAN):
  index 4 -> red    (vanilla: 10:00, old notes: 08:00)
  index 5 -> green  (vanilla: 12:00, old notes: 09:00)
  index 6 -> blue   (vanilla: 16:00, old notes: 13:00)
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "vanilla/update.rpf/common/data/timecycle/w_extrasunny.xml"
OUT = REPO / "build/mapping_test/w_extrasunny.xml"

# channel -> {index: value}
EDITS = {
    "postfx_correct_col_r": {4: 1.0, 5: 0.0, 6: 0.0},
    "postfx_correct_col_g": {4: 0.0, 5: 1.0, 6: 0.0},
    "postfx_correct_col_b": {4: 0.0, 5: 0.0, 6: 1.0},
}


def main() -> int:
    with open(SRC, "r", encoding="utf-8", newline="") as f:
        lines = f.readlines()
    counts = {k: 0 for k in EDITS}
    pat = re.compile(r"^(\s*<([A-Za-z0-9_]+)>)(\s*)(.*?)(</\2>\s*)$")

    for i, line in enumerate(lines):
        ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
        body = line[: len(line) - len(ending)]
        m = pat.match(body)
        if not m:
            continue
        tag = m.group(2)
        if tag not in EDITS:
            continue
        vals = m.group(4).split()
        if len(vals) != 13:
            raise SystemExit(f"{tag}: expected 13 values, got {len(vals)}")
        for idx, val in EDITS[tag].items():
            vals[idx] = f"{val:.4f}"
        lines[i] = f"{m.group(1)}{m.group(3)}{' '.join(vals)}{m.group(5)}{ending}"
        counts[tag] += 1

    if any(c != 2 for c in counts.values()):
        raise SystemExit(f"Expected 2 regions per tag, got: {counts}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)
    print(f"Wrote: {OUT}")
    print("Color test: index4=red(10:00), index5=green(12:00), index6=blue(16:00)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
