"""Patchers for GTA V text-table data files (popcycle.dat, relationships.dat)."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending


def apply_popcycle_edit(
    lines: list[str], edit: dict[str, Any], base_lines: list[str] | None = None
) -> None:
    """Edit numeric population columns in popcycle.dat schedule rows.

    Supported ops: ``clamp_max`` (cap columns) and ``restore`` (discard earlier
    edits and return to the unmodified base lines).
    """
    op = edit.get("op", "clamp_max")
    if op == "restore":
        if base_lines is None:
            raise LucidVError("popcycle: 'restore' requires base_lines")
        lines[:] = list(base_lines)
        return
    if op != "clamp_max":
        raise LucidVError(f"popcycle: unsupported op {op!r}")
    col_map = {
        "peds": 0,
        "scenario": 1,
        "cars": 2,
        "parked": 3,
        "low_parked": 4,
        "max_scen_peds": 7,
        "max_scen_vehs": 8,
    }
    caps = {col_map[k]: int(v) for k, v in edit.get("caps", {}).items() if k in col_map}
    if not caps:
        raise LucidVError("popcycle: edit requires non-empty 'caps'")
    for idx, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("/"):
            continue
        tokens = list(re.finditer(r"\S+", line))
        if len(tokens) < 10 or not all(tokens[c].group(0).isdigit() for c in range(10)):
            continue
        new_line = line
        changed = False
        # Replace from right to left so character offsets stay valid
        for col in sorted(caps, reverse=True):
            tok = tokens[col]
            val = int(tok.group(0))
            if val > caps[col]:
                rep = str(caps[col]).rjust(len(tok.group(0)))
                new_line = new_line[: tok.start()] + rep + new_line[tok.end() :]
                changed = True
        if changed:
            lines[idx] = new_line


def apply_relationships_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Remove acquaintance targets from one group in relationships.dat.

    The group's relationship block starts after the `#` separator line.
    ``op: remove_acquaintance`` removes the listed ``targets`` from the
    group's ``relation`` lines; a line with no remaining targets is deleted.
    """
    op = edit.get("op", "remove_acquaintance")
    if op != "remove_acquaintance":
        raise LucidVError(f"relationships: unsupported op {op!r}")
    group = edit.get("group")
    relation = edit.get("relation")
    targets = edit.get("targets")
    if not isinstance(group, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", group):
        raise LucidVError(f"relationships: invalid 'group': {group!r}")
    if relation not in ("Hate", "Dislike", "Like", "Respect"):
        raise LucidVError(f"relationships: invalid 'relation': {relation!r}")
    if not isinstance(targets, list) or not targets:
        raise LucidVError("relationships: 'targets' must be a non-empty list")
    normalized_targets: list[str] = []
    for raw in targets:
        if not isinstance(raw, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", raw):
            raise LucidVError(f"relationships: invalid target: {raw!r}")
        if raw in normalized_targets:
            raise LucidVError(f"relationships: duplicate target: {raw!r}")
        normalized_targets.append(raw)

    separator = next(
        (i for i, line in enumerate(lines) if split_ending(line)[0].strip() == "#"),
        None,
    )
    if separator is None:
        raise LucidVError("relationships: missing '#' separator line")

    group_matches: list[int] = []
    for i in range(separator + 1, len(lines)):
        body, _ending = split_ending(lines[i])
        if body and not body[0].isspace() and body.rstrip() == group:
            group_matches.append(i)
    if len(group_matches) != 1:
        raise LucidVError(
            f"relationships: group {group!r} found {len(group_matches)} times, expected 1"
        )
    group_i = group_matches[0]
    end = len(lines)
    for j in range(group_i + 1, len(lines)):
        body, _ending = split_ending(lines[j])
        if body.strip() and not body[0].isspace():
            end = j
            break

    matched: list[dict[str, Any]] = []
    for j in range(group_i + 1, end):
        body, ending = split_ending(lines[j])
        tokens = body.strip().split()
        if tokens and tokens[0] == relation:
            indent = body[: len(body) - len(body.lstrip())]
            matched.append(
                {"index": j, "tokens": tokens, "indent": indent, "ending": ending}
            )
    if not matched:
        raise LucidVError(f"relationships: group {group!r} has no {relation} line")
    for target in normalized_targets:
        for rec in matched:
            if target in rec["tokens"][1:]:
                rec["tokens"].remove(target)
                break
        else:
            raise LucidVError(
                f"relationships: group {group!r} does not have {relation} target {target!r}"
            )
    for rec in matched:
        if len(rec["tokens"]) > 1:
            lines[rec["index"]] = (
                f"{rec['indent']}{' '.join(rec['tokens'])}{rec['ending']}"
            )
    for rec in sorted(matched, key=lambda item: item["index"], reverse=True):
        if len(rec["tokens"]) == 1:
            del lines[rec["index"]]
