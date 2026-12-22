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


def apply_popcycle_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Clamp numeric population columns in popcycle.dat schedule rows."""
    op = edit.get("op", "clamp_max")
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
    """Add and/or remove behaviour flags on one CCombatInfo item.

    Edits only the ``<BehaviourFlags>`` line of the matched ``<Name>`` item,
    preserving the rest of the owner overlay XML, formatting, and line endings.
    """
    info_name = edit.get("combat_info")
    add_flags = edit.get("add_flags", [])
    remove_flags = edit.get("remove_flags", [])
    if (
        not info_name
        or not isinstance(add_flags, list)
        or not isinstance(remove_flags, list)
        or (not add_flags and not remove_flags)
    ):
        raise LucidVError(
            "combatbehaviour edit requires 'combat_info' and a non-empty "
            f"'add_flags' or 'remove_flags': {edit}"
        )
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"combatbehaviour expected_count must be positive: {edit}")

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
    matches: list[tuple[int, re.Match[str]]] = []
    for i, line in enumerate(lines):
        body, _ending = split_ending(line)
        nm = name_re.match(body)
        if nm:
            current_name = nm.group(1).strip()
            continue
        if current_name != info_name:
            continue
        fm = flags_re.match(body)
        if fm:
            matches.append((i, fm))

    if len(matches) != expected:
        raise LucidVError(
            f"CombatInfo {info_name!r}: found {len(matches)} BehaviourFlags lines, "
            f"expected {expected}"
        )
    for i, fm in matches:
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
    if flags not in ("", "InfiniteAmmo"):
        raise LucidVError(f"Unsupported loadout flags at {where}: {flags!r}")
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
    if not any(weapon in ("WEAPON_KNIFE", "WEAPON_BAT") for weapon in weapons):
        raise LucidVError("loadout edits must include WEAPON_KNIFE or WEAPON_BAT")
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


def apply_pedhealth_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit one scalar tag inside a named ``<Item>`` block in ``pedhealth.meta``.

    Matches ``<Name>{profile}</Name>`` inside ``<aHealthConfig>`` and updates
    ``<{tag} value="..." />`` in place while preserving original indentation
    and line endings.
    """
    profile = edit.get("profile")
    tag = edit.get("tag")
    if not isinstance(profile, str) or not profile:
        raise LucidVError(f"pedhealth_meta edit requires 'profile': {edit}")
    if not isinstance(tag, str) or not tag or "value" not in edit:
        raise LucidVError(f"pedhealth_meta edit requires 'tag' and 'value': {edit}")

    name_marker = f"<Name>{profile}</Name>"
    name_idx = None
    for i, line in enumerate(lines):
        if split_ending(line)[0].strip() == name_marker:
            if name_idx is not None:
                raise LucidVError(f"pedhealth.meta: duplicate profile {profile!r}")
            name_idx = i
    if name_idx is None:
        raise LucidVError(f"pedhealth.meta: profile not found: {profile!r}")

    end_idx = None
    for j in range(name_idx + 1, len(lines)):
        if split_ending(lines[j])[0].strip() == "</Item>":
            end_idx = j
            break
    if end_idx is None:
        raise LucidVError(f"pedhealth.meta: missing </Item> for profile {profile!r}")

    val = edit["value"]
    if isinstance(val, bool):
        val_str = "true" if val else "false"
    elif isinstance(val, (int, float)):
        val_str = f"{float(val):.6f}"
    else:
        val_str = str(val)

    pat = re.compile(rf'^(\s*<{re.escape(tag)}\s+value=")([^"]*)("\s*/>)(\s*)$')
    found = False
    for k in range(name_idx + 1, end_idx):
        body, ending = split_ending(lines[k])
        m = pat.match(body)
        if m:
            lines[k] = f"{m.group(1)}{val_str}{m.group(3)}{m.group(4)}{ending}"
            found = True
            break
    if not found:
        raise LucidVError(f"pedhealth.meta: tag <{tag}> not found in profile {profile!r}")


