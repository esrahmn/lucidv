#!/usr/bin/env python3
"""In-place & relocated-block binary patcher for GTA V RSC7 Meta scenario files (.ymt).

GTA V scenario region files are RSC7 v2 resources whose deflated body is a
little-endian ``rage::parMeta`` (``0DRP``) image containing 64-byte
``CScenarioPoint`` records:

- ``+0x15`` (``off + 0x05``): ``iType`` (u8, index into ``LookUps/TypeNames``)
- ``+0x16`` (``off + 0x06``): ``ModelSetId`` (u8, index into ``PedModelSetNames``
  or ``VehicleModelSetNames``)
- ``+0x1a`` (``off + 0x0a``): ``uAvailableInMpSp`` (u8, 0=Both, 1=SP only, 2=MP only)
- ``+0x1b`` (``off + 0x0b``): ``iTimeStartOverride`` (u8, hour 0..24)
- ``+0x1c`` (``off + 0x0c``): ``iTimeEndOverride`` (u8, hour 0..24)
- ``+0x24`` (``off + 0x14``): ``Flags`` (u32 LE bitmask)
- ``+0x30`` (``off + 0x20``): ``vPositionAndDirection`` (4 x float32)

All edits preserve Rockstar's original ``StructureInfos`` (13), ``EnumInfos`` (5),
``ChainingGraph``, ``EntityOverrides``, and ``Clusters`` byte-for-byte. (We
intentionally avoid ``rage resource build`` on scenario regions because
``rage 0.29.0`` drops 3 of 5 enum tables on ``CScenarioPointRegion``, causing
GTA V to crash on stream-in.)

When ``add_lookups`` or ``append_points`` is used, only the grown ``DataBlock``(s)
(``Region.Points.MyPoints`` and/or ``LookUps``) are relocated to the tail of a
single contiguous power-of-two RSC7 virtual page (updating ``sys_flags``,
``pgBase::m_BlockMap``, ``DataBlocks`` entries, ``CScenarioPointRegion`` counts,
and rebuilding ``hash_E529D603`` in place with bit-15 ``ExtendedRange`` tracking).
"""

from __future__ import annotations

import math
import re
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

import cameras_pso as pso

RSC7_MAGIC = b"RSC7"
HEADER_SIZE = 16
POINT_SIZE = 64
CHAIN_NODE_SIZE = 32
CHAIN_NODE_STRUCT_HASH = 0xC71EC7F7
OFF_TYPE = 0x05
OFF_MODEL_SET = 0x06
OFF_AVAILABLE_IN_MPSP = 0x0A
OFF_TIME_START = 0x0B
OFF_TIME_END = 0x0C
OFF_FLAGS = 0x14

# Verified CScenarioPoint.Flags (u32 LE at record +0x24, off +0x14)
SCENARIO_FLAG_BITS: dict[str, int] = {
    "IgnoreMaxInRange": 1 << 0,
    "NoSpawn": 1 << 1,
    "StationaryReactions": 1 << 2,
    "EventsInRadiusTriggerThreatResponse": 1 << 13,
    "NoVehicleSpawnMaxDistance": 1 << 21,
    "ExtendedRange": 1 << 22,
    "HighPriority": 1 << 24,
    "UseVehicleFrontForArrival": 1 << 29,
}

# Offsets inside CScenarioPointRegion (376 B, struct 0x58FCEA50)
REG_OFF_MYPOINTS = 0x018
REG_OFF_ACCEL_GRID = 0x0B8
REG_OFF_GRID_INDICES = 0x0F8
REG_OFF_LOOKUPS = (
    ("TypeNames", 0x118),
    ("PedModelSetNames", 0x128),
    ("VehicleModelSetNames", 0x138),
    ("GroupNames", 0x148),
    ("InteriorNames", 0x158),
    ("RequiredIMapNames", 0x168),
)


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


def _canonical_token(name: str) -> str:
    """Normalize a scenario/modelset name or hash_XXXXXXXX token for matching."""
    text = name.strip()
    if re.fullmatch(r"hash_[0-9A-Fa-f]{8}", text):
        return f"hash_{text[5:].upper()}"
    return f"hash_{pso.joaat(text.lower()):08X}"


def _token_to_u32(name: str) -> int:
    text = name.strip()
    if re.fullmatch(r"hash_[0-9A-Fa-f]{8}", text):
        return int(text[5:], 16)
    return pso.joaat(text.lower())


def _resolve_lookup_index(lookup_items: list[str], label: str, name: str) -> int:
    want_raw = name.strip()
    want_hash = _canonical_token(want_raw)
    for idx, val in enumerate(lookup_items):
        if val == want_raw or _canonical_token(val) == want_hash:
            return idx
    raise ScenarioPatchError(f"lookup {label!r} has no entry matching {name!r}")


def _flags_mask(flag_names: Any, label: str) -> int:
    if not isinstance(flag_names, list) or not flag_names:
        raise ScenarioPatchError(f"{label} must be a non-empty list of flag names")
    mask = 0
    for name in flag_names:
        if not isinstance(name, str) or name not in SCENARIO_FLAG_BITS:
            raise ScenarioPatchError(
                f"unsupported scenario flag {name!r} in {label} "
                f"(supported: {sorted(SCENARIO_FLAG_BITS)})"
            )
        mask |= SCENARIO_FLAG_BITS[name]
    return mask


def _parse_parmeta_header(body: bytes) -> dict[str, Any]:
    if len(body) < 0x50 or body[0x10:0x14] != b"0DRP":
        raise ScenarioPatchError("decompressed RSC7 body is not a valid parMeta ('0DRP')")
    bm_ptr = struct.unpack_from("<Q", body, 0x08)[0]
    root_blk = struct.unpack_from("<I", body, 0x1C)[0]
    s_ptr, e_ptr, d_ptr = struct.unpack_from("<QQQ", body, 0x20)
    s_cnt, e_cnt, d_cnt = struct.unpack_from("<HHH", body, 0x48)
    d_off = d_ptr & 0x0FFFFFFF
    blocks: list[dict[str, Any]] = []
    for bi in range(d_cnt):
        entry_off = d_off + bi * 16
        struct_hash, block_len, blk_ptr = struct.unpack_from("<IIQ", body, entry_off)
        blocks.append(
            {
                "index": bi + 1,  # 1-based Meta block index
                "entry_off": entry_off,
                "struct_hash": struct_hash,
                "length": block_len,
                "offset": blk_ptr & 0x0FFFFFFF,
                "raw_ptr": blk_ptr,
            }
        )
    return {
        "bm_off": bm_ptr & 0x0FFFFFFF,
        "root_blk": root_blk,
        "struct_cnt": s_cnt,
        "enum_cnt": e_cnt,
        "data_cnt": d_cnt,
        "data_table_off": d_off,
        "blocks": blocks,
    }


