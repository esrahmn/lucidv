#!/usr/bin/env python3
"""In-place patcher for RSC7 Meta scenario files (.ymt).

GTA V scenario region files are RSC7 resources whose deflated body is a
little-endian metadata image. CScenarioPoint items are fixed 64-byte records;
the fields used here were verified against the owner Davis overlay:

- ``+0x05``: iType (u8)
- ``+0x06``: ModelSetId (u8; 9 = GANG_BALLAS)
- ``+0x0b``: iTimeStartOverride (u8, hour)
- ``+0x0c``: iTimeEndOverride (u8, hour)
- ``+0x20``: vPositionAndDirection (4 x float32)

The resource header stays unchanged. Only the matching point fields change in
the decompressed body, then the body is deflated again. File size can change
because the compressed stream changes; the decompressed body length and all
non-target bytes stay identical.
"""

from __future__ import annotations

import struct
import zlib
from typing import Any

RSC7_MAGIC = b"RSC7"
HEADER_SIZE = 16
POINT_SIZE = 64
OFF_TYPE = 0x05
OFF_MODEL_SET = 0x06
OFF_TIME_START = 0x0B
OFF_TIME_END = 0x0C


class ScenarioPatchError(ValueError):
    """Raised when a scenario YMT patch cannot be applied safely."""


def _decompress(raw: bytes) -> tuple[bytes, bytes]:
    if len(raw) < HEADER_SIZE + 2 or raw[:4] != RSC7_MAGIC:
        raise ScenarioPatchError("not an RSC7 resource")
    header = raw[:HEADER_SIZE]
    try:
        body = zlib.decompress(raw[HEADER_SIZE:], -15)
    except zlib.error as exc:
        raise ScenarioPatchError(f"cannot inflate RSC7 body: {exc}") from exc
    return header, body


def _compress(header: bytes, body: bytes) -> bytes:
    compressor = zlib.compressobj(6, zlib.DEFLATED, -15)
    payload = compressor.compress(body) + compressor.flush()
    return header + payload


def apply_edits(base_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    """Apply scenario point time-window edits and return patched YMT bytes."""
    header, body = _decompress(base_data)
    data = bytearray(body)
    limits = len(data)

    for edit in edits:
        model_set = edit.get("model_set_id")
        type_ids = edit.get("type_ids")
        new_start = edit.get("start")
        new_end = edit.get("end")
        expected = edit.get("expected_count")
        if not isinstance(model_set, int) or not 0 <= model_set <= 255:
            raise ScenarioPatchError(f"invalid model_set_id: {model_set!r}")
        if (
            not isinstance(type_ids, list)
            or not type_ids
            or any(not isinstance(t, int) or not 0 <= t <= 255 for t in type_ids)
        ):
            raise ScenarioPatchError(f"invalid type_ids: {type_ids!r}")
        if not isinstance(new_start, int) or not 0 <= new_start <= 24:
            raise ScenarioPatchError(f"invalid start hour: {new_start!r}")
        if not isinstance(new_end, int) or not 0 <= new_end <= 24:
            raise ScenarioPatchError(f"invalid end hour: {new_end!r}")
        if expected is None:
            expected = 1
        if not isinstance(expected, int) or expected < 1:
            raise ScenarioPatchError(f"invalid expected_count: {expected!r}")
        wanted_types = set(type_ids)

        matched: list[int] = []
        for offset in range(0, limits - POINT_SIZE + 1, 16):
            if (
                data[offset + OFF_TYPE] in wanted_types
                and data[offset + OFF_MODEL_SET] == model_set
            ):
                start = data[offset + OFF_TIME_START]
                end = data[offset + OFF_TIME_END]
                if start > 24 or end > 24:
                    continue
                x, y, z, w = struct.unpack_from("<ffff", data, offset + 0x20)
                if not all(v == v and abs(v) < 1e6 for v in (x, y, z, w)):
                    continue
                matched.append(offset)

        if len(matched) != expected:
            raise ScenarioPatchError(
                f"model_set_id={model_set} type_ids={type_ids}: matched "
                f"{len(matched)} points, expected {expected}"
            )
        for offset in matched:
            data[offset + OFF_TIME_START] = new_start
            data[offset + OFF_TIME_END] = new_end

    patched_body = bytes(data)
    check = zlib.decompress(_compress(header, patched_body)[HEADER_SIZE:], -15)
    if check != patched_body:
        raise ScenarioPatchError("recompressed body does not round-trip")
    return _compress(header, patched_body)
