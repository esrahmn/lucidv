"""Patchers for GTA V text-table data files (popcycle.dat, relationships.dat)."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending

POPCYCLE_COL_MAP: dict[str, int] = {
    "peds": 0,
    "scenario": 1,
    "cars": 2,
    "parked": 3,
    "low_parked": 4,
    "perc_cop_cars": 5,
    "perc_cop_ped": 6,
    "max_scen_peds": 7,
    "max_scen_vehs": 8,
    "max_pre_assigned_parked": 9,
}

_VALID_RELATIONS = ("Hate", "Dislike", "Like", "Respect")
_GROUP_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]*")
_POPGROUP_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


def _validate_pop_weights(raw: Any, label: str) -> list[tuple[str, int]]:
    if not isinstance(raw, dict) or not raw:
        raise LucidVError(f"popcycle: '{label}' must be a non-empty mapping")
    pairs: list[tuple[str, int]] = []
    total = 0
    for name, weight in raw.items():
        if not isinstance(name, str) or not _POPGROUP_NAME_RE.fullmatch(name):
            raise LucidVError(f"popcycle: invalid {label} group name {name!r}")
        if isinstance(weight, bool) or not isinstance(weight, int) or weight < 0:
            raise LucidVError(
                f"popcycle: invalid {label} weight for {name!r}: {weight!r}"
            )
        pairs.append((name, weight))
        total += weight
    if total != 100:
        raise LucidVError(
            f"popcycle: '{label}' weights must sum to 100 (got {total})"
        )
    return pairs


def _apply_popcycle_zone_schedule(lines: list[str], edit: dict[str, Any]) -> None:
    zone = edit.get("zone")
    if not isinstance(zone, str) or not zone.strip():
        raise LucidVError(f"popcycle: invalid 'zone': {zone!r}")
    rows_spec = edit.get("rows")
    if not isinstance(rows_spec, list) or not rows_spec:
        raise LucidVError("popcycle: 'set_zone_schedule' requires non-empty 'rows'")

    zone_matches: list[list[int]] = []
    i = 0
    while i < len(lines):
        if split_ending(lines[i])[0].strip() == "POP_SCHEDULE:":
            if i + 1 < len(lines) and split_ending(lines[i + 1])[0].strip() == zone:
                row_indices: list[int] = []
                j = i + 2
                while j < len(lines):
                    body = split_ending(lines[j])[0].strip()
                    if body == "END_POP_SCHEDULE":
                        break
                    if body and not body.startswith("/"):
                        toks = body.split()
                        if len(toks) >= 10 and all(t.isdigit() for t in toks[:10]):
                            row_indices.append(j)
                    j += 1
                zone_matches.append(row_indices)
                i = j + 1
                continue
        i += 1

    if len(zone_matches) != 1:
        raise LucidVError(
            f"popcycle: zone {zone!r} found {len(zone_matches)} times, expected 1"
        )
    row_indices = zone_matches[0]
    if len(row_indices) != 12:
        raise LucidVError(
            f"popcycle: zone {zone!r} has {len(row_indices)} schedule rows, expected 12"
        )

    for rule in rows_spec:
        if not isinstance(rule, dict):
            raise LucidVError("popcycle: each row rule must be an object")
        slots = rule.get("slots")
        if not isinstance(slots, list) or not slots:
            raise LucidVError("popcycle: each row rule requires non-empty 'slots'")
        seen_slots: set[int] = set()
        for slot in slots:
            if isinstance(slot, bool) or not isinstance(slot, int) or not (0 <= slot < 12):
                raise LucidVError(f"popcycle: invalid slot {slot!r} (expected 0..11)")
            if slot in seen_slots:
                raise LucidVError(f"popcycle: duplicate slot {slot} in row rule")
            seen_slots.add(slot)

        raw_cols = rule.get("cols")
        cols: dict[int, int] = {}
        if raw_cols is not None:
            if not isinstance(raw_cols, dict):
                raise LucidVError("popcycle: 'cols' must be an object")
            for col_name, col_val in raw_cols.items():
                if col_name not in POPCYCLE_COL_MAP:
                    raise LucidVError(f"popcycle: unknown column {col_name!r}")
                if isinstance(col_val, bool) or not isinstance(col_val, int) or col_val < 0:
                    raise LucidVError(
                        f"popcycle: invalid integer value for {col_name!r}: {col_val!r}"
                    )
                cols[POPCYCLE_COL_MAP[col_name]] = col_val

        peds_pairs = (
            _validate_pop_weights(rule["peds"], "peds")
            if "peds" in rule and rule["peds"] is not None
            else None
        )
        cars_pairs = (
            _validate_pop_weights(rule["cars"], "cars")
            if "cars" in rule and rule["cars"] is not None
            else None
        )
        if not cols and peds_pairs is None and cars_pairs is None:
            raise LucidVError(
                "popcycle: row rule must specify at least one of 'cols', 'peds', or 'cars'"
            )

        for slot in slots:
            line_idx = row_indices[slot]
            body, ending = split_ending(lines[line_idx])
            if cols:
                tokens = list(re.finditer(r"\S+", body))
                for col in sorted(cols, reverse=True):
                    tok = tokens[col]
                    rep = str(cols[col])
                    start = tok.start()
                    if len(rep) < len(tok.group(0)):
                        rep = rep.rjust(len(tok.group(0)))
                    elif len(rep) > len(tok.group(0)):
                        extra = len(rep) - len(tok.group(0))
                        lead_spaces = 0
                        while (
                            lead_spaces < extra
                            and start - lead_spaces - 1 >= 0
                            and body[start - lead_spaces - 1] == " "
                        ):
                            lead_spaces += 1
                        if start - lead_spaces > 0 and body[start - lead_spaces - 1] != " ":
                            lead_spaces = max(0, lead_spaces - 1)
                        start -= lead_spaces
                    body = body[:start] + rep + body[tok.end() :]

            if peds_pairs is not None or cars_pairs is not None:
                tokens = list(re.finditer(r"\S+", body))
                peds_tok = next((t for t in tokens[10:] if t.group(0) == "peds"), None)
                cars_tok = next((t for t in tokens[10:] if t.group(0) == "cars"), None)
                if peds_tok is None or cars_tok is None or cars_tok.start() <= peds_tok.end():
                    raise LucidVError(
                        f"popcycle: zone {zone!r} slot {slot} missing 'peds'/'cars' sections"
                    )
                if cars_pairs is not None:
                    cars_str = "  ".join(f"{name} {weight}" for name, weight in cars_pairs)
                    body = body[: cars_tok.end()] + "  " + cars_str
                if peds_pairs is not None:
                    peds_str = "  ".join(f"{name} {weight}" for name, weight in peds_pairs)
                    body = (
                        body[: peds_tok.end()]
                        + "  "
                        + peds_str
                        + "  "
                        + body[cars_tok.start() :]
                    )

            lines[line_idx] = body + ending


def apply_popcycle_edit(
    lines: list[str], edit: dict[str, Any], base_lines: list[str] | None = None
) -> None:
    """Edit population schedules in popcycle.dat.

    Supported ops:
    - ``clamp_max``: cap numeric columns across all schedule rows.
    - ``restore``: discard earlier edits and return to unmodified base lines.
    - ``set_zone_schedule``: set numeric columns and/or ped/car group weights
      for specific 2-hour slots (0..11) in one ``POP_SCHEDULE`` zone.
    """
    op = edit.get("op", "clamp_max")
    if op == "restore":
        if base_lines is None:
            raise LucidVError("popcycle: 'restore' requires base_lines")
        lines[:] = list(base_lines)
        return
    if op == "set_zone_schedule":
        _apply_popcycle_zone_schedule(lines, edit)
        return
    if op != "clamp_max":
        raise LucidVError(f"popcycle: unsupported op {op!r}")
    raw_caps = edit.get("caps")
    if not isinstance(raw_caps, dict) or not raw_caps:
        raise LucidVError("popcycle: edit requires non-empty 'caps'")
    unknown_caps = [k for k in raw_caps if k not in POPCYCLE_COL_MAP]
    if unknown_caps:
        raise LucidVError(
            f"popcycle: unknown caps column(s): {', '.join(sorted(unknown_caps))}"
        )
    caps = {POPCYCLE_COL_MAP[k]: int(v) for k, v in raw_caps.items()}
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


def _find_relationships_group_span(lines: list[str], group: str) -> tuple[int, int]:
    separator = next(
        (i for i, line in enumerate(lines) if split_ending(line)[0].strip() == "#"),
        None,
    )
    if separator is None:
        raise LucidVError("relationships: missing '#' separator line")

    group_matches: list[int] = []
    for i in range(separator + 1, len(lines)):
        body, _ending = split_ending(lines[i])
        if (
            body
            and not body[0].isspace()
            and not body.startswith("#")
            and body.rstrip() == group
        ):
            group_matches.append(i)
    if len(group_matches) != 1:
        raise LucidVError(
            f"relationships: group {group!r} found {len(group_matches)} times, expected 1"
        )
    group_i = group_matches[0]
    end = len(lines)
    for j in range(group_i + 1, len(lines)):
        body, _ending = split_ending(lines[j])
        if body.strip() and not body[0].isspace() and not body.startswith("#"):
            end = j
            break
    return group_i, end


def _validate_group_list(raw_list: Any, field_name: str) -> list[str]:
    if not isinstance(raw_list, list) or not raw_list:
        raise LucidVError(f"relationships: '{field_name}' must be a non-empty list")
    normalized: list[str] = []
    for raw in raw_list:
        if not isinstance(raw, str) or not _GROUP_NAME_RE.fullmatch(raw):
            raise LucidVError(f"relationships: invalid group name: {raw!r}")
        if raw in normalized:
            raise LucidVError(f"relationships: duplicate group name: {raw!r}")
        normalized.append(raw)
    return normalized


def _add_relationships_acquaintance(
    lines: list[str], group: str, relation: str, targets: list[str]
) -> None:
    group_i, end = _find_relationships_group_span(lines, group)
    matched: list[dict[str, Any]] = []
    first_indent: str | None = None
    last_active_idx = group_i
    for j in range(group_i + 1, end):
        body, ending = split_ending(lines[j])
        stripped = body.strip()
        if not stripped or stripped.startswith("#"):
            continue
        last_active_idx = j
        indent = body[: len(body) - len(body.lstrip())]
        if first_indent is None and indent:
            first_indent = indent
        tokens = stripped.split()
        if tokens and tokens[0] == relation:
            matched.append(
                {"index": j, "tokens": tokens, "indent": indent, "ending": ending}
            )

    existing = {t for rec in matched for t in rec["tokens"][1:]}
    to_add = [t for t in targets if t not in existing]
    if not to_add:
        return

    if matched:
        rec = matched[-1]
        rec["tokens"].extend(to_add)
        lines[rec["index"]] = (
            f"{rec['indent']}{' '.join(rec['tokens'])}{rec['ending']}"
        )
    else:
        _body, group_ending = split_ending(lines[group_i])
        ending = group_ending or "\n"
        indent = first_indent or "\t"
        new_line = f"{indent}{relation} {' '.join(to_add)}{ending}"
        lines.insert(last_active_idx + 1, new_line)


def _remove_relationships_acquaintance(
    lines: list[str],
    group: str,
    relation: str,
    targets: list[str],
    allow_missing_remove: bool = False,
) -> None:
    group_i, end = _find_relationships_group_span(lines, group)
    matched: list[dict[str, Any]] = []
    for j in range(group_i + 1, end):
        body, ending = split_ending(lines[j])
        stripped = body.strip()
        if not stripped or stripped.startswith("#"):
            continue
        tokens = stripped.split()
        if tokens and tokens[0] == relation:
            indent = body[: len(body) - len(body.lstrip())]
            matched.append(
                {"index": j, "tokens": tokens, "indent": indent, "ending": ending}
            )
    if not matched:
        if allow_missing_remove:
            return
        raise LucidVError(f"relationships: group {group!r} has no {relation} line")
    for target in targets:
        for rec in matched:
            if target in rec["tokens"][1:]:
                rec["tokens"].remove(target)
                break
        else:
            if not allow_missing_remove:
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


def apply_relationships_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit acquaintance relationships in relationships.dat.

    Supported ops:
    - ``remove_acquaintance``: remove listed ``targets`` from ``group``'s
      ``relation`` lines (deleting empty relation lines); set
      ``allow_missing_remove: true`` to tolerate absent legacy entries.
    - ``remove_mutual_acquaintance``: remove symmetric ``relation`` between
      every distinct pair in ``groups``.
    - ``add_acquaintance``: add ``targets`` under ``group``'s ``relation``.
    - ``add_mutual_acquaintance``: add symmetric ``relation`` between every
      distinct pair in ``groups``.
    """
    op = edit.get("op", "remove_acquaintance")
    relation = edit.get("relation")
    if relation not in _VALID_RELATIONS:
        raise LucidVError(f"relationships: invalid 'relation': {relation!r}")

    if op in ("add_mutual_acquaintance", "remove_mutual_acquaintance"):
        groups = _validate_group_list(edit.get("groups"), "groups")
        if len(groups) < 2:
            raise LucidVError(
                f"relationships: '{op}' requires at least 2 groups"
            )
        allow_missing_remove = bool(edit.get("allow_missing_remove", False))
        for group in groups:
            others = [other for other in groups if other != group]
            if op == "add_mutual_acquaintance":
                _add_relationships_acquaintance(lines, group, relation, others)
            else:
                _remove_relationships_acquaintance(
                    lines, group, relation, others, allow_missing_remove
                )
        return

    if op not in ("remove_acquaintance", "add_acquaintance"):
        raise LucidVError(f"relationships: unsupported op {op!r}")

    group = edit.get("group")
    if not isinstance(group, str) or not _GROUP_NAME_RE.fullmatch(group):
        raise LucidVError(f"relationships: invalid 'group': {group!r}")
    normalized_targets = _validate_group_list(edit.get("targets"), "targets")

    if op == "add_acquaintance":
        _add_relationships_acquaintance(lines, group, relation, normalized_targets)
        return

    _remove_relationships_acquaintance(
        lines,
        group,
        relation,
        normalized_targets,
        bool(edit.get("allow_missing_remove", False)),
    )