def apply_action_results_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit ``<NmReactionSet>`` inside named ``<Item type="CActionResult">`` blocks in ``results.meta``."""
    actions = edit.get("actions")
    nm_set = edit.get("nm_reaction_set")
    if not isinstance(actions, list) or not actions or not isinstance(nm_set, str):
        raise LucidVError(
            f"action_results_meta edit requires non-empty 'actions' list and 'nm_reaction_set' str: {edit}"
        )
    wanted = set(actions)
    if len(wanted) != len(actions):
        raise LucidVError(f"action_results_meta edit has duplicate action names: {edit}")

    matched: set[str] = set()
    in_item = False
    cur_name: str | None = None
    nm_idx: int | None = None
    name_re = re.compile(r"^\s*<Name>([^<]+)</Name>\s*$")
    nm_re = re.compile(r"^(\s*)<NmReactionSet(?:\s*/>|>[^<]*</NmReactionSet>)(\s*)$")

    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        stripped = body.strip()
        if stripped == '<Item type="CActionResult">':
            in_item = True
            cur_name = None
            nm_idx = None
        elif in_item and stripped == "</Item>":
            if cur_name in wanted:
                if nm_idx is None:
                    raise LucidVError(f"results.meta: <NmReactionSet> missing in {cur_name!r}")
                nm_body, nm_ending = split_ending(lines[nm_idx])
                m = nm_re.match(nm_body)
                if not m:
                    raise LucidVError(f"results.meta: unexpected <NmReactionSet> line in {cur_name!r}")
                tag_txt = f"<NmReactionSet>{nm_set}</NmReactionSet>" if nm_set else "<NmReactionSet />"
                lines[nm_idx] = f"{m.group(1)}{tag_txt}{m.group(2)}{nm_ending}"
                matched.add(cur_name)
            in_item = False
            cur_name = None
            nm_idx = None
        elif in_item:
            m_name = name_re.match(body)
            if m_name and cur_name is None:
                cur_name = m_name.group(1).strip()
            elif nm_re.match(body):
                nm_idx = i

    missing = sorted(wanted - matched)
    if missing:
        raise LucidVError(f"results.meta: CActionResult names not found: {missing}")


def apply_action_definitions_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit ``<Priority>`` and/or top-level ``<aCondSpecials>`` of a named ``CActionDefinition`` in ``definitions.meta``."""
    defn = edit.get("definition")
    if not isinstance(defn, str) or not defn:
        raise LucidVError(f"action_definitions_meta edit requires 'definition': {edit}")

    name_marker = f"<Name>{defn}</Name>"
    name_idx = None
    for i, line in enumerate(lines):
        if split_ending(line)[0].strip() == name_marker:
            if name_idx is not None:
                raise LucidVError(f"definitions.meta: duplicate definition {defn!r}")
            name_idx = i
    if name_idx is None:
        raise LucidVError(f"definitions.meta: definition not found: {defn!r}")

    start_idx = name_idx
    while start_idx >= 0 and split_ending(lines[start_idx])[0].strip() != '<Item type="CActionDefinition">':
        start_idx -= 1
    if start_idx < 0:
        raise LucidVError(f"definitions.meta: enclosing CActionDefinition not found for {defn!r}")

    open_body, _ = split_ending(lines[start_idx])
    indent = open_body[: len(open_body) - len(open_body.lstrip())]
    close_marker = indent + "</Item>"
    end_idx = None
    for j in range(name_idx + 1, len(lines)):
        if split_ending(lines[j])[0] == close_marker:
            end_idx = j
            break
    if end_idx is None:
        raise LucidVError(f"definitions.meta: closing </Item> not found for {defn!r}")

    if "priority" in edit:
        prio_str = str(int(edit["priority"]))
        pat = re.compile(r'^(\s*<Priority\s+value=")([^"]*)("\s*/>)(\s*)$')
        found_p = False
        for k in range(start_idx + 1, end_idx):
            body, ending = split_ending(lines[k])
            m = pat.match(body)
            if m:
                lines[k] = f"{m.group(1)}{prio_str}{m.group(3)}{m.group(4)}{ending}"
                found_p = True
                break
        if not found_p:
            raise LucidVError(f"definitions.meta: <Priority> not found in {defn!r}")

    if edit.get("clear_cond_specials"):
        child_indent = indent + "  "
        cond_open = child_indent + "<aCondSpecials>"
        cond_close = child_indent + "</aCondSpecials>"
        cond_empty = child_indent + "<aCondSpecials />"
        c_start = None
        c_end = None
        for k in range(start_idx + 1, end_idx):
            body, ending = split_ending(lines[k])
            if body.rstrip() == cond_empty:
                c_start = c_end = k
                break
            if body.rstrip() == cond_open:
                c_start = k
            elif c_start is not None and body.rstrip() == cond_close:
                c_end = k
                break
        if c_start is None or c_end is None:
            raise LucidVError(f"definitions.meta: top-level <aCondSpecials> not found in {defn!r}")
        _, ending = split_ending(lines[c_start])
        lines[c_start : c_end + 1] = [f"{cond_empty}{ending}"]


