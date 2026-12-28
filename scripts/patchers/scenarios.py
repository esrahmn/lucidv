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


_ALLOWED_MOD_TYPES = frozenset(
    {
        "VMT_BONNET",
        "VMT_BUMPER_F",
        "VMT_BUMPER_R",
        "VMT_CHASSIS",
        "VMT_EXHAUST",
        "VMT_GRILL",
        "VMT_ROOF",
        "VMT_SKIRT",
        "VMT_SPOILER",
        "VMT_SUSPENSION",
        "VMT_WHEELS",
        "VMT_WING_L",
        "VMT_WING_R",
    }
)
_EXTRA_MODES = ("Either", "CantUse")


def _as_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LucidVError(f"modelsets: {label} must be an integer, got {value!r}")
    return value


def _validate_probability(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise LucidVError(f"modelsets: invalid probability for {name!r}: {value!r}")
    return float(value)


def _render_mods_block(
    mods_raw: Any, mods_indent: str, ending: str
) -> list[str]:
    if mods_raw is None:
        mods_raw = []
    if not isinstance(mods_raw, list):
        raise LucidVError("modelsets: 'variations.mods' must be a list")
    if not mods_raw:
        return [f"{mods_indent}<Mods />{ending}"]
    item_indent = mods_indent + "  "
    field_indent = item_indent + "  "
    out = [f"{mods_indent}<Mods>{ending}"]
    for idx, spec in enumerate(mods_raw):
        if not isinstance(spec, dict):
            raise LucidVError(f"modelsets: variations.mods[{idx}] must be an object")
        mod_type = spec.get("type")
        if not isinstance(mod_type, str) or mod_type not in _ALLOWED_MOD_TYPES:
            raise LucidVError(
                f"modelsets: variations.mods[{idx}].type invalid: {mod_type!r}"
            )
        mod_index = _as_int(
            spec.get("index", 0), f"variations.mods[{idx}].index"
        )
        if mod_index < 0:
            raise LucidVError(
                f"modelsets: variations.mods[{idx}].index must be >= 0"
            )
        out.extend(
            [
                f"{item_indent}<Item>{ending}",
                f"{field_indent}<ModType>{mod_type}</ModType>{ending}",
                f'{field_indent}<ModIndex value="{mod_index}" />{ending}',
                f"{item_indent}</Item>{ending}",
            ]
        )
    out.append(f"{mods_indent}</Mods>{ending}")
    return out


def _render_extra_modes(raw: Any) -> list[str]:
    if isinstance(raw, str):
        if raw not in _EXTRA_MODES:
            raise LucidVError(
                f"modelsets: invalid extras mode {raw!r} (expected 'Either' or 'CantUse')"
            )
        return [raw] * 10
    if isinstance(raw, dict):
        modes = ["Either"] * 10
        for key, value in raw.items():
            if isinstance(key, str):
                if key.startswith("extra"):
                    key = key[5:]
                if not key.isdigit():
                    raise LucidVError(f"modelsets: invalid extras key {key!r}")
                extra_num = int(key)
            else:
                extra_num = _as_int(key, "extras key")
            if not (1 <= extra_num <= 10):
                raise LucidVError(
                    f"modelsets: extras key {extra_num} out of range (1..10)"
                )
            if not isinstance(value, str) or value not in _EXTRA_MODES:
                raise LucidVError(
                    f"modelsets: invalid extras mode for extra {extra_num}: {value!r}"
                )
            modes[extra_num - 1] = value
        return modes
    raise LucidVError(
        "modelsets: 'variations.extras' must be 'Either'/'CantUse' or an object"
    )


def _render_variations_block(
    variations: Any, variations_indent: str, ending: str
) -> list[str]:
    if variations is None:
        return [f'{variations_indent}<Variations type="NULL" />{ending}']
    if not isinstance(variations, dict):
        raise LucidVError(
            "modelsets: 'variations' must be an object or null"
        )
    inner = variations_indent + "  "
    c1 = _as_int(variations.get("color1", 0), "variations.color1")
    c2 = _as_int(variations.get("color2", c1), "variations.color2")
    c3 = _as_int(variations.get("color3", c1), "variations.color3")
    c4 = _as_int(variations.get("color4", 156), "variations.color4")
    tint = _as_int(variations.get("window_tint", 0), "variations.window_tint")
    colour_combo = _as_int(
        variations.get("colour_combination", -1), "variations.colour_combination"
    )
    livery = _as_int(variations.get("livery", -1), "variations.livery")
    mod_kit = _as_int(variations.get("mod_kit", 0), "variations.mod_kit")
    extras = _render_extra_modes(variations.get("extras", "Either"))
    out = [
        f'{variations_indent}<Variations type="CAmbientVehicleModelVariations">{ending}',
        f'{inner}<BodyColour1 value="{c1}" />{ending}',
        f'{inner}<BodyColour2 value="{c2}" />{ending}',
        f'{inner}<BodyColour3 value="{c3}" />{ending}',
        f'{inner}<BodyColour4 value="{c4}" />{ending}',
        f'{inner}<WindowTint value="{tint}" />{ending}',
        f'{inner}<ColourCombination value="{colour_combo}" />{ending}',
        f'{inner}<Livery value="{livery}" />{ending}',
        f'{inner}<ModKit value="{mod_kit}" />{ending}',
    ]
    out.extend(
        _render_mods_block(variations.get("mods"), inner, ending)
    )
    for extra_idx, mode in enumerate(extras, 1):
        out.append(f"{inner}<Extra{extra_idx}>{mode}</Extra{extra_idx}>{ending}")
    out.append(f"{variations_indent}</Variations>{ending}")
    return out


def _render_model_item(
    spec: dict[str, Any], ending: str, item_indent: str = "        "
) -> list[str]:
    if not isinstance(spec, dict):
        raise LucidVError(f"modelsets: model entry must be an object: {spec!r}")
    name = spec.get("name")
    if not isinstance(name, str) or not _IDENT_RE.fullmatch(name):
        raise LucidVError(f"modelsets: invalid model name: {name!r}")
    prob = _validate_probability(spec.get("probability", 1.0), name)
    child_indent = item_indent + "  "
    out = [
        f"{item_indent}<Item>{ending}",
        f"{child_indent}<Name>{name}</Name>{ending}",
    ]
    out.extend(
        _render_variations_block(spec.get("variations"), child_indent, ending)
    )
    out.append(f'{child_indent}<Probability value="{prob:.6f}" />{ending}')
    out.append(f"{item_indent}</Item>{ending}")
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


def _find_model_item_spans(lines: list[str], set_start: int, set_end: int) -> list[dict[str, Any]]:
    models_open = next(
        (i for i in range(set_start + 1, set_end) if lines[i].strip() == "<Models>"),
        None,
    )
    if models_open is None:
        raise LucidVError("modelsets: model set missing '<Models>' opening tag")
    models_close = next(
        (i for i in range(models_open + 1, set_end) if lines[i].strip() == "</Models>"),
        None,
    )
    if models_close is None:
        raise LucidVError("modelsets: model set missing '</Models>' closing tag")

    raw_items: list[dict[str, Any]] = []
    depth = 0
    item_start: int | None = None
    item_indent = ""
    for idx in range(models_open + 1, models_close):
        stripped = lines[idx].strip()
        if depth == 0:
            if stripped == "<Item>" or (stripped.startswith("<Item ") and not stripped.endswith("/>")):
                item_start = idx
                item_indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
                depth = 1
        else:
            if stripped == "<Item>" or (stripped.startswith("<Item ") and not stripped.endswith("/>")):
                depth += 1
            elif stripped == "</Item>":
                depth -= 1
                if depth == 0:
                    assert item_start is not None
                    raw_items.append(
                        {"start": item_start, "end": idx, "indent": item_indent}
                    )
                    item_start = None
    if depth != 0:
        raise LucidVError("modelsets: unclosed model <Item> block")

    entries: list[dict[str, Any]] = []
    for rec in raw_items:
        start, end = rec["start"], rec["end"]
        name: str | None = None
        prob_idx: int | None = None
        var_start: int | None = None
        var_end: int | None = None
        var_indent: str | None = None
        for idx in range(start + 1, end):
            body, _ = split_ending(lines[idx])
            stripped = body.strip()
            if name is None and stripped.startswith("<Name>") and stripped.endswith("</Name>"):
                name = stripped[6:-7].strip()
            elif prob_idx is None and stripped.startswith("<Probability") and stripped.endswith("/>"):
                prob_idx = idx
            elif var_start is None and stripped.startswith("<Variations"):
                var_start = idx
                var_indent = body[: len(body) - len(body.lstrip())]
                if stripped.endswith("/>"):
                    var_end = idx
                else:
                    for close_i in range(idx + 1, end):
                        if lines[close_i].strip() == "</Variations>":
                            var_end = close_i
                            break
                    if var_end is None:
                        raise LucidVError("modelsets: unclosed <Variations> block")
        if name is None:
            raise LucidVError("modelsets: model item missing <Name>")
        if prob_idx is None:
            raise LucidVError(f"modelsets: model {name!r} missing <Probability>")
        if var_start is None or var_end is None:
            raise LucidVError(f"modelsets: model {name!r} missing <Variations>")
        entries.append(
            {
                "start": start,
                "end": end,
                "indent": rec["indent"],
                "name": name,
                "prob_idx": prob_idx,
                "var_start": var_start,
                "var_end": var_end,
                "var_indent": var_indent,
            }
        )
    return entries


def _select_model_entry(
    entries: list[dict[str, Any]],
    modelset: str,
    model: str,
    occurrence: Any,
) -> dict[str, Any]:
    matches = [rec for rec in entries if rec["name"] == model]
    if not matches:
        raise LucidVError(
            f"modelsets: model {model!r} not found in set {modelset!r}"
        )
    if occurrence is None:
        if len(matches) > 1:
            raise LucidVError(
                f"modelsets: model {model!r} appears {len(matches)} times in set "
                f"{modelset!r}; specify 'occurrence' (1-based)"
            )
        return matches[0]
    occ = _as_int(occurrence, "occurrence")
    if occ < 1 or occ > len(matches):
        raise LucidVError(
            f"modelsets: occurrence {occ} out of range for model {model!r} "
            f"in set {modelset!r} (1..{len(matches)})"
        )
    return matches[occ - 1]


def apply_modelsets_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit ``vehiclemodelsets.meta`` or ``ambientpedmodelsets.meta``.

    Supported ops:
    - ``create_modelset``: append a new ``<Item type="CAmbientModelSet">``
      before ``</ModelSets>``.
    - ``add_models``: append new ``<Item>`` model entries before ``</Models>``
      inside an existing model set.
    - ``set_model_fields``: update ``probability`` and/or replace
      ``variations`` on an existing model entry (selected by ``model`` plus
      optional 1-based ``occurrence`` when names repeat).
    - ``remove_models``: remove existing model entries (list of names removes
      every matching entry; ``{"name": ..., "occurrence": n}`` removes one).
    - ``clone_modelset``: copy an existing model set to a new unique name.
    """
    op = edit.get("op")
    if op not in (
        "create_modelset",
        "add_models",
        "set_model_fields",
        "remove_models",
        "clone_modelset",
    ):
        raise LucidVError(f"modelsets: unsupported op {op!r}")

    if op == "clone_modelset":
        source = edit.get("from")
        new_name = edit.get("modelset")
        if not isinstance(source, str) or not _IDENT_RE.fullmatch(source):
            raise LucidVError(f"modelsets: invalid 'from': {source!r}")
        if not isinstance(new_name, str) or not _IDENT_RE.fullmatch(new_name):
            raise LucidVError(f"modelsets: invalid 'modelset': {new_name!r}")
        src_span = _find_modelset_span(lines, source)
        if src_span is None:
            raise LucidVError(f"modelsets: model set {source!r} not found")
        if _find_modelset_span(lines, new_name) is not None:
            raise LucidVError(f"modelsets: model set {new_name!r} already exists")
        close_idx = next(
            (i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == "</ModelSets>"),
            None,
        )
        if close_idx is None:
            raise LucidVError("modelsets: missing '</ModelSets>' closing tag")
        block = list(lines[src_span[0] : src_span[1]])
        models_line = next(
            (i for i, line in enumerate(block) if line.strip() == "<Models>"),
            len(block),
        )
        renamed = False
        for i in range(1, models_line):
            body, ending = split_ending(block[i])
            m = re.match(r"^(\s*)<Name>([^<]+)</Name>\s*$", body)
            if m and m.group(2).strip() == source:
                block[i] = f"{m.group(1)}<Name>{new_name}</Name>{ending}"
                renamed = True
                break
        if not renamed:
            raise LucidVError(
                f"modelsets: failed to rename cloned set {source!r} to {new_name!r}"
            )
        lines[close_idx:close_idx] = block
        return

    set_name = edit.get("modelset")
    if not isinstance(set_name, str) or not _IDENT_RE.fullmatch(set_name):
        raise LucidVError(f"modelsets: invalid 'modelset': {set_name!r}")
    span = _find_modelset_span(lines, set_name)
    if op in ("set_model_fields", "remove_models") and span is None:
        raise LucidVError(f"modelsets: model set {set_name!r} not found")
    ending = _detect_ending(lines)

    if op == "set_model_fields":
        model = edit.get("model")
        if not isinstance(model, str) or not _IDENT_RE.fullmatch(model):
            raise LucidVError(f"modelsets: invalid 'model': {model!r}")
        has_probability = "probability" in edit
        has_variations = "variations" in edit
        if not has_probability and not has_variations:
            raise LucidVError(
                "modelsets: 'set_model_fields' requires 'probability' and/or 'variations'"
            )
        assert span is not None
        entries = _find_model_item_spans(lines, span[0], span[1])
        rec = _select_model_entry(entries, set_name, model, edit.get("occurrence"))
        if has_probability:
            prob = _validate_probability(edit["probability"], model)
            pidx = rec["prob_idx"]
            pbody, pending = split_ending(lines[pidx])
            pm = re.match(
                r'^(\s*<Probability\s+value=")[^"]+("\s*/>\s*)$', pbody
            )
            if not pm:
                raise LucidVError(
                    f"modelsets: invalid <Probability> line for model {model!r}"
                )
            lines[pidx] = f"{pm.group(1)}{prob:.6f}{pm.group(2)}{pending}"
        if has_variations:
            new_block = _render_variations_block(
                edit["variations"], rec["var_indent"], ending
            )
            lines[rec["var_start"] : rec["var_end"] + 1] = new_block
        return

    if op == "remove_models":
        raw_models = edit.get("models")
        if not isinstance(raw_models, list) or not raw_models:
            raise LucidVError("modelsets: 'remove_models' requires non-empty 'models'")
        assert span is not None
        entries = _find_model_item_spans(lines, span[0], span[1])
        removals: dict[int, dict[str, Any]] = {}
        for idx, spec in enumerate(raw_models):
            if isinstance(spec, str):
                if not _IDENT_RE.fullmatch(spec):
                    raise LucidVError(
                        f"modelsets: invalid model name in remove_models[{idx}]: {spec!r}"
                    )
                matched = [rec for rec in entries if rec["name"] == spec]
                if not matched:
                    raise LucidVError(
                        f"modelsets: model {spec!r} not found in set {set_name!r}"
                    )
                for rec in matched:
                    removals[rec["start"]] = rec
            elif isinstance(spec, dict):
                model = spec.get("name")
                if not isinstance(model, str) or not _IDENT_RE.fullmatch(model):
                    raise LucidVError(
                        f"modelsets: invalid model name in remove_models[{idx}]: {model!r}"
                    )
                rec = _select_model_entry(entries, set_name, model, spec.get("occurrence"))
                removals[rec["start"]] = rec
            else:
                raise LucidVError(
                    f"modelsets: remove_models[{idx}] must be a string or object"
                )
        if len(removals) >= len(entries):
            raise LucidVError(
                f"modelsets: refusing to remove all models from set {set_name!r}"
            )
        for rec in sorted(removals.values(), key=lambda r: r["start"], reverse=True):
            del lines[rec["start"] : rec["end"] + 1]
        return

    models = edit.get("models")
    if not isinstance(models, list) or not models:
        raise LucidVError("modelsets: 'models' must be a non-empty list")

    rendered_models: list[str] = []
    for spec in models:
        rendered_models.extend(_render_model_item(spec, ending))

    if op == "create_modelset":
        if span is not None:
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
