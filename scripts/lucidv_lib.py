#!/usr/bin/env python3
"""Shared utilities for LucidV scripts.

All visual value changes are defined as JSON patches in `scripts/patches/`.
`src/` is always rebuilt from vanilla files in `vanilla/` plus active patches,
so the result is idempotent.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import cameras_pso
import pedpersonality_pso
import scenario_ymt

REPO = Path(__file__).resolve().parent.parent
VANILLA = REPO / "vanilla"
BASELINE = REPO / "baseline"
SRC = REPO / "src"
SCRIPTS = REPO / "scripts"
PATCH_DIR = SCRIPTS / "patches"
TARGETS_FILE = SCRIPTS / "targets.json"
DEFAULT_GAME = Path.home() / ".local/share/Steam/steamapps/common/Grand Theft Auto V"
CHECKPOINT_ROOT = Path.home() / "gtav-checkpoints"

VISUAL_PATTERN = re.compile(
    r"timecycle|visualsettings|weather|clouds|skydome|cloudhats|lensflare|"
    r"watertune|graphics\.ytd|update2|time\.xml|cameras\.ymt"
)


class LucidVError(RuntimeError):
    """Error that can be explained to the user."""


def game_dir() -> Path:
    raw = os.environ.get("GTAV_PATH")
    return Path(raw).expanduser() if raw else DEFAULT_GAME


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise LucidVError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{detail}")
    return proc


def load_targets() -> list[dict[str, Any]]:
    if not TARGETS_FILE.exists():
        raise LucidVError(f"Target manifest not found: {TARGETS_FILE}")
    data = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    targets = data.get("targets", [])
    if not targets:
        raise LucidVError("Target manifest is empty.")
    seen: set[str] = set()
    for t in targets:
        for key in ("path", "archive", "kind"):
            if key not in t:
                raise LucidVError(f"Incomplete target (missing {key}): {t}")
        if t["path"] in seen:
            raise LucidVError(f"Duplicate target in manifest: {t['path']}")
        seen.add(t["path"])
    return targets


def select_targets(targets: list[dict[str, Any]], only: list[str] | None) -> list[dict[str, Any]]:
    if not only:
        return targets
    by_path = {t["path"]: t for t in targets}
    selected = []
    for rel in only:
        if rel not in by_path:
            raise LucidVError(
                f"Target not found in scripts/targets.json: {rel}\n"
                f"Available: {', '.join(by_path)}"
            )
        selected.append(by_path[rel])
    return selected


def vanilla_path(target: dict[str, Any]) -> Path:
    # update/update.rpf -> vanilla/update.rpf; common.rpf -> vanilla/common.rpf
    if target.get("vanilla_from"):
        return VANILLA / target["vanilla_from"]
    archive_dir = Path(target["archive"]).name
    return VANILLA / archive_dir / target["path"]


def base_path(target: dict[str, Any]) -> Path:
    """Build input for a target.

    Normally this is the root-archive vanilla file. Targets with
    ``"base": "overlay"`` build on a snapshot of the pre-existing mods overlay
    file (saved under ``baseline/``) so changes from other gameplay mods are
    preserved instead of overwritten.
    """
    archive_dir = Path(target["archive"]).name
    if target.get("base") == "overlay":
        return BASELINE / archive_dir / target["path"]
    return vanilla_path(target)


def src_path(target: dict[str, Any]) -> Path:
    return SRC / target["path"]


def virtual_path(target: dict[str, Any]) -> str:
    return f"{target['archive']}/{target['path']}"


def split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    if line.endswith("\r"):
        return line[:-1], "\r"
    return line, ""


def read_lines(path: Path) -> list[str]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.readlines()


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)


def value_to_str(value: Any, *, timecycle: bool) -> str:
    if isinstance(value, bool):
        raise LucidVError(f"Boolean values are not supported: {value!r}")
    if isinstance(value, str):
        return value
    if timecycle and isinstance(value, (int, float)):
        return f"{float(value):.4f}"
    if isinstance(value, (int, float)):
        return str(value)
    raise LucidVError(f"Unsupported value: {value!r}")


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
    start_re = re.compile(r'^(\s*)' + re.escape(start_tag) + r'(?=[\s>])')
    end_re = re.compile(r'^\s*</modifier>\s*$')
    self_close_re = re.compile(r'^\s*<modifier\b[^>]*/>\s*$')
    tag_re = re.compile(
        r'^(\s*<' + re.escape(tag) + r'>)(\s*)(\S+)(\s+)(\S+)(</' + re.escape(tag) + r'>\s*)$'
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
        raise LucidVError(
            f"relationships: group {group!r} has no {relation} line"
        )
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


def build_cameras_meta(
    target: dict[str, Any],
    edits: list[dict[str, Any]],
    vanilla: Path,
    out: Path,
) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = cameras_pso.apply_edits(vanilla.read_bytes(), edits)
    except cameras_pso.PsoPatchError as exc:
        raise LucidVError(f"cameras.ymt: {exc}") from exc
    out.write_bytes(patched)


def build_pedpersonality_meta(
    target: dict[str, Any],
    edits: list[dict[str, Any]],
    base: Path,
    out: Path,
) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = pedpersonality_pso.apply_edits(base.read_bytes(), edits)
    except pedpersonality_pso.PsoPatchError as exc:
        raise LucidVError(f"pedpersonality.ymt: {exc}") from exc
    out.write_bytes(patched)


def build_scenario_ymt(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = scenario_ymt.apply_edits(base.read_bytes(), edits)
    except scenario_ymt.ScenarioPatchError as exc:
        raise LucidVError(f"scenario ymt: {exc}") from exc
    out.write_bytes(patched)


def apply_combatbehaviour_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit one CCombatInfo item in ``combatbehaviour.meta``.

    Supports adding/removing ``<BehaviourFlags>`` tokens and replacing scalar
    fields such as ``<CombatMovement>`` and ``<AttackRanges>``. Only the
    matched ``<Name>`` item is touched; the rest of the owner overlay XML,
    formatting, and line endings are preserved.
    """
    info_name = edit.get("combat_info")
    add_flags = edit.get("add_flags", [])
    remove_flags = edit.get("remove_flags", [])
    fields = edit.get("fields", {})
    if (
        not info_name
        or not isinstance(add_flags, list)
        or not isinstance(remove_flags, list)
        or not isinstance(fields, dict)
        or (not add_flags and not remove_flags and not fields)
    ):
        raise LucidVError(
            "combatbehaviour edit requires 'combat_info' and a non-empty "
            f"'add_flags', 'remove_flags', or 'fields': {edit}"
        )
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"combatbehaviour expected_count must be positive: {edit}")

    normalized_fields: dict[str, str] = {}
    for tag, value in fields.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(tag)):
            raise LucidVError(f"Invalid combatbehaviour field name: {tag!r}")
        if tag in ("Name", "BehaviourFlags"):
            raise LucidVError(f"combatbehaviour field cannot be edited via fields: {tag!r}")
        text = str(value).strip()
        if not text or "<" in text or ">" in text:
            raise LucidVError(f"Invalid combatbehaviour field value for {tag!r}: {value!r}")
        normalized_fields[str(tag)] = text
    field_res = {
        tag: (
            re.compile(rf"^(\s*<{tag}>)([^<]*)(</{tag}>\s*)$"),
            re.compile(rf'^(\s*<{tag}\s+value=")([^"]*)("\s*/>\s*)$'),
        )
        for tag in normalized_fields
    }

    def normalize_flags(raw_flags: list[Any], operation: str) -> list[str]:
        flags: list[str] = []
        for raw in raw_flags:
            flag = str(raw).strip()
            if not flag or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", flag):
                raise LucidVError(f"Invalid combat behaviour flag: {raw!r}")
            if flag in flags:
                raise LucidVError(
                    f"Duplicate combat behaviour flag in {operation} list: {flag!r}"
                )
            flags.append(flag)
        return flags

    flags_to_add = normalize_flags(add_flags, "add")
    flags_to_remove = normalize_flags(remove_flags, "remove")
    overlap = set(flags_to_add) & set(flags_to_remove)
    if overlap:
        raise LucidVError(
            f"Combat behaviour flag cannot be added and removed together: {sorted(overlap)}"
        )

    name_re = re.compile(r"^\s*<Name>([^<]*)</Name>\s*$")
    flags_re = re.compile(r"^(\s*<BehaviourFlags>)(.*?)(</BehaviourFlags>\s*)$")
    current_name: str | None = None
    flag_matches: list[tuple[int, re.Match[str]]] = []
    field_matches: dict[str, list[tuple[int, re.Match[str]]]] = {
        tag: [] for tag in normalized_fields
    }
    for i, line in enumerate(lines):
        body, _ending = split_ending(line)
        nm = name_re.match(body)
        if nm:
            current_name = nm.group(1).strip()
            continue
        if current_name != info_name:
            continue
        if flags_to_add or flags_to_remove:
            fm = flags_re.match(body)
            if fm:
                flag_matches.append((i, fm))
        for tag, (text_re, value_re) in field_res.items():
            fdm = text_re.match(body) or value_re.match(body)
            if fdm:
                field_matches[tag].append((i, fdm))

    if flags_to_add or flags_to_remove:
        if len(flag_matches) != expected:
            raise LucidVError(
                f"CombatInfo {info_name!r}: found {len(flag_matches)} BehaviourFlags lines, "
                f"expected {expected}"
            )
        for i, fm in flag_matches:
            _body, ending = split_ending(lines[i])
            tokens = fm.group(2).split()
            for flag in flags_to_remove:
                if flag not in tokens:
                    raise LucidVError(
                        f"CombatInfo {info_name!r}: flag {flag!r} is not present"
                    )
                tokens = [token for token in tokens if token != flag]
            for flag in flags_to_add:
                if flag not in tokens:
                    tokens.append(flag)
            lines[i] = f"{fm.group(1)}{' '.join(tokens)}{fm.group(3)}{ending}"

    for tag, matches in field_matches.items():
        if len(matches) != expected:
            raise LucidVError(
                f"CombatInfo {info_name!r}: found {len(matches)} <{tag}> lines, "
                f"expected {expected}"
            )
        for i, fdm in matches:
            _body, ending = split_ending(lines[i])
            lines[i] = f"{fdm.group(1)}{normalized_fields[tag]}{fdm.group(3)}{ending}"


