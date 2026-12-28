"""Patcher for GTA V weather.xml (WeatherCycles and WeatherTypes)."""

from __future__ import annotations

import re
from typing import Any

from .common import LucidVError, split_ending, value_to_str

_WEATHER_TYPES_OPEN_RE = re.compile(r"^\s*<WeatherTypes>\s*$")
_WEATHER_TYPES_CLOSE_RE = re.compile(r"^\s*</WeatherTypes>\s*$")
_WEATHER_CYCLES_OPEN_RE = re.compile(r"^\s*<WeatherCycles>\s*$")
_WEATHER_CYCLES_CLOSE_RE = re.compile(r"^\s*</WeatherCycles>\s*$")
_ITEM_OPEN_RE = re.compile(r"^\s*<Item(?:\s[^>]*)?>\s*$")
_ITEM_CLOSE_RE = re.compile(r"^\s*</Item>\s*$")
_NAME_RE = re.compile(r"^(\s*<Name>)([^<]+)(</Name>\s*)$")
_CYCLE_NAME_RE = re.compile(r"^(\s*<CycleName>)([^<]+)(</CycleName>\s*)$")
_TIME_MULT_RE = re.compile(
    r'^(\s*<TimeMult\b[^>]*\bvalue=")([^"]+)("[^>]*/>\s*)$'
)
_FIELD_VALUE_RE = re.compile(
    r'^(\s*<([A-Za-z0-9_]+)\b[^>]*\bvalue=")([^"]+)("[^>]*/>\s*)$'
)


def _find_section(
    lines: list[str], open_re: re.Pattern[str], close_re: re.Pattern[str], label: str
) -> tuple[int, int]:
    start = None
    for idx, line in enumerate(lines):
        if start is None:
            if open_re.match(line):
                start = idx
        elif close_re.match(line):
            return start, idx
    raise LucidVError(f"weather.xml: missing <{label}> section")


def _parse_items(lines: list[str], sec_start: int, sec_end: int) -> list[tuple[int, int]]:
    items: list[tuple[int, int]] = []
    cur_start: int | None = None
    for idx in range(sec_start + 1, sec_end):
        if cur_start is None:
            if _ITEM_OPEN_RE.match(lines[idx]):
                cur_start = idx
        elif _ITEM_CLOSE_RE.match(lines[idx]):
            items.append((cur_start, idx))
            cur_start = None
    if cur_start is not None:
        raise LucidVError("weather.xml: unclosed <Item> block")
    return items


def _defined_weather_types(lines: list[str]) -> dict[str, tuple[int, int]]:
    wt_start, wt_end = _find_section(
        lines, _WEATHER_TYPES_OPEN_RE, _WEATHER_TYPES_CLOSE_RE, "WeatherTypes"
    )
    out: dict[str, tuple[int, int]] = {}
    for item_start, item_end in _parse_items(lines, wt_start, wt_end):
        for idx in range(item_start + 1, item_end):
            m = _NAME_RE.match(lines[idx])
            if m:
                out[m.group(2).strip()] = (item_start, item_end)
                break
    if not out:
        raise LucidVError("weather.xml: no weather types found in <WeatherTypes>")
    return out


