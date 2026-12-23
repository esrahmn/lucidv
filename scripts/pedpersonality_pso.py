#!/usr/bin/env python3
"""In-place binary PSO patcher for GTA V ``pedpersonality.ymt`` metadata.

``pedpersonality.ymt`` is a big-endian PSO container like ``cameras.ymt``:
``PSIN`` (data blocks), ``PMAP`` (block map), ``PSCH`` (schema), then
``PSIG``, ``STRS``/``STRE``, and ``CHKS``. This module patches fields in place
inside the existing data blocks and recomputes the ``CHKS`` checksum, keeping
file size and every section layout unchanged.

Supported edit fields:
- Root named arrays (currently ``BraveryTypes``) whose items are contiguous
  structure values inside one block.
- ``where`` matching on item fields, including nested paths.
- ``field`` paths into nested inline structures (for example
  ``ThreatResponseUnarmed.Action.Weights.Fight``).
- Scalar values (bool, integers, float) plus PSO name hashes (kind ``0x0B``)
  and flag bitfields (kind ``0x0F``) via ``set_flags`` / ``clear_flags``.
"""

from __future__ import annotations

import struct
from typing import Any

import cameras_pso as pso

TYPE_HASH = 0x0B
TYPE_FLAGS = 0x0F

# Verified against the pedpersonality.ymt schema (eBraveryFlags) and
# vanilla/overlay flag bitmasks. The same 32-bit field kind is also used by
# CriminalityTypes (CF_*), so those names coexist here by name.
FLAG_BITS = {
    "BF_INTERVENE_ON_MELEE_ACTION": 0,
    "BF_DONT_RUN_ON_MELEE_ATTACK": 1,
    "BF_WATCH_ON_CAR_STOLEN": 2,
    "BF_INTIMIDATE_PLAYER": 3,
    "BF_GET_PISSED_WHEN_HIT_BY_CAR": 4,
    "BF_DONT_SCREAM_ON_FLEE": 5,
    "BF_DONT_SAY_PANIC_ON_FLEE": 6,
    "BF_REACT_ON_COMBAT": 7,
    "BF_PLAY_CAR_HORN": 8,
    "BF_ARGUMENTATIVE": 9,
    "BF_CONFRONTATIONAL": 10,
    "BF_LIMIT_COMBATANTS": 11,
    "BF_PURSUE_WHEN_HIT_BY_CAR": 12,
    "BF_COWARDLY_FOR_SHOCKING_EVENTS": 13,
    "BF_BOOST_BRAVERY_IN_GROUP": 14,
    "BF_CAN_ACCELERATE_IN_CAR": 15,
    "BF_CAN_GET_OUT_WHEN_HIT_BY_CAR": 16,
    "BF_AGGRESSIVE_AFTER_RUNNING_PED_OVER": 17,
    "BF_CAN_FLEE_WHEN_HIT_BY_CAR": 18,
    "BF_ALLOW_CONFRONT_FOR_TERRITORY_REACTIONS": 19,
    "BF_DONT_FORCE_FLEE_COMBAT": 20,
    # CriminalityTypes Flags (different enum, shares the 32-bit field kind).
    "CF_JACKING": 0,
    "CF_ALLOWED_COP_PURSUIT": 1,
}

PsoPatchError = pso.PsoPatchError


def _walk(structs: dict[int, pso.StructInfo], info: pso.StructInfo, path: str) -> tuple[int, pso.SchemaEntry]:
    """Resolve a dotted field path to (offset relative to item start, entry)."""
    parts = path.split(".")
    cur = info
    rel = 0
    for index, part in enumerate(parts):
        entry = pso._find_field(cur, part)
        if entry is None:
            raise PsoPatchError(f"field {path!r}: {part!r} not found in struct {cur.length}-byte schema")
        if entry.offset < 0 or entry.offset >= cur.length:
            raise PsoPatchError(f"field {path!r}: {part!r} offset is outside its struct")
        if index < len(parts) - 1:
            if entry.kind != pso.TYPE_STRUCTURE:
                raise PsoPatchError(f"field {path!r}: {part!r} is not a structure")
            child = structs.get(entry.key)
            if child is None:
                raise PsoPatchError(f"field {path!r}: structure {entry.key:#x} is missing from schema")
            if entry.offset + child.length > cur.length:
                raise PsoPatchError(f"field {path!r}: nested struct {part!r} exceeds its parent")
            rel += entry.offset
            cur = child
        else:
            return rel + entry.offset, entry
    raise PsoPatchError(f"empty field path: {path!r}")


