"""Patchers for GTA V event decision-maker XML (common/data/events.meta)."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending

_FLAG_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_TASK_NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


def _collect_defined_tasks(lines: list[str]) -> set[str]:
    tasks: set[str] = set()
    in_tasks = False
    for line in lines:
        s = split_ending(line)[0].strip()
        if s == "<eventResponseTaskData>":
            in_tasks = True
            continue
        if s == "</eventResponseTaskData>":
            break
        if in_tasks and s.startswith("<Name>") and s.endswith("</Name>"):
            tasks.add(s[6:-7].strip())
    return tasks


def _format_chance(value: Any, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LucidVError(f"events_meta: {label} must be numeric, got {value!r}")
    fval = float(value)
    if not (0.0 <= fval <= 1.0):
        raise LucidVError(f"events_meta: {label} must be in [0.0, 1.0], got {value!r}")
    return f"{fval:.6f}"


def _format_dist_sq(value: Any, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LucidVError(f"events_meta: {label} must be numeric, got {value!r}")
    fval = float(value)
    if fval < 0.0 and fval != -1.0:
        raise LucidVError(
            f"events_meta: {label} must be -1.0 (unlimited) or >= 0.0, got {value!r}"
        )
    return f"{fval:.6f}"


def _find_response_decision_span(
    lines: list[str], response_name: str
) -> tuple[int, int, str]:
    """Return (decision_open_idx, decision_close_idx, decision_indent) for response_name."""
    name_tag = f"<Name>{response_name}</Name>"
    in_section = False
    matches: list[tuple[int, int, str]] = []
    i = 0
    while i < len(lines):
        s = split_ending(lines[i])[0].strip()
        if s == "<eventDecisionMakerResponseData>":
            in_section = True
            i += 1
            continue
        if s == "</eventDecisionMakerResponseData>":
            break
        if in_section and s == name_tag:
            dec_open = None
            dec_close = None
            dec_indent = ""
            for j in range(i + 1, len(lines)):
                body, _ = split_ending(lines[j])
                sj = body.strip()
                if sj.startswith('<Item type="CEventDecisionMakerResponse"') or sj == "</eventDecisionMakerResponseData>":
                    break
                if dec_open is None and sj == "<Decision>":
                    dec_open = j
                    dec_indent = body[: len(body) - len(body.lstrip())]
                elif dec_open is not None and sj == "</Decision>":
                    dec_close = j
                    break
            if dec_open is None or dec_close is None:
                raise LucidVError(
                    f"events_meta: response {response_name!r} missing <Decision> block"
                )
            matches.append((dec_open, dec_close, dec_indent))
            i = dec_close + 1
            continue
        i += 1

    if len(matches) != 1:
        raise LucidVError(
            f"events_meta: response {response_name!r} found {len(matches)} times, expected 1"
        )
    return matches[0]


def apply_events_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit a ``CEventDecisionMakerResponse`` block in ``common/data/events.meta``.

    Supported op:
    - ``set_decisions``: replace the ``<Decision>`` list of ``response`` with
      validated ``Decision/Item`` entries referencing defined ``TaskRef`` names.
    """
    op = edit.get("op", "set_decisions")
    if op != "set_decisions":
        raise LucidVError(f"events_meta: unsupported op {op!r}")

    response_name = edit.get("response")
    if not isinstance(response_name, str) or not response_name.strip():
        raise LucidVError(f"events_meta: invalid 'response': {response_name!r}")

    decisions = edit.get("decisions")
    if not isinstance(decisions, list) or not decisions:
        raise LucidVError("events_meta: 'set_decisions' requires non-empty 'decisions'")

    defined_tasks = _collect_defined_tasks(lines)
    dec_open, dec_close, dec_indent = _find_response_decision_span(lines, response_name)
    ending = split_ending(lines[dec_open])[1] or "\n"
    unit = "\t" if dec_indent.startswith("\t") else "  "
    item_indent = dec_indent + unit
    field_indent = item_indent + unit

    new_block = [f"{dec_indent}<Decision>{ending}"]
    for idx, dec in enumerate(decisions):
        if not isinstance(dec, dict):
            raise LucidVError(
                f"events_meta ({response_name}): decisions[{idx}] must be an object"
            )
        task = dec.get("task")
        if not isinstance(task, str) or not _TASK_NAME_RE.fullmatch(task):
            raise LucidVError(
                f"events_meta ({response_name}): invalid task {task!r} at decisions[{idx}]"
            )
        if defined_tasks and task not in defined_tasks:
            raise LucidVError(
                f"events_meta ({response_name}): unknown TaskRef {task!r} at decisions[{idx}]"
            )

        cp = _format_chance(
            dec.get("chance_player", 1.0), f"{response_name}[{idx}].chance_player"
        )
        cf = _format_chance(
            dec.get("chance_friend", 1.0), f"{response_name}[{idx}].chance_friend"
        )
        ct = _format_chance(
            dec.get("chance_threat", 1.0), f"{response_name}[{idx}].chance_threat"
        )
        co = _format_chance(
            dec.get("chance_other", 1.0), f"{response_name}[{idx}].chance_other"
        )
        dmin = _format_dist_sq(
            dec.get("min_dist_sq", -1.0), f"{response_name}[{idx}].min_dist_sq"
        )
        dmax = _format_dist_sq(
            dec.get("max_dist_sq", -1.0), f"{response_name}[{idx}].max_dist_sq"
        )
        raw_flags = dec.get("flags")
        if not isinstance(raw_flags, list) or not raw_flags:
            raise LucidVError(
                f"events_meta ({response_name}): decisions[{idx}] requires non-empty 'flags'"
            )
        clean_flags: list[str] = []
        for fl in raw_flags:
            if not isinstance(fl, str) or not _FLAG_TOKEN_RE.fullmatch(fl):
                raise LucidVError(
                    f"events_meta ({response_name}): invalid flag {fl!r} at decisions[{idx}]"
                )
            clean_flags.append(fl)

        new_block.append(f"{item_indent}<Item>{ending}")
        new_block.append(f"{field_indent}<TaskRef>{task}</TaskRef>{ending}")
        new_block.append(f'{field_indent}<Chance_SourcePlayer value="{cp}"/>{ending}')
        new_block.append(f'{field_indent}<Chance_SourceFriend value="{cf}"/>{ending}')
        new_block.append(f'{field_indent}<Chance_SourceThreat value="{ct}"/>{ending}')
        new_block.append(f'{field_indent}<Chance_SourceOther value="{co}"/>{ending}')
        new_block.append(f'{field_indent}<DistanceMinSq value="{dmin}"/>{ending}')
        new_block.append(f'{field_indent}<DistanceMaxSq value="{dmax}"/>{ending}')
        new_block.append(
            f"{field_indent}<EventResponseDecisionFlags>{' '.join(clean_flags)}</EventResponseDecisionFlags>{ending}"
        )
        new_block.append(f"{item_indent}</Item>{ending}")

    new_block.append(f"{dec_indent}</Decision>{ending}")
    lines[dec_open : dec_close + 1] = new_block