def apply_weather_xml_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Apply declarative edits to GTA V weather.xml.

    Supported ops:
    - ``set_cycle_entries``: update ``<CycleName>`` (and optionally ``<TimeMult>``)
      for listed ``<WeatherCycles><Item>`` indices, with optional ``expected_from``
      verification against the current ``<CycleName>``.
    - ``set_weather_type_fields``: update scalar ``value="..."`` attributes on a
      named ``<WeatherTypes><Item>``.
    """
    op = edit.get("op")
    defined_types = _defined_weather_types(lines)

    if op == "set_cycle_entries":
        entries = edit.get("entries")
        if not isinstance(entries, list) or not entries:
            raise LucidVError("weather.xml: 'set_cycle_entries' requires non-empty 'entries'")
        wc_start, wc_end = _find_section(
            lines, _WEATHER_CYCLES_OPEN_RE, _WEATHER_CYCLES_CLOSE_RE, "WeatherCycles"
        )
        items = _parse_items(lines, wc_start, wc_end)
        seen: set[int] = set()
        for entry in entries:
            if not isinstance(entry, dict):
                raise LucidVError(f"weather.xml: invalid cycle entry: {entry!r}")
            idx = entry.get("index")
            if isinstance(idx, bool) or not isinstance(idx, int) or not (0 <= idx < len(items)):
                raise LucidVError(
                    f"weather.xml: cycle index {idx!r} out of range (0..{len(items) - 1})"
                )
            if idx in seen:
                raise LucidVError(f"weather.xml: duplicate cycle index {idx}")
            seen.add(idx)

            new_name = entry.get("cycle_name")
            if not isinstance(new_name, str) or new_name not in defined_types:
                raise LucidVError(
                    f"weather.xml: unknown cycle_name {new_name!r} at index {idx}"
                )
            expected_from = entry.get("expected_from")
            new_mult = entry.get("time_mult")
            if new_mult is not None:
                if isinstance(new_mult, bool) or not isinstance(new_mult, int) or new_mult < 1:
                    raise LucidVError(
                        f"weather.xml: invalid time_mult {new_mult!r} at index {idx}"
                    )

            item_start, item_end = items[idx]
            name_line_i: int | None = None
            mult_line_i: int | None = None
            for line_i in range(item_start + 1, item_end):
                if name_line_i is None and _CYCLE_NAME_RE.match(lines[line_i]):
                    name_line_i = line_i
                elif mult_line_i is None and _TIME_MULT_RE.match(lines[line_i]):
                    mult_line_i = line_i
            if name_line_i is None:
                raise LucidVError(f"weather.xml: cycle item #{idx} missing <CycleName>")

            body, ending = split_ending(lines[name_line_i])
            m = _CYCLE_NAME_RE.match(body)
            assert m is not None
            cur_name = m.group(2).strip()
            if expected_from is not None and cur_name != expected_from:
                raise LucidVError(
                    f"weather.xml: cycle #{idx} expected {expected_from!r}, found {cur_name!r}"
                )
            lines[name_line_i] = f"{m.group(1)}{new_name}{m.group(3)}{ending}"

            if new_mult is not None:
                if mult_line_i is None:
                    raise LucidVError(f"weather.xml: cycle item #{idx} missing <TimeMult>")
                mbody, mending = split_ending(lines[mult_line_i])
                mm = _TIME_MULT_RE.match(mbody)
                assert mm is not None
                lines[mult_line_i] = f"{mm.group(1)}{new_mult}{mm.group(3)}{mending}"
        return

    if op == "set_weather_type_fields":
        weather = edit.get("weather")
        if not isinstance(weather, str) or weather not in defined_types:
            raise LucidVError(f"weather.xml: unknown weather type {weather!r}")
        fields = edit.get("fields")
        if not isinstance(fields, dict) or not fields:
            raise LucidVError("weather.xml: 'set_weather_type_fields' requires non-empty 'fields'")

        item_start, item_end = defined_types[weather]
        remaining = dict(fields)
        for line_i in range(item_start + 1, item_end):
            body, ending = split_ending(lines[line_i])
            m = _FIELD_VALUE_RE.match(body)
            if m and m.group(2) in remaining:
                field_name = m.group(2)
                raw_val = remaining.pop(field_name)
                if isinstance(raw_val, bool):
                    val_str = "true" if raw_val else "false"
                else:
                    val_str = value_to_str(raw_val, timecycle=False)
                lines[line_i] = f"{m.group(1)}{val_str}{m.group(4)}{ending}"
        if remaining:
            missing = ", ".join(sorted(remaining))
            raise LucidVError(
                f"weather.xml: weather type {weather!r} missing field(s): {missing}"
            )
        return

    raise LucidVError(f"weather.xml: unsupported op {op!r}")