def apply_pediksettings_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Line-preserving edit of scalar values in pediksettings.meta XML."""
    # For now, just support full file replacement via edits
    # TODO: implement granular edits if needed
    pass


def build_nm_taskparams_xml(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    """Build taskparams.xml from base + edits (line-preserving XML)."""
    lines = read_lines(base)
    for edit in edits:
        # TODO: implement granular edits
        pass
    text = "".join(lines)
    try:
        ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
    except ET.ParseError as exc:
        raise LucidVError(f"taskparams.xml: invalid XML after edits: {exc}") from exc
    write_lines(out, lines)


def build_nm_behaviours_xml(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    """Build behaviours.xml from base + edits (line-preserving XML)."""
    lines = read_lines(base)
    for edit in edits:
        # TODO: implement granular edits
        pass
    text = "".join(lines)
    try:
        ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
    except ET.ParseError as exc:
        raise LucidVError(f"behaviours.xml: invalid XML after edits: {exc}") from exc
    write_lines(out, lines)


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


def _joaat_hex(name: str) -> str:
    h = 0
    for b in name.lower().encode("ascii"):
        h = (h + b) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    h = (h + (h << 15)) & 0xFFFFFFFF
    return f"hash_{h:08X}"


def _nm_name_matches(existing: str | None, target_name: str) -> bool:
    if not existing:
        return False
    low = existing.strip().lower()
    return low == target_name.lower() or low == _joaat_hex(target_name).lower()


_NM_PARAM_TYPES = {
    "float": "CNmParameterFloat",
    "int": "CNmParameterInt",
    "bool": "CNmParameterBool",
    "string": "CNmParameterString",
    "vec3": "CNmParameterVector",
}


_NM_HASH_MAP_CACHE: dict[str, str] | None = None


def _build_nm_hash_map() -> dict[str, str]:
    """Build JOAAT hash -> plain name dictionary from vanilla Rockstar XML files."""
    global _NM_HASH_MAP_CACHE
    if _NM_HASH_MAP_CACHE is not None:
        return _NM_HASH_MAP_CACHE

    hmap: dict[str, str] = {}

    def add(name: str | None) -> None:
        if name:
            s = name.strip()
            if s:
                hmap[_joaat_hex(s).lower()] = s

    beh_path = VANILLA / "common.rpf/data/naturalmotion/behaviours.xml"
    if beh_path.is_file():
        beh_tree = ET.parse(beh_path)
        for b in beh_tree.findall(".//behaviors/Item"):
            add(b.findtext("name"))
            for p in b.findall("./params/Item"):
                add(p.findtext("name"))
                add(p.findtext("init"))

    tm_path = VANILLA / "common.rpf/data/naturalmotion/taskmessages.xml"
    if tm_path.is_file():
        for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", tm_path.read_text(encoding="utf-8", errors="ignore")):
            add(tok)

    wep_path = VANILLA / "update.rpf/common/data/ai/weapons.meta"
    if wep_path.is_file():
        for m in re.findall(r"<NmShotTuningSet>([^<]+)</NmShotTuningSet>", wep_path.read_text(encoding="utf-8", errors="ignore")):
            add(m)

    # Standard RAGE task names, reset param, and two-letter NM body masks
    for extra in (
        "CGrabHelper", "CTaskNMControl", "CTaskNMBehaviour", "CTaskNMBalance", "CTaskNMBrace",
        "CTaskNMBuoyancy", "CTaskNMDraggingToSafety", "CTaskNMDrunk", "CTaskNMElectrocute",
        "CTaskNMExplosion", "CTaskNMFlinch", "CTaskNMHighFall", "CTaskNMInjuredOnGround",
        "CTaskNMJumpRollFromRoadVehicle", "CTaskNMOnFire", "CTaskNMPrototype", "CTaskNMRiverRapids",
        "CTaskNMShot", "CTaskNMSimple", "CTaskNMThroughWindscreen", "CTaskRageRagdoll",
        "AutomaticMG", "BAT_FRONT", "BAT_SMASH", "HAMMER_FACE", "HAMMER_TOWN",
        "KICK_STANDING", "Knife", "PRONE_BOOSTER_SHOT", "PUNCH_STANDING",
        "reset", "default", "start", "stop", "mask",
    ):
        add(extra)
    alpha = "abcdefghijklmnopqrstuvwxyz"
    for a in alpha:
        for b in alpha:
            add(a + b)

    _NM_HASH_MAP_CACHE = hmap
    return hmap


def _dehash_physicstasks_tree(root: ET.Element) -> None:
    """Resolve OpenRAGE hash_XXXXXXXX tokens in Name, CNmParameterString Value, and WeaponSets keys."""
    hmap = _build_nm_hash_map()
    hash_re = re.compile(r"^hash_[0-9A-Fa-f]{8}$")

    for el in root.iter():
        if el.tag in ("Name", "Id") and el.text:
            tok = el.text.strip()
            if hash_re.match(tok):
                resolved = hmap.get(tok.lower())
                if resolved:
                    el.text = resolved
        elif el.tag == "Item" and el.attrib.get("type") == "CNmParameterString":
            vel = el.find("Value")
            if vel is not None and vel.text:
                tok = vel.text.strip()
                if hash_re.match(tok):
                    resolved = hmap.get(tok.lower())
                    if resolved:
                        vel.text = resolved
        if "key" in el.attrib:
            tok = el.attrib["key"].strip()
            if hash_re.match(tok):
                resolved = hmap.get(tok.lower())
                if resolved:
                    el.set("key", resolved)


def _apply_nm_message_edit(tunable_el: ET.Element, edit: dict[str, Any]) -> None:
    block_path = edit.get("block")
    msg_name = edit.get("message")
    params = edit.get("params")
    if not block_path or not msg_name or not isinstance(params, dict):
        raise LucidVError(
            f"physicstasks_xml nm_message requires block, message, params dict: {edit}"
        )
    segs = block_path.split("/")
    if len(segs) == 2 and segs[0] in ("WeaponSets", "ActionSets"):
        set_group, ws_key = segs[0], segs[1]
        sets_el = tunable_el.find(f"{set_group}/sets")
        block_el = None
        if sets_el is not None:
            for item in sets_el.findall("Item"):
                if _nm_name_matches(item.attrib.get("key"), ws_key):
                    block_el = item
                    break
        if block_el is None and set_group == "ActionSets" and sets_el is not None and edit.get("create"):
            block_el = ET.SubElement(sets_el, "Item", {"type": "CNmTuningSet", "key": ws_key})
            id_el = ET.SubElement(block_el, "Id")
            id_el.text = ws_key
            ET.SubElement(block_el, "Priority", {"value": str(edit.get("priority", 40))})
            ET.SubElement(block_el, "Enabled", {"value": "true"})
            ET.SubElement(block_el, "Messages")
        if block_el is None:
            raise LucidVError(
                f"physicstasks_xml: {set_group} '{ws_key}' not found in {tunable_el.attrib.get('type')}"
            )
    else:
        block_el = tunable_el
        for seg in segs:
            block_el = block_el.find(seg)
            if block_el is None:
                raise LucidVError(
                    f"physicstasks_xml: block '{block_path}' not found in {tunable_el.attrib.get('type')}"
                )
    messages_el = block_el.find("Messages")
    if messages_el is None:
        messages_el = ET.SubElement(block_el, "Messages")

    msg_el = None
    for item in messages_el.findall("Item"):
        if _nm_name_matches(item.findtext("Name"), msg_name):
            msg_el = item
            break
    if msg_el is None:
        msg_el = ET.SubElement(messages_el, "Item", {"type": "CNmMessage"})
        name_el = ET.SubElement(msg_el, "Name")
        name_el.text = msg_name
        ET.SubElement(msg_el, "Params")

    params_el = msg_el.find("Params")
    if params_el is None:
        params_el = ET.SubElement(msg_el, "Params")

    for pname, spec in params.items():
        if not isinstance(spec, dict) or "type" not in spec or "value" not in spec:
            raise LucidVError(
                f"physicstasks_xml: param '{pname}' must be {{type, value}}: {spec}"
            )
        ptype = _NM_PARAM_TYPES.get(spec["type"])
        if not ptype:
            raise LucidVError(f"physicstasks_xml: unsupported param type '{spec['type']}' for {pname}")
        val = spec["value"]
        val_str = ("true" if val else "false") if isinstance(val, bool) else str(val)

        pel = None
        for item in params_el.findall("Item"):
            if _nm_name_matches(item.findtext("Name"), pname):
                pel = item
                break
        if pel is None:
            pel = ET.SubElement(params_el, "Item", {"type": ptype})
            nel = ET.SubElement(pel, "Name")
            nel.text = pname
            vel = ET.SubElement(pel, "Value")
        else:
            vel = pel.find("Value")
            if vel is None:
                vel = ET.SubElement(pel, "Value")

        if ptype == "CNmParameterString":
            vel.attrib.pop("value", None)
            vel.text = val_str
        elif ptype == "CNmParameterVector":
            if not isinstance(val, (list, tuple)) or len(val) != 3:
                raise LucidVError(f"physicstasks_xml: vec3 param '{pname}' requires [x, y, z]: {val}")
            vel.text = None
            vel.attrib.clear()
            vel.set("x", str(float(val[0])))
            vel.set("y", str(float(val[1])))
            vel.set("z", str(float(val[2])))
        else:
            vel.text = None
            vel.set("value", val_str)


def build_nm_rig_xml(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    """Patch joint muscle/stiffness/damping fields in common.rpf/data/naturalmotion/fred*.xml & wilma*.xml."""
    tree = ET.parse(base)
    root = tree.getroot()
    joints_by_name: dict[str, ET.Element] = {}
    for el in root:
        if el.tag in ("threedof", "onedof") and "name" in el.attrib:
            joints_by_name[el.attrib["name"]] = el

    for edit in edits:
        joints = edit.get("joints")
        fields = edit.get("fields")
        if not joints or not isinstance(fields, dict):
            raise LucidVError(f"nm_rig_xml edit requires joints list/glob and fields dict: {edit}")
        patterns = joints if isinstance(joints, list) else [str(joints)]
        matched = [
            jn for jn in joints_by_name
            if any(fnmatch.fnmatchcase(jn, pat) for pat in patterns)
        ]
        if not matched:
            raise LucidVError(f"nm_rig_xml: no joints matched {patterns} in {base.name}")
        for jn in matched:
            jel = joints_by_name[jn]
            for tag, val in fields.items():
                fel = jel.find(tag)
                if fel is None:
                    raise LucidVError(f"nm_rig_xml: tag '{tag}' not found in joint '{jn}' ({base.name})")
                fel.text = str(val)

    out.parent.mkdir(parents=True, exist_ok=True)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    ET.fromstring(xml_bytes)
    out.write_bytes(xml_bytes + b"\n")


def apply_materials_dat_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Line-preserving edit of a numeric column (0-based token index) in materials.dat rows."""
    materials = edit.get("materials")
    col = edit.get("column")
    if not materials or col is None or "value" not in edit:
        raise LucidVError(f"materials_dat edit requires materials, column, value: {edit}")
    wanted = set(materials) if isinstance(materials, list) else {str(materials)}
    col_idx = int(col)
    new_val = str(edit["value"])
    matched: set[str] = set()

    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        tokens = list(re.finditer(r"\S+", line))
        if len(tokens) <= col_idx:
            continue
        mat_name = tokens[0].group(0)
        if mat_name in wanted:
            tok = tokens[col_idx]
            lines[i] = line[:tok.start()] + new_val + line[tok.end():]
            matched.add(mat_name)

    missing = wanted - matched
    if missing:
        raise LucidVError(f"materials_dat: materials not found: {sorted(missing)}")


