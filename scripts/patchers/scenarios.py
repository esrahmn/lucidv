"""XML patchers for GTA V ambient model sets and scenario definitions.

Covers:
- ``vehiclemodelsets.meta`` & ``ambientpedmodelsets.meta`` (``CAmbientModelSets``)
- ``scenarios.meta`` (``CScenarioInfoManager``)
"""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending

_IDENT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_INT_SCENARIO_FIELDS = frozenset(
    {"SpawnInterval", "MaxNoInRange", "MinNumPassengers", "MaxNumPassengers"}
)
_FLOAT_SCENARIO_FIELDS = frozenset(
    {
        "SpawnProbability",
        "SpawnHistoryRange",
        "TimeTilPedLeaves",
        "ChanceOfRunningTowards",
        "ProbabilityForDriver",
        "ProbabilityForPassengers",
        "ProbabilityForTrailer",
        "Range",
    }
)
_REF_SCENARIO_FIELDS = frozenset(
    {"Models", "BlockedModels", "VehicleModelSet", "VehicleTrailerModelSet"}
)


def _detect_ending(lines: list[str]) -> str:
    for line in lines:
        _body, ending = split_ending(line)
        if ending:
            return ending
    return "\r\n"


def _render_model_item(spec: dict[str, Any], ending: str) -> list[str]:
    if not isinstance(spec, dict):
        raise LucidVError(f"modelsets: model entry must be an object: {spec!r}")
    name = spec.get("name")
    if not isinstance(name, str) or not _IDENT_RE.fullmatch(name):
        raise LucidVError(f"modelsets: invalid model name: {name!r}")
    prob = spec.get("probability", 1.0)
    if isinstance(prob, bool) or not isinstance(prob, (int, float)) or prob <= 0:
        raise LucidVError(f"modelsets: invalid probability for {name!r}: {prob!r}")

    out = [
        f"        <Item>{ending}",
        f"          <Name>{name}</Name>{ending}",
    ]
    variations = spec.get("variations")
    if variations is None:
        out.append(f'          <Variations type="NULL" />{ending}')
    else:
        if not isinstance(variations, dict):
            raise LucidVError(
                f"modelsets: 'variations' for {name!r} must be an object or null"
            )
        c1 = int(variations.get("color1", 0))
        c2 = int(variations.get("color2", c1))
        c3 = int(variations.get("color3", c1))
        c4 = int(variations.get("color4", 156))
        tint = int(variations.get("window_tint", 0))
        colour_combo = int(variations.get("colour_combination", -1))
        livery = int(variations.get("livery", -1))
        mod_kit = int(variations.get("mod_kit", 0))
        extras_mode = str(variations.get("extras", "Either"))
        if extras_mode not in ("Either", "CantUse"):
            raise LucidVError(
                f"modelsets: invalid extras mode {extras_mode!r} (expected 'Either' or 'CantUse')"
            )
        out.extend(
            [
                f'          <Variations type="CAmbientVehicleModelVariations">{ending}',
                f'            <BodyColour1 value="{c1}" />{ending}',
                f'            <BodyColour2 value="{c2}" />{ending}',
                f'            <BodyColour3 value="{c3}" />{ending}',
                f'            <BodyColour4 value="{c4}" />{ending}',
                f'            <WindowTint value="{tint}" />{ending}',
                f'            <ColourCombination value="{colour_combo}" />{ending}',
                f'            <Livery value="{livery}" />{ending}',
                f'            <ModKit value="{mod_kit}" />{ending}',
                f"            <Mods />{ending}",
            ]
        )
        for extra_idx in range(1, 11):
            out.append(
                f"            <Extra{extra_idx}>{extras_mode}</Extra{extra_idx}>{ending}"
            )
        out.append(f"          </Variations>{ending}")

    out.append(f'          <Probability value="{float(prob):.6f}" />{ending}')
    out.append(f"        </Item>{ending}")
    return out


