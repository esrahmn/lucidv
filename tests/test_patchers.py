"""Unit tests for LucidV text, XML, PSO, and RSC7 patchers plus patch loading."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import cameras_pso
import lucidv_lib as lib
import pedpersonality_pso
import scenario_ymt


def _build_synthetic_cameras_pso() -> bytes:
    """Build a minimal valid big-endian PSO file matching cameras_pso's schema."""
    root_hash = cameras_pso.joaat("camMetadataStore")
    item_hash = cameras_pso.joaat("camCinematicMountedCameraMetadata")

    # Item struct (32 bytes):
    #   +0x00 FirstPersonCamera (BOOL, 1 byte)
    #   +0x04 BaseFov (FLOAT, 4 bytes)
    #   +0x08 PitchOffsetToApply (FLOAT, 4 bytes)
    #   +0x10 RelativeAttachPosition (VECTOR3, 16 bytes: x, y, z, pad)
    item_struct_len = 32
    item1 = bytearray(item_struct_len)
    item1[0] = 1
    struct.pack_into(">f", item1, 4, 50.0)
    struct.pack_into(">f", item1, 8, 0.0)
    struct.pack_into(">fff", item1, 16, 0.0, 0.1, 0.5)

    item2 = bytearray(item_struct_len)
    item2[0] = 1
    struct.pack_into(">f", item2, 4, 65.0)
    struct.pack_into(">f", item2, 8, 0.0)
    struct.pack_into(">fff", item2, 16, 0.0, 0.1, 0.5)

    # Block 1: root struct (16 bytes) with MetadataList array header at +0
    # Block 2: pointer array (2 * 8 = 16 bytes) pointing into Block 3
    # Block 3: two contiguous item structs (64 bytes)
    b1_offset = 8
    b1_len = 16
    b2_offset = b1_offset + b1_len
    b2_len = 16
    b3_offset = b2_offset + b2_len
    b3_len = item_struct_len * 2

    root_data = bytearray(b1_len)
    # Packed pointer to block 2 offset 0: (0 << 12) | 2
    struct.pack_into(">I", root_data, 0, 2)
    struct.pack_into(">H", root_data, 8, 2)  # count = 2

    ptr_data = bytearray(b2_len)
    struct.pack_into(">I", ptr_data, 0, (0 << 12) | 3)
    struct.pack_into(">I", ptr_data, 8, (item_struct_len << 12) | 3)

    psin_payload = bytes(root_data) + bytes(ptr_data) + bytes(item1) + bytes(item2)
    psin = b"PSIN" + struct.pack(">I", 8 + len(psin_payload)) + psin_payload

    # PMAP: root_id=1, count=3, pad=0
    pmap_body = struct.pack(">IHH", 1, 3, 0)
    pmap_body += struct.pack(">IIII", root_hash, b1_offset, 0, b1_len)
    pmap_body += struct.pack(">IIII", 0x11111111, b2_offset, 0, b2_len)
    pmap_body += struct.pack(">IIII", item_hash, b3_offset, 0, b3_len)
    pmap = b"PMAP" + struct.pack(">I", 8 + len(pmap_body)) + pmap_body

    # PSCH: 2 structs (root + item)
    root_entries = [
        (cameras_pso.joaat("MetadataList"), cameras_pso.TYPE_ARRAY, 0, 0, 1),
        (cameras_pso.ARRAYINFO, cameras_pso.TYPE_STRUCTURE, 3, 0, item_hash),
    ]
    item_entries = [
        (cameras_pso.joaat("FirstPersonCamera"), cameras_pso.TYPE_BOOL, 0, 0, 0),
        (cameras_pso.joaat("BaseFov"), cameras_pso.TYPE_FLOAT, 0, 4, 0),
        (cameras_pso.joaat("PitchOffsetToApply"), cameras_pso.TYPE_FLOAT, 0, 8, 0),
        (cameras_pso.joaat("RelativeAttachPosition"), cameras_pso.TYPE_VECTOR3, 0, 16, 0),
    ]

    def encode_struct(length: int, entries: list[tuple[int, int, int, int, int]]) -> bytes:
        hdr = struct.pack(">III", len(entries), length, 0)
        body = b"".join(struct.pack(">IBBHI", *e) for e in entries)
        return hdr + body

    s_root = encode_struct(b1_len, root_entries)
    s_item = encode_struct(item_struct_len, item_entries)
    index_start = 12
    root_off = index_start + 2 * 8
    item_off = root_off + len(s_root)
    psch_payload = (
        struct.pack(">I", 2)
        + struct.pack(">II", root_hash, root_off)
        + struct.pack(">II", item_hash, item_off)
        + s_root
        + s_item
    )
    psch = b"PSCH" + struct.pack(">I", 8 + len(psch_payload)) + psch_payload

    total_len = len(psin) + len(pmap) + len(psch) + 20
    chks = b"CHKS" + struct.pack(">IIII", 20, total_len, 0, 0x79707070)
    raw = bytearray(psin + pmap + psch + chks)
    sections = cameras_pso._parse_sections(raw)
    cameras_pso._update_checksum(raw, sections[b"CHKS"])
    return bytes(raw)


def _build_synthetic_pedpersonality_pso() -> bytes:
    """Build a minimal valid big-endian PSO file for pedpersonality_pso."""
    root_hash = cameras_pso.joaat("CPedModelPersonalityDataList")
    bravery_hash = cameras_pso.joaat("CBraveryData")
    weights_hash = cameras_pso.joaat("CActionWeights")

    # Nested struct CActionWeights (8 bytes): Fight (float @0), Flee (float @4)
    # Item struct CBraveryData (16 bytes): Name (HASH @0), Flags (FLAGS @4), Weights (STRUCT @8)
    item_len = 16
    item = bytearray(item_len)
    struct.pack_into(">I", item, 0, cameras_pso.joaat("gang"))
    initial_flags = (1 << pedpersonality_pso.FLAG_BITS["BF_INTERVENE_ON_MELEE_ACTION"]) | (
        1 << pedpersonality_pso.FLAG_BITS["BF_CONFRONTATIONAL"]
    )
    struct.pack_into(">I", item, 4, initial_flags)
    struct.pack_into(">ff", item, 8, 0.5, 0.5)

    b1_offset = 8
    b1_len = 16
    b2_offset = b1_offset + b1_len
    b2_len = item_len

    root_data = bytearray(b1_len)
    struct.pack_into(">I", root_data, 0, 2)  # block 2, offset 0
    struct.pack_into(">H", root_data, 8, 1)  # count = 1

    psin_payload = bytes(root_data) + bytes(item)
    psin = b"PSIN" + struct.pack(">I", 8 + len(psin_payload)) + psin_payload

    pmap_body = struct.pack(">IHH", 1, 2, 0)
    pmap_body += struct.pack(">IIII", root_hash, b1_offset, 0, b1_len)
    pmap_body += struct.pack(">IIII", bravery_hash, b2_offset, 0, b2_len)
    pmap = b"PMAP" + struct.pack(">I", 8 + len(pmap_body)) + pmap_body

    def encode_struct(length: int, entries: list[tuple[int, int, int, int, int]]) -> bytes:
        hdr = struct.pack(">III", len(entries), length, 0)
        return hdr + b"".join(struct.pack(">IBBHI", *e) for e in entries)

    s_root = encode_struct(
        b1_len,
        [
            (cameras_pso.joaat("BraveryTypes"), cameras_pso.TYPE_ARRAY, 0, 0, 1),
            (cameras_pso.ARRAYINFO, cameras_pso.TYPE_STRUCTURE, 0, 0, bravery_hash),
        ],
    )
    s_bravery = encode_struct(
        item_len,
        [
            (cameras_pso.joaat("Name"), pedpersonality_pso.TYPE_HASH, 0, 0, 0),
            (cameras_pso.joaat("Flags"), pedpersonality_pso.TYPE_FLAGS, 0, 4, 0),
            (cameras_pso.joaat("Weights"), cameras_pso.TYPE_STRUCTURE, 0, 8, weights_hash),
        ],
    )
    s_weights = encode_struct(
        8,
        [
            (cameras_pso.joaat("Fight"), cameras_pso.TYPE_FLOAT, 0, 0, 0),
            (cameras_pso.joaat("Flee"), cameras_pso.TYPE_FLOAT, 0, 4, 0),
        ],
    )
    off_root = 12 + 3 * 8
    off_bravery = off_root + len(s_root)
    off_weights = off_bravery + len(s_bravery)
    psch_payload = (
        struct.pack(">I", 3)
        + struct.pack(">II", root_hash, off_root)
        + struct.pack(">II", bravery_hash, off_bravery)
        + struct.pack(">II", weights_hash, off_weights)
        + s_root
        + s_bravery
        + s_weights
    )
    psch = b"PSCH" + struct.pack(">I", 8 + len(psch_payload)) + psch_payload

    total_len = len(psin) + len(pmap) + len(psch) + 20
    chks = b"CHKS" + struct.pack(">IIII", 20, total_len, 0, 0x79707070)
    raw = bytearray(psin + pmap + psch + chks)
    sections = cameras_pso._parse_sections(raw)
    cameras_pso._update_checksum(raw, sections[b"CHKS"])
    return bytes(raw)