def apply_weapons_meta_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Line-preserving edit of scalar <Tag value="..."/> fields inside CWeaponInfo blocks."""
    weapons = edit.get("weapons")
    tag = edit.get("tag")
    op = edit.get("op", "set")
    if not weapons or not tag or "value" not in edit:
        raise LucidVError(f"weapons_meta edit requires weapons, tag, value: {edit}")
    wanted = set(weapons) if isinstance(weapons, list) else {str(weapons)}
    val_num = float(edit["value"])
    item_open = re.compile(r'<Item\s+type="CWeaponInfo">')
    name_re = re.compile(r'<Name>([^<]+)</Name>')
    tag_re = re.compile(rf'^(\s*<{re.escape(tag)}\s+value=")([^"]+)("\s*/>)(\r?\n?)$')

    in_weapon = False
    depth = 0
    cur_name: str | None = None
    matched: set[str] = set()

    for i, line in enumerate(lines):
        if not in_weapon:
            if item_open.search(line):
                in_weapon = True
                depth = 1
                cur_name = None
            continue

        # Track nested <Item ...> / </Item> depth inside CWeaponInfo
        depth += len(re.findall(r'<Item(?:\s+[^>]*)?>', line)) - len(re.findall(r'<Item(?:\s+[^>]*)?/>', line))
        depth -= len(re.findall(r'</Item>', line))

        if cur_name is None and depth == 1:
            nm = name_re.search(line)
            if nm:
                cur_name = nm.group(1).strip()

        if cur_name in wanted and depth == 1:
            m = tag_re.match(line)
            if m:
                old_v = float(m.group(2))
                new_v = old_v * val_num if op == "scale" else val_num
                lines[i] = f"{m.group(1)}{new_v:.6f}{m.group(3)}{m.group(4)}"
                matched.add(cur_name)

        if depth <= 0:
            in_weapon = False
            cur_name = None

    missing = wanted - matched
    if missing:
        raise LucidVError(f"weapons_meta: tag '{tag}' not updated for weapons: {sorted(missing)}")


def build_physicstasks_xml(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    tree = ET.parse(base)
    root = tree.getroot()
    _dehash_physicstasks_tree(root)
    tunables_by_type: dict[str, ET.Element] = {}
    for item in root.findall("./Tunables/Item"):
        t = item.attrib.get("type")
        if t:
            tunables_by_type[t] = item

    for edit in edits:
        tunable_name = edit.get("tunable")
        if not tunable_name:
            raise LucidVError(f"physicstasks_xml edit requires tunable: {edit}")
        node = tunables_by_type.get(tunable_name)
        if node is None:
            raise LucidVError(f"physicstasks_xml: tunable not found: {tunable_name}")

        if edit.get("op") == "nm_message":
            _apply_nm_message_edit(node, edit)
            continue

        field_name = edit.get("field")
        if not field_name or "value" not in edit:
            raise LucidVError(f"physicstasks_xml edit requires field and value: {edit}")
        struct_name = edit.get("struct")
        parent = node
        if struct_name:
            segs = struct_name.split("/")
            if len(segs) == 2 and segs[0] in ("WeaponSets", "ActionSets"):
                set_group, ws_key = segs[0], segs[1]
                sets_el = node.find(f"{set_group}/sets")
                parent = None
                if sets_el is not None:
                    for item in sets_el.findall("Item"):
                        if _nm_name_matches(item.attrib.get("key"), ws_key):
                            parent = item
                            break
                if parent is None:
                    raise LucidVError(
                        f"physicstasks_xml: {set_group} '{ws_key}' not found in {tunable_name}"
                    )
            else:
                for seg in segs:
                    parent = parent.find(seg)
                    if parent is None:
                        raise LucidVError(
                            f"physicstasks_xml: struct '{struct_name}' not found in {tunable_name}"
                        )
        field_el = parent.find(field_name)
        if field_el is None or "value" not in field_el.attrib:
            raise LucidVError(
                f"physicstasks_xml: value field '{field_name}' not found in {tunable_name}"
                + (f".{struct_name}" if struct_name else "")
            )
        val = edit["value"]
        if isinstance(val, bool):
            val_str = "true" if val else "false"
        else:
            val_str = str(val)
        field_el.set("value", val_str)

    out.parent.mkdir(parents=True, exist_ok=True)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    ET.fromstring(xml_bytes)
    out.write_bytes(xml_bytes + b"\n")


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
        is_new = target.get("new_file", False)
        out = src_path(target)
        edits = by_file[rel]
        
        if is_new:
            # New file without vanilla base - verify it exists in src/
            src_file = REPO / "src" / rel
            if not src_file.exists():
                raise LucidVError(f"New file source not found: {src_file}")
            # File already in src/, nothing to build
            out = src_file
        else:
            vanilla = vanilla_path(target)
            base = base_path(target)
            if not vanilla.exists():
                raise LucidVError(f"Vanilla file not found: {vanilla}\nRun: python3 scripts/extract_vanilla.py")
            if not base.exists():
                raise LucidVError(
                    f"Build base file not found: {base}\nRun: python3 scripts/extract_vanilla.py"
                )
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
            elif target["kind"] == "pedhealth_meta":
                lines = read_lines(base)
                for edit in edits:
                    apply_pedhealth_edit(lines, edit)
                text = "".join(lines)
                try:
                    ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
                except ET.ParseError as exc:
                    raise LucidVError(f"pedhealth.meta: invalid XML after edits: {exc}") from exc
                write_lines(out, lines)
            elif target["kind"] == "action_results_meta":
                lines = read_lines(base)
                for edit in edits:
                    apply_action_results_edit(lines, edit)
                text = "".join(lines)
                try:
                    ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
                except ET.ParseError as exc:
                    raise LucidVError(f"results.meta: invalid XML after edits: {exc}") from exc
                write_lines(out, lines)
            elif target["kind"] == "action_definitions_meta":
                lines = read_lines(base)
                for edit in edits:
                    apply_action_definitions_edit(lines, edit)
                text = "".join(lines)
                try:
                    ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
                except ET.ParseError as exc:
                    raise LucidVError(f"definitions.meta: invalid XML after edits: {exc}") from exc
                write_lines(out, lines)
            elif target["kind"] == "pediksettings_meta":
                lines = read_lines(base)
                for edit in edits:
                    apply_pediksettings_edit(lines, edit)
                text = "".join(lines)
                try:
                    ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
                except ET.ParseError as exc:
                    raise LucidVError(f"pediksettings.meta: invalid XML after edits: {exc}") from exc
                write_lines(out, lines)
            elif target["kind"] == "nm_taskparams_xml":
                build_nm_taskparams_xml(base, edits, out)
            elif target["kind"] == "nm_behaviours_xml":
                build_nm_behaviours_xml(base, edits, out)
            elif target["kind"] == "iksolvers_ymt":
                # Binary YMT file - copy as-is (no patching support yet)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(base, out)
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
            elif target["kind"] == "physicstasks_xml":
                build_physicstasks_xml(base, edits, out)
            elif target["kind"] == "nm_rig_xml":
                build_nm_rig_xml(base, edits, out)
            elif target["kind"] == "weapons_meta":
                lines = read_lines(base)
                for edit in edits:
                    apply_weapons_meta_edit(lines, edit)
                text = "".join(lines)
                try:
                    ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
                except ET.ParseError as exc:
                    raise LucidVError(f"weapons.meta: invalid XML after edits: {exc}") from exc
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
                        apply_popcycle_edit(lines, edit)
                    elif target["kind"] == "materials_dat":
                        apply_materials_dat_edit(lines, edit)
                    else:
                        raise LucidVError(f"Unknown target kind: {target['kind']}")
                write_lines(out, lines)
        if is_new:
            # For new files, compare with src file
            src_file = REPO / "src" / rel
            same = sha256_file(out) == sha256_file(src_file)
            summary[rel] = {
                "sha256": sha256_file(out),
                "vanilla_sha256": "",
                "base_sha256": sha256_file(src_file),
                "modified": not same,
            }
        else:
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