def apply_pedperception_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Set numeric fields on one CPedPerceptionInfo item.

    Edits only the matched ``<Name>`` item, preserving the rest of the owner
    overlay XML, formatting, and line endings.
    """
    perception = edit.get("perception")
    fields = edit.get("fields")
    if not isinstance(perception, str) or not perception:
        raise LucidVError(f"pedperception edit requires 'perception': {edit}")
    if not isinstance(fields, dict) or not fields:
        raise LucidVError(f"pedperception edit requires non-empty 'fields': {edit}")
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"pedperception expected_count must be positive: {edit}")

    normalized: dict[str, str] = {}
    for tag, value in fields.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(tag)):
            raise LucidVError(f"Invalid pedperception field name: {tag!r}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LucidVError(f"pedperception field {tag!r} needs a number: {value!r}")
        normalized[str(tag)] = f"{float(value):.1f}f"

    name_re = re.compile(r"^\s*<Name>([^<]*)</Name>\s*$")
    field_res = {
        tag: re.compile(rf"^(\s*<{tag} value=\")([^\"]*)(\"\s*/>\s*)$")
        for tag in normalized
    }
    counts = {tag: 0 for tag in normalized}
    current_name: str | None = None
    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        nm = name_re.match(body)
        if nm:
            current_name = nm.group(1).strip()
            continue
        if current_name != perception:
            continue
        for tag, field_re in field_res.items():
            fm = field_re.match(body)
            if fm:
                lines[i] = f"{fm.group(1)}{normalized[tag]}{fm.group(3)}{ending}"
                counts[tag] += 1
                break

    for tag, count in counts.items():
        if count != expected:
            raise LucidVError(
                f"Perception {perception!r}: found {count} {tag} lines, expected {expected}"
            )


def _normalize_loadout_weapon(spec: dict[str, Any], where: str) -> dict[str, Any]:
    weapon = spec.get("weapon")
    if not isinstance(weapon, str) or not re.fullmatch(r"WEAPON_[A-Z0-9_]+", weapon):
        raise LucidVError(f"Invalid loadout weapon name at {where}: {weapon!r}")
    ammo = spec.get("ammo", 0)
    if isinstance(ammo, bool) or not isinstance(ammo, int) or ammo < 0:
        raise LucidVError(f"Loadout ammo must be a non-negative integer at {where}: {ammo!r}")
    flags = spec.get("flags", "")
    if flags is None:
        flags = ""
    if not isinstance(flags, str):
        raise LucidVError(f"Loadout flags must be a string at {where}: {flags!r}")
    flags = flags.strip()
    supported_flags = ("EquipThisWeapon", "InfiniteAmmo")
    tokens = flags.split()
    if any(token not in supported_flags for token in tokens):
        raise LucidVError(
            f"Unsupported loadout flags at {where}: {flags!r} "
            "(supported: EquipThisWeapon, InfiniteAmmo)"
        )
    if len(tokens) != len(set(tokens)):
        raise LucidVError(f"Duplicate loadout flags at {where}: {flags!r}")
    flags = " ".join(token for token in supported_flags if token in tokens)
    return {"weapon": weapon, "ammo": ammo, "flags": flags}


def _normalize_loadout_items(items: Any) -> list[tuple[str, Any]]:
    if not isinstance(items, list) or not items:
        raise LucidVError("loadouts edit requires a non-empty 'items' list")
    normalized: list[tuple[str, Any]] = []
    weapons: list[str] = []
    for index, spec in enumerate(items):
        if not isinstance(spec, dict):
            raise LucidVError(f"loadout item {index} must be an object")
        has_weapon = "weapon" in spec
        has_random = "random" in spec
        if has_weapon == has_random:
            raise LucidVError(
                f"loadout item {index} must have exactly one of 'weapon' or 'random'"
            )
        if has_weapon:
            weapon = _normalize_loadout_weapon(spec, f"item {index}")
            normalized.append(("weapon", weapon))
            weapons.append(weapon["weapon"])
        else:
            random_items = spec["random"]
            if not isinstance(random_items, list) or not random_items:
                raise LucidVError(f"loadout item {index} 'random' must be a non-empty list")
            group: list[dict[str, Any]] = []
            for choice_index, choice in enumerate(random_items):
                if not isinstance(choice, dict):
                    raise LucidVError(
                        f"loadout random choice {choice_index} in item {index} must be an object"
                    )
                weapon = _normalize_loadout_weapon(
                    choice, f"item {index} random[{choice_index}]"
                )
                try:
                    chance = float(choice["chance"])
                except (KeyError, TypeError, ValueError) as exc:
                    raise LucidVError(
                        f"loadout random choice {choice_index} in item {index} needs numeric 'chance'"
                    ) from exc
                if chance <= 0:
                    raise LucidVError(
                        f"loadout random chance must be positive at item {index} choice {choice_index}"
                    )
                weapon["chance"] = chance
                group.append(weapon)
                weapons.append(weapon["weapon"])
            normalized.append(("random", group))
    if "WEAPON_UNARMED" in weapons:
        raise LucidVError("loadout edits must not include WEAPON_UNARMED")
    if len(weapons) != len(set(weapons)):
        raise LucidVError(f"loadout edits contain duplicate weapons: {weapons}")
    return normalized


def _render_loadout_weapon_lines(
    indent: str, weapon: dict[str, Any], ending: str
) -> list[str]:
    flags = weapon["flags"]
    flags_line = f"<Flags>{flags}</Flags>" if flags else "<Flags />"
    return [
        f'{indent}<Item type="CLoadOutWeapon">{ending}',
        f'{indent}  <WeaponName>{weapon["weapon"]}</WeaponName>{ending}',
        f'{indent}  <Ammo value="{weapon["ammo"]}" />{ending}',
        f"{indent}  {flags_line}{ending}",
        f"{indent}  <ComponentNames />{ending}",
        f"{indent}</Item>{ending}",
    ]


def _render_loadout_items_lines(
    normalized: list[tuple[str, Any]], indent: str, ending: str
) -> list[str]:
    lines = [f"{indent}<Items>{ending}"]
    item_indent = indent + "  "
    for kind, value in normalized:
        if kind == "weapon":
            lines.extend(_render_loadout_weapon_lines(item_indent, value, ending))
        else:
            lines.append(f'{item_indent}<Item type="CLoadOutRandom">{ending}')
            lines.append(f"{item_indent}  <Items>{ending}")
            choice_indent = item_indent + "    "
            for weapon in value:
                lines.append(f"{choice_indent}<Item>{ending}")
                lines.extend(
                    _render_loadout_weapon_lines(choice_indent + "  ", weapon, ending)
                )
                lines.append(
                    f'{choice_indent}  <Chance value="{weapon["chance"]:.6f}" />{ending}'
                )
                lines.append(f"{choice_indent}</Item>{ending}")
            lines.append(f"{item_indent}  </Items>{ending}")
            lines.append(f"{item_indent}</Item>{ending}")
    lines.append(f"{indent}</Items>{ending}")
    return lines


def _render_loadout_block(
    name: str, normalized: list[tuple[str, Any]], indent: str, ending: str
) -> list[str]:
    lines = [f"{indent}<Item>{ending}", f"{indent}  <Name>{name}</Name>{ending}"]
    lines.extend(_render_loadout_items_lines(normalized, indent + "  ", ending))
    lines.append(f"{indent}</Item>{ending}")
    return lines


def _loadout_span(lines: list[str], name: str) -> tuple[int, int, str] | None:
    name_line = f"<Name>{name}</Name>"
    matches = []
    for i, line in enumerate(lines):
        body, _ending = split_ending(line)
        if body.strip() == name_line:
            matches.append(i)
    if not matches:
        return None
    if len(matches) > 1:
        raise LucidVError(f"loadout {name!r} appears {len(matches)} times")
    name_i = matches[0]
    start = name_i
    while start >= 0:
        body, _ending = split_ending(lines[start])
        if body.strip() == "<Item>":
            break
        start -= 1
    if start < 0:
        raise LucidVError(f"loadout {name!r} has no enclosing <Item>")
    start_body, _ending = split_ending(lines[start])
    indent = start_body[: len(start_body) - len(start_body.lstrip())]
    close = indent + "</Item>"
    for j in range(name_i + 1, len(lines)):
        body, _ending = split_ending(lines[j])
        if body == close:
            return start, j, indent
    raise LucidVError(f"loadout {name!r} has no closing </Item>")


def apply_loadouts_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Replace or add one loadout entry in ``loadouts.meta``.

    Only the matched top-level loadout block is rewritten; every other line,
    the UTF-8 BOM, and CRLF line endings are preserved.
    """
    name = edit.get("loadout")
    if not isinstance(name, str) or not re.fullmatch(r"LOADOUT_[A-Z0-9_]+", name):
        raise LucidVError(f"loadouts edit requires a valid 'loadout': {edit}")
    normalized = _normalize_loadout_items(edit.get("items"))
    ending = split_ending(lines[0])[1] or "\n"
    create_after = edit.get("create_after")
    if create_after is not None and (
        not isinstance(create_after, str) or not re.fullmatch(r"LOADOUT_[A-Z0-9_]+", create_after)
    ):
        raise LucidVError(f"Invalid create_after loadout: {create_after!r}")

    span = _loadout_span(lines, name)
    if span is not None:
        if create_after is not None:
            raise LucidVError(f"loadout {name!r} already exists; remove 'create_after'")
        start, end, indent = span
        replacement = _render_loadout_block(name, normalized, indent, ending)
        lines[start : end + 1] = replacement
        return

    if create_after is None:
        raise LucidVError(f"loadout {name!r} not found (add 'create_after' to create it)")
    after_span = _loadout_span(lines, create_after)
    if after_span is None:
        raise LucidVError(f"create_after loadout not found: {create_after!r}")
    _start, after_end, indent = after_span
    block = _render_loadout_block(name, normalized, indent, ending)
    lines[after_end + 1 : after_end + 1] = block