def _find_modelset_span(lines: list[str], set_name: str) -> tuple[int, int] | None:
    target_tag = f"<Name>{set_name}</Name>"
    matches: list[tuple[int, int]] = []
    i = 0
    while i < len(lines):
        if '<Item type="CAmbientModelSet">' in lines[i]:
            start = i
            j = i + 1
            depth = 1
            found_name = False
            while j < len(lines) and depth > 0:
                stripped = lines[j].strip()
                if stripped == target_tag and depth == 1:
                    found_name = True
                if stripped.startswith("<Item") and not stripped.endswith("/>"):
                    depth += 1
                elif stripped == "</Item>":
                    depth -= 1
                j += 1
            if found_name:
                matches.append((start, j))
            i = j
        else:
            i += 1
    if len(matches) > 1:
        raise LucidVError(f"modelsets: model set {set_name!r} matched {len(matches)} times")
    return matches[0] if matches else None


def apply_modelsets_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit ``vehiclemodelsets.meta`` or ``ambientpedmodelsets.meta``.

    Supported ops:
    - ``create_modelset``: append a new ``<Item type="CAmbientModelSet">``
      before ``</ModelSets>``.
    - ``add_models``: append new ``<Item>`` model entries before ``</Models>``
      inside an existing model set.
    """
    op = edit.get("op")
    set_name = edit.get("modelset")
    if not isinstance(set_name, str) or not _IDENT_RE.fullmatch(set_name):
        raise LucidVError(f"modelsets: invalid 'modelset': {set_name!r}")
    models = edit.get("models")
    if not isinstance(models, list) or not models:
        raise LucidVError("modelsets: 'models' must be a non-empty list")

    ending = _detect_ending(lines)
    rendered_models: list[str] = []
    for spec in models:
        rendered_models.extend(_render_model_item(spec, ending))

    if op == "create_modelset":
        if _find_modelset_span(lines, set_name) is not None:
            raise LucidVError(f"modelsets: model set {set_name!r} already exists")
        close_idx = next(
            (i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == "</ModelSets>"),
            None,
        )
        if close_idx is None:
            raise LucidVError("modelsets: missing '</ModelSets>' closing tag")
        block = [
            f'    <Item type="CAmbientModelSet">{ending}',
            f"      <Name>{set_name}</Name>{ending}",
            f"      <Models>{ending}",
            *rendered_models,
            f"      </Models>{ending}",
            f"    </Item>{ending}",
        ]
        lines[close_idx:close_idx] = block
        return

    if op == "add_models":
        span = _find_modelset_span(lines, set_name)
        if span is None:
            raise LucidVError(f"modelsets: model set {set_name!r} not found")
        start, end = span
        close_models = next(
            (i for i in range(end - 1, start, -1) if lines[i].strip() == "</Models>"),
            None,
        )
        if close_models is None:
            raise LucidVError(f"modelsets: {set_name!r} has no '</Models>' closing tag")
        lines[close_models:close_models] = rendered_models
        return

    raise LucidVError(f"modelsets: unsupported op {op!r}")


def _find_scenarios_container(lines: list[str]) -> tuple[int, int]:
    start = next((i for i, l in enumerate(lines) if l.strip() == "<Scenarios>"), None)
    end = next((i for i, l in enumerate(lines) if l.strip() == "</Scenarios>"), None)
    if start is None or end is None or end <= start:
        raise LucidVError("scenarios: missing <Scenarios>...</Scenarios> block")
    return start, end


def _find_scenario_item_span(
    lines: list[str], scenario_name: str, container_start: int, container_end: int
) -> tuple[int, int] | None:
    target_tag = f"<Name>{scenario_name}</Name>"
    matches: list[tuple[int, int]] = []
    i = container_start + 1
    while i < container_end:
        stripped = lines[i].strip()
        if stripped.startswith('<Item type="CScenario') and not stripped.endswith("/>"):
            start = i
            item_indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
            child_indent = item_indent + "  "
            j = i + 1
            depth = 1
            found_name = False
            while j < container_end and depth > 0:
                s = lines[j].strip()
                if (
                    depth == 1
                    and s == target_tag
                    and lines[j][: len(lines[j]) - len(lines[j].lstrip())] == child_indent
                ):
                    found_name = True
                if s.startswith("<Item") and not s.endswith("/>"):
                    depth += 1
                elif s == "</Item>":
                    depth -= 1
                j += 1
            if found_name:
                matches.append((start, j))
            i = j
        else:
            i += 1
    if len(matches) > 1:
        raise LucidVError(
            f"scenarios: scenario {scenario_name!r} matched {len(matches)} times"
        )
    return matches[0] if matches else None


def _apply_scenario_block_updates(
    block: list[str], edit: dict[str, Any], label: str
) -> list[str]:
    out = list(block)
    ending = _detect_ending(out)
    item_indent = out[0][: len(out[0]) - len(out[0].lstrip())]
    child_indent = item_indent + "  "

    # Update top-level ref tags (<Models ref="..." />, <VehicleModelSet ref="..." />, etc.)
    refs = edit.get("refs") or {}
    if not isinstance(refs, dict):
        raise LucidVError(f"scenarios ({label}): 'refs' must be an object")
    for tag, ref_val in refs.items():
        if tag not in _REF_SCENARIO_FIELDS:
            raise LucidVError(f"scenarios ({label}): unsupported ref field {tag!r}")
        if not isinstance(ref_val, str) or not _IDENT_RE.fullmatch(ref_val):
            raise LucidVError(f"scenarios ({label}): invalid ref value {ref_val!r} for {tag}")
        pattern = re.compile(
            rf'^{re.escape(child_indent)}<{re.escape(tag)}\s+ref="[^"]*"\s*/>(\r?\n?)$'
        )
        replaced = 0
        for idx, line in enumerate(out):
            m = pattern.match(line)
            if m:
                out[idx] = f'{child_indent}<{tag} ref="{ref_val}" />{m.group(1)}'
                replaced += 1
        if replaced != 1:
            raise LucidVError(
                f"scenarios ({label}): ref field <{tag}> matched {replaced} times, expected 1"
            )

    # Update top-level scalar value="..." fields
    fields = edit.get("fields") or {}
    if not isinstance(fields, dict):
        raise LucidVError(f"scenarios ({label}): 'fields' must be an object")
    for tag, val in fields.items():
        if tag in _INT_SCENARIO_FIELDS:
            if isinstance(val, bool) or not isinstance(val, int):
                raise LucidVError(f"scenarios ({label}): {tag} expects int, got {val!r}")
            formatted = str(val)
        elif tag in _FLOAT_SCENARIO_FIELDS:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise LucidVError(f"scenarios ({label}): {tag} expects float, got {val!r}")
            formatted = f"{float(val):.6f}"
        else:
            raise LucidVError(f"scenarios ({label}): unsupported scalar field {tag!r}")
        pattern = re.compile(
            rf'^{re.escape(child_indent)}<{re.escape(tag)}\s+value="[^"]*"\s*/>(\r?\n?)$'
        )
        replaced = 0
        for idx, line in enumerate(out):
            m = pattern.match(line)
            if m:
                out[idx] = f'{child_indent}<{tag} value="{formatted}" />{m.group(1)}'
                replaced += 1
        if replaced != 1:
            raise LucidVError(
                f"scenarios ({label}): scalar field <{tag}> matched {replaced} times, expected 1"
            )

    # Update top-level <Flags>...</Flags> or <Flags />
    if "flags" in edit:
        raw_flags = edit["flags"]
        if isinstance(raw_flags, list):
            flag_str = " ".join(str(f).strip() for f in raw_flags if str(f).strip())
        elif isinstance(raw_flags, str):
            flag_str = raw_flags.strip()
        else:
            raise LucidVError(f"scenarios ({label}): 'flags' must be a string or list")
        flag_pat = re.compile(
            rf"^{re.escape(child_indent)}(?:<Flags>[^<]*</Flags>|<Flags\s*/>)(\r?\n?)$"
        )
        replaced = 0
        for idx, line in enumerate(out):
            m = flag_pat.match(line)
            if m:
                if flag_str:
                    out[idx] = f"{child_indent}<Flags>{flag_str}</Flags>{m.group(1)}"
                else:
                    out[idx] = f"{child_indent}<Flags />{m.group(1)}"
                replaced += 1
        if replaced != 1:
            raise LucidVError(
                f"scenarios ({label}): <Flags> matched {replaced} times, expected 1"
            )

    # Optionally clear top-level <Condition ...>...</Condition> to <Condition type="NULL" />
    if edit.get("clear_condition"):
        cond_start = next(
            (
                i
                for i, l in enumerate(out)
                if l.startswith(f"{child_indent}<Condition")
            ),
            None,
        )
        if cond_start is None:
            raise LucidVError(f"scenarios ({label}): missing <Condition> element")
        if out[cond_start].strip().endswith("/>"):
            out[cond_start] = f'{child_indent}<Condition type="NULL" />{ending}'
        else:
            cond_end = next(
                (
                    i
                    for i in range(cond_start + 1, len(out))
                    if out[i].startswith(f"{child_indent}</Condition>")
                ),
                None,
            )
            if cond_end is None:
                raise LucidVError(f"scenarios ({label}): unclosed <Condition> element")
            out[cond_start : cond_end + 1] = [
                f'{child_indent}<Condition type="NULL" />{ending}'
            ]

    return out


def apply_scenarios_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit ``scenarios.meta`` (``CScenarioInfoManager``).

    Supported ops:
    - ``clone_scenario``: clone an existing scenario ``from`` under a new unique
      ``name``, apply ``refs`` / ``fields`` / ``flags`` / ``clear_condition``,
      and insert before ``</Scenarios>``.
    - ``set_fields``: update ``refs`` / ``fields`` / ``flags`` / ``clear_condition``
      on an existing ``scenario``.
    """
    op = edit.get("op")
    c_start, c_end = _find_scenarios_container(lines)

    if op == "clone_scenario":
        src_name = edit.get("from")
        new_name = edit.get("name")
        if not isinstance(src_name, str) or not _IDENT_RE.fullmatch(src_name):
            raise LucidVError(f"scenarios: invalid 'from': {src_name!r}")
        if not isinstance(new_name, str) or not _IDENT_RE.fullmatch(new_name):
            raise LucidVError(f"scenarios: invalid 'name': {new_name!r}")
        if _find_scenario_item_span(lines, new_name, c_start, c_end) is not None:
            raise LucidVError(f"scenarios: scenario {new_name!r} already exists")
        span = _find_scenario_item_span(lines, src_name, c_start, c_end)
        if span is None:
            raise LucidVError(f"scenarios: template scenario {src_name!r} not found")
        block = list(lines[span[0] : span[1]])
        name_pat = re.compile(rf"^(\s*)<Name>{re.escape(src_name)}</Name>(\r?\n?)$")
        renamed = 0
        for idx, line in enumerate(block):
            m = name_pat.match(line)
            if m:
                block[idx] = f"{m.group(1)}<Name>{new_name}</Name>{m.group(2)}"
                renamed += 1
                break
        if renamed != 1:
            raise LucidVError(
                f"scenarios: failed to rename template {src_name!r} to {new_name!r}"
            )
        block = _apply_scenario_block_updates(block, edit, new_name)
        lines[c_end:c_end] = block
        return

    if op == "set_fields":
        name = edit.get("scenario")
        if not isinstance(name, str) or not _IDENT_RE.fullmatch(name):
            raise LucidVError(f"scenarios: invalid 'scenario': {name!r}")
        span = _find_scenario_item_span(lines, name, c_start, c_end)
        if span is None:
            raise LucidVError(f"scenarios: scenario {name!r} not found")
        updated = _apply_scenario_block_updates(lines[span[0] : span[1]], edit, name)
        lines[span[0] : span[1]] = updated
        return

    raise LucidVError(f"scenarios: unsupported op {op!r}")
