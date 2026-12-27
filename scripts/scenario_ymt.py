#!/usr/bin/env python3
"""In-place binary patcher for GTA V RSC7 Meta scenario region files (.ymt).

GTA V scenario region files are RSC7 resources whose deflated body is a
little-endian ``rage::parMeta`` image containing 64-byte ``CScenarioPoint``
records:

- ``+0x05``: ``iType`` (u8, index into ``LookUps/TypeNames``)
- ``+0x06``: ``ModelSetId`` (u8, index into ``PedModelSetNames`` or
  ``VehicleModelSetNames``)
- ``+0x0b``: ``iTimeStartOverride`` (u8, hour 0..24)
- ``+0x0c``: ``iTimeEndOverride`` (u8, hour 0..24)
- ``+0x20``: ``vPositionAndDirection`` (4 x float32)

Both legacy numeric-ID edits (``iter-040``) and structured ``in_place_patch``
edits patch ONLY the matching 64-byte point fields in place inside Rockstar's
original decompressed ``parMeta`` body, then re-deflate it while keeping the
RSC7 header, ``StructureInfos``, ``EnumInfos``, ``ChainingGraph``, and every
other byte 100% untouched. (We intentionally avoid ``rage resource build`` on
scenario regions because ``rage 0.29.0`` drops 3 of 5 enum tables on
``CScenarioPointRegion``, causing GTA V to crash on stream-in.)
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


def _canonical_token(name: str) -> str:
    """Normalize a scenario/modelset name or hash_XXXXXXXX token for matching."""
    text = name.strip()
    if re.fullmatch(r"hash_[0-9A-Fa-f]{8}", text):
        return f"hash_{text[5:].upper()}"
    return f"hash_{pso.joaat(text.lower()):08X}"


def _resolve_lookup_index(lookup_items: list[str], label: str, name: str) -> int:
    want_raw = name.strip()
    want_hash = _canonical_token(want_raw)
    for idx, val in enumerate(lookup_items):
        if val == want_raw or _canonical_token(val) == want_hash:
            return idx
    raise ScenarioPatchError(f"lookup {label!r} has no entry matching {name!r}")


def _parse_parmeta_point_blocks(body: bytes) -> list[tuple[int, int]]:
    """Return list of (offset, count) for all CScenarioPoint (0xf48f9112) blocks."""
    if len(body) < 0x50 or body[0x10:0x14] != b"0DRP":
        raise ScenarioPatchError("decompressed RSC7 body is not a valid parMeta ('0DRP')")
    data_ptr = struct.unpack_from("<Q", body, 0x30)[0]
    data_cnt = struct.unpack_from("<H", body, 0x4C)[0]
    d_off = data_ptr & 0x0FFFFFFF
    blocks: list[tuple[int, int]] = []
    for bi in range(data_cnt):
        struct_hash, block_len, blk_ptr = struct.unpack_from("<IIQ", body, d_off + bi * 16)
        if struct_hash == 0xF48F9112:
            if block_len % POINT_SIZE != 0:
                raise ScenarioPatchError(
                    f"CScenarioPoint block length {block_len} is not a multiple of 64"
                )
            blocks.append((blk_ptr & 0x0FFFFFFF, block_len // POINT_SIZE))
    if not blocks:
        raise ScenarioPatchError("no CScenarioPoint (0xf48f9112) data blocks found")
    return blocks


def _map_xml_points_to_offsets(
    root: ET.Element, body: bytes
) -> list[dict[str, Any]]:
    """Match each MyPoints/Item in dumped XML to its exact 64-byte offset in body."""
    point_blocks = _parse_parmeta_point_blocks(body)
    # Build lookup index of all 64-byte point records in body by (type, ms, start, end, pos_bytes)
    by_sig: dict[tuple[int, int, int, int, bytes], list[int]] = {}
    all_offsets: list[int] = []
    for blk_off, count in point_blocks:
        for i in range(count):
            # Inside each 64-byte CScenarioPoint record, iType/ModelSetId/TimeStart/TimeEnd
            # live at +0x15/+0x16/+0x1B/+0x1C and vPositionAndDirection at +0x30, so shifting
            # the base by +0x10 aligns cleanly with OFF_TYPE(+0x05)..+0x20.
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

    # Fast path: MyPoints/Item corresponds 1:1 to block 0 (the main MyPoints block)
    # Verify every single XML point matches its exact binary record!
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
            # Float string rounding fallback: match within 1e-4 on (x,y,z,w) + exact u8 fields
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


def _apply_structured_rules(
    data: bytearray,
    tp_names: list[str],
    pms_names: list[str],
    vms_names: list[str],
    points: list[dict[str, Any]],
    edits: list[dict[str, Any]],
) -> None:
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

    for edit in edits:
        rules = edit.get("rules")
        if not isinstance(rules, list) or not rules:
            raise ScenarioPatchError("in_place_patch edit requires non-empty 'rules'")
        for rule in rules:
            if not isinstance(rule, dict):
                raise ScenarioPatchError(f"invalid rule: {rule!r}")
            action = rule.get("action")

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
                        write_window(rec, int(tier["start"]), int(tier["end"]))
                else:
                    for rec in matched:
                        if new_type_idx is not None:
                            write_type(rec, new_type_idx)
                        if new_ms_idx is not None:
                            write_ms(rec, new_ms_idx)
                        if "start" in rule and "end" in rule:
                            write_window(rec, int(rule["start"]), int(rule["end"]))
            else:
                raise ScenarioPatchError(f"unsupported in_place_patch action {action!r}")


def _apply_structured_in_place(base_data: bytes, edits: list[dict[str, Any]]) -> bytes:
    header, body = _decompress(base_data)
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

    lookups = root.find("LookUps")
    if lookups is None:
        raise ScenarioPatchError("scenario XML is missing <LookUps>")
    tp_names = [(it.text or "").strip() for it in lookups.findall("TypeNames/Item")]
    pms_names = [(it.text or "").strip() for it in lookups.findall("PedModelSetNames/Item")]
    vms_names = [(it.text or "").strip() for it in lookups.findall("VehicleModelSetNames/Item")]

    points = _map_xml_points_to_offsets(root, body)
    data = bytearray(body)
    _apply_structured_rules(data, tp_names, pms_names, vms_names, points, edits)

    patched_body = bytes(data)
    if len(patched_body) != len(body):
        raise ScenarioPatchError("patched RSC7 body size changed unexpectedly")
    out = _compress(header, patched_body)
    if zlib.decompress(out[HEADER_SIZE:], -15) != patched_body:
        raise ScenarioPatchError("recompressed body does not round-trip")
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
