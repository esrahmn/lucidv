"""Patcher for GTA V visualsettings.dat key-value files."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending, value_to_str


def apply_visualsettings_edit(lines: list[str], edit: dict[str, Any]) -> None:
    key = edit.get("key")
    if not key:
        raise LucidVError(f"visualsettings edit is missing 'key': {edit}")
    if "value" not in edit:
        raise LucidVError(f"visualsettings edit is missing 'value': {edit}")
    new_value = value_to_str(edit["value"], timecycle=False)
    occurrence = edit.get("occurrence")

    matches: list[tuple[int, str, str]] = []
    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        stripped = body.lstrip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        parts = body.split(None, 2)
        if parts and parts[0] == key:
            matches.append((i, body, ending))

    if not matches:
        raise LucidVError(f"visualsettings key not found: {key}")
    if occurrence is None:
        if len(matches) > 1:
            raise LucidVError(
                f"Key {key} appears {len(matches)} times; add 'occurrence' (1..{len(matches)})"
            )
        chosen = matches
    else:
        if not isinstance(occurrence, int) or not 1 <= occurrence <= len(matches):
            raise LucidVError(
                f"Key {key}: occurrence={occurrence!r} is invalid ({len(matches)} occurrences)"
            )
        chosen = [matches[occurrence - 1]]

    for i, body, ending in chosen:
        m = re.match(r"^(\s*\S+\s+)(.*?)(\s*)$", body)
        if not m:
            raise LucidVError(f"Unrecognized line format for key {key}: {body!r}")
        lines[i] = f"{m.group(1)}{new_value}{m.group(3)}{ending}"
