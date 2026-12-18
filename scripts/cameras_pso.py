#!/usr/bin/env python3
"""In-place binary PSO patcher for GTA V ``cameras.ymt`` metadata.

The vanilla file is a big-endian PSO container with ``PSIN`` (data), ``PMAP``
(block map), ``PSCH`` (schema), and trailer sections ``PSIG``, ``STRE``, and
``CHKS``. Rebuilding through XML drops the trailer sections, so this module
patches scalar fields directly in the existing data section and updates the
``CHKS`` checksum. File size and every section layout stay unchanged.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any

ARRAYINFO = 0x100

TYPE_BOOL = 0x00
TYPE_SBYTE = 0x01
TYPE_UBYTE = 0x02
TYPE_SSHORT = 0x03
TYPE_USHORT = 0x04
TYPE_SINT = 0x05
TYPE_UINT = 0x06
TYPE_FLOAT = 0x07
TYPE_VECTOR2 = 0x08
TYPE_VECTOR3 = 0x09
TYPE_STRUCTURE = 0x0C
TYPE_ARRAY = 0x0D

VECTOR_COMPONENTS = {
    TYPE_VECTOR2: (("x", 0), ("y", 4)),
    TYPE_VECTOR3: (("x", 0), ("y", 4), ("z", 8)),
}
VECTOR_SIZES = {
    TYPE_VECTOR2: 8,
    TYPE_VECTOR3: 16,
}


class PsoPatchError(ValueError):
    """Raised when a cameras.ymt PSO patch cannot be applied safely."""


@dataclass(frozen=True)
class Section:
    tag: bytes
    start: int
    length: int

    @property
    def end(self) -> int:
        return self.start + self.length


@dataclass(frozen=True)
class Block:
    name_hash: int
    offset: int
    length: int


@dataclass(frozen=True)
class SchemaEntry:
    name_hash: int
    kind: int
    sub: int
    offset: int
    key: int


@dataclass(frozen=True)
class StructInfo:
    length: int
    entries: tuple[SchemaEntry, ...]


def joaat(name: str) -> int:
    """Case-sensitive Jenkins one-at-a-time hash used by PSO field names."""
    value = 0
    for byte in name.encode("utf-8"):
        value = (value + byte) & 0xFFFFFFFF
        value = (value + (value << 10)) & 0xFFFFFFFF
        value ^= value >> 6
    value = (value + (value << 3)) & 0xFFFFFFFF
    value ^= value >> 11
    value = (value + (value << 15)) & 0xFFFFFFFF
    return value & 0xFFFFFFFF


def _u16(data: bytes | bytearray, offset: int, limit: int, what: str) -> int:
    if offset < 0 or offset + 2 > limit:
        raise PsoPatchError(f"{what} is outside the file")
    return struct.unpack_from(">H", data, offset)[0]


def _u32(data: bytes | bytearray, offset: int, limit: int, what: str) -> int:
    if offset < 0 or offset + 4 > limit:
        raise PsoPatchError(f"{what} is outside the file")
    return struct.unpack_from(">I", data, offset)[0]


def _parse_sections(data: bytes | bytearray) -> dict[bytes, Section]:
    if len(data) < 12 or bytes(data[:4]) != b"PSIN":
        raise PsoPatchError("input is not a PSIN/PSO file")
    sections: dict[bytes, Section] = {}
    pos = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise PsoPatchError(f"truncated section header at {pos:#x}")
        tag = bytes(data[pos : pos + 4])
        length = struct.unpack_from(">I", data, pos + 4)[0]
        if length < 8 or pos + length > len(data):
            raise PsoPatchError(f"section {tag!r} at {pos:#x} has invalid length {length}")
        if tag in sections:
            raise PsoPatchError(f"duplicate PSO section {tag!r}")
        sections[tag] = Section(tag, pos, length)
        pos += length
    if pos != len(data):
        raise PsoPatchError("sections do not cover the entire file")
    for required in (b"PSIN", b"PMAP", b"PSCH", b"CHKS"):
        if required not in sections:
            raise PsoPatchError(f"missing PSO section {required!r}")
    return sections


def _parse_blocks(
    data: bytes | bytearray,
    sections: dict[bytes, Section],
) -> tuple[int, list[Block]]:
    pmap = sections[b"PMAP"]
    psin = sections[b"PSIN"]
    if pmap.length < 16:
        raise PsoPatchError("PMAP section is too short")
    root_id = _u32(data, pmap.start + 8, pmap.end, "PMAP root block")
    count = _u16(data, pmap.start + 12, pmap.end, "PMAP block count")
    if count == 0:
        raise PsoPatchError("PMAP block count is zero (unsupported layout)")
    if 16 + count * 16 != pmap.length:
        raise PsoPatchError(f"PMAP length {pmap.length} does not match {count} blocks")
    if not 1 <= root_id <= count:
        raise PsoPatchError(f"PMAP root block {root_id} is out of range")
    blocks: list[Block] = []
    for index in range(count):
        pos = pmap.start + 16 + index * 16
        name_hash, offset, _unknown, length = struct.unpack_from(">IIII", data, pos)
        if offset < 0 or length < 0 or offset + length > psin.length:
            raise PsoPatchError(
                f"block {index + 1} (offset {offset:#x}, length {length:#x}) "
                "is outside PSIN"
            )
        blocks.append(Block(name_hash, offset, length))
    return root_id, blocks


def _parse_schema(
    data: bytes | bytearray,
    sections: dict[bytes, Section],
) -> dict[int, StructInfo]:
    psch = sections[b"PSCH"]
    if psch.length < 12:
        raise PsoPatchError("PSCH section is too short")
    count = _u32(data, psch.start + 8, psch.end, "PSCH entry count")
    index_end = 12 + count * 8
    if index_end > psch.length:
        raise PsoPatchError("PSCH index table extends beyond the section")
    structs: dict[int, StructInfo] = {}
    for index in range(count):
        pos = psch.start + 12 + index * 8
        name_hash, offset = struct.unpack_from(">II", data, pos)
        info_start = psch.start + offset
        if info_start < psch.start or info_start + 12 > psch.end:
            raise PsoPatchError(f"schema entry {name_hash:#x} is outside PSCH")
        header = struct.unpack_from(">I", data, info_start)[0]
        entry_type = header >> 24
        if entry_type == 1:
            continue
        if entry_type != 0:
            raise PsoPatchError(f"unknown PSCH entry type {entry_type} for {name_hash:#x}")
        entry_count = header & 0xFFFF
        length = struct.unpack_from(">I", data, info_start + 4)[0]
        entries_end = info_start + 12 + entry_count * 12
        if entries_end > psch.end:
            raise PsoPatchError(f"schema struct {name_hash:#x} entries are outside PSCH")
        entries = []
        for entry_index in range(entry_count):
            entry_pos = info_start + 12 + entry_index * 12
            entry_name, kind, sub, field_offset, key = struct.unpack_from(
                ">IBBHI", data, entry_pos
            )
            entries.append(
                SchemaEntry(entry_name, kind, sub, field_offset, key)
            )
        structs[name_hash] = StructInfo(length, tuple(entries))
    return structs


def _find_field(info: StructInfo, name: str) -> SchemaEntry | None:
    wanted = joaat(name)
    for entry in info.entries:
        if entry.name_hash == wanted and entry.name_hash != ARRAYINFO:
            return entry
    return None


def _resolve_field(
    info: StructInfo, field_name: str
) -> tuple[SchemaEntry | None, int | None]:
    base, sep, component = field_name.partition(".")
    entry = _find_field(info, base)
    if entry is None:
        return None, None
    if not sep:
        return entry, None
    offsets = dict(VECTOR_COMPONENTS.get(entry.kind, ()))
    if component not in offsets:
        raise PsoPatchError(f"field {base!r} has no component {component!r}")
    return entry, offsets[component]


def _is_scalar(kind: int) -> bool:
    return kind in (
        TYPE_BOOL,
        TYPE_SBYTE,
        TYPE_UBYTE,
        TYPE_SSHORT,
        TYPE_USHORT,
        TYPE_SINT,
        TYPE_UINT,
        TYPE_FLOAT,
    )


def _coerce_float(raw: Any, field_name: str) -> float:
    try:
        value = float(str(raw).strip())
        packed = struct.pack(">f", value)
    except (TypeError, ValueError, struct.error) as exc:
        raise PsoPatchError(f"invalid float value {raw!r} for {field_name}") from exc
    return struct.unpack(">f", packed)[0]


def _coerce_value(entry: SchemaEntry, raw: Any, field_name: str) -> Any:
    kind = entry.kind
    if kind == TYPE_FLOAT:
        return _coerce_float(raw, field_name)
    if kind == TYPE_BOOL:
        text = str(raw).strip().lower()
        if text in ("true", "1"):
            return 1
        if text in ("false", "0"):
            return 0
        raise PsoPatchError(f"invalid bool value {raw!r} for {field_name}")
    if kind in (TYPE_SBYTE, TYPE_UBYTE, TYPE_SSHORT, TYPE_USHORT, TYPE_SINT, TYPE_UINT):
        try:
            return int(str(raw).strip(), 0)
        except ValueError as exc:
            raise PsoPatchError(f"invalid integer value {raw!r} for {field_name}") from exc
    raise PsoPatchError(f"field {field_name} has unsupported scalar type {kind:#x}")


def _read_scalar(
    data: bytes | bytearray,
    offset: int,
    limit: int,
    entry: SchemaEntry,
    field_name: str,
) -> Any:
    kind = entry.kind
    sizes = {
        TYPE_BOOL: 1,
        TYPE_SBYTE: 1,
        TYPE_UBYTE: 1,
        TYPE_SSHORT: 2,
        TYPE_USHORT: 2,
        TYPE_SINT: 4,
        TYPE_UINT: 4,
        TYPE_FLOAT: 4,
    }
    size = sizes.get(kind)
    if size is None:
        raise PsoPatchError(f"field {field_name} has unsupported scalar type {kind:#x}")
    if offset < 0 or offset + size > limit:
        raise PsoPatchError(f"field {field_name} lies outside its data block")
    if kind == TYPE_BOOL:
        return 1 if data[offset] else 0
    formats = {
        TYPE_SBYTE: ">b",
        TYPE_UBYTE: ">B",
        TYPE_SSHORT: ">h",
        TYPE_USHORT: ">H",
        TYPE_SINT: ">i",
        TYPE_UINT: ">I",
        TYPE_FLOAT: ">f",
    }
    return struct.unpack_from(formats[kind], data, offset)[0]


def _write_scalar(
    data: bytearray,
    offset: int,
    limit: int,
    entry: SchemaEntry,
    field_name: str,
    value: Any,
) -> None:
    kind = entry.kind
    sizes = {
        TYPE_BOOL: 1,
        TYPE_SBYTE: 1,
        TYPE_UBYTE: 1,
        TYPE_SSHORT: 2,
        TYPE_USHORT: 2,
        TYPE_SINT: 4,
        TYPE_UINT: 4,
        TYPE_FLOAT: 4,
    }
    size = sizes.get(kind)
    if size is None:
        raise PsoPatchError(f"field {field_name} has unsupported scalar type {kind:#x}")
    if offset < 0 or offset + size > limit:
        raise PsoPatchError(f"field {field_name} lies outside its data block")
    if kind == TYPE_BOOL:
        data[offset] = 1 if value else 0
        return
    formats = {
        TYPE_SBYTE: ">b",
        TYPE_UBYTE: ">B",
        TYPE_SSHORT: ">h",
        TYPE_USHORT: ">H",
        TYPE_SINT: ">i",
        TYPE_UINT: ">I",
        TYPE_FLOAT: ">f",
    }
    try:
        struct.pack_into(formats[kind], data, offset, value)
    except struct.error as exc:
        raise PsoPatchError(f"value {value!r} does not fit {field_name}") from exc


def _pso_checksum(data: bytes | bytearray) -> int:
    """Checksum used by PSO CHKS sections (verified on vanilla GTA V files)."""
    value = 0x3FAC7125
    for byte in data:
        if byte >= 128:
            byte -= 256
        value = (value + byte) & 0xFFFFFFFF
        value = (value + (value << 10)) & 0xFFFFFFFF
        value ^= value >> 6
    value = (value + (value << 3)) & 0xFFFFFFFF
    value ^= value >> 11
    value = (value + (value << 15)) & 0xFFFFFFFF
    return value & 0xFFFFFFFF


def _update_checksum(data: bytearray, chks: Section) -> None:
    if chks.length != 20 or chks.end != len(data):
        raise PsoPatchError("CHKS section is not the expected 20-byte trailer")
    file_size = struct.unpack_from(">I", data, chks.start + 8)[0]
    if file_size != len(data):
        raise PsoPatchError(
            f"CHKS FileSize {file_size} does not match file length {len(data)}"
        )
    data[chks.start + 8 : chks.start + 16] = b"\0" * 8
    checksum = _pso_checksum(data)
    struct.pack_into(">I", data, chks.start + 8, len(data))
    struct.pack_into(">I", data, chks.start + 12, checksum)


def apply_edits(vanilla_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    """Apply camera metadata edits in place and return the patched PSO bytes."""
    data = bytearray(vanilla_data)
    sections = _parse_sections(data)
    root_id, blocks = _parse_blocks(data, sections)
    structs = _parse_schema(data, sections)
    psin = sections[b"PSIN"]

    root_block = blocks[root_id - 1]
    root_info = structs.get(root_block.name_hash)
    if root_info is None:
        raise PsoPatchError(f"root struct {root_block.name_hash:#x} is missing from PSCH")

    metadata_field = _find_field(root_info, "MetadataList")
    if metadata_field is None or metadata_field.kind != TYPE_ARRAY:
        raise PsoPatchError("root struct has no MetadataList array field")
    item_index = metadata_field.key & 0xFFFF
    if item_index >= len(root_info.entries):
        raise PsoPatchError("MetadataList item type index is out of range")
    item_entry = root_info.entries[item_index]
    if (
        item_entry.name_hash != ARRAYINFO
        or item_entry.kind != TYPE_STRUCTURE
        or item_entry.sub not in (3, 4)
    ):
        raise PsoPatchError("MetadataList is not an array of structure pointers")

    list_abs = psin.start + root_block.offset + metadata_field.offset
    if metadata_field.offset + 16 > root_info.length:
        raise PsoPatchError("MetadataList array header extends past its structure")
    list_ptr = _u32(data, list_abs, psin.end, "MetadataList pointer")
    list_block_id = list_ptr & 0xFFF
    list_offset = list_ptr >> 12
    list_count = _u16(data, list_abs + 8, psin.end, "MetadataList count")
    if list_count == 0 or list_block_id == 0:
        raise PsoPatchError("MetadataList is empty")
    list_block = blocks[list_block_id - 1]
    if list_offset + list_count * 8 > list_block.length:
        raise PsoPatchError("MetadataList pointers extend past their block")
    list_items_abs = psin.start + list_block.offset + list_offset

    for edit in edits:
        item_type = edit.get("item_type")
        where = edit.get("where")
        field = edit.get("field")
        if not item_type or not field or not isinstance(where, dict) or not where:
            raise PsoPatchError(
                "cameras.ymt edit requires 'item_type', non-empty 'where', and 'field'"
            )
        if "value" not in edit:
            raise PsoPatchError(f"cameras.ymt edit is missing 'value': {edit}")
        type_hash = joaat(str(item_type))
        matched = 0

        for index in range(list_count):
            pos = list_items_abs + index * 8
            packed = _u32(data, pos, psin.end, "MetadataList item pointer")
            block_id = packed & 0xFFF
            if block_id == 0:
                continue
            item_offset = packed >> 12
            block = blocks[block_id - 1]
            if block.name_hash != type_hash:
                continue
            info = structs.get(block.name_hash)
            if info is None:
                raise PsoPatchError(f"item struct {block.name_hash:#x} is missing from PSCH")
            if item_offset + info.length > block.length:
                raise PsoPatchError(
                    f"item at block {block_id} offset {item_offset:#x} exceeds its block"
                )
            item_abs = psin.start + block.offset + item_offset
            item_limit = item_abs + info.length

            matches = True
            for where_name, where_value in where.items():
                where_entry = _find_field(info, str(where_name))
                if where_entry is None or not _is_scalar(where_entry.kind):
                    matches = False
                    break
                expected = _coerce_value(where_entry, where_value, str(where_name))
                actual = _read_scalar(
                    data,
                    item_abs + where_entry.offset,
                    item_limit,
                    where_entry,
                    str(where_name),
                )
                if actual != expected:
                    matches = False
                    break
            if not matches:
                continue

            field_name = str(field)
            field_entry, component_offset = _resolve_field(info, field_name)
            if field_entry is None:
                raise PsoPatchError(f"item matched but has no field {field_name!r}")
            if component_offset is None and not _is_scalar(field_entry.kind):
                raise PsoPatchError(
                    f"item matched but field {field_name!r} is not a scalar or vector component"
                )
            if component_offset is not None:
                vector_end = (
                    item_abs
                    + field_entry.offset
                    + VECTOR_SIZES[field_entry.kind]
                )
                if vector_end > item_limit:
                    raise PsoPatchError(
                        f"vector field {field_name!r} exceeds its structure"
                    )

            op = str(edit.get("op", "set"))
            if op not in ("set", "add"):
                raise PsoPatchError(f"unsupported edit op {op!r} for {field_name}")
            is_float_target = (
                component_offset is not None or field_entry.kind == TYPE_FLOAT
            )
            if op == "add" and not is_float_target:
                raise PsoPatchError(f"'add' op requires a float field: {field_name}")

            if is_float_target:
                value = _coerce_float(edit["value"], field_name)
            else:
                value = _coerce_value(field_entry, edit["value"], field_name)

            if component_offset is not None:
                target_abs = item_abs + field_entry.offset + component_offset
                if target_abs < 0 or target_abs + 4 > item_limit:
                    raise PsoPatchError(f"field {field_name} lies outside its structure")
                if op == "add":
                    current = struct.unpack_from(">f", data, target_abs)[0]
                    value = struct.unpack(">f", struct.pack(">f", current + value))[0]
                struct.pack_into(">f", data, target_abs, value)
            else:
                target_abs = item_abs + field_entry.offset
                if op == "add":
                    current = _read_scalar(
                        data,
                        target_abs,
                        item_limit,
                        field_entry,
                        field_name,
                    )
                    value = struct.unpack(">f", struct.pack(">f", current + value))[0]
                _write_scalar(
                    data,
                    target_abs,
                    item_limit,
                    field_entry,
                    field_name,
                    value,
                )
            matched += 1

        expected_count = edit.get("expected_count")
        if expected_count is not None and matched != int(expected_count):
            raise PsoPatchError(
                f"edit matched {matched} items, expected {expected_count}: {edit}"
            )
        if matched == 0:
            raise PsoPatchError(f"edit matched no items: {edit}")

    _update_checksum(data, sections[b"CHKS"])
    return bytes(data)