def _item_block_span(lines: list[str], open_index: int) -> tuple[int, int, str]:
    body, _ending = split_ending(lines[open_index])
    if body.rstrip().endswith("/>"):
        raise LucidVError(f"line {open_index + 1} is a self-closing <Item> tag")
    match = re.match(r"^(\s*)<Item(?:\s[^>]*)?>\s*$", body)
    if not match:
        raise LucidVError(f"line {open_index + 1} is not an opening <Item> tag")
    indent = match.group(1)
    close = indent + "</Item>"
    for j in range(open_index + 1, len(lines)):
        line_body, _ending = split_ending(lines[j])
        if line_body.rstrip() == close:
            return open_index, j, indent
    raise LucidVError(f"unterminated <Item> at line {open_index + 1}")


def _keyed_item_indices(
    lines: list[str], start: int, end: int, key: str
) -> list[tuple[int, str]]:
    pattern = re.compile(r'^(\s*)<Item key="([^"]+)">\s*$')
    matches: list[tuple[int, str]] = []
    for i in range(start, end + 1):
        body, _ending = split_ending(lines[i])
        match = pattern.match(body)
        if match and match.group(2) == key:
            matches.append((i, match.group(1)))
    return matches


def _find_direct_keyed_item(
    lines: list[str], start: int, end: int, key: str, where: str
) -> tuple[int, int, str]:
    matches = _keyed_item_indices(lines, start, end, key)
    if not matches:
        raise LucidVError(f"agitatedresponses: {where} item {key!r} not found")
    min_indent = min(len(indent) for _index, indent in matches)
    direct = [index for index, indent in matches if len(indent) == min_indent]
    if len(direct) != 1:
        raise LucidVError(
            f"agitatedresponses: {where} item {key!r} found {len(direct)} times, expected 1"
        )
    return _item_block_span(lines, direct[0])