def _value_size(entry: pso.SchemaEntry, field_name: str) -> int:
    sizes = {
        pso.TYPE_BOOL: 1,
        pso.TYPE_SBYTE: 1,
        pso.TYPE_UBYTE: 1,
        pso.TYPE_SSHORT: 2,
        pso.TYPE_USHORT: 2,
        pso.TYPE_SINT: 4,
        pso.TYPE_UINT: 4,
        pso.TYPE_FLOAT: 4,
        TYPE_HASH: 4,
        TYPE_FLAGS: 4,
    }
    size = sizes.get(entry.kind)
    if size is None:
        raise PsoPatchError(f"field {field_name!r} has unsupported type {entry.kind:#x}")
    return size


def _read_value(data: bytes | bytearray, offset: int, limit: int, entry: pso.SchemaEntry, field_name: str) -> Any:
    size = _value_size(entry, field_name)
    if offset < 0 or offset + size > limit:
        raise PsoPatchError(f"field {field_name!r} lies outside its item")
    if entry.kind in (TYPE_HASH, TYPE_FLAGS):
        return struct.unpack_from(">I", data, offset)[0]
    return pso._read_scalar(data, offset, limit, entry, field_name)


def _coerce_hash(raw: Any, field_name: str) -> int:
    text = str(raw).strip()
    try:
        if text.lower().startswith("hash_"):
            return int(text[5:], 16)
        if text.lower().startswith("0x"):
            return int(text, 16)
        if len(text) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in text):
            return int(text, 16)
        if text.isdigit():
            return int(text)
        return pso.joaat(text)
    except ValueError as exc:
        raise PsoPatchError(f"invalid name hash {raw!r} for {field_name}") from exc


def _coerce_value(entry: pso.SchemaEntry, raw: Any, field_name: str) -> Any:
    if entry.kind == TYPE_HASH:
        return _coerce_hash(raw, field_name)
    if entry.kind == TYPE_FLAGS:
        try:
            return int(str(raw), 0) & 0xFFFFFFFF
        except ValueError as exc:
            raise PsoPatchError(f"invalid flag mask {raw!r} for {field_name}") from exc
    if entry.kind == pso.TYPE_FLOAT:
        return pso._coerce_float(raw, field_name)
    return pso._coerce_value(entry, raw, field_name)


def _write_value(data: bytearray, offset: int, limit: int, entry: pso.SchemaEntry, field_name: str, value: Any) -> None:
    if entry.kind in (TYPE_HASH, TYPE_FLAGS):
        if offset < 0 or offset + 4 > limit:
            raise PsoPatchError(f"field {field_name!r} lies outside its item")
        try:
            struct.pack_into(">I", data, offset, int(value) & 0xFFFFFFFF)
        except (struct.error, ValueError) as exc:
            raise PsoPatchError(f"invalid value {value!r} for {field_name}") from exc
        return
    pso._write_scalar(data, offset, limit, entry, field_name, value)


def _flag_mask(value: Any) -> int:
    names = value if isinstance(value, list) else [value]
    mask = 0
    for name in names:
        key = str(name)
        if key not in FLAG_BITS:
            raise PsoPatchError(f"unknown or ambiguous bravery flag: {key!r}")
        mask |= 1 << FLAG_BITS[key]
    return mask