def _parse_parmeta_point_blocks(body: bytes) -> list[tuple[int, int]]:
    """Return list of (offset, count) for all CScenarioPoint (0xf48f9112) blocks."""
    meta = _parse_parmeta_header(body)
    blocks: list[tuple[int, int]] = []
    for blk in meta["blocks"]:
        if blk["struct_hash"] == 0xF48F9112:
            if blk["length"] % POINT_SIZE != 0:
                raise ScenarioPatchError(
                    f"CScenarioPoint block length {blk['length']} is not a multiple of 64"
                )
            blocks.append((blk["offset"], blk["length"] // POINT_SIZE))
    if not blocks:
        raise ScenarioPatchError("no CScenarioPoint (0xf48f9112) data blocks found")
    return blocks


def _parse_parmeta_chain_nodes_block(body: bytes, expected_count: int) -> int | None:
    """Return the byte offset of the CScenarioChainingNode (0xc71ec7f7) block, or None."""
    if expected_count == 0:
        return None
    meta = _parse_parmeta_header(body)
    matches = [b for b in meta["blocks"] if b["struct_hash"] == CHAIN_NODE_STRUCT_HASH]
    if len(matches) != 1:
        raise ScenarioPatchError(
            f"expected 1 CScenarioChainingNode block, found {len(matches)}"
        )
    blk = matches[0]
    if blk["length"] != expected_count * CHAIN_NODE_SIZE:
        raise ScenarioPatchError(
            f"CScenarioChainingNode block length {blk['length']} != "
            f"{expected_count} * {CHAIN_NODE_SIZE}"
        )
    return blk["offset"]


def _map_xml_points_to_offsets(
    root: ET.Element, body: bytes
) -> list[dict[str, Any]]:
    """Match each MyPoints/Item in dumped XML to its exact 64-byte offset in body."""
    point_blocks = _parse_parmeta_point_blocks(body)
    by_sig: dict[tuple[int, int, int, int, bytes], list[int]] = {}
    all_offsets: list[int] = []
    for blk_off, count in point_blocks:
        for i in range(count):
            off = blk_off + i * POINT_SIZE + 0x10
            all_offsets.append(off)
            sig = (
                body[off + OFF_TYPE],
                body[off + OFF_MODEL_SET],
                body[off + OFF_TIME_START],
                body[off + OFF_TIME_END],
                body[off + 0x20 : off + 0x30],
            )
            by_sig.setdefault(sig, []).append(off)

    chained_xy: set[tuple[float, float]] = set()
    for node in root.findall("ChainingGraph/Nodes/Item"):
        pos = node.find("Position")
        if pos is not None and "x" in pos.attrib and "y" in pos.attrib:
            chained_xy.add(
                (round(float(pos.attrib["x"]), 2), round(float(pos.attrib["y"]), 2))
            )

    xml_pts = root.findall(".//Points/MyPoints/Item")
    if not xml_pts:
        raise ScenarioPatchError("scenario XML has no MyPoints/Item entries")

    used_offsets: set[int] = set()
    mapped: list[dict[str, Any]] = []
    for idx, pt in enumerate(xml_pts):
        tp = int(pt.find("iType").attrib["value"])
        ms = int(pt.find("ModelSetId").attrib["value"])
        ts = int(pt.find("iTimeStartOverride").attrib["value"])
        te = int(pt.find("iTimeEndOverride").attrib["value"])
        pos = pt.find("vPositionAndDirection")
        x = float(pos.attrib["x"])
        y = float(pos.attrib["y"])
        z = float(pos.attrib["z"])
        w = float(pos.attrib["w"])
        pos_bytes = struct.pack("<ffff", x, y, z, w)

        sig = (tp, ms, ts, te, pos_bytes)
        candidates = [o for o in by_sig.get(sig, []) if o not in used_offsets]
        if not candidates:
            for off in all_offsets:
                if off in used_offsets:
                    continue
                if (
                    body[off + OFF_TYPE] == tp
                    and body[off + OFF_MODEL_SET] == ms
                    and body[off + OFF_TIME_START] == ts
                    and body[off + OFF_TIME_END] == te
                ):
                    bx, by, bz, bw = struct.unpack_from("<ffff", body, off + 0x20)
                    if (
                        abs(bx - x) < 1e-4
                        and abs(by - y) < 1e-4
                        and abs(bz - z) < 1e-4
                        and abs(bw - w) < 1e-4
                    ):
                        candidates.append(off)
                        break
        if not candidates:
            raise ScenarioPatchError(
                f"failed to locate binary offset for MyPoints/Item #{idx}"
            )
        off = candidates[0]
        used_offsets.add(off)
        mapped.append(
            {
                "index": idx,
                "offset": off,
                "type": tp,
                "model_set": ms,
                "start": ts,
                "end": te,
                "x": x,
                "y": y,
                "z": z,
                "w": w,
                "chained": (round(x, 2), round(y, 2)) in chained_xy,
            }
        )
    return mapped


def _align16(n: int) -> int:
    return (n + 15) & ~15


def _single_page_rsc7_flags(min_size: int) -> tuple[int, int]:
    """Return (sys_flags, page_size) for the smallest single power-of-2 RSC7 page."""
    # Standard GTA V single virtual page encoding: 0x08000000 | shift -> size = 512 << shift
    for shift in range(4, 16):
        size = 512 << shift
        if size >= min_size:
            return (0x08000000 | shift), size
    raise ScenarioPatchError(f"required RSC7 body size {min_size} exceeds single-page limit")


def _rebuild_lookups_and_append_points(
    header: bytes,
    data: bytearray,
    lookups: dict[str, list[str]],
    add_lookups_ops: list[dict[str, Any]],
    append_specs: list[dict[str, Any]],
    grid_meta: dict[str, Any],
    resort_points: bool = False,
) -> tuple[bytes, bytearray]:
    """Relocate grown LookUps and/or Region.MyPoints blocks into a single RSC7 page."""
    meta = _parse_parmeta_header(bytes(data))
    root_blk = next(
        (b for b in meta["blocks"] if b["index"] == meta["root_blk"]), None
    )
    if root_blk is None or root_blk["struct_hash"] != 0x58FCEA50:
        raise ScenarioPatchError("cannot locate CScenarioPointRegion root block")
    reg_off = root_blk["offset"]

    # Read Region.Points.MyPoints descriptor
    mp_ptr, _, mp_cnt, _mp_cap = struct.unpack_from("<IIHH", data, reg_off + REG_OFF_MYPOINTS)
    mp_blk_idx = mp_ptr & 0xFFF
    mp_blk_rel = (mp_ptr >> 12) & 0xFFFFF
    if mp_blk_rel != 0:
        raise ScenarioPatchError(f"unexpected non-zero MyPoints block offset {mp_blk_rel}")
    mp_blk = next((b for b in meta["blocks"] if b["index"] == mp_blk_idx), None)
    if mp_blk is None or mp_blk["struct_hash"] != 0xF48F9112:
        raise ScenarioPatchError(f"cannot locate Region.Points.MyPoints block {mp_blk_idx}")
    if mp_blk["length"] != mp_cnt * POINT_SIZE:
        raise ScenarioPatchError(
            f"Region.Points.MyPoints block length {mp_blk['length']} != {mp_cnt} * 64"
        )

    # Read hash_E529D603 descriptor
    gi_ptr, _, gi_cnt, _gi_cap = struct.unpack_from("<IIHH", data, reg_off + REG_OFF_GRID_INDICES)
    gi_blk_idx = gi_ptr & 0xFFF
    gi_blk_rel = (gi_ptr >> 12) & 0xFFFFF
    gi_blk = next((b for b in meta["blocks"] if b["index"] == gi_blk_idx), None)
    if gi_blk is None or gi_blk["struct_hash"] != 0x00000013:
        raise ScenarioPatchError(f"cannot locate hash_E529D603 block {gi_blk_idx}")
    cmin_x = grid_meta["MinCellX"]
    cmax_x = grid_meta["MaxCellX"]
    cmin_y = grid_meta["MinCellY"]
    cmax_y = grid_meta["MaxCellY"]
    cdim_x = grid_meta["CellDimX"]
    cdim_y = grid_meta["CellDimY"]
    nx = cmax_x - cmin_x + 1
    ny = cmax_y - cmin_y + 1
    total_cells = nx * ny
    if gi_cnt != total_cells:
        raise ScenarioPatchError(
            f"hash_E529D603 count {gi_cnt} != AccelGrid cells {total_cells}"
        )

    # Step 1: Resolve any LookUps additions
    lookup_blk = None
    new_lookup_bytes: bytes | None = None
    new_lookup_layout: list[tuple[int, int, int]] = []  # (reg_rel, blk_rel_off, cnt)
    if add_lookups_ops:
        first_ptr, _, _, _ = struct.unpack_from("<IIHH", data, reg_off + REG_OFF_LOOKUPS[0][1])
        lk_blk_idx = first_ptr & 0xFFF
        lookup_blk = next((b for b in meta["blocks"] if b["index"] == lk_blk_idx), None)
        if lookup_blk is None or lookup_blk["struct_hash"] != 0x0000004A:
            raise ScenarioPatchError(f"cannot locate LookUps block {lk_blk_idx}")

        # Read original u32 hashes per lookup table
        table_hashes: dict[str, list[int]] = {}
        for tname, reg_rel in REG_OFF_LOOKUPS:
            arr_ptr, _, arr_cnt, _ = struct.unpack_from("<IIHH", data, reg_off + reg_rel)
            if (arr_ptr & 0xFFF) != lk_blk_idx:
                raise ScenarioPatchError(f"LookUps.{tname} is not in block {lk_blk_idx}")
            arr_off = (arr_ptr >> 12) & 0xFFFFF
            hashes = list(
                struct.unpack_from(f"<{arr_cnt}I", data, lookup_blk["offset"] + arr_off)
            )
            table_hashes[tname] = hashes

        changed_lookups = False
        for op_spec in add_lookups_ops:
            for tname, _ in REG_OFF_LOOKUPS:
                additions = op_spec.get(tname)
                if additions is None:
                    continue
                if not isinstance(additions, list):
                    raise ScenarioPatchError(f"add_lookups.{tname} must be a list")
                for raw_name in additions:
                    if not isinstance(raw_name, str) or not raw_name.strip():
                        raise ScenarioPatchError(f"invalid lookup entry {raw_name!r}")
                    h = _token_to_u32(raw_name)
                    if h not in table_hashes[tname]:
                        table_hashes[tname].append(h)
                        lookups[tname].append(raw_name.strip())
                        changed_lookups = True

        if changed_lookups:
            packed = bytearray()
            for tname, reg_rel in REG_OFF_LOOKUPS:
                rel_off = len(packed)
                hashes = table_hashes[tname]
                packed.extend(struct.pack(f"<{len(hashes)}I", *hashes))
                new_lookup_layout.append((reg_rel, rel_off, len(hashes)))
            new_lookup_bytes = bytes(packed)

    # Step 2: Build appended 64-byte CScenarioPoint records & sort all Region.MyPoints by AccelGrid cell
    new_points_bytes: bytes | None = None
    new_point_count = mp_cnt
    new_grid_u16: list[int] | None = None
    if append_specs or resort_points:
        existing_records: list[bytes] = [
            bytes(data[mp_blk["offset"] + i * POINT_SIZE : mp_blk["offset"] + (i + 1) * POINT_SIZE])
            for i in range(mp_cnt)
        ]

        appended_records: list[bytes] = []
        for idx, pt in enumerate(append_specs):
            if not isinstance(pt, dict):
                raise ScenarioPatchError(f"append_points[{idx}] must be an object")
            tp_name = pt.get("type")
            if not isinstance(tp_name, str) or not tp_name.strip():
                raise ScenarioPatchError(f"append_points[{idx}] missing 'type'")
            tp_idx = _resolve_lookup_index(lookups["TypeNames"], "TypeNames", tp_name)

            ped_ms = pt.get("ped_modelset")
            veh_ms = pt.get("vehicle_modelset")
            if ped_ms is not None and veh_ms is not None:
                raise ScenarioPatchError(
                    f"append_points[{idx}] cannot set both ped_modelset and vehicle_modelset"
                )
            if ped_ms is not None:
                ms_idx = _resolve_lookup_index(
                    lookups["PedModelSetNames"], "PedModelSetNames", str(ped_ms)
                )
            elif veh_ms is not None:
                ms_idx = _resolve_lookup_index(
                    lookups["VehicleModelSetNames"], "VehicleModelSetNames", str(veh_ms)
                )
            else:
                ms_idx = 0

            start_h = int(pt.get("start", 0))
            end_h = int(pt.get("end", 24))
            if not (0 <= start_h <= 24 and 0 <= end_h <= 24):
                raise ScenarioPatchError(
                    f"append_points[{idx}] invalid time window {start_h}..{end_h}"
                )

            pos = pt.get("pos")
            if not isinstance(pos, list) or len(pos) != 4:
                raise ScenarioPatchError(
                    f"append_points[{idx}] 'pos' must be [x, y, z, heading_rad]"
                )
            x, y, z, w = (float(v) for v in pos)
            gx = math.floor(x / cdim_x)
            gy = math.floor(y / cdim_y)
            if not (cmin_x <= gx <= cmax_x and cmin_y <= gy <= cmax_y):
                raise ScenarioPatchError(
                    f"append_points[{idx}] ({x:.2f}, {y:.2f}) -> cell ({gx}, {gy}) "
                    f"is outside AccelGrid X=[{cmin_x}..{cmax_x}] Y=[{cmin_y}..{cmax_y}]"
                )

            flags_val = 0
            if "flags" in pt and pt["flags"]:
                flags_val = _flags_mask(pt["flags"], f"append_points[{idx}].flags")

            rec = bytearray(POINT_SIZE)
            rec[0x15] = tp_idx
            rec[0x16] = ms_idx
            rec[0x1B] = start_h
            rec[0x1C] = end_h
            struct.pack_into("<I", rec, 0x24, flags_val)
            struct.pack_into("<ffff", rec, 0x30, x, y, z, w)
            appended_records.append(bytes(rec))

        all_recs = existing_records + appended_records
        by_cell: list[list[bytes]] = [[] for _ in range(total_cells)]
        for rec in all_recs:
            rx, ry = struct.unpack_from("<ff", rec, 0x30)
            gx = math.floor(rx / cdim_x)
            gy = math.floor(ry / cdim_y)
            if not (cmin_x <= gx <= cmax_x and cmin_y <= gy <= cmax_y):
                raise ScenarioPatchError(
                    f"point ({rx:.2f}, {ry:.2f}) -> cell ({gx}, {gy}) outside AccelGrid"
                )
            cell = (gy - cmin_y) * nx + (gx - cmin_x)
            by_cell[cell].append(rec)

        sorted_buf = bytearray()
        grid_u16: list[int] = []
        running = 0
        ext_bit = SCENARIO_FLAG_BITS["ExtendedRange"]
        for cell in range(total_cells):
            recs = by_cell[cell]
            has_ext = False
            for rec in recs:
                sorted_buf.extend(rec)
                if struct.unpack_from("<I", rec, 0x24)[0] & ext_bit:
                    has_ext = True
            running += len(recs)
            if running >= 0x8000:
                raise ScenarioPatchError(f"point count {running} overflows 15-bit AccelGrid index")
            grid_u16.append(running | (0x8000 if has_ext else 0))

        new_points_bytes = bytes(sorted_buf)
        new_point_count = running
        new_grid_u16 = grid_u16

    if new_points_bytes is None and new_lookup_bytes is None:
        return header, data

    # Fast in-place path when only re-sorting existing Region.MyPoints (no growth)
    if (
        new_points_bytes is not None
        and len(new_points_bytes) == mp_blk["length"]
        and new_lookup_bytes is None
    ):
        assert new_grid_u16 is not None
        data[mp_blk["offset"] : mp_blk["offset"] + mp_blk["length"]] = new_points_bytes
        struct.pack_into(
            f"<{len(new_grid_u16)}H",
            data,
            gi_blk["offset"] + gi_blk_rel,
            *new_grid_u16,
        )
        return header, data

    # Step 3: Allocate relocated tail inside a single contiguous power-of-2 RSC7 virtual page
    cursor = _align16(len(data))
    mp_new_off: int | None = None
    lk_new_off: int | None = None

    if new_points_bytes is not None:
        mp_new_off = cursor
        cursor = _align16(cursor + len(new_points_bytes))
    if new_lookup_bytes is not None:
        lk_new_off = cursor
        cursor = _align16(cursor + len(new_lookup_bytes))

    new_sys_flags, new_page_size = _single_page_rsc7_flags(cursor)
    new_data = bytearray(new_page_size)
    new_data[: len(data)] = data

    # Update pgBase::m_BlockMap virtual page count -> 1
    bm_off = meta["bm_off"]
    if bm_off + 12 > len(data):
        raise ScenarioPatchError(f"invalid pgBase::m_BlockMap offset 0x{bm_off:X}")
    struct.pack_into("<I", new_data, bm_off + 0x08, 1)

    if new_points_bytes is not None and mp_new_off is not None:
        # Zero old blk[3] region cleanly, write relocated blk[3]
        new_data[mp_blk["offset"] : mp_blk["offset"] + mp_blk["length"]] = bytes(mp_blk["length"])
        new_data[mp_new_off : mp_new_off + len(new_points_bytes)] = new_points_bytes
        # Update DataBlocks[mp_blk]
        struct.pack_into(
            "<IIQ",
            new_data,
            mp_blk["entry_off"],
            mp_blk["struct_hash"],
            len(new_points_bytes),
            0x50000000 | mp_new_off,
        )
        # Update CScenarioPointRegion.Points.MyPoints Count & Capacity
        struct.pack_into("<HH", new_data, reg_off + REG_OFF_MYPOINTS + 8, new_point_count, new_point_count)
        # Update hash_E529D603 in place inside blk[9]
        assert new_grid_u16 is not None
        struct.pack_into(
            f"<{len(new_grid_u16)}H",
            new_data,
            gi_blk["offset"] + gi_blk_rel,
            *new_grid_u16,
        )

    if new_lookup_bytes is not None and lk_new_off is not None and lookup_blk is not None:
        new_data[lookup_blk["offset"] : lookup_blk["offset"] + lookup_blk["length"]] = bytes(
            lookup_blk["length"]
        )
        new_data[lk_new_off : lk_new_off + len(new_lookup_bytes)] = new_lookup_bytes
        struct.pack_into(
            "<IIQ",
            new_data,
            lookup_blk["entry_off"],
            lookup_blk["struct_hash"],
            len(new_lookup_bytes),
            0x50000000 | lk_new_off,
        )
        for reg_rel, rel_off, cnt in new_lookup_layout:
            meta_ptr = (rel_off << 12) | (lookup_blk["index"] & 0xFFF)
            struct.pack_into("<IIHH", new_data, reg_off + reg_rel, meta_ptr, 0, cnt, cnt)

    # Update RSC7 header sys_flags
    magic, version, _old_sf, gfx_flags = struct.unpack_from("<4sIII", header, 0)
    new_header = struct.pack("<4sIII", magic, version, new_sys_flags, gfx_flags)
    return new_header, new_data


def _verify_relocated_output(
    out_bytes: bytes,
    orig_meta: dict[str, Any],
    expected_region_points: int,
    grid_meta: dict[str, Any],
    moved_chain_checks: list[tuple[int, float, float, float]] | None = None,
) -> None:
    """Strict post-build invariant check via rage resource dump."""
    _, body = _decompress(out_bytes)
    new_meta = _parse_parmeta_header(body)
    if (
        new_meta["struct_cnt"] != orig_meta["struct_cnt"]
        or new_meta["enum_cnt"] != orig_meta["enum_cnt"]
        or new_meta["data_cnt"] != orig_meta["data_cnt"]
    ):
        raise ScenarioPatchError(
            f"parMeta table count drift: structs={new_meta['struct_cnt']} "
            f"enums={new_meta['enum_cnt']} blocks={new_meta['data_cnt']}"
        )

    with tempfile.TemporaryDirectory(prefix="lucidv-scen-vfy-") as td:
        out_ymt = Path(td) / "out.ymt"
        out_ymt.write_bytes(out_bytes)
        dump = subprocess.run(
            ["rage", "resource", "dump", str(out_ymt)],
            capture_output=True,
            text=True,
        )
        if dump.returncode != 0:
            raise ScenarioPatchError(
                f"post-build rage resource dump failed: {dump.stderr.strip()}"
            )
        root = ET.fromstring(dump.stdout)

    reg_pts = root.findall("./Points/MyPoints/Item")
    if len(reg_pts) != expected_region_points:
        raise ScenarioPatchError(
            f"post-build Region.MyPoints={len(reg_pts)}, expected {expected_region_points}"
        )

    vals = [int(x) for x in (root.findtext("hash_E529D603") or "").split()]
    nx = grid_meta["MaxCellX"] - grid_meta["MinCellX"] + 1
    ny = grid_meta["MaxCellY"] - grid_meta["MinCellY"] + 1
    if len(vals) != nx * ny:
        raise ScenarioPatchError(f"post-build hash_E529D603 len={len(vals)}, expected {nx * ny}")
    if (vals[-1] & 0x7FFF) != expected_region_points:
        raise ScenarioPatchError(
            f"post-build hash_E529D603[-1]={vals[-1] & 0x7FFF}, expected {expected_region_points}"
        )
    for cell, rv in enumerate(vals):
        s = 0 if cell == 0 else (vals[cell - 1] & 0x7FFF)
        e = rv & 0x7FFF
        if e < s:
            raise ScenarioPatchError(f"non-monotonic hash_E529D603 at cell {cell}")
        cy, cx = divmod(cell, nx)
        gx, gy = grid_meta["MinCellX"] + cx, grid_meta["MinCellY"] + cy
        has_ext = False
        for pi in range(s, e):
            pos = reg_pts[pi].find("vPositionAndDirection")
            x, y = float(pos.attrib["x"]), float(pos.attrib["y"])
            if math.floor(x / grid_meta["CellDimX"]) != gx or math.floor(y / grid_meta["CellDimY"]) != gy:
                raise ScenarioPatchError(
                    f"post-build AccelGrid mismatch on point #{pi} at cell {cell}"
                )
            if "ExtendedRange" in (reg_pts[pi].findtext("Flags") or ""):
                has_ext = True
        if has_ext != bool(rv & 0x8000):
            raise ScenarioPatchError(f"post-build ExtendedRange bit15 mismatch at cell {cell}")

    if moved_chain_checks:
        xml_nodes = root.findall("./ChainingGraph/Nodes/Item")
        pt_coords = []
        for it in reg_pts:
            p = it.find("vPositionAndDirection")
            pt_coords.append((float(p.attrib["x"]), float(p.attrib["y"]), float(p.attrib["z"])))
        for node_idx, tx, ty, tz in moved_chain_checks:
            if not (0 <= node_idx < len(xml_nodes)):
                raise ScenarioPatchError(f"post-build ChainingGraph node #{node_idx} out of range")
            np = xml_nodes[node_idx].find("Position")
            nx, ny, nz = float(np.attrib["x"]), float(np.attrib["y"]), float(np.attrib["z"])
            if abs(nx - tx) > 1e-3 or abs(ny - ty) > 1e-3 or abs(nz - tz) > 1e-3:
                raise ScenarioPatchError(
                    f"post-build ChainingGraph node #{node_idx} position mismatch: "
                    f"got ({nx}, {ny}, {nz}), expected ({tx}, {ty}, {tz})"
                )
            if not any(
                abs(px - tx) <= 1e-3 and abs(py - ty) <= 1e-3 and abs(pz - tz) <= 1e-3
                for px, py, pz in pt_coords
            ):
                raise ScenarioPatchError(
                    f"post-build ChainingGraph node #{node_idx} at ({tx}, {ty}, {tz}) "
                    f"has no matching MyPoints record"
                )


def _apply_structured_rules(
    data: bytearray,
    tp_names: list[str],
    pms_names: list[str],
    vms_names: list[str],
    points: list[dict[str, Any]],
    edits: list[dict[str, Any]],
    chain_nodes_off: int | None = None,
    chain_nodes_count: int = 0,
    grid_meta: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, list[tuple[int, float, float, float]]]:
    def write_window(rec: dict[str, Any], start: int, end: int) -> None:
        if not (0 <= start <= 24 and 0 <= end <= 24):
            raise ScenarioPatchError(f"invalid time window {start}..{end}")
        off = rec["offset"]
        data[off + OFF_TIME_START] = start
        data[off + OFF_TIME_END] = end
        rec["start"] = start
        rec["end"] = end

    def write_type(rec: dict[str, Any], new_type: int) -> None:
        if rec["chained"]:
            raise ScenarioPatchError(
                f"refusing to change iType on ChainingGraph point #{rec['index']}"
            )
        data[rec["offset"] + OFF_TYPE] = new_type
        rec["type"] = new_type

    def write_ms(rec: dict[str, Any], new_ms: int) -> None:
        data[rec["offset"] + OFF_MODEL_SET] = new_ms
        rec["model_set"] = new_ms

    def write_avail(rec: dict[str, Any], avail: int) -> None:
        if isinstance(avail, bool) or not isinstance(avail, int) or not (0 <= avail <= 2):
            raise ScenarioPatchError(
                f"invalid set_available_in_mp_sp {avail!r} (expected 0=Both, 1=SP, 2=MP)"
            )
        data[rec["offset"] + OFF_AVAILABLE_IN_MPSP] = avail

    def write_flags(rec: dict[str, Any], set_mask: int, clear_mask: int) -> None:
        if rec["chained"] and (clear_mask & SCENARIO_FLAG_BITS["NoSpawn"]):
            raise ScenarioPatchError(
                f"refusing to clear NoSpawn on ChainingGraph point #{rec['index']}"
            )
        off = rec["offset"] + OFF_FLAGS
        cur = struct.unpack_from("<I", data, off)[0]
        nxt = (cur | set_mask) & ~clear_mask
        struct.pack_into("<I", data, off, nxt)

    def write_pos(rec: dict[str, Any], pos_spec: Any) -> None:
        if rec["chained"]:
            raise ScenarioPatchError(
                f"refusing to move ChainingGraph point #{rec['index']}"
            )
        if not isinstance(pos_spec, list) or len(pos_spec) != 4:
            raise ScenarioPatchError(f"set_pos expects [x, y, z, w], got {pos_spec!r}")
        nx, ny, nz, nw = (float(v) for v in pos_spec)
        if "x" in rec and "y" in rec:
            old_cell = (math.floor(rec["x"] / 32.0), math.floor(rec["y"] / 32.0))
            new_cell = (math.floor(nx / 32.0), math.floor(ny / 32.0))
            if old_cell != new_cell:
                raise ScenarioPatchError(
                    f"set_pos on point #{rec['index']} crosses AccelGrid cell "
                    f"{old_cell} -> {new_cell}"
                )
        struct.pack_into("<ffff", data, rec["offset"] + 0x20, nx, ny, nz, nw)
        rec["x"], rec["y"], rec["z"], rec["w"] = nx, ny, nz, nw

    tp_names = list(tp_names)
    pms_names = list(pms_names)
    vms_names = list(vms_names)
    local_tables = {
        "TypeNames": tp_names,
        "PedModelSetNames": pms_names,
        "VehicleModelSetNames": vms_names,
    }
    add_lookups_ops: list[dict[str, Any]] = []
    append_specs: list[dict[str, Any]] = []
    resort_points = False
    moved_chain_checks: list[tuple[int, float, float, float]] = []

    for edit in edits:
        rules = edit.get("rules")
        if not isinstance(rules, list) or not rules:
            raise ScenarioPatchError("in_place_patch edit requires non-empty 'rules'")
        for rule in rules:
            if not isinstance(rule, dict):
                raise ScenarioPatchError(f"invalid rule: {rule!r}")
            action = rule.get("action")

            if action == "move_chained_nodes":
                if chain_nodes_off is None or chain_nodes_count <= 0:
                    raise ScenarioPatchError(
                        "move_chained_nodes requires a ChainingGraph/Nodes block"
                    )
                node_moves = rule.get("nodes")
                if not isinstance(node_moves, list) or not node_moves:
                    raise ScenarioPatchError("move_chained_nodes requires non-empty 'nodes'")
                for item in node_moves:
                    if not isinstance(item, dict):
                        raise ScenarioPatchError(f"invalid move_chained_nodes entry: {item!r}")
                    node_idx = item.get("node_index")
                    point_idx = item.get("point_index")
                    pos_spec = item.get("pos")
                    if (
                        isinstance(node_idx, bool)
                        or not isinstance(node_idx, int)
                        or not (0 <= node_idx < chain_nodes_count)
                    ):
                        raise ScenarioPatchError(
                            f"move_chained_nodes node_index out of range: {node_idx!r}"
                        )
                    if (
                        isinstance(point_idx, bool)
                        or not isinstance(point_idx, int)
                        or not (0 <= point_idx < len(points))
                    ):
                        raise ScenarioPatchError(
                            f"move_chained_nodes point_index out of range: {point_idx!r}"
                        )
                    if not isinstance(pos_spec, list) or len(pos_spec) != 4:
                        raise ScenarioPatchError(
                            f"move_chained_nodes pos expects [x, y, z, w], got {pos_spec!r}"
                        )
                    rec = points[point_idx]
                    n_off = chain_nodes_off + node_idx * CHAIN_NODE_SIZE
                    cx, cy, cz = struct.unpack_from("<fff", data, n_off)
                    if (
                        abs(cx - rec["x"]) > 0.02
                        or abs(cy - rec["y"]) > 0.02
                        or abs(cz - rec["z"]) > 0.02
                    ):
                        raise ScenarioPatchError(
                            f"move_chained_nodes node #{node_idx} ({cx:.3f}, {cy:.3f}, {cz:.3f}) "
                            f"does not match MyPoints #{point_idx} "
                            f"({rec['x']:.3f}, {rec['y']:.3f}, {rec['z']:.3f})"
                        )
                    nx, ny, nz, nw = (float(v) for v in pos_spec)
                    cdim_x = grid_meta["CellDimX"] if grid_meta else 32.0
                    cdim_y = grid_meta["CellDimY"] if grid_meta else 32.0
                    gx, gy = math.floor(nx / cdim_x), math.floor(ny / cdim_y)
                    if grid_meta is not None and not (
                        grid_meta["MinCellX"] <= gx <= grid_meta["MaxCellX"]
                        and grid_meta["MinCellY"] <= gy <= grid_meta["MaxCellY"]
                    ):
                        raise ScenarioPatchError(
                            f"move_chained_nodes node #{node_idx} ({nx:.2f}, {ny:.2f}) -> "
                            f"cell ({gx}, {gy}) outside AccelGrid"
                        )
                    old_cell = (math.floor(rec["x"] / cdim_x), math.floor(rec["y"] / cdim_y))
                    if old_cell != (gx, gy):
                        resort_points = True
                    struct.pack_into("<fff", data, n_off, nx, ny, nz)
                    struct.pack_into("<ffff", data, rec["offset"] + 0x20, nx, ny, nz, nw)
                    rec["x"], rec["y"], rec["z"], rec["w"] = nx, ny, nz, nw
                    moved_chain_checks.append((node_idx, nx, ny, nz))
                continue

            if action == "add_lookups":
                add_lookups_ops.append(rule)
                for tname, tbl in local_tables.items():
                    extras = rule.get(tname)
                    if isinstance(extras, list):
                        existing_h = {_token_to_u32(n) for n in tbl}
                        for raw_name in extras:
                            if isinstance(raw_name, str) and raw_name.strip():
                                nh = _token_to_u32(raw_name)
                                if nh not in existing_h:
                                    tbl.append(raw_name.strip())
                                    existing_h.add(nh)
                continue
            if action == "append_points":
                pts_list = rule.get("points")
                if not isinstance(pts_list, list) or not pts_list:
                    raise ScenarioPatchError("append_points requires non-empty 'points'")
                append_specs.extend(
                    dict(p) if isinstance(p, dict) else p for p in pts_list
                )
                continue
            if action == "patch_appended":
                changes = rule.get("points")
                if changes is not None:
                    if not isinstance(changes, list) or not changes:
                        raise ScenarioPatchError("patch_appended 'points' must be non-empty")
                    for change in changes:
                        if not isinstance(change, dict):
                            raise ScenarioPatchError(f"invalid patch_appended entry: {change!r}")
                        old_pos = change.get("from_pos")
                        new_pos = change.get("pos")
                        has_window = "start" in change and "end" in change
                        add_fl = change.get("set_flags")
                        rem_fl = change.get("clear_flags")
                        if not isinstance(old_pos, list) or len(old_pos) != 4:
                            raise ScenarioPatchError(
                                "patch_appended entries require 4-value 'from_pos'"
                            )
                        if new_pos is None and not has_window and add_fl is None and rem_fl is None:
                            raise ScenarioPatchError(
                                "patch_appended entries require 'pos', 'start'/'end', 'set_flags', or 'clear_flags'"
                            )
                        if new_pos is not None and (
                            not isinstance(new_pos, list) or len(new_pos) != 4
                        ):
                            raise ScenarioPatchError(
                                "patch_appended 'pos' must be a 4-value list"
                            )
                        if add_fl is not None:
                            _flags_mask(add_fl, "patch_appended.set_flags")
                        if rem_fl is not None:
                            _flags_mask(rem_fl, "patch_appended.clear_flags")
                        old_vals = [float(v) for v in old_pos]
                        matches = []
                        for spec in append_specs:
                            if not isinstance(spec, dict):
                                continue
                            spec_pos = spec.get("pos")
                            if not isinstance(spec_pos, list) or len(spec_pos) != 4:
                                continue
                            if all(
                                abs(float(a) - b) <= 1e-4
                                for a, b in zip(spec_pos, old_vals)
                            ):
                                matches.append(spec)
                        if len(matches) != 1:
                            raise ScenarioPatchError(
                                f"patch_appended matched {len(matches)} appended points for "
                                f"from_pos={old_pos}, expected 1"
                            )
                        if new_pos is not None:
                            matches[0]["pos"] = [float(v) for v in new_pos]
                        if has_window:
                            sh, eh = int(change["start"]), int(change["end"])
                            if not (0 <= sh <= 24 and 0 <= eh <= 24):
                                raise ScenarioPatchError(
                                    f"patch_appended invalid time window {sh}..{eh}"
                                )
                            matches[0]["start"] = sh
                            matches[0]["end"] = eh
                        if add_fl is not None or rem_fl is not None:
                            cur_flags = list(matches[0].get("flags") or [])
                            if add_fl is not None:
                                for fl in add_fl:
                                    if fl not in cur_flags:
                                        cur_flags.append(fl)
                            if rem_fl is not None:
                                cur_flags = [fl for fl in cur_flags if fl not in rem_fl]
                            matches[0]["flags"] = cur_flags
                    continue

                if "start" not in rule or "end" not in rule:
                    raise ScenarioPatchError(
                        "patch_appended requires 'points' or bulk 'start'/'end'"
                    )
                sh, eh = int(rule["start"]), int(rule["end"])
                if not (0 <= sh <= 24 and 0 <= eh <= 24):
                    raise ScenarioPatchError(
                        f"patch_appended invalid time window {sh}..{eh}"
                    )
                want_types = (
                    {_canonical_token(str(t)) for t in rule["types"]}
                    if rule.get("types")
                    else None
                )
                want_vms = (
                    _canonical_token(str(rule["vehicle_modelset"]))
                    if rule.get("vehicle_modelset") is not None
                    else None
                )
                want_pms = (
                    _canonical_token(str(rule["ped_modelset"]))
                    if rule.get("ped_modelset") is not None
                    else None
                )
                matched_specs = []
                for spec in append_specs:
                    if not isinstance(spec, dict):
                        continue
                    if want_types is not None and _canonical_token(str(spec.get("type", ""))) not in want_types:
                        continue
                    if want_vms is not None and (
                        spec.get("vehicle_modelset") is None
                        or _canonical_token(str(spec["vehicle_modelset"])) != want_vms
                    ):
                        continue
                    if want_pms is not None and (
                        spec.get("ped_modelset") is None
                        or _canonical_token(str(spec["ped_modelset"])) != want_pms
                    ):
                        continue
                    matched_specs.append(spec)
                expected = rule.get("expected_count")
                if expected is not None and len(matched_specs) != int(expected):
                    raise ScenarioPatchError(
                        f"patch_appended matched {len(matched_specs)} points, expected {expected}"
                    )
                if not matched_specs:
                    raise ScenarioPatchError(f"patch_appended matched 0 points: {rule}")
                for spec in matched_specs:
                    spec["start"] = sh
                    spec["end"] = eh
                continue

            set_type = rule.get("set_type")
            new_type_idx = (
                _resolve_lookup_index(tp_names, "TypeNames", str(set_type))
                if set_type is not None
                else None
            )
            set_ped_ms = rule.get("set_ped_modelset")
            set_veh_ms = rule.get("set_vehicle_modelset")
            if set_ped_ms is not None and set_veh_ms is not None:
                raise ScenarioPatchError(
                    "cannot set both set_ped_modelset and set_vehicle_modelset"
                )
            new_ms_idx: int | None = None
            if set_ped_ms is not None:
                new_ms_idx = _resolve_lookup_index(
                    pms_names, "PedModelSetNames", str(set_ped_ms)
                )
            elif set_veh_ms is not None:
                new_ms_idx = _resolve_lookup_index(
                    vms_names, "VehicleModelSetNames", str(set_veh_ms)
                )

            set_mask = _flags_mask(rule["set_flags"], "set_flags") if "set_flags" in rule else 0
            clear_mask = _flags_mask(rule["clear_flags"], "clear_flags") if "clear_flags" in rule else 0
            set_avail = rule.get("set_available_in_mp_sp")

            if action == "patch_indices":
                indices = rule.get("indices")
                if not isinstance(indices, list) or not indices:
                    raise ScenarioPatchError("patch_indices requires non-empty 'indices'")
                for raw_i in indices:
                    if isinstance(raw_i, bool) or not isinstance(raw_i, int) or not (0 <= raw_i < len(points)):
                        raise ScenarioPatchError(f"point index out of range: {raw_i!r}")
                    rec = points[raw_i]
                    if new_type_idx is not None:
                        write_type(rec, new_type_idx)
                    if new_ms_idx is not None:
                        write_ms(rec, new_ms_idx)
                    if set_mask or clear_mask:
                        write_flags(rec, set_mask, clear_mask)
                    if set_avail is not None:
                        write_avail(rec, set_avail)
                    if "set_pos" in rule:
                        if len(indices) != 1:
                            raise ScenarioPatchError(
                                "set_pos can only be used with a single index in patch_indices"
                            )
                        write_pos(rec, rule["set_pos"])
                    if "start" in rule and "end" in rule:
                        write_window(rec, int(rule["start"]), int(rule["end"]))

            elif action == "patch_matching":
                match_types = rule.get("types")
                match_pms = rule.get("ped_modelset")
                match_vms = rule.get("vehicle_modelset")
                standalone_only = bool(rule.get("standalone_only", False))
                want_type_ids = (
                    {_resolve_lookup_index(tp_names, "TypeNames", str(t)) for t in match_types}
                    if match_types
                    else None
                )
                want_ms_id: int | None = None
                if match_pms is not None:
                    want_ms_id = _resolve_lookup_index(
                        pms_names, "PedModelSetNames", str(match_pms)
                    )
                elif match_vms is not None:
                    want_ms_id = _resolve_lookup_index(
                        vms_names, "VehicleModelSetNames", str(match_vms)
                    )

                matched = [
                    rec
                    for rec in points
                    if (not standalone_only or not rec["chained"])
                    and (want_type_ids is None or rec["type"] in want_type_ids)
                    and (want_ms_id is None or rec["model_set"] == want_ms_id)
                ]
                expected = rule.get("expected_count")
                if expected is not None and len(matched) != int(expected):
                    raise ScenarioPatchError(
                        f"patch_matching matched {len(matched)} points, expected {expected}: {rule}"
                    )
                if not matched:
                    raise ScenarioPatchError(f"patch_matching matched 0 points: {rule}")

                limit = rule.get("limit")
                if limit is not None:
                    matched = matched[: int(limit)]

                tiers = rule.get("tiers")
                if tiers is not None:
                    if not isinstance(tiers, list) or not tiers:
                        raise ScenarioPatchError("patch_matching 'tiers' must be a non-empty list")
                    for pos_i, rec in enumerate(matched):
                        tier = tiers[pos_i % len(tiers)]
                        if new_type_idx is not None:
                            write_type(rec, new_type_idx)
                        if new_ms_idx is not None:
                            write_ms(rec, new_ms_idx)
                        if set_mask or clear_mask:
                            write_flags(rec, set_mask, clear_mask)
                        if set_avail is not None:
                            write_avail(rec, set_avail)
                        write_window(rec, int(tier["start"]), int(tier["end"]))
                else:
                    for rec in matched:
                        if new_type_idx is not None:
                            write_type(rec, new_type_idx)
                        if new_ms_idx is not None:
                            write_ms(rec, new_ms_idx)
                        if set_mask or clear_mask:
                            write_flags(rec, set_mask, clear_mask)
                        if set_avail is not None:
                            write_avail(rec, set_avail)
                        if "start" in rule and "end" in rule:
                            write_window(rec, int(rule["start"]), int(rule["end"]))
            else:
                raise ScenarioPatchError(f"unsupported in_place_patch action {action!r}")

    return add_lookups_ops, append_specs, resort_points, moved_chain_checks


def _apply_structured_in_place(base_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    header, body = _decompress(base_data)
    orig_meta = _parse_parmeta_header(body)
    with tempfile.TemporaryDirectory(prefix="lucidv-scen-dump-") as td:
        in_ymt = Path(td) / "in.ymt"
        in_ymt.write_bytes(base_data)
        dump = subprocess.run(
            ["rage", "resource", "dump", str(in_ymt)],
            capture_output=True,
            text=True,
        )
        if dump.returncode != 0:
            raise ScenarioPatchError(f"rage resource dump failed: {dump.stderr.strip()}")
        try:
            root = ET.fromstring(dump.stdout)
        except ET.ParseError as exc:
            raise ScenarioPatchError(f"failed to parse dumped scenario XML: {exc}") from exc

    lookups_el = root.find("LookUps")
    if lookups_el is None:
        raise ScenarioPatchError("scenario XML is missing <LookUps>")
    lookups = {
        tag: [(it.text or "").strip() for it in lookups_el.findall(f"{tag}/Item")]
        for tag, _ in REG_OFF_LOOKUPS
    }
    ag = root.find("AccelGrid")
    if ag is None:
        raise ScenarioPatchError("scenario XML is missing <AccelGrid>")
    grid_meta = {
        "MinCellX": int(ag.find("MinCellX").attrib["value"]),
        "MaxCellX": int(ag.find("MaxCellX").attrib["value"]),
        "MinCellY": int(ag.find("MinCellY").attrib["value"]),
        "MaxCellY": int(ag.find("MaxCellY").attrib["value"]),
        "CellDimX": float(ag.find("CellDimX").attrib["value"]),
        "CellDimY": float(ag.find("CellDimY").attrib["value"]),
    }
    orig_region_pts = len(root.findall("./Points/MyPoints/Item"))
    chain_nodes_count = len(root.findall("./ChainingGraph/Nodes/Item"))
    chain_nodes_off = _parse_parmeta_chain_nodes_block(body, chain_nodes_count)

    points = _map_xml_points_to_offsets(root, body)
    data = bytearray(body)
    add_lookups_ops, append_specs, resort_points, moved_chain_checks = _apply_structured_rules(
        data,
        lookups["TypeNames"],
        lookups["PedModelSetNames"],
        lookups["VehicleModelSetNames"],
        points,
        edits,
        chain_nodes_off=chain_nodes_off,
        chain_nodes_count=chain_nodes_count,
        grid_meta=grid_meta,
    )

    relocated = False
    if add_lookups_ops or append_specs or resort_points:
        header, data = _rebuild_lookups_and_append_points(
            header,
            data,
            lookups,
            add_lookups_ops,
            append_specs,
            grid_meta,
            resort_points=resort_points,
        )
        relocated = bool(add_lookups_ops or append_specs)

    patched_body = bytes(data)
    if not relocated and len(patched_body) != len(body):
        raise ScenarioPatchError("patched RSC7 body size changed unexpectedly")
    out = _compress(header, patched_body)
    if zlib.decompress(out[HEADER_SIZE:], -15) != patched_body:
        raise ScenarioPatchError("recompressed body does not round-trip")

    if relocated or resort_points or moved_chain_checks:
        _verify_relocated_output(
            out,
            orig_meta,
            orig_region_pts + len(append_specs),
            grid_meta,
            moved_chain_checks=moved_chain_checks,
        )
    return out


def apply_edits(base_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    """Apply scenario point edits in place and return patched RSC7 YMT bytes."""
    struct_edits = [e for e in edits if e.get("op") == "in_place_patch"]
    bin_edits = [e for e in edits if e.get("op") != "in_place_patch"]
    if struct_edits and bin_edits:
        raise ScenarioPatchError(
            "cannot mix legacy binary and in_place_patch edits on the same target"
        )
    if struct_edits:
        return _apply_structured_in_place(base_data, struct_edits)

    header, body = _decompress(base_data)
    data = bytearray(body)
    limits = len(data)

    for edit in bin_edits:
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