def apply_agitated_responses_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Replace one CAgitated action inside a response state.

    Only the matched action line inside the named response/state block is
    rewritten; formatting, line endings, and every other response stay intact.
    """
    op = edit.get("op", "replace_action")
    if op != "replace_action":
        raise LucidVError(f"agitatedresponses: unsupported op {op!r}")
    response = edit.get("response")
    state = edit.get("state")
    old_action = edit.get("from")
    new_action = edit.get("to")
    action_re_name = re.compile(r"CAgitated[A-Za-z0-9_]+")
    if not isinstance(response, str) or not response:
        raise LucidVError(f"agitatedresponses edit requires 'response': {edit}")
    if not isinstance(state, str) or not state:
        raise LucidVError(f"agitatedresponses edit requires 'state': {edit}")
    if not isinstance(old_action, str) or not action_re_name.fullmatch(old_action):
        raise LucidVError(f"agitatedresponses edit has invalid 'from' action: {edit}")
    if not isinstance(new_action, str) or not action_re_name.fullmatch(new_action):
        raise LucidVError(f"agitatedresponses edit has invalid 'to' action: {edit}")
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"agitatedresponses expected_count must be positive: {edit}")

    resp_start, resp_end, _resp_indent = _find_direct_keyed_item(
        lines, 0, len(lines) - 1, response, "response"
    )
    states_lines = [
        i
        for i in range(resp_start, resp_end + 1)
        if split_ending(lines[i])[0].strip() == "<States>"
    ]
    if len(states_lines) != 1:
        raise LucidVError(
            f"agitatedresponses: response {response!r} has {len(states_lines)} "
            "<States> blocks, expected 1"
        )
    states_start = states_lines[0]
    states_body, _ending = split_ending(lines[states_start])
    states_indent = states_body[: len(states_body) - len(states_body.lstrip())]
    states_close = states_indent + "</States>"
    states_end = None
    for j in range(states_start + 1, resp_end + 1):
        body, _ending = split_ending(lines[j])
        if body.rstrip() == states_close:
            states_end = j
            break
    if states_end is None:
        raise LucidVError(
            f"agitatedresponses: response {response!r} has unterminated <States>"
        )
    state_start, state_end, _state_indent = _find_direct_keyed_item(
        lines, states_start + 1, states_end - 1, state, f"response {response!r} state"
    )

    action_re = re.compile(r'^(\s*<Action type=")([^"]+)("(?:\s*/>|>).*)$')
    matches: list[tuple[int, re.Match[str], str]] = []
    for i in range(state_start, state_end + 1):
        body, ending = split_ending(lines[i])
        match = action_re.match(body)
        if match and match.group(2) == old_action:
            matches.append((i, match, ending))
    if len(matches) != expected:
        raise LucidVError(
            f"agitatedresponses: response {response!r} state {state!r} action "
            f"{old_action!r} found {len(matches)} times, expected {expected}"
        )
    for i, match, ending in matches:
        lines[i] = f"{match.group(1)}{new_action}{match.group(3)}{ending}"


def load_patches(through: str | None = None) -> list[tuple[Path, dict[str, Any]]]:
    if not PATCH_DIR.exists():
        patches: list[tuple[Path, dict[str, Any]]] = []
    else:
        patches = []
        seen_ids: set[str] = set()
        for path in sorted(PATCH_DIR.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            pid = data.get("id")
            if not pid:
                raise LucidVError(f"Patch is missing 'id': {path}")
            if pid in seen_ids:
                raise LucidVError(f"Duplicate patch ID: {pid}")
            seen_ids.add(pid)
            if not isinstance(data.get("edits"), list):
                raise LucidVError(f"Patch {pid}: 'edits' must be a list")
            patches.append((path, data))
    if through is not None:
        ids = [data["id"] for _, data in patches]
        if through not in ids:
            raise LucidVError(f"Unknown iteration: {through}. Available: {', '.join(ids) or '(none)'}")
        cutoff = ids.index(through)
        patches = patches[: cutoff + 1]
    return patches


def build_all(through: str | None = None, *, quiet: bool = False) -> dict[str, dict[str, Any]]:
    targets = load_targets()
    patches = load_patches(through)
    by_file: dict[str, list[dict[str, Any]]] = {t["path"]: [] for t in targets}
    for _, patch in patches:
        for edit in patch["edits"]:
            rel = edit.get("file")
            if not rel:
                raise LucidVError(f"Edit is missing 'file' in patch {patch['id']}: {edit}")
            if rel in by_file:
                matched = [rel]
            elif any(ch in rel for ch in "*?["):
                matched = [p for p in by_file if fnmatch.fnmatchcase(p, rel)]
            else:
                matched = []
            if not matched:
                raise LucidVError(
                    f"Patch {patch['id']} touches a file outside targets.json: {rel}"
                )
            excluded = edit.get("exclude") or []
            if not isinstance(excluded, list):
                raise LucidVError(
                    f"Patch {patch['id']}: 'exclude' must be a list of paths/globs: {edit}"
                )
            for target_path in matched:
                if any(fnmatch.fnmatchcase(target_path, pattern) for pattern in excluded):
                    continue
                by_file[target_path].append(edit)

    summary: dict[str, dict[str, Any]] = {}
    for target in targets:
        rel = target["path"]
        vanilla = vanilla_path(target)
        base = base_path(target)
        if not vanilla.exists():
            raise LucidVError(f"Vanilla file not found: {vanilla}\nRun: python3 scripts/extract_vanilla.py")
        if not base.exists():
            raise LucidVError(
                f"Build base file not found: {base}\nRun: python3 scripts/extract_vanilla.py"
            )
        out = src_path(target)
        edits = by_file[rel]
        if not edits:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base, out)
        elif target["kind"] == "cameras_meta":
            build_cameras_meta(target, edits, base, out)
        elif target["kind"] == "pedpersonality_meta":
            build_pedpersonality_meta(target, edits, base, out)
        elif target["kind"] == "scenario_ymt":
            build_scenario_ymt(base, edits, out)
        elif target["kind"] == "combatbehaviour_meta":
            lines = read_lines(base)
            for edit in edits:
                apply_combatbehaviour_edit(lines, edit)
            write_lines(out, lines)
        elif target["kind"] == "pedperception_meta":
            lines = read_lines(base)
            for edit in edits:
                apply_pedperception_edit(lines, edit)
            write_lines(out, lines)
        elif target["kind"] == "loadouts_meta":
            lines = read_lines(base)
            for edit in edits:
                apply_loadouts_edit(lines, edit)
            text = "".join(lines)
            try:
                ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
            except ET.ParseError as exc:
                raise LucidVError(f"loadouts.meta: invalid XML after edits: {exc}") from exc
            write_lines(out, lines)
        elif target["kind"] == "agitated_responses":
            lines = read_lines(base)
            for edit in edits:
                apply_agitated_responses_edit(lines, edit)
            text = "".join(lines)
            try:
                ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
            except ET.ParseError as exc:
                raise LucidVError(
                    f"agitatedresponses.meta: invalid XML after edits: {exc}"
                ) from exc
            write_lines(out, lines)
        else:
            lines = read_lines(base)
            for edit in edits:
                if target["kind"] == "timecycle":
                    apply_timecycle_edit(lines, edit)
                elif target["kind"] == "timecycle_mods":
                    apply_tcmods_edit(lines, edit)
                elif target["kind"] == "visualsettings":
                    apply_visualsettings_edit(lines, edit)
                elif target["kind"] == "popcycle":
                    apply_popcycle_edit(lines, edit, read_lines(base))
                elif target["kind"] == "relationships":
                    apply_relationships_edit(lines, edit)
                else:
                    raise LucidVError(f"Unknown target kind: {target['kind']}")
            write_lines(out, lines)
        same = sha256_file(out) == sha256_file(base)
        summary[rel] = {
            "sha256": sha256_file(out),
            "vanilla_sha256": sha256_file(vanilla),
            "base_sha256": sha256_file(base),
            "modified": not same,
        }
        if not quiet:
            label = "same as base" if same else "CHANGED from base"
            print(f"src/{rel}: {summary[rel]['sha256'][:12]}… ({label})")
    return summary


def create_checkpoint(label: str) -> Path:
    game = game_dir()
    mods = game / "mods"
    if not mods.exists():
        raise LucidVError(f"mods folder not found: {mods}")
    CHECKPOINT_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = datetime_now()
    dest = CHECKPOINT_ROOT / f"pre-lucidv-{label}-{stamp}"
    n = 1
    while dest.exists():
        dest = CHECKPOINT_ROOT / f"pre-lucidv-{label}-{stamp}-{n}"
        n += 1
    run(["cp", "-r", "--reflink=auto", str(mods), str(dest)])
    return dest


def datetime_now() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y%m%d_%H%M%S")


def put_file(local_file: Path, target: dict[str, Any]) -> str:
    proc = run(
        [
            "openrage-cli",
            "put",
            "--game",
            str(game_dir()),
            str(local_file),
            virtual_path(target),
        ]
    )
    return (proc.stdout or "").strip()


def extract_effective(target: dict[str, Any]) -> tuple[bytes | None, str, str]:
    """Read effective content from mods (overlay) or root. Return (data, source, message)."""
    game = game_dir()
    for prefix, label in (("mods/", "mods overlay"), ("", "root (no overlay)")):
        rel = f"{prefix}{virtual_path(target)}"
        with tempfile_tempdir() as td:
            out_dir = Path(td)
            proc = run(
                [
                    "openrage-cli",
                    "extract",
                    "--game",
                    str(game),
                    "-o",
                    str(out_dir),
                    rel,
                ],
                check=False,
            )
            if proc.returncode != 0:
                continue
            wanted = Path(target["path"]).name
            candidate = out_dir / wanted
            if not candidate.exists():
                found = list(out_dir.rglob(wanted))
                candidate = found[0] if found else None
            if candidate and candidate.is_file():
                return candidate.read_bytes(), label, ""
    return None, "not found", "failed to extract from mods or root"


def tempfile_tempdir():
    import tempfile

    return tempfile.TemporaryDirectory(prefix="lucidv-verify-")


def list_deep_changes() -> list[str]:
    proc = run(
        ["openrage-cli", "mods", "--changes", "--deep", "--game", str(game_dir())],
        check=False,
        timeout=180,
    )
    if proc.returncode != 0:
        return []
    out = []
    for line in (proc.stdout or "").splitlines():
        if re.match(r"^\s*\[\d+/\d+\]", line):
            continue
        if VISUAL_PATTERN.search(line):
            out.append(line.rstrip())
    return out
