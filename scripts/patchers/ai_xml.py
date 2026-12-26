"""Patchers for GTA V AI/ped XML metadata files.

Covers:
- combatbehaviour.meta
- pedperception.meta
- loadouts.meta
- agitatedresponses.meta
"""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending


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
        allow_missing_remove = bool(edit.get("allow_missing_remove", False))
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
                    if allow_missing_remove:
                        continue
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
    """Edit one response state action or reaction parameter in ``agitatedresponses.meta``.

    Supported ops:
    - ``replace_action`` (default): replace one ``CAgitated*`` action inside a response state.
    - ``set_reaction_field``: update a numeric ``<Field value="..." />`` inside a named
      ``<Reactions>/<Item key="...">`` block of a response (e.g. ``Time`` or ``Chances``).
    """
    op = edit.get("op", "replace_action")
    if op not in ("replace_action", "set_reaction_field"):
        raise LucidVError(f"agitatedresponses: unsupported op {op!r}")
    response = edit.get("response")
    if not isinstance(response, str) or not response:
        raise LucidVError(f"agitatedresponses edit requires 'response': {edit}")
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"agitatedresponses expected_count must be positive: {edit}")

    resp_start, resp_end, _resp_indent = _find_direct_keyed_item(
        lines, 0, len(lines) - 1, response, "response"
    )

    if op == "set_reaction_field":
        reaction = edit.get("reaction")
        field = edit.get("field")
        if not isinstance(reaction, str) or not reaction:
            raise LucidVError(f"agitatedresponses set_reaction_field requires 'reaction': {edit}")
        if not isinstance(field, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", field):
            raise LucidVError(f"agitatedresponses set_reaction_field has invalid 'field': {edit}")
        if "value" not in edit or isinstance(edit["value"], bool) or not isinstance(edit["value"], (int, float)):
            raise LucidVError(f"agitatedresponses set_reaction_field requires numeric 'value': {edit}")

        # Find the top-level <Reactions> block belonging directly to this response (min indent)
        cand_starts = [
            (i, len(split_ending(lines[i])[0]) - len(split_ending(lines[i])[0].lstrip()))
            for i in range(resp_start + 1, resp_end)
            if split_ending(lines[i])[0].strip() == "<Reactions>"
        ]
        if not cand_starts:
            raise LucidVError(f"agitatedresponses: response {response!r} has no <Reactions> block")
        min_indent = min(ind for _idx, ind in cand_starts)
        direct_starts = [idx for idx, ind in cand_starts if ind == min_indent]
        if len(direct_starts) != 1:
            raise LucidVError(
                f"agitatedresponses: response {response!r} has {len(direct_starts)} direct <Reactions> blocks"
            )
        r_start = direct_starts[0]
        r_body, _ = split_ending(lines[r_start])
        r_close = r_body[: len(r_body) - len(r_body.lstrip())] + "</Reactions>"
        r_end = next(
            (j for j in range(r_start + 1, resp_end) if split_ending(lines[j])[0].rstrip() == r_close),
            None,
        )
        if r_end is None:
            raise LucidVError(f"agitatedresponses: response {response!r} has unterminated <Reactions>")

        item_start, item_end, _ = _find_direct_keyed_item(
            lines, r_start + 1, r_end - 1, reaction, f"response {response!r} reaction"
        )
        field_re = re.compile(rf'^(\s*<{field}\s+value=")([^"]*)("\s*/>\s*)$')
        hits: list[tuple[int, re.Match[str], str]] = []
        for i in range(item_start + 1, item_end):
            body, ending = split_ending(lines[i])
            m = field_re.match(body)
            if m:
                hits.append((i, m, ending))
        if len(hits) != expected:
            raise LucidVError(
                f"agitatedresponses: {response}.{reaction}.{field} found {len(hits)} times, expected {expected}"
            )
        for i, m, ending in hits:
            existing = m.group(2)
            has_f = existing.endswith("f")
            core = existing[:-1] if has_f else existing
            decimals = len(core.split(".", 1)[1]) if "." in core else 1
            rendered = f"{float(edit['value']):.{decimals}f}" + ("f" if has_f else "")
            lines[i] = f"{m.group(1)}{rendered}{m.group(3)}{ending}"
        return

    state = edit.get("state")
    old_action = edit.get("from")
    new_action = edit.get("to")
    action_re_name = re.compile(r"CAgitated[A-Za-z0-9_]+")
    if not isinstance(state, str) or not state:
        raise LucidVError(f"agitatedresponses edit requires 'state': {edit}")
    if not isinstance(old_action, str) or not action_re_name.fullmatch(old_action):
        raise LucidVError(f"agitatedresponses edit has invalid 'from' action: {edit}")
    if not isinstance(new_action, str) or not action_re_name.fullmatch(new_action):
        raise LucidVError(f"agitatedresponses edit has invalid 'to' action: {edit}")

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


def _section_span(lines: list[str], tag: str, start: int = 0, end: int | None = None) -> tuple[int, int]:
    hi = len(lines) - 1 if end is None else end
    open_tag = f"<{tag}>"
    close_tag = f"</{tag}>"
    starts = [i for i in range(start, hi + 1) if split_ending(lines[i])[0].strip() == open_tag]
    if len(starts) != 1:
        raise LucidVError(f"agitatedtriggers: <{tag}> found {len(starts)} times, expected 1")
    s_i = starts[0]
    body, _ending = split_ending(lines[s_i])
    indent = body[: len(body) - len(body.lstrip())]
    close = indent + close_tag
    for j in range(s_i + 1, hi + 1):
        if split_ending(lines[j])[0].rstrip() == close:
            return s_i, j
    raise LucidVError(f"agitatedtriggers: unterminated <{tag}>")


def _format_trigger_value(raw: Any, existing: str, label: str) -> str:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise LucidVError(f"agitatedtriggers: {label} must be numeric: {raw!r}")
    if "." in existing:
        decimals = len(existing.split(".", 1)[1])
        return f"{float(raw):.{decimals}f}"
    return f"{float(raw):.1f}"


def apply_agitated_triggers_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit reaction timers or set trigger fields in ``agitatedtriggers.meta``.

    Two forms are supported:
    - Reaction timer: ``{"reaction": "Intimidate", "timer": "TimeBeforeInitialReaction", "min": 1.2, "max": 2.5}``
    - Set trigger fields: ``{"set": "Gang", "reaction": "Intimidate", "fields": {"Chances": 0.22, "Distance": 8.5}}``
    """
    set_name = edit.get("set")
    reaction = edit.get("reaction")
    if not isinstance(reaction, str) or not reaction:
        raise LucidVError(f"agitatedtriggers edit requires 'reaction': {edit}")

    if set_name is None:
        timer = edit.get("timer")
        if not isinstance(timer, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", timer):
            raise LucidVError(f"agitatedtriggers reaction edit requires valid 'timer': {edit}")
        if "min" not in edit and "max" not in edit:
            raise LucidVError(f"agitatedtriggers timer edit requires 'min' and/or 'max': {edit}")
        r_start, r_end = _section_span(lines, "Reactions")
        item_start, item_end, _ = _find_direct_keyed_item(
            lines, r_start + 1, r_end - 1, reaction, "reaction"
        )
        t_start, t_end = _section_span(lines, timer, item_start + 1, item_end - 1)
        for bound_key, xml_tag in (("min", "Min"), ("max", "Max")):
            if bound_key not in edit:
                continue
            pat = re.compile(rf'^(\s*<{xml_tag}\s+value=")([^"]*)("\s*/>\s*)$')
            matches = []
            for i in range(t_start + 1, t_end):
                body, ending = split_ending(lines[i])
                m = pat.match(body)
                if m:
                    matches.append((i, m, ending))
            if len(matches) != 1:
                raise LucidVError(
                    f"agitatedtriggers: {reaction}.{timer}.{xml_tag} found {len(matches)} times, expected 1"
                )
            i, m, ending = matches[0]
            formatted = _format_trigger_value(edit[bound_key], m.group(2), f"{reaction}.{timer}.{xml_tag}")
            lines[i] = f"{m.group(1)}{formatted}{m.group(3)}{ending}"
        return

    if not isinstance(set_name, str) or not set_name:
        raise LucidVError(f"agitatedtriggers edit has invalid 'set': {set_name!r}")
    fields = edit.get("fields")
    if not isinstance(fields, dict) or not fields:
        raise LucidVError(f"agitatedtriggers set edit requires non-empty 'fields': {edit}")
    for tag in fields:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(tag)):
            raise LucidVError(f"agitatedtriggers: invalid field name {tag!r}")

    s_start, s_end = _section_span(lines, "Sets")
    set_start, set_end, _ = _find_direct_keyed_item(lines, s_start + 1, s_end - 1, set_name, "set")
    tr_start, tr_end = _section_span(lines, "Triggers", set_start + 1, set_end - 1)

    matched_blocks: list[tuple[int, int]] = []
    i = tr_start + 1
    while i < tr_end:
        body, _ending = split_ending(lines[i])
        if body.strip() == "<Item>":
            b_start, b_end, _ = _item_block_span(lines, i)
            if any(
                split_ending(lines[k])[0].strip() == f"<Reaction>{reaction}</Reaction>"
                for k in range(b_start + 1, b_end)
            ):
                matched_blocks.append((b_start, b_end))
            i = b_end + 1
        else:
            i += 1

    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"agitatedtriggers expected_count must be positive: {edit}")
    if len(matched_blocks) != expected:
        raise LucidVError(
            f"agitatedtriggers: set {set_name!r} reaction {reaction!r} found "
            f"{len(matched_blocks)} triggers, expected {expected}"
        )

    for b_start, b_end in matched_blocks:
        for tag, val in fields.items():
            pat = re.compile(rf'^(\s*<{tag}\s+value=")([^"]*)("\s*/>\s*)$')
            hits = []
            for k in range(b_start + 1, b_end):
                body, ending = split_ending(lines[k])
                m = pat.match(body)
                if m:
                    hits.append((k, m, ending))
            if len(hits) != 1:
                raise LucidVError(
                    f"agitatedtriggers: set {set_name!r} reaction {reaction!r} field {tag!r} "
                    f"found {len(hits)} times, expected 1"
                )
            k, m, ending = hits[0]
            formatted = _format_trigger_value(val, m.group(2), f"{set_name}.{reaction}.{tag}")
            lines[k] = f"{m.group(1)}{formatted}{m.group(3)}{ending}"


def apply_weapons_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit fields on one ``<Item type="CWeaponInfo">`` block in ``weapons.meta``.

    Supports replacing numeric/scalar child elements (``<Tag value="..." />`` or
    ``<Tag>value</Tag>``) while preserving formatting, precision, and line endings.
    """
    weapon = edit.get("weapon")
    fields = edit.get("fields")
    if not isinstance(weapon, str) or not re.fullmatch(r"WEAPON_[A-Z0-9_]+", weapon):
        raise LucidVError(f"weapons edit requires valid 'weapon': {edit}")
    if not isinstance(fields, dict) or not fields:
        raise LucidVError(f"weapons edit requires non-empty 'fields': {edit}")
    expected = edit.get("expected_count", 1)
    if not isinstance(expected, int) or expected < 1:
        raise LucidVError(f"weapons expected_count must be positive: {edit}")

    for tag in fields:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", str(tag)):
            raise LucidVError(f"weapons: invalid field name {tag!r}")
        if tag == "Name":
            raise LucidVError("weapons: 'Name' cannot be edited via fields")

    open_re = re.compile(r'^(\s*)<Item type="CWeaponInfo">\s*$')
    name_line = f"<Name>{weapon}</Name>"
    matched_blocks: list[tuple[int, int, str]] = []
    i = 0
    n = len(lines)
    while i < n:
        body, _ending = split_ending(lines[i])
        if open_re.match(body):
            b_start, b_end, indent = _item_block_span(lines, i)
            field_indent = indent + "  "
            found_name = False
            for k in range(b_start + 1, min(b_start + 8, b_end)):
                kb, _ = split_ending(lines[k])
                if kb.strip() == name_line:
                    found_name = True
                    break
            if found_name:
                matched_blocks.append((b_start, b_end, field_indent))
            i = b_end + 1
        else:
            i += 1

    if len(matched_blocks) != expected:
        raise LucidVError(
            f"weapons: CWeaponInfo {weapon!r} found {len(matched_blocks)} times, expected {expected}"
        )

    for b_start, b_end, _field_indent in matched_blocks:
        for tag, raw_val in fields.items():
            val_re = re.compile(rf'^(\s*<{tag}\s+value=")([^"]*)("\s*/>\s*)$')
            txt_re = re.compile(rf"^(\s*<{tag}>)([^<]*)(</{tag}>\s*)$")
            hits: list[tuple[int, re.Match[str], bool, str]] = []
            for k in range(b_start + 1, b_end):
                kb, ending = split_ending(lines[k])
                m = val_re.match(kb)
                if m:
                    hits.append((k, m, True, ending))
                    continue
                m = txt_re.match(kb)
                if m:
                    hits.append((k, m, False, ending))
            if len(hits) != 1:
                raise LucidVError(
                    f"weapons: {weapon}.{tag} found {len(hits)} times, expected 1"
                )
            k, m, is_attr, ending = hits[0]
            if is_attr and isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
                existing = m.group(2)
                if "." in existing:
                    decimals = len(existing.split(".", 1)[1])
                    rendered = f"{float(raw_val):.{decimals}f}"
                else:
                    rendered = str(int(raw_val)) if isinstance(raw_val, int) else f"{float(raw_val):.6f}"
            else:
                rendered = str(raw_val).strip()
                if not rendered or "<" in rendered or ">" in rendered:
                    raise LucidVError(f"weapons: invalid value for {weapon}.{tag}: {raw_val!r}")
            lines[k] = f"{m.group(1)}{rendered}{m.group(3)}{ending}"