def apply_edits(base_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    """Apply pedpersonality.ymt edits in place and return patched PSO bytes."""
    data = bytearray(base_data)
    sections = pso._parse_sections(data)
    root_id, blocks = pso._parse_blocks(data, sections)
    structs = pso._parse_schema(data, sections)
    psin = sections[b"PSIN"]

    root_block = blocks[root_id - 1]
    root_info = structs.get(root_block.name_hash)
    if root_info is None:
        raise PsoPatchError(f"root struct {root_block.name_hash:#x} is missing from PSCH")
    root_abs = psin.start + root_block.offset

    for edit in edits:
        array_name = str(edit.get("array", "BraveryTypes"))
        where = edit.get("where")
        field_name = edit.get("field")
        if not isinstance(where, dict) or not where or not field_name:
            raise PsoPatchError(
                "pedpersonality.ymt edit requires non-empty 'where' and 'field'"
            )
        if "value" not in edit:
            raise PsoPatchError(f"pedpersonality.ymt edit is missing 'value': {edit}")

        array_entry = pso._find_field(root_info, array_name)
        if array_entry is None or array_entry.kind != pso.TYPE_ARRAY:
            raise PsoPatchError(f"root struct has no array field {array_name!r}")
        if array_entry.offset + 16 > root_info.length:
            raise PsoPatchError(f"array field {array_name!r} header exceeds root struct")
        array_abs = root_abs + array_entry.offset
        packed = struct.unpack_from(">I", data, array_abs)[0]
        count = struct.unpack_from(">H", data, array_abs + 8)[0]
        block_id = packed & 0xFFF
        block_offset = packed >> 12
        if count == 0 or block_id == 0:
            raise PsoPatchError(f"array {array_name!r} is empty")
        type_index = array_entry.key & 0xFFFF
        if type_index >= len(root_info.entries):
            raise PsoPatchError(f"array {array_name!r} item type index is out of range")
        type_entry = root_info.entries[type_index]
        if type_entry.name_hash != pso.ARRAYINFO or type_entry.kind != pso.TYPE_STRUCTURE:
            raise PsoPatchError(f"array {array_name!r} is not an inline structure array")
        item_type = type_entry.key
        block = blocks[block_id - 1]
        if block.name_hash != item_type:
            raise PsoPatchError(
                f"array {array_name!r} points to block {block_id} with unexpected type {block.name_hash:#x}"
            )
        item_info = structs.get(item_type)
        if item_info is None:
            raise PsoPatchError(f"array {array_name!r} item struct {item_type:#x} is missing from PSCH")
        item_length = item_info.length
        if block_offset + count * item_length > block.length:
            raise PsoPatchError(f"array {array_name!r} items exceed their block")
        items_abs = psin.start + block.offset + block_offset

        field_path = str(field_name)
        target_rel, target_entry = _walk(structs, item_info, field_path)
        op = str(edit.get("op", "set"))
        if op not in ("set", "add", "set_flags", "clear_flags"):
            raise PsoPatchError(f"unsupported pedpersonality.ymt op {op!r}")
        if op in ("set_flags", "clear_flags") and target_entry.kind != TYPE_FLAGS:
            raise PsoPatchError(f"op {op!r} requires a flag bitfield field, got {field_path!r}")
        target_mask = _flag_mask(edit["value"]) if op in ("set_flags", "clear_flags") else 0
        if op in ("set", "add"):
            if target_entry.kind == pso.TYPE_FLOAT:
                value = pso._coerce_float(edit["value"], field_path)
            else:
                value = _coerce_value(target_entry, edit["value"], field_path)

        target_size = _value_size(target_entry, field_path)
        matched = 0
        for index in range(count):
            item_abs = items_abs + index * item_length
            limit = item_abs + item_length
            matches = True
            for where_name, where_value in where.items():
                where_rel, where_entry = _walk(structs, item_info, str(where_name))
                actual = _read_value(
                    data,
                    item_abs + where_rel,
                    limit,
                    where_entry,
                    str(where_name),
                )
                expected = _coerce_value(where_entry, where_value, str(where_name))
                if actual != expected:
                    matches = False
                    break
            if not matches:
                continue
            target_abs = item_abs + target_rel
            if target_abs < 0 or target_abs + target_size > limit:
                raise PsoPatchError(f"field {field_path!r} lies outside its item")
            if op == "set":
                _write_value(data, target_abs, limit, target_entry, field_path, value)
            elif op == "add":
                if target_entry.kind != pso.TYPE_FLOAT:
                    raise PsoPatchError(f"'add' requires a float field: {field_path!r}")
                current = struct.unpack_from(">f", data, target_abs)[0]
                new_value = struct.unpack(">f", struct.pack(">f", current + value))[0]
                struct.pack_into(">f", data, target_abs, new_value)
            else:
                current = struct.unpack_from(">I", data, target_abs)[0]
                if op == "set_flags":
                    new_value = current | target_mask
                else:
                    new_value = current & ~target_mask
                struct.pack_into(">I", data, target_abs, new_value & 0xFFFFFFFF)
            matched += 1

        expected_count = edit.get("expected_count")
        if expected_count is not None and matched != int(expected_count):
            raise PsoPatchError(
                f"edit matched {matched} items, expected {expected_count}: {edit}"
            )
        if matched == 0:
            raise PsoPatchError(f"edit matched no items: {edit}")

    pso._update_checksum(data, sections[b"CHKS"])
    if len(data) != len(base_data):
        raise PsoPatchError("patched file size changed unexpectedly")
    return bytes(data)