def _build_synthetic_scenario_ymt() -> bytes:
    """Build a minimal synthetic RSC7 resource with two 64-byte CScenarioPoint records."""
    header = b"RSC7" + b"\x00" * 12
    body = bytearray(128)
    # Record 0: matches model_set=9, type=6, window 22..4
    body[0x05] = 6
    body[0x06] = 9
    body[0x0B] = 22
    body[0x0C] = 4
    struct.pack_into("<ffff", body, 0x20, 100.0, -1500.0, 29.0, 1.0)
    # Record 1: different model_set=4, must remain untouched
    body[64 + 0x05] = 6
    body[64 + 0x06] = 4
    body[64 + 0x0B] = 8
    body[64 + 0x0C] = 18
    struct.pack_into("<ffff", body, 64 + 0x20, 200.0, -1600.0, 29.0, 1.0)

    comp = zlib.compressobj(6, zlib.DEFLATED, -15)
    return header + comp.compress(bytes(body)) + comp.flush()


class TestTextAndXmlPatchers(unittest.TestCase):
    def test_timecycle_set_and_scale_with_clamp(self) -> None:
        lines = [
            "<timecycle_keyframe_data>\n",
            '  <cycle name="EXTRASUNNY" regions="2">\n',
            '    <region name="GLOBAL">\n',
            "      <postfx_exposure> 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000 1.0000</postfx_exposure>\n",
            "    </region>\n",
            '    <region name="URBAN">\n',
            "      <postfx_exposure> 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000 2.0000</postfx_exposure>\n",
            "    </region>\n",
            "  </cycle>\n",
            "</timecycle_keyframe_data>\n",
        ]
        lib.apply_timecycle_edit(
            lines, {"tag": "postfx_exposure", "region": "GLOBAL", "samples": {"5": 0.25}}
        )
        self.assertIn(" 0.2500 ", lines[3])
        self.assertNotIn(" 0.2500 ", lines[6])

        lib.apply_timecycle_edit(
            lines,
            {
                "tag": "postfx_exposure",
                "region": "BOTH",
                "op": "scale",
                "samples": {"all": 0.5, "5": 4.0},
                "max": 1.5,
            },
        )
        # GLOBAL[5] was 0.25 * 4 = 1.0; URBAN[5] was 2.0 * 4 = 8.0 clamped to 1.5
        global_vals = lines[3].split(">", 1)[1].split("<", 1)[0].split()
        urban_vals = lines[6].split(">", 1)[1].split("<", 1)[0].split()
        self.assertEqual(global_vals[5], "1.0000")
        self.assertEqual(urban_vals[5], "1.5000")
        self.assertEqual(urban_vals[0], "1.0000")

    def test_tcmods_preserves_weight(self) -> None:
        lines = [
            "<timecycle_modifier_data>\n",
            '  <modifier name="Shop247" numMods="1" userFlags="0">\n',
            "    <fog_density>10.000 0.750</fog_density>\n",
            "  </modifier>\n",
            "</timecycle_modifier_data>\n",
        ]
        lib.apply_tcmods_edit(lines, {"modifier": "Shop247", "tag": "fog_density", "value": 0})
        self.assertEqual(lines[2], "    <fog_density>0.000 0.750</fog_density>\n")

        with self.assertRaises(lib.LucidVError):
            lib.apply_tcmods_edit(lines, {"modifier": "Missing", "tag": "fog_density", "value": 0})

    def test_visualsettings_unique_and_occurrence(self) -> None:
        lines = [
            "# comment\n",
            "misc.BloomIntensityClamp.HD 10.0\n",
            "dup.key 1.0\n",
            "dup.key 2.0\n",
        ]
        lib.apply_visualsettings_edit(lines, {"key": "misc.BloomIntensityClamp.HD", "value": "8.5"})
        self.assertEqual(lines[1], "misc.BloomIntensityClamp.HD 8.5\n")

        with self.assertRaises(lib.LucidVError):
            lib.apply_visualsettings_edit(lines, {"key": "dup.key", "value": 3.0})

        lib.apply_visualsettings_edit(lines, {"key": "dup.key", "occurrence": 2, "value": 9.0})
        self.assertEqual(lines[2], "dup.key 1.0\n")
        self.assertEqual(lines[3], "dup.key 9.0\n")

    def test_combatbehaviour_flags_and_fields(self) -> None:
        lines = [
            "<CCombatInfoManager>\n",
            "  <Items>\n",
            "    <Item>\n",
            "      <Name>GANG</Name>\n",
            "      <BehaviourFlags>BF_CanUseCover BF_CanCharge</BehaviourFlags>\n",
            "      <CombatMovement>CM_Defensive</CombatMovement>\n",
            '      <WeaponAccuracy value="0.18" />\n',
            "    </Item>\n",
            "  </Items>\n",
            "</CCombatInfoManager>\n",
        ]
        lib.apply_combatbehaviour_edit(
            lines,
            {
                "combat_info": "GANG",
                "add_flags": ["BF_AlwaysEquipBestWeapon"],
                "remove_flags": ["BF_CanCharge"],
                "fields": {"CombatMovement": "CM_WillAdvance", "WeaponAccuracy": "0.50"},
            },
        )
        self.assertIn("BF_CanUseCover BF_AlwaysEquipBestWeapon", lines[4])
        self.assertNotIn("BF_CanCharge", lines[4])
        self.assertIn("<CombatMovement>CM_WillAdvance</CombatMovement>", lines[5])
        self.assertIn('<WeaponAccuracy value="0.50" />', lines[6])
        lib._validate_xml_lines(lines, "combatbehaviour.meta")

        with self.assertRaises(lib.LucidVError):
            lib.apply_combatbehaviour_edit(
                lines, {"combat_info": "GANG", "remove_flags": ["BF_NotPresent"]}
            )
        lib.apply_combatbehaviour_edit(
            lines,
            {
                "combat_info": "GANG",
                "remove_flags": ["BF_NotPresent"],
                "allow_missing_remove": True,
            },
        )

    def test_pedperception_formats_float_suffix(self) -> None:
        lines = [
            "<CPedPerceptionInfoManager>\n",
            "  <Item>\n",
            "    <Name>DEFAULT_PERCEPTION</Name>\n",
            '    <SeeingRange value="60.0f" />\n',
            "  </Item>\n",
            "</CPedPerceptionInfoManager>\n",
        ]
        lib.apply_pedperception_edit(
            lines, {"perception": "DEFAULT_PERCEPTION", "fields": {"SeeingRange": 95}}
        )
        self.assertIn('<SeeingRange value="95.0f" />', lines[3])
        lib._validate_xml_lines(lines, "pedperception.meta")

    def test_loadouts_replace_create_and_validation(self) -> None:
        lines = [
            '\ufeff<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CLoadOutList>\r\n",
            "  <LoadOuts>\r\n",
            "    <Item>\r\n",
            "      <Name>LOADOUT_FAMILY</Name>\r\n",
            "      <Items />\r\n",
            "    </Item>\r\n",
            "  </LoadOuts>\r\n",
            "</CLoadOutList>\r\n",
        ]
        lib.apply_loadouts_edit(
            lines,
            {
                "loadout": "LOADOUT_FAMILY",
                "items": [
                    {"weapon": "WEAPON_MICROSMG", "ammo": 100, "flags": "InfiniteAmmo EquipThisWeapon"},
                    {"random": [{"weapon": "WEAPON_SMG", "ammo": 100, "flags": "InfiniteAmmo", "chance": 0.25}]},
                ],
            },
        )
        lib.apply_loadouts_edit(
            lines,
            {
                "loadout": "LOADOUT_CIVILIAN",
                "create_after": "LOADOUT_FAMILY",
                "items": [{"weapon": "WEAPON_PISTOL", "ammo": 50, "flags": "InfiniteAmmo"}],
            },
        )
        joined = "".join(lines)
        self.assertIn("<Flags>EquipThisWeapon InfiniteAmmo</Flags>", joined)
        self.assertIn("<Name>LOADOUT_CIVILIAN</Name>", joined)
        lib._validate_xml_lines(lines, "loadouts.meta")

        with self.assertRaises(lib.LucidVError):
            lib.apply_loadouts_edit(
                lines, {"loadout": "LOADOUT_FAMILY", "items": [{"weapon": "WEAPON_UNARMED"}]}
            )

    def test_agitated_responses_replace_action(self) -> None:
        lines = [
            "<CAgitatedManager>\n",
            "  <Responses>\n",
            '    <Item key="Confront">\n',
            "      <States>\n",
            '        <Item key="Fight">\n',
            '          <Action type="CAgitatedActionFight" />\n',
            "        </Item>\n",
            "      </States>\n",
            "      <Reactions>\n",
            '        <Item key="FightDueToInactivity">\n',
            '          <Time value="1.5" />\n',
            "        </Item>\n",
            "      </Reactions>\n",
            "    </Item>\n",
            "  </Responses>\n",
            "</CAgitatedManager>\n",
        ]
        lib.apply_agitated_responses_edit(
            lines,
            {
                "response": "Confront",
                "state": "Fight",
                "from": "CAgitatedActionFight",
                "to": "CAgitatedActionFace",
            },
        )
        lib.apply_agitated_responses_edit(
            lines,
            {
                "op": "set_reaction_field",
                "response": "Confront",
                "reaction": "FightDueToInactivity",
                "field": "Time",
                "value": 3.0,
            },
        )
        self.assertIn('type="CAgitatedActionFace"', lines[5])
        self.assertIn('<Time value="3.0" />', lines[10])
        lib._validate_xml_lines(lines, "agitatedresponses.meta")

    def test_agitated_triggers_reaction_timer_and_set_fields(self) -> None:
        lines = [
            "<CAgitatedTriggers>\n",
            "\t<Reactions>\n",
            '\t\t<Item key="Intimidate">\n',
            "\t\t\t<TimeBeforeInitialReaction>\n",
            '\t\t\t\t<Min value="0.3" />\n',
            '\t\t\t\t<Max value="1.0" />\n',
            "\t\t\t</TimeBeforeInitialReaction>\n",
            "\t\t</Item>\n",
            "\t</Reactions>\n",
            "\t<Sets>\n",
            '\t\t<Item key="Gang">\n',
            "\t\t\t<Triggers>\n",
            "\t\t\t\t<Item>\n",
            '\t\t\t\t\t<Chances value="0.25" />\n',
            '\t\t\t\t\t<Distance value="10.0" />\n',
            "\t\t\t\t\t<Reaction>Intimidate</Reaction>\n",
            "\t\t\t\t</Item>\n",
            "\t\t\t</Triggers>\n",
            "\t\t</Item>\n",
            "\t</Sets>\n",
            "</CAgitatedTriggers>\n",
        ]
        lib.apply_agitated_triggers_edit(
            lines,
            {
                "reaction": "Intimidate",
                "timer": "TimeBeforeInitialReaction",
                "min": 1.2,
                "max": 2.5,
            },
        )
        lib.apply_agitated_triggers_edit(
            lines,
            {
                "set": "Gang",
                "reaction": "Intimidate",
                "fields": {"Chances": 0.22, "Distance": 8.5},
            },
        )
        self.assertIn('<Min value="1.2" />', lines[4])
        self.assertIn('<Max value="2.5" />', lines[5])
        self.assertIn('<Chances value="0.22" />', lines[13])
        self.assertIn('<Distance value="8.5" />', lines[14])
        lib._validate_xml_lines(lines, "agitatedtriggers.meta")

    def test_weapons_meta_edits_target_cweaponinfo_only(self) -> None:
        lines = [
            "<CWeaponInfoBlob>\n",
            "  <Infos>\n",
            '    <Item type="CWeaponInfo">\n',
            "      <Name>WEAPON_ASSAULTRIFLE</Name>\n",
            '      <Damage value="30.000000" />\n',
            '      <AccuracySpread value="3.500000" />\n',
            '      <WeaponRange value="120.000000" />\n',
            "    </Item>\n",
            '    <Item type="CWeaponInfo">\n',
            "      <Name>WEAPON_PISTOL</Name>\n",
            '      <Damage value="26.000000" />\n',
            "    </Item>\n",
            "  </Infos>\n",
            "</CWeaponInfoBlob>\n",
        ]
        lib.apply_weapons_edit(
            lines,
            {
                "weapon": "WEAPON_ASSAULTRIFLE",
                "fields": {"Damage": 32.0, "AccuracySpread": 2.4, "WeaponRange": 180.0},
            },
        )
        self.assertIn('<Damage value="32.000000" />', lines[4])
        self.assertIn('<AccuracySpread value="2.400000" />', lines[5])
        self.assertIn('<WeaponRange value="180.000000" />', lines[6])
        self.assertIn('<Damage value="26.000000" />', lines[10])
        lib._validate_xml_lines(lines, "weapons.meta")

    def test_modelsets_add_and_create_with_variations(self) -> None:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CAmbientModelSets>\r\n",
            "  <ModelSets>\r\n",
            '    <Item type="CAmbientModelSet">\r\n',
            "      <Name>BIKER_GANG</Name>\r\n",
            "      <Models>\r\n",
            "        <Item>\r\n",
            "          <Name>HEXER</Name>\r\n",
            '          <Variations type="NULL" />\r\n',
            '          <Probability value="1.000000" />\r\n',
            "        </Item>\r\n",
            "      </Models>\r\n",
            "    </Item>\r\n",
            "  </ModelSets>\r\n",
            "</CAmbientModelSets>\r\n",
        ]
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "add_models",
                "modelset": "BIKER_GANG",
                "models": [
                    {"name": "daemon", "probability": 0.9},
                    {"name": "bagger", "probability": 0.7, "variations": {"color1": 12, "color2": 0}},
                ],
            },
        )
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "create_modelset",
                "modelset": "LUCIDV_VEH_KOREAN",
                "models": [
                    {"name": "sultan", "variations": {"color1": 0, "color2": 4, "window_tint": 1}},
                ],
            },
        )
        joined = "".join(lines)
        self.assertIn("<Name>daemon</Name>", joined)
        self.assertIn("<BodyColour1 value=\"12\" />", joined)
        self.assertIn("<Name>LUCIDV_VEH_KOREAN</Name>", joined)
        self.assertIn("<Extra1>Either</Extra1>", joined)
        lib._validate_xml_lines(lines, "vehiclemodelsets.meta")

        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {"op": "create_modelset", "modelset": "BIKER_GANG", "models": [{"name": "pcj"}]},
            )

    def test_modelsets_update_fields_remove_and_clone(self) -> None:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CAmbientModelSets>\r\n",
            "  <ModelSets>\r\n",
            '    <Item type="CAmbientModelSet">\r\n',
            "      <Name>CARS_GANG</Name>\r\n",
            "      <Models>\r\n",
            "        <Item>\r\n",
            "          <Name>buccaneer</Name>\r\n",
            '          <Variations type="NULL" />\r\n',
            '          <Probability value="1.000000" />\r\n',
            "        </Item>\r\n",
            "        <Item>\r\n",
            "          <Name>tornado2</Name>\r\n",
            '          <Variations type="CAmbientVehicleModelVariations">\r\n',
            '            <BodyColour1 value="3" />\r\n',
            '            <Mods />\r\n',
            "          </Variations>\r\n",
            '          <Probability value="0.800000" />\r\n',
            "        </Item>\r\n",
            "        <Item>\r\n",
            "          <Name>tornado2</Name>\r\n",
            '          <Variations type="NULL" />\r\n',
            '          <Probability value="0.900000" />\r\n',
            "        </Item>\r\n",
            "        <Item>\r\n",
            "          <Name>BUFFALO</Name>\r\n",
            '          <Variations type="NULL" />\r\n',
            '          <Probability value="1.000000" />\r\n',
            "        </Item>\r\n",
            "      </Models>\r\n",
            "    </Item>\r\n",
            '    <Item type="CAmbientModelSet">\r\n',
            "      <Name>BMX</Name>\r\n",
            "      <Models>\r\n",
            "        <Item>\r\n",
            "          <Name>BMX</Name>\r\n",
            '          <Variations type="NULL" />\r\n',
            '          <Probability value="1.000000" />\r\n',
            "        </Item>\r\n",
            "      </Models>\r\n",
            "    </Item>\r\n",
            "  </ModelSets>\r\n",
            "</CAmbientModelSets>\r\n",
        ]

        # Clone must rename only the set-level Name, not a same-named model.
        lib.apply_modelsets_edit(
            lines,
            {"op": "clone_modelset", "from": "BMX", "modelset": "BMX_CUSTOM"},
        )
        joined = "".join(lines)
        # Original set + model = 2, plus cloned model (set renamed) = 3.
        self.assertEqual(joined.count("<Name>BMX</Name>"), 3)
        self.assertIn("<Name>BMX_CUSTOM</Name>", joined)
        self.assertEqual(joined.count("<Name>tornado2</Name>"), 2)
        lib._validate_xml_lines(lines, "vehiclemodelsets.meta")

        # Update an existing model's probability and full variations block.
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "set_model_fields",
                "modelset": "CARS_GANG",
                "model": "buccaneer",
                "probability": 0.6,
                "variations": {
                    "color1": 12,
                    "color2": 4,
                    "window_tint": 1,
                    "extras": {"1": "CantUse", "extra3": "CantUse"},
                    "mods": [
                        {"type": "VMT_WHEELS", "index": 7},
                        {"type": "VMT_SUSPENSION", "index": 3},
                    ],
                },
            },
        )
        joined = "".join(lines)
        self.assertIn('<BodyColour1 value="12" />', joined)
        self.assertIn('<BodyColour2 value="4" />', joined)
        self.assertIn('<Probability value="0.600000" />', joined)
        self.assertIn("<ModType>VMT_WHEELS</ModType>", joined)
        self.assertIn('<ModIndex value="7" />', joined)
        self.assertIn("<Extra1>CantUse</Extra1>", joined)
        self.assertIn("<Extra2>Either</Extra2>", joined)
        self.assertIn("<Extra3>CantUse</Extra3>", joined)

        # Null variations is supported, and duplicate names require occurrence.
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "set_model_fields",
                "modelset": "CARS_GANG",
                "model": "tornado2",
                "occurrence": 1,
                "variations": None,
            },
        )
        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {
                    "op": "set_model_fields",
                    "modelset": "CARS_GANG",
                    "model": "tornado2",
                    "probability": 0.5,
                },
            )
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "set_model_fields",
                "modelset": "CARS_GANG",
                "model": "tornado2",
                "occurrence": 2,
                "probability": 0.5,
            },
        )
        joined = "".join(lines)
        self.assertEqual(joined.count('<Probability value="0.500000" />'), 1)
        self.assertIn('<Probability value="0.800000" />', joined)
        # Only buccaneer still carries rich variations; both tornado2 entries
        # use NULL variations now.
        self.assertEqual(joined.count('type="CAmbientVehicleModelVariations"'), 1)

        # Remove one duplicate occurrence, then a whole named model.
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "remove_models",
                "modelset": "CARS_GANG",
                "models": [{"name": "tornado2", "occurrence": 1}, "BUFFALO"],
            },
        )
        joined = "".join(lines)
        self.assertEqual(joined.count("<Name>tornado2</Name>"), 1)
        self.assertNotIn("<Name>BUFFALO</Name>", joined)
        self.assertIn("<Name>buccaneer</Name>", joined)

        # New models can also carry explicit mods in variations.
        lib.apply_modelsets_edit(
            lines,
            {
                "op": "create_modelset",
                "modelset": "TEST_SET",
                "models": [
                    {
                        "name": "sultan",
                        "variations": {
                            "color1": 0,
                            "mods": [{"type": "VMT_GRILL", "index": 0}],
                        },
                    }
                ],
            },
        )
        lib._validate_xml_lines(lines, "vehiclemodelsets.meta")

        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {"op": "clone_modelset", "from": "BMX", "modelset": "TEST_SET"},
            )
        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {"op": "remove_models", "modelset": "BMX_CUSTOM", "models": ["BMX"]},
            )
        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {
                    "op": "set_model_fields",
                    "modelset": "CARS_GANG",
                    "model": "buccaneer",
                    "variations": {
                        "mods": [{"type": "VMT_NOT_REAL", "index": 1}]
                    },
                },
            )
        with self.assertRaises(lib.LucidVError):
            lib.apply_modelsets_edit(
                lines,
                {
                    "op": "set_model_fields",
                    "modelset": "CARS_GANG",
                    "model": "buccaneer",
                },
            )

    def test_scenarios_clone_and_set_fields(self) -> None:
        lines = [
            '\ufeff<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CScenarioInfoManager>\r\n",
            "  <Scenarios>\r\n",
            '    <Item type="CScenarioVehicleInfo">\r\n',
            "      <Name>WORLD_VEHICLE_BIKER</Name>\r\n",
            '      <Models ref="GANG_BIKER" />\r\n',
            '      <SpawnProbability value="1.000000" />\r\n',
            '      <SpawnHistoryRange value="150.000000" />\r\n',
            '      <MaxNoInRange value="0" />\r\n',
            "      <Flags>DontSpawnInRain ForceModel SpawnMalePedsOnly</Flags>\r\n",
            '      <Condition type="CScenarioConditionRaining">\r\n',
            "        <Result>False</Result>\r\n",
            "      </Condition>\r\n",
            '      <VehicleModelSet ref="BIKER_GANG" />\r\n',
            '      <ProbabilityForDriver value="1.000000" />\r\n',
            '      <ProbabilityForPassengers value="0.000000" />\r\n',
            '      <MaxNumPassengers value="1" />\r\n',
            '      <MinNumPassengers value="1" />\r\n',
            "    </Item>\r\n",
            "  </Scenarios>\r\n",
            "</CScenarioInfoManager>\r\n",
        ]
        lib.apply_scenarios_edit(
            lines,
            {
                "op": "clone_scenario",
                "from": "WORLD_VEHICLE_BIKER",
                "name": "WORLD_VEHICLE_LOWRIDERS_BALLAS",
                "refs": {"Models": "GANG_BALLAS", "VehicleModelSet": "LOWRIDERS_MODDED_BALLAS"},
                "fields": {
                    "SpawnProbability": 0.70,
                    "SpawnHistoryRange": 75.0,
                    "MaxNoInRange": 3,
                    "ProbabilityForPassengers": 0.70,
                    "MaxNumPassengers": 3,
                },
                "flags": ["AllowConversations", "ForceModel", "SpawnMalePedsOnly"],
                "clear_condition": True,
            },
        )
        lib.apply_scenarios_edit(
            lines,
            {
                "op": "set_fields",
                "scenario": "WORLD_VEHICLE_BIKER",
                "fields": {"ProbabilityForPassengers": 0.35, "MaxNoInRange": 4},
            },
        )
        joined = "".join(lines)
        self.assertIn("<Name>WORLD_VEHICLE_LOWRIDERS_BALLAS</Name>", joined)
        self.assertIn('<VehicleModelSet ref="LOWRIDERS_MODDED_BALLAS" />', joined)
        self.assertIn('<Condition type="NULL" />', joined)
        self.assertIn('<ProbabilityForPassengers value="0.350000" />', joined)
        lib._validate_xml_lines(lines, "scenarios.meta")

        with self.assertRaises(lib.LucidVError):
            lib.apply_scenarios_edit(
                lines,
                {"op": "clone_scenario", "from": "WORLD_VEHICLE_BIKER", "name": "WORLD_VEHICLE_LOWRIDERS_BALLAS"},
            )

    def test_popcycle_clamp_restore_and_zone_schedule(self) -> None:
        base_lines = [
            "POP_SCHEDULE:\r\n",
            "Chamberlain\r\n",
            "// Weekday\r\n",
        ] + [
            "      16     50        80      30         50           2           0           8          5                   4           peds  Chamberlain_SC 40  Chamberlain_Gang 60  cars  VEH_POOR 70  VEH_MID 30\r\n"
            for _ in range(12)
        ] + [
            "END_POP_SCHEDULE\r\n",
        ]
        lines = list(base_lines)
        lib.apply_popcycle_edit(
            lines,
            {
                "op": "set_zone_schedule",
                "zone": "Chamberlain",
                "rows": [
                    {
                        "slots": [0, 11],
                        "cols": {"peds": 36, "scenario": 80, "max_scen_peds": 12},
                        "peds": {"Chamberlain_SC": 25, "Chamberlain_Gang": 75},
                    }
                ],
            },
        )
        # Slot 0 and slot 11 updated, cars untouched, slot 1 unchanged
        self.assertIn("36", lines[3].split()[:1])
        self.assertIn("80", lines[3].split()[1:2])
        self.assertIn("12", lines[3].split()[7:8])
        self.assertIn("Chamberlain_Gang 75", lines[3])
        self.assertIn("cars  VEH_POOR 70  VEH_MID 30\r\n", lines[3])
        self.assertEqual(lines[4], base_lines[4])
        self.assertIn("Chamberlain_Gang 75", lines[14])

        # Invalid ped weight sum must fail loudly
        with self.assertRaises(lib.LucidVError):
            lib.apply_popcycle_edit(
                lines,
                {
                    "op": "set_zone_schedule",
                    "zone": "Chamberlain",
                    "rows": [{"slots": [0], "peds": {"Chamberlain_SC": 50}}],
                },
            )

        # Unknown caps key must fail loudly instead of silently skipping
        with self.assertRaises(lib.LucidVError):
            lib.apply_popcycle_edit(
                lines, {"op": "clamp_max", "caps": {"peds": 26, "nonexistent_col": 10}}
            )

        lib.apply_popcycle_edit(
            lines, {"op": "clamp_max", "caps": {"peds": 26, "scenario": 62, "max_scen_peds": 10}}
        )
        self.assertEqual(lines[3].split()[0], "26")
        self.assertEqual(lines[3].split()[1], "62")
        self.assertEqual(lines[3].split()[7], "10")
        lib.apply_popcycle_edit(lines, {"op": "restore"}, base_lines)
        self.assertEqual(lines, base_lines)

    def test_relationships_remove_add_and_mutual(self) -> None:
        lines = [
            "CIVMALE\r\n",
            "GANG_1\r\n",
            "GANG_2\r\n",
            "PRISONER\r\n",
            "#\r\n",
            "CIVMALE\t\r\n",
            "#   Respect CIVMALE\r\n",
            "GANG_1\r\n",
            "\tRespect GANG_1\r\n",
            "GANG_2\r\n",
            "\tRespect GANG_2\r\n",
            "PRISONER\r\n",
            "  Like PRISONER\r\n",
            "  Hate PLAYER\r\n",
            "  Hate GANG_1 GANG_2\r\n",
        ]
        lib.apply_relationships_edit(
            lines, {"group": "PRISONER", "relation": "Hate", "targets": ["GANG_1", "GANG_2"]}
        )
        self.assertIn("  Hate PLAYER\r\n", lines)
        self.assertNotIn("GANG_1", "".join(lines[11:]))

        # Missing target fails strictly unless allow_missing_remove is true
        with self.assertRaises(lib.LucidVError):
            lib.apply_relationships_edit(
                lines, {"group": "PRISONER", "relation": "Hate", "targets": ["GANG_1"]}
            )
        lib.apply_relationships_edit(
            lines,
            {
                "group": "PRISONER",
                "relation": "Hate",
                "targets": ["GANG_1"],
                "allow_missing_remove": True,
            },
        )

        # add_acquaintance into comment-only block + idempotency
        lib.apply_relationships_edit(
            lines,
            {
                "op": "add_acquaintance",
                "group": "CIVMALE",
                "relation": "Respect",
                "targets": ["PLAYER", "CIVFEMALE"],
            },
        )
        lib.apply_relationships_edit(
            lines,
            {
                "op": "add_acquaintance",
                "group": "CIVMALE",
                "relation": "Respect",
                "targets": ["PLAYER"],
            },
        )
        self.assertIn("\tRespect PLAYER CIVFEMALE\r\n", lines)

        # add_mutual_acquaintance
        lib.apply_relationships_edit(
            lines,
            {
                "op": "add_mutual_acquaintance",
                "relation": "Hate",
                "groups": ["GANG_1", "GANG_2"],
            },
        )
        joined = "".join(lines)
        self.assertIn("GANG_1\r\n\tRespect GANG_1\r\n\tHate GANG_2\r\n", joined)
        self.assertIn("GANG_2\r\n\tRespect GANG_2\r\n\tHate GANG_1\r\n", joined)

        lib.apply_relationships_edit(
            lines,
            {
                "op": "remove_mutual_acquaintance",
                "relation": "Hate",
                "groups": ["GANG_1", "GANG_2"],
            },
        )
        self.assertNotIn("Hate GANG_", "".join(lines))

    def test_weather_xml_set_cycle_entries_and_type_fields(self) -> None:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CContentsOfWeatherXmlFile>\r\n",
            "  <WeatherTypes>\r\n",
            "    <Item>\r\n",
            "      <Name>EXTRASUNNY</Name>\r\n",
            '      <WindMax value="1.0"/>\r\n',
            "    </Item>\r\n",
            "    <Item>\r\n",
            "      <Name>SMOG</Name>\r\n",
            '      <WindMax value="0.7"/>\r\n',
            "    </Item>\r\n",
            "    <Item>\r\n",
            "      <Name>RAIN</Name>\r\n",
            '      <OceanWaveAmplitude value="2.030000"/>\r\n',
            '      <Lightning value="false"/>\r\n',
            "    </Item>\r\n",
            "  </WeatherTypes>\r\n",
            "  <WeatherCycles>\r\n",
            "    <Item>\r\n",
            "      <CycleName>SMOG</CycleName>\r\n",
            '      <TimeMult value="4"/>\r\n',
            "    </Item>\r\n",
            "    <Item>\r\n",
            "      <CycleName>EXTRASUNNY</CycleName>\r\n",
            '      <TimeMult value="1"/>\r\n',
            "    </Item>\r\n",
            "  </WeatherCycles>\r\n",
            "</CContentsOfWeatherXmlFile>\r\n",
        ]
        lib.apply_weather_xml_edit(
            lines,
            {
                "op": "set_cycle_entries",
                "entries": [
                    {"index": 0, "expected_from": "SMOG", "cycle_name": "EXTRASUNNY", "time_mult": 2},
                    {"index": 1, "expected_from": "EXTRASUNNY", "cycle_name": "RAIN", "time_mult": 3},
                ],
            },
        )
        lib.apply_weather_xml_edit(
            lines,
            {
                "op": "set_weather_type_fields",
                "weather": "RAIN",
                "fields": {"OceanWaveAmplitude": 3.5, "Lightning": True},
            },
        )
        joined = "".join(lines)
        self.assertIn("<CycleName>EXTRASUNNY</CycleName>\r\n      <TimeMult value=\"2\"/>", joined)
        self.assertIn("<CycleName>RAIN</CycleName>\r\n      <TimeMult value=\"3\"/>", joined)
        self.assertIn('<OceanWaveAmplitude value="3.5"/>', joined)
        self.assertIn('<Lightning value="true"/>', joined)

        with self.assertRaises(lib.LucidVError):
            lib.apply_weather_xml_edit(
                lines,
                {
                    "op": "set_cycle_entries",
                    "entries": [{"index": 0, "expected_from": "SMOG", "cycle_name": "RAIN"}],
                },
            )
        with self.assertRaises(lib.LucidVError):
            lib.apply_weather_xml_edit(
                lines,
                {
                    "op": "set_cycle_entries",
                    "entries": [{"index": 0, "cycle_name": "NOT_A_WEATHER"}],
                },
            )


