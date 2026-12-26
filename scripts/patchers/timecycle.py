"""Patchers for GTA V weather timecycle (w_*.xml) and timecycle_mods_*.xml files."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending, value_to_str


def apply_timecycle_edit(lines: list[str], edit: dict[str, Any]) -> None:
    tag = edit.get("tag")
    if not tag:
        raise LucidVError(f"Timecycle edit is missing 'tag': {edit}")
    region = edit.get("region", "BOTH")
    if region == "BOTH":
        region_names = ["GLOBAL", "URBAN"]
    elif region in ("GLOBAL", "URBAN"):
        region_names = [region]
    else:
        raise LucidVError(f"Unknown region: {region!r} (use GLOBAL/URBAN/BOTH)")

    sample_map = edit.get("samples")
    if not isinstance(sample_map, dict) or not sample_map:
        raise LucidVError(f"Timecycle edit requires 'samples' with indices 0-12 or 'all': {edit}")
    for key in sample_map:
        if key == "all":
            continue
        try:
            idx = int(key)
        except ValueError as exc:
            raise LucidVError(f"Sample index is not a number: {key!r}") from exc
        if not 0 <= idx < 13:
            raise LucidVError(f"Sample index outside 0-12: {idx}")

    op = edit.get("op", "set")
    if op not in ("set", "scale"):
        raise LucidVError(f"Unknown timecycle operation: {op!r} (use 'set' or 'scale')")
    clamp_min = edit.get("min")
    clamp_max = edit.get("max")

    def finalize(number: float) -> str:
        if clamp_min is not None:
            number = max(float(clamp_min), number)
        if clamp_max is not None:
            number = min(float(clamp_max), number)
        return f"{number:.4f}"

    tag_re = re.compile(rf"^(\s*<{re.escape(tag)}>)(\s*)(.*?)(</{re.escape(tag)}>\s*)$")
    region_re = re.compile(r'<region\s+name="([^"]+)"')
    counts = {name: 0 for name in region_names}
    current_region: str | None = None

    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        rm = region_re.search(body)
        if rm:
            current_region = rm.group(1)
            continue
        if current_region not in region_names:
            continue
        m = tag_re.match(body)
        if not m:
            continue
        vals = m.group(3).split()
        if len(vals) != 13:
            raise LucidVError(
                f"Tag {tag} in region {current_region} has {len(vals)} values, expected 13"
            )
        if op == "scale":
            factors = [1.0] * 13
            if "all" in sample_map:
                try:
                    factors = [float(sample_map["all"])] * 13
                except (TypeError, ValueError) as exc:
                    raise LucidVError(f"Invalid scale factor: {sample_map['all']!r}") from exc
            for key, factor in sample_map.items():
                if key == "all":
                    continue
                try:
                    factors[int(key)] = float(factor)
                except (TypeError, ValueError) as exc:
                    raise LucidVError(f"Invalid scale factor: {factor!r}") from exc
            vals = [finalize(float(old) * factor) for old, factor in zip(vals, factors)]
        else:
            if "all" in sample_map:
                vals = [value_to_str(sample_map["all"], timecycle=True)] * 13
            for key, value in sample_map.items():
                if key == "all":
                    continue
                vals[int(key)] = value_to_str(value, timecycle=True)
        lines[i] = f"{m.group(1)}{m.group(2)}{' '.join(vals)}{m.group(4)}{ending}"
        counts[current_region] += 1

    for name in region_names:
        if counts[name] != 1:
            raise LucidVError(
                f"Tag {tag} in region {name}: found {counts[name]} lines, expected 1"
            )


def apply_tcmods_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Change one tag line inside <modifier name="..."> in timecycle_mods_*.xml.

    Each line has the form `<tag>value weight</tag>`; only the first value is
    replaced, while the second weight is preserved as-is.
    """
    modifier = edit.get("modifier")
    tag = edit.get("tag")
    if not modifier or not tag:
        raise LucidVError(f"timecycle_mods edit requires 'modifier' and 'tag': {edit}")
    if "value" not in edit:
        raise LucidVError(f"timecycle_mods edit is missing 'value': {edit}")

    start_tag = f'<modifier name="{modifier}"'
    start_re = re.compile(r"^(\s*)" + re.escape(start_tag) + r"(?=[\s>])")
    end_re = re.compile(r"^\s*</modifier>\s*$")
    self_close_re = re.compile(r"^\s*<modifier\b[^>]*/>\s*$")
    tag_re = re.compile(
        r"^(\s*<" + re.escape(tag) + r">)(\s*)(\S+)(\s+)(\S+)(</" + re.escape(tag) + r">\s*)$"
    )

    in_mod = False
    found_mod = False
    matches: list[tuple[int, re.Match[str]]] = []
    for i, line in enumerate(lines):
        body, _ending = split_ending(line)
        if not in_mod:
            if start_re.match(body):
                if found_mod:
                    raise LucidVError(
                        f"Modifier {modifier} appears more than once in this file"
                    )
                found_mod = True
                if not self_close_re.match(body):
                    in_mod = True
            continue
        if end_re.match(body):
            in_mod = False
            continue
        m = tag_re.match(body)
        if m:
            matches.append((i, m))

    if not found_mod:
        raise LucidVError(f"Modifier not found: {modifier}")
    if len(matches) != 1:
        raise LucidVError(
            f"Tag {tag} in modifier {modifier}: found {len(matches)} lines, expected 1"
        )
    i, m = matches[0]
    _body, ending = split_ending(lines[i])
    value = edit["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LucidVError(f"timecycle_mods value must be numeric: {value!r}")
    new_value = f"{float(value):.3f}"
    lines[i] = f"{m.group(1)}{m.group(2)}{new_value}{m.group(4)}{m.group(5)}{m.group(6)}{ending}"
