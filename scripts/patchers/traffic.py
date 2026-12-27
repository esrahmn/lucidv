"""Patchers for GTA V traffic AI XML files (vehicleaihandlinginfo.meta)."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending

_ALLOWED_HANDLING_FIELDS = frozenset(
    {
        "MinBrakeDistance",
        "MaxBrakeDistance",
        "MaxSpeedAtBrakeDistance",
        "AbsoluteMinSpeed",
    }
)


def _format_float6(value: Any, label: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LucidVError(f"vehicle_ai_handling: {label} must be numeric, got {value!r}")
    fval = float(value)
    if fval < 0.0:
        raise LucidVError(f"vehicle_ai_handling: {label} must be >= 0, got {value!r}")
    return f"{fval:.6f}"


def _find_profile_span(lines: list[str], profile: str) -> tuple[int, int, str]:
    item_re = re.compile(r'^([ \t]*)<Item\s+type="CAIHandlingInfo"\s*>\s*$')
    name_tag = f"<Name>{profile}</Name>"
    matches: list[tuple[int, int, str]] = []
    i = 0
    while i < len(lines):
        body, _ = split_ending(lines[i])
        m = item_re.match(body)
        if not m:
            i += 1
            continue
        indent = m.group(1)
        close_line = f"{indent}</Item>"
        end = None
        for j in range(i + 1, len(lines)):
            if split_ending(lines[j])[0].rstrip() == close_line:
                end = j
                break
        if end is None:
            raise LucidVError(
                f"vehicle_ai_handling: unclosed <Item type=\"CAIHandlingInfo\"> at line {i + 1}"
            )
        if any(split_ending(lines[k])[0].strip() == name_tag for k in range(i + 1, end)):
            matches.append((i, end, indent))
        i = end + 1

    if len(matches) != 1:
        raise LucidVError(
            f"vehicle_ai_handling: profile {profile!r} found {len(matches)} times, expected 1"
        )
    return matches[0]


def apply_vehicle_ai_handling_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Edit a ``CAIHandlingInfo`` profile in ``vehicleaihandlinginfo.meta``.

    Supported op:
    - ``set_profile``: update scalar brake/speed fields (``fields``) and/or
      replace ``<AICurvePoints>`` (``curve_points``) for one named profile
      (``SPORTS_CAR``, ``AVERAGE``, ``CRAP``, ``TRUCK``).
    """
    op = edit.get("op", "set_profile")
    if op != "set_profile":
        raise LucidVError(f"vehicle_ai_handling: unsupported op {op!r}")

    profile = edit.get("profile")
    if not isinstance(profile, str) or not profile.strip():
        raise LucidVError(f"vehicle_ai_handling: invalid 'profile': {profile!r}")

    fields = edit.get("fields")
    curve_points = edit.get("curve_points")
    if not fields and curve_points is None:
        raise LucidVError(
            "vehicle_ai_handling: 'set_profile' requires 'fields' and/or 'curve_points'"
        )

    start, end, indent = _find_profile_span(lines, profile)
    child_indent = indent + "  "
    ending = split_ending(lines[start])[1] or "\r\n"

    if fields is not None:
        if not isinstance(fields, dict) or not fields:
            raise LucidVError("vehicle_ai_handling: 'fields' must be a non-empty object")
        for key, raw_val in fields.items():
            if key not in _ALLOWED_HANDLING_FIELDS:
                raise LucidVError(
                    f"vehicle_ai_handling: unknown field {key!r} "
                    f"(allowed: {sorted(_ALLOWED_HANDLING_FIELDS)})"
                )
            formatted = _format_float6(raw_val, f"{profile}.{key}")
            tag_re = re.compile(
                rf'^({re.escape(child_indent)}<{re.escape(key)}\s+value=")[^"]+("\s*/>\s*)$'
            )
            hit_indices = [
                k for k in range(start + 1, end) if tag_re.match(split_ending(lines[k])[0])
            ]
            if len(hit_indices) != 1:
                raise LucidVError(
                    f"vehicle_ai_handling ({profile}): <{key}> matched {len(hit_indices)} times, expected 1"
                )
            k = hit_indices[0]
            body, line_end = split_ending(lines[k])
            lines[k] = tag_re.sub(rf"\g<1>{formatted}\g<2>", body) + line_end

    if curve_points is not None:
        if not isinstance(curve_points, list) or not curve_points:
            raise LucidVError(
                "vehicle_ai_handling: 'curve_points' must be a non-empty list"
            )
        parsed_points: list[tuple[float, str, str]] = []
        prev_angle = -1.0
        for idx, pt in enumerate(curve_points):
            if not isinstance(pt, dict) or "angle" not in pt or "speed" not in pt:
                raise LucidVError(
                    f"vehicle_ai_handling ({profile}): curve_points[{idx}] must have 'angle' and 'speed'"
                )
            ang_str = _format_float6(pt["angle"], f"{profile}.curve_points[{idx}].angle")
            spd_str = _format_float6(pt["speed"], f"{profile}.curve_points[{idx}].speed")
            ang = float(pt["angle"])
            spd = float(pt["speed"])
            if ang > 180.0:
                raise LucidVError(
                    f"vehicle_ai_handling ({profile}): angle {ang} exceeds 180.0"
                )
            if ang <= prev_angle:
                raise LucidVError(
                    f"vehicle_ai_handling ({profile}): curve_points angles must be strictly increasing"
                )
            if spd <= 0.0:
                raise LucidVError(
                    f"vehicle_ai_handling ({profile}): speed must be > 0, got {spd}"
                )
            prev_angle = ang
            parsed_points.append((ang, ang_str, spd_str))

        open_tag = f"{child_indent}<AICurvePoints>"
        close_tag = f"{child_indent}</AICurvePoints>"
        cp_start = next(
            (k for k in range(start + 1, end) if split_ending(lines[k])[0].rstrip() == open_tag),
            None,
        )
        cp_end = (
            next(
                (k for k in range(cp_start + 1, end) if split_ending(lines[k])[0].rstrip() == close_tag),
                None,
            )
            if cp_start is not None
            else None
        )
        if cp_start is None or cp_end is None:
            raise LucidVError(
                f"vehicle_ai_handling ({profile}): missing <AICurvePoints> block"
            )

        item_indent = child_indent + "  "
        field_indent = item_indent + "  "
        new_block = [f"{open_tag}{ending}"]
        for _ang, ang_str, spd_str in parsed_points:
            new_block.append(f'{item_indent}<Item type="CAICurvePoint">{ending}')
            new_block.append(f'{field_indent}<Angle value="{ang_str}" />{ending}')
            new_block.append(f'{field_indent}<Speed value="{spd_str}" />{ending}')
            new_block.append(f"{item_indent}</Item>{ending}")
        new_block.append(f"{close_tag}{ending}")
        lines[cp_start : cp_end + 1] = new_block