class TestBinaryPatchers(unittest.TestCase):
    def test_cameras_pso_in_place_and_checksum(self) -> None:
        raw = _build_synthetic_cameras_pso()
        patched = cameras_pso.apply_edits(
            raw,
            [
                {
                    "item_type": "camCinematicMountedCameraMetadata",
                    "where": {"FirstPersonCamera": "true", "BaseFov": "50"},
                    "field": "BaseFov",
                    "value": "68",
                    "expected_count": 1,
                },
                {
                    "item_type": "camCinematicMountedCameraMetadata",
                    "where": {"FirstPersonCamera": "true", "BaseFov": "68"},
                    "field": "RelativeAttachPosition.z",
                    "op": "add",
                    "value": "0.03",
                    "expected_count": 1,
                },
            ],
        )
        self.assertEqual(len(patched), len(raw))
        self.assertNotEqual(patched, raw)
        # Re-verify CHKS checksum matches recomputed value
        sections = cameras_pso._parse_sections(patched)
        chks = sections[b"CHKS"]
        stored_csum = struct.unpack_from(">I", patched, chks.start + 12)[0]
        check_buf = bytearray(patched)
        check_buf[chks.start + 8 : chks.start + 16] = b"\0" * 8
        self.assertEqual(stored_csum, cameras_pso._pso_checksum(check_buf))

    def test_pedpersonality_pso_flags_and_nested_field(self) -> None:
        raw = _build_synthetic_pedpersonality_pso()
        patched = pedpersonality_pso.apply_edits(
            raw,
            [
                {
                    "array": "BraveryTypes",
                    "where": {"Name": "gang"},
                    "field": "Flags",
                    "op": "clear_flags",
                    "value": "BF_INTERVENE_ON_MELEE_ACTION",
                    "expected_count": 1,
                },
                {
                    "array": "BraveryTypes",
                    "where": {"Name": "gang"},
                    "field": "Weights.Fight",
                    "value": "1.0",
                    "expected_count": 1,
                },
            ],
        )
        self.assertEqual(len(patched), len(raw))
        # Read patched flags and fight weight directly from block 2 (offset 8+16=24)
        flags = struct.unpack_from(">I", patched, 24 + 4)[0]
        fight = struct.unpack_from(">f", patched, 24 + 8)[0]
        self.assertEqual(flags, 1 << pedpersonality_pso.FLAG_BITS["BF_CONFRONTATIONAL"])
        self.assertAlmostEqual(fight, 1.0)

    def test_scenario_ymt_patches_matching_record_only(self) -> None:
        raw = _build_synthetic_scenario_ymt()
        patched = scenario_ymt.apply_edits(
            raw,
            [{"model_set_id": 9, "type_ids": [6], "start": 0, "end": 24, "expected_count": 1}],
        )
        _hdr, body = scenario_ymt._decompress(patched)
        self.assertEqual(body[0x0B], 0)
        self.assertEqual(body[0x0C], 24)
        # Second record must stay unchanged
        self.assertEqual(body[64 + 0x0B], 8)
        self.assertEqual(body[64 + 0x0C], 18)

    def test_scenario_ymt_structured_in_place_rules_protect_chaining_graph(self) -> None:
        buf = bytearray(128)
        # Point 0 (standalone): type=0, ms=0, 22..4
        buf[0x05], buf[0x06], buf[0x0B], buf[0x0C] = 0, 0, 22, 4
        # Point 1 (chained): type=0, ms=0, 7..11
        buf[64 + 0x05], buf[64 + 0x06], buf[64 + 0x0B], buf[64 + 0x0C] = 0, 0, 7, 11

        tp_names = ["WORLD_VEHICLE_EMPTY", "WORLD_HUMAN_SMOKING"]
        pms_names = ["none", "GANG_FAMILY"]
        vms_names = ["none", "LOWRIDERS_MODDED_FAMILY"]
        points = [
            {"index": 0, "offset": 0, "type": 0, "model_set": 0, "start": 22, "end": 4, "chained": False},
            {"index": 1, "offset": 64, "type": 0, "model_set": 0, "start": 7, "end": 11, "chained": True},
        ]
        scenario_ymt._apply_structured_rules(
            buf,
            tp_names,
            pms_names,
            vms_names,
            points,
            [
                {
                    "op": "in_place_patch",
                    "rules": [
                        {
                            "action": "patch_indices",
                            "indices": [0],
                            "set_vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                            "start": 6,
                            "end": 2,
                        },
                        {
                            "action": "patch_indices",
                            "indices": [1],
                            "set_vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                            "start": 12,
                            "end": 1,
                        },
                    ],
                }
            ],
        )
        self.assertEqual(buf[0x06], 1)
        self.assertEqual((buf[0x0B], buf[0x0C]), (6, 2))
        self.assertEqual(buf[64 + 0x06], 1)
        self.assertEqual((buf[64 + 0x0B], buf[64 + 0x0C]), (12, 1))

        # Changing iType on chained point #1 must fail safely
        with self.assertRaises(scenario_ymt.ScenarioPatchError):
            scenario_ymt._apply_structured_rules(
                buf,
                tp_names,
                pms_names,
                vms_names,
                points,
                [
                    {
                        "op": "in_place_patch",
                        "rules": [
                            {
                                "action": "patch_indices",
                                "indices": [1],
                                "set_type": "WORLD_HUMAN_SMOKING",
                            }
                        ],
                    }
                ],
            )

    def test_scenario_ymt_patch_appended_relocates_prior_spec(self) -> None:
        buf = bytearray(64)
        tp_names = ["WORLD_VEHICLE_EMPTY"]
        pms_names = ["none"]
        vms_names = ["none", "LOWRIDERS_MODDED_FAMILY"]
        points = [
            {
                "index": 0,
                "offset": 0,
                "type": 0,
                "model_set": 0,
                "start": 0,
                "end": 24,
                "chained": False,
            }
        ]
        _add, appended, _resort, _moved = scenario_ymt._apply_structured_rules(
            buf,
            tp_names,
            pms_names,
            vms_names,
            points,
            [
                {
                    "op": "in_place_patch",
                    "rules": [
                        {
                            "action": "append_points",
                            "points": [
                                {
                                    "type": "WORLD_VEHICLE_EMPTY",
                                    "vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                                    "pos": [-17.94, -1412.62, 28.35, 1.54],
                                    "start": 6,
                                    "end": 2,
                                    "flags": ["HighPriority"],
                                }
                            ],
                        },
                        {
                            "action": "patch_appended",
                            "points": [
                                {
                                    "from_pos": [-17.94, -1412.62, 28.35, 1.54],
                                    "pos": [-17.27637, -1412.6301, 28.273468, -1.5551064],
                                    "set_flags": ["ExtendedRange"],
                                }
                            ],
                        },
                        {
                            "action": "patch_appended",
                            "types": ["WORLD_VEHICLE_EMPTY"],
                            "vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                            "expected_count": 1,
                            "start": 0,
                            "end": 24,
                        },
                        {
                            "action": "patch_indices",
                            "indices": [0],
                            "set_available_in_mp_sp": 2,
                        },
                    ],
                }
            ],
        )
        self.assertEqual(
            appended[0]["pos"], [-17.27637, -1412.6301, 28.273468, -1.5551064]
        )
        self.assertEqual((appended[0]["start"], appended[0]["end"]), (0, 24))
        self.assertIn("ExtendedRange", appended[0]["flags"])
        self.assertEqual(buf[scenario_ymt.OFF_AVAILABLE_IN_MPSP], 2)

        with self.assertRaises(scenario_ymt.ScenarioPatchError):
            scenario_ymt._apply_structured_rules(
                buf,
                tp_names,
                pms_names,
                vms_names,
                points,
                [
                    {
                        "op": "in_place_patch",
                        "rules": [
                            {"action": "patch_indices", "indices": [0], "set_available_in_mp_sp": 3}
                        ],
                    }
                ],
            )

        with self.assertRaises(scenario_ymt.ScenarioPatchError):
            scenario_ymt._apply_structured_rules(
                buf,
                tp_names,
                pms_names,
                vms_names,
                points,
                [
                    {
                        "op": "in_place_patch",
                        "rules": [
                            {
                                "action": "patch_appended",
                                "points": [
                                    {
                                        "from_pos": [-999.0, 0.0, 0.0, 0.0],
                                        "pos": [-17.27637, -1412.6301, 28.273468, -1.5551064],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            )


class TestPatchOrderingAndXmlValidation(unittest.TestCase):
    def test_load_patches_numeric_order_past_999(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            for name in ("iter-1000.json", "iter-099.json", "iter-100.json", "iter-009.json"):
                pid = name.removesuffix(".json")
                (pdir / name).write_text(json.dumps({"id": pid, "edits": []}), encoding="utf-8")

            orig_patch_dir = lib.PATCH_DIR
            try:
                lib.PATCH_DIR = pdir
                loaded = [data["id"] for _, data in lib.load_patches()]
                self.assertEqual(loaded, ["iter-009", "iter-099", "iter-100", "iter-1000"])
                sliced = [data["id"] for _, data in lib.load_patches(through="iter-100")]
                self.assertEqual(sliced, ["iter-009", "iter-099", "iter-100"])
            finally:
                lib.PATCH_DIR = orig_patch_dir

    def test_validate_xml_lines_rejects_broken_xml(self) -> None:
        with self.assertRaises(lib.LucidVError):
            lib._validate_xml_lines(["<root><unclosed></root>\n"], "broken.xml")

    def test_vehicle_ai_handling_set_profile_and_validation(self) -> None:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>\r\n',
            "<CAIHandlingInfoMgr>\r\n",
            "  <AIHandlingInfos>\r\n",
            '    <Item type="CAIHandlingInfo">\r\n',
            "      <Name>CRAP</Name>\r\n",
            '      <MinBrakeDistance value="10.000000" />\r\n',
            '      <MaxBrakeDistance value="100.000000" />\r\n',
            '      <MaxSpeedAtBrakeDistance value="30.000000" />\r\n',
            '      <AbsoluteMinSpeed value="1.000000" />\r\n',
            "      <AICurvePoints>\r\n",
            '        <Item type="CAICurvePoint">\r\n',
            '          <Angle value="0.000000" />\r\n',
            '          <Speed value="45.000000" />\r\n',
            "        </Item>\r\n",
            '        <Item type="CAICurvePoint">\r\n',
            '          <Angle value="3.000000" />\r\n',
            '          <Speed value="20.000000" />\r\n',
            "        </Item>\r\n",
            "      </AICurvePoints>\r\n",
            "    </Item>\r\n",
            "  </AIHandlingInfos>\r\n",
            "</CAIHandlingInfoMgr>\r\n",
        ]
        lib.apply_vehicle_ai_handling_edit(
            lines,
            {
                "op": "set_profile",
                "profile": "CRAP",
                "fields": {"MinBrakeDistance": 13.0, "AbsoluteMinSpeed": 2.0},
                "curve_points": [
                    {"angle": 0.0, "speed": 45.0},
                    {"angle": 3.0, "speed": 40.0},
                    {"angle": 12.0, "speed": 30.0},
                ],
            },
        )
        joined = "".join(lines)
        self.assertIn('<MinBrakeDistance value="13.000000" />', joined)
        self.assertIn('<AbsoluteMinSpeed value="2.000000" />', joined)
        self.assertIn('<Angle value="12.000000" />', joined)
        self.assertIn('<Speed value="40.000000" />', joined)
        lib._validate_xml_lines(lines, "vehicleaihandlinginfo.meta")

        # Non-increasing angles must fail loudly
        with self.assertRaises(lib.LucidVError):
            lib.apply_vehicle_ai_handling_edit(
                lines,
                {
                    "op": "set_profile",
                    "profile": "CRAP",
                    "curve_points": [
                        {"angle": 10.0, "speed": 30.0},
                        {"angle": 5.0, "speed": 20.0},
                    ],
                },
            )

    def test_events_meta_set_decisions_and_task_validation(self) -> None:
        lines = [
            '<?xml version="1.0" encoding="UTF-8"?>\n',
            "<CEventDataManager>\n",
            "\t<eventResponseTaskData>\n",
            '\t\t<Item type="CEventDataResponseTaskThreat">\n',
            "\t\t\t<Name>RESPONSE_TASK_THREAT</Name>\n",
            "\t\t</Item>\n",
            '\t\t<Item type="CEventDataResponseTaskHeadTrack">\n',
            "\t\t\t<Name>RESPONSE_TASK_HEAD_TRACK</Name>\n",
            "\t\t</Item>\n",
            "\t</eventResponseTaskData>\n",
            "\t<eventDecisionMakerResponseData>\n",
            '\t\t<Item type="CEventDecisionMakerResponse">\n',
            "\t\t\t<Name>DEFAULT_RESPONSE_SHOT_FIRED</Name>\n",
            "\t\t\t<Event>EVENT_SHOT_FIRED</Event>\n",
            "\t\t\t<Decision>\n",
            "\t\t\t\t<Item>\n",
            "\t\t\t\t\t<TaskRef>RESPONSE_TASK_THREAT</TaskRef>\n",
            '\t\t\t\t\t<Chance_SourcePlayer value="1.000000"/>\n',
            '\t\t\t\t\t<Chance_SourceFriend value="0.000000"/>\n',
            '\t\t\t\t\t<Chance_SourceThreat value="1.000000"/>\n',
            '\t\t\t\t\t<Chance_SourceOther value="1.000000"/>\n',
            '\t\t\t\t\t<DistanceMinSq value="-1.000000"/>\n',
            '\t\t\t\t\t<DistanceMaxSq value="-1.000000"/>\n',
            "\t\t\t\t\t<EventResponseDecisionFlags>ValidOnFoot ValidInCar</EventResponseDecisionFlags>\n",
            "\t\t\t\t</Item>\n",
            "\t\t\t</Decision>\n",
            "\t\t</Item>\n",
            "\t</eventDecisionMakerResponseData>\n",
            "</CEventDataManager>\n",
        ]
        lib.apply_events_edit(
            lines,
            {
                "op": "set_decisions",
                "response": "DEFAULT_RESPONSE_SHOT_FIRED",
                "decisions": [
                    {
                        "task": "RESPONSE_TASK_THREAT",
                        "chance_player": 1.0,
                        "chance_friend": 0.0,
                        "chance_threat": 1.0,
                        "chance_other": 1.0,
                        "min_dist_sq": -1.0,
                        "max_dist_sq": 1600.0,
                        "flags": ["ValidInCar"],
                    },
                    {
                        "task": "RESPONSE_TASK_HEAD_TRACK",
                        "chance_player": 1.0,
                        "chance_friend": 0.0,
                        "chance_threat": 1.0,
                        "chance_other": 1.0,
                        "min_dist_sq": 1600.0,
                        "max_dist_sq": -1.0,
                        "flags": ["ValidInCar"],
                    },
                ],
            },
        )
        joined = "".join(lines)
        self.assertIn('<DistanceMaxSq value="1600.000000"/>', joined)
        self.assertIn("<TaskRef>RESPONSE_TASK_HEAD_TRACK</TaskRef>", joined)
        lib._validate_xml_lines(lines, "events.meta")

        # Unknown TaskRef must fail loudly
        with self.assertRaises(lib.LucidVError):
            lib.apply_events_edit(
                lines,
                {
                    "op": "set_decisions",
                    "response": "DEFAULT_RESPONSE_SHOT_FIRED",
                    "decisions": [
                        {
                            "task": "RESPONSE_TASK_NONEXISTENT",
                            "flags": ["ValidOnFoot"],
                        }
                    ],
                },
            )

    def test_scenario_ymt_flags_and_relocated_append_on_vanilla(self) -> None:
        van_ch = lib.VANILLA / "x64a.rpf" / "levels/gta5/scenario/chamberlain_hills.ymt"
        van_st = lib.VANILLA / "update.rpf" / "x64/levels/gta5/scenario/strawberry.ymt"
        if not van_ch.exists() or not van_st.exists():
            self.skipTest("vanilla scenario YMTs not extracted")

        # 1. Chamberlain: set_flags + append_points (must pass built-in rage dump & AccelGrid verification)
        out_ch = scenario_ymt.apply_edits(
            van_ch.read_bytes(),
            [
                {
                    "op": "in_place_patch",
                    "rules": [
                        {
                            "action": "patch_indices",
                            "indices": [227],
                            "set_flags": [
                                "IgnoreMaxInRange",
                                "NoVehicleSpawnMaxDistance",
                                "HighPriority",
                            ],
                        },
                        {
                            "action": "append_points",
                            "points": [
                                {
                                    "type": "WORLD_VEHICLE_EMPTY",
                                    "vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                                    "pos": [-178.80, -1623.00, 32.65, 0.01],
                                    "start": 6,
                                    "end": 2,
                                    "flags": [
                                        "IgnoreMaxInRange",
                                        "NoVehicleSpawnMaxDistance",
                                        "HighPriority",
                                    ],
                                }
                            ],
                        },
                    ],
                }
            ],
        )
        _, body_ch = scenario_ymt._decompress(out_ch)
        meta_ch = scenario_ymt._parse_parmeta_header(body_ch)
        self.assertEqual((meta_ch["struct_cnt"], meta_ch["enum_cnt"], meta_ch["data_cnt"]), (13, 5, 11))

        # 2. Strawberry: add_lookups + append_points referencing the newly added VehicleModelSet
        out_st = scenario_ymt.apply_edits(
            van_st.read_bytes(),
            [
                {
                    "op": "in_place_patch",
                    "rules": [
                        {
                            "action": "add_lookups",
                            "VehicleModelSetNames": ["LOWRIDERS_MODDED_FAMILY"],
                        },
                        {
                            "action": "append_points",
                            "points": [
                                {
                                    "type": "WORLD_VEHICLE_EMPTY",
                                    "vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
                                    "pos": [-95.86, -1455.30, 32.75, -0.69],
                                    "start": 6,
                                    "end": 2,
                                    "flags": [
                                        "IgnoreMaxInRange",
                                        "NoVehicleSpawnMaxDistance",
                                        "HighPriority",
                                    ],
                                }
                            ],
                        },
                    ],
                }
            ],
        )
        _, body_st = scenario_ymt._decompress(out_st)
        meta_st = scenario_ymt._parse_parmeta_header(body_st)
        self.assertEqual((meta_st["struct_cnt"], meta_st["enum_cnt"], meta_st["data_cnt"]), (13, 5, 11))

        # 3. Strawberry: move_chained_nodes across AccelGrid cells (pure in-place re-sort + sync check)
        out_move = scenario_ymt.apply_edits(
            van_st.read_bytes(),
            [
                {
                    "op": "in_place_patch",
                    "rules": [
                        {
                            "action": "move_chained_nodes",
                            "nodes": [
                                {
                                    "node_index": 161,
                                    "point_index": 461,
                                    "pos": [7.5291, -1416.026, 28.2962, -1.5071132],
                                }
                            ],
                        }
                    ],
                }
            ],
        )
        _, body_mv = scenario_ymt._decompress(out_move)
        meta_mv = scenario_ymt._parse_parmeta_header(body_mv)
        self.assertEqual((meta_mv["struct_cnt"], meta_mv["enum_cnt"], meta_mv["data_cnt"]), (13, 5, 11))

        # Mismatched node_index / point_index pairing must fail loudly
        with self.assertRaises(scenario_ymt.ScenarioPatchError):
            scenario_ymt.apply_edits(
                van_st.read_bytes(),
                [
                    {
                        "op": "in_place_patch",
                        "rules": [
                            {
                                "action": "move_chained_nodes",
                                "nodes": [
                                    {
                                        "node_index": 161,
                                        "point_index": 0,
                                        "pos": [7.5291, -1416.026, 28.2962, -1.5071132],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
