# Iteration patch format

One JSON file represents one iteration. Files are loaded in alphabetical order,
for example `iter-001.json`, `iter-002.json`, and so on. Every value is applied
to the vanilla baseline; `src/` is rebuilt by `scripts/build_src.py`.

```json
{
  "id": "iter-001",
  "description": "Short summary of the change",
  "edits": [
    {
      "file": "common/data/timecycle/w_extrasunny.xml",
      "tag": "postfx_exposure",
      "region": "BOTH",
      "samples": {"all": 0.05}
    },
    {
      "file": "common/data/timecycle/w_clear.xml",
      "tag": "postfx_correct_col_r",
      "region": "GLOBAL",
      "samples": {"4": 1.01, "5": 1.01}
    },
    {
      "file": "common/data/visualsettings.dat",
      "key": "misc.BloomIntensityClamp.HD",
      "value": "10"
    }
  ]
}
```

Edit rules:

- `file` must match an entry in `scripts/targets.json` (by internal path when
  unique across archives, or qualified with the archive such as
  `common.rpf/data/ai/agitatedresponses.meta` or
  `update/update.rpf/common/data/visualsettings.dat`), or be a glob such as
  `common/data/timecycle/w_*.xml` that matches manifest targets.
- Optional `archive` restricts matching to one archive (e.g.
  `"archive": "common.rpf"` or `"archive": "update/update.rpf"`). Required when
  the same internal `file` path exists in more than one archive.
- Optional `exclude` is a list of paths/globs (internal path or
  archive-qualified path) used to skip specific files from a `file` glob, for
  example for mass edits with per-weather factors.
- **Timecycle XML** (`w_*.xml`):
  - `tag`: element name without angle brackets, for example `postfx_exposure`.
  - `region`: `GLOBAL`, `URBAN`, or `BOTH` (default: `BOTH`).
  - `op`: `"set"` (default) overwrites values; `"scale"` multiplies old values
    by the factors in `samples` (useful for mass edits that preserve
    differences between weather types).
  - `samples`: `{"all": number}` for all 13 samples and/or indices `0`–`12`
    as string keys. Specific indices override `all`.
  - Optional `min` / `max` clamp results (typically used with `op: scale`).
  - Numeric values in `set` mode are written with 4 decimal places; strings are
    written as-is. `scale` mode always formats with 4 decimal places.
- **Timecycle modifiers** (`timecycle_mods_*.xml`):
  - `modifier`: `<modifier name="...">` value.
  - `tag`: element name inside the modifier, for example `fog_density`.
  - `value`: replacement for the first numeric value (written with 3 decimal
    places, matching the original file). The existing second value (weight) is
    preserved as-is.
- **visualsettings.dat**:
  - `key` and `value`. String values are written as-is; numbers are converted
    with `str()`.
  - If a key appears more than once, add `"occurrence": 1` (or `2`, etc.,
    counted from the top of the file).
- **Vehicle camera metadata** (`x64/data/metadata/cameras.ymt`):
  - `item_type`: metadata item type, for example
    `camCinematicMountedCameraMetadata`.
  - `where`: object mapping direct child field names to the exact values they
    must currently have, for example
    `{"FirstPersonCamera": "true", "BaseFov": "50"}`.
  - `field` and `value`: field to replace and its new value. A field may be a
    scalar name or a vector component such as `RelativeAttachPosition.z`
    (`x`/`y` for vector2, `x`/`y`/`z` for vector3).
  - Optional `op`: `"set"` (default) replaces the value; `"add"` adds a
    numeric delta to the current float value or vector component, which is
    useful when the original values differ between matched items.
  - Optional `expected_count`: required number of matched items; the build
    fails if the match count differs.
  - The build patches the original PSO data in place, keeping the same file
    size and all sections, and recomputes the `CHKS` checksum.
- **Citizen/gang bravery metadata** (`x64/data/metadata/pedpersonality.ymt`,
  `base: overlay`):
  - The build starts from the saved overlay snapshot in `baseline/` (created by
    `scripts/extract_vanilla.py`) so pre-existing gameplay mod changes are
    preserved. The file is patched in place as binary PSO by
    `scripts/pedpersonality_pso.py`; size and sections stay unchanged and the
    `CHKS` checksum is recomputed.
  - `array`: root array field name, for example `BraveryTypes` or
    `CriminalityTypes`.
  - `where`: object mapping item field names (or nested paths) to expected
    values. Name-hash fields accept `hash_XXXXXXXX`, `0x...`, 8-digit hex, or a
    plain name hashed with joaat.
  - `field`: scalar or nested field path, for example
    `ThreatResponseArmed.Action.Weights.Fight`.
  - `op`: `"set"` (default) or `"add"` for numeric fields; `"set_flags"` /
    `"clear_flags"` for flag bitfields (`Flags`) with a flag name or list of
    flag names in `value`. Only flags with unambiguous verified bit positions
    are accepted (see `scripts/pedpersonality_pso.py`).
  - Optional `expected_count`: required number of matched items.
- **Citizen/gang combat behaviour metadata**
  (`common/data/ai/combatbehaviour.meta`, `base: overlay`):
  - The build starts from the saved overlay snapshot in `baseline/` so
    pre-existing owner edits (for example `GANG` behaviour flags) are
    preserved.
  - `combat_info`: `CCombatInfo` `<Name>` to match, for example `DEFAULT`.
  - `add_flags`: list of behaviour flags to append to that item's
    `<BehaviourFlags>` line without duplicates; the rest of the XML,
    formatting, and line endings are untouched.
  - `remove_flags`: list of behaviour flags to remove from that item's
    `<BehaviourFlags>` line; every listed flag must be present or the build
    fails. An edit needs a non-empty `add_flags`, `remove_flags`, and/or
    `fields`.
  - `fields`: object mapping scalar child tags to replacement values, for
    example `{"CombatMovement": "CM_Defensive", "AttackRanges": "CR_Far"}`.
    Both text elements (`<Tag>value</Tag>`) and `value="..."` numeric elements
    (`<Tag value="10.0" />`) are supported. Only the matched item's tag lines
    are rewritten.
  - Optional `expected_count` (default `1`): required number of matching
    `<BehaviourFlags>` / field lines.
- **Ped perception metadata** (`common/data/pedperception.meta`,
  `base: overlay`):
  - The build starts from the saved overlay snapshot in `baseline/` so
    pre-existing owner perception edits are preserved.
  - `perception`: `CPedPerceptionInfoData` `<Name>` to match, for example
    `DEFAULT_PERCEPTION`.
  - `fields`: object mapping field names to numeric values, for example
    `{"SeeingRange": 120.0}`. Values are written with one decimal place and an
    `f` suffix, matching the original XML.
  - Optional `expected_count` (default `1`): required number of matching field
    lines per field.
- **Scenario region metadata** (`x64/levels/gta5/scenario/davis.ymt` and
  `levels/gta5/scenario/davis.ymt`, `base: overlay`):
  - The build starts from the saved overlay snapshots in `baseline/` so
    pre-existing owner scenario edits are preserved. The RSC7 body is patched
    in place by `scripts/scenario_ymt.py`; the resource header stays unchanged,
    the decompressed body length and non-target bytes stay identical, and
    only the compressed stream size may change.
  - `model_set_id`: scenario model set to match (`9` = `GANG_BALLAS`).
  - `type_ids`: list of scenario point type ids to match.
  - `start` / `end`: replacement hour window (`0`–`24`) for
    `iTimeStartOverride` / `iTimeEndOverride`.
  - Optional `expected_count`: required number of matched points; the build
    fails if the match count differs.
- **Citizen/gang weapon loadouts** (`common/data/ai/loadouts.meta`):
  - The build starts from the vanilla root update file; loadout overlays from
    other mods must be removed/reverted first.
  - `loadout`: `LOADOUT_*` entry to replace. Add `"create_after": "LOADOUT_..."`
    to insert a new entry after an existing one instead.
  - `items`: ordered list of entries:
    - direct weapon: `{"weapon": "WEAPON_PISTOL", "ammo": 100, "flags": "InfiniteAmmo"}`
      (`ammo` defaults to `0`, `flags` defaults to empty; supported flag tokens
      are `EquipThisWeapon` and `InfiniteAmmo`, and combined flags are written
      as `EquipThisWeapon InfiniteAmmo`).
    - random group: `{"random": [{"weapon": "WEAPON_MICROSMG", "ammo": 100,
      "flags": "InfiniteAmmo", "chance": 0.25}, ...]}`.
  - Patches must not contain `WEAPON_UNARMED` and must not repeat a weapon
    name in one
    loadout. Only the matched loadout block is rewritten; other blocks, the
    UTF-8 BOM, CRLF line endings, and XML formatting are preserved. The build
    validates the resulting XML.
- **Agitated responses** (`data/ai/agitatedresponses.meta`, archive
  `common.rpf`):
  - The build starts from the vanilla root `common.rpf` file.
  - `op: "replace_action"` (default): `response`, `state`, `from`, `to`
    (`CAgitated*` action names), plus optional `expected_count` (default `1`).
  - `op: "set_reaction_field"`: `response`, `reaction` (keyed `<Item>` inside
    the response's `<Reactions>`), `field` (e.g. `Time`, `Chances`), numeric
    `value`, plus optional `expected_count` (default `1`).
  - Only the matched line is rewritten; XML formatting, line endings, and all
    other responses/states are preserved. The build validates the resulting XML.
- **Agitated triggers** (`common/data/ai/agitatedtriggers.meta`, archive
  `update/update.rpf`, `vanilla_from: common.rpf/data/ai/agitatedtriggers.meta`):
  - The build starts from the vanilla root `common.rpf` file and installs as an
    overlay in `update/update.rpf`.
  - Reaction timer edit: `reaction` (keyed `<Item>` inside `<Reactions>`),
    `timer` (child element such as `TimeBeforeInitialReaction`), and numeric
    `min` and/or `max`.
  - Set trigger edit: `set` (keyed `<Item>` inside `<Sets>`), `reaction`
    (matching `<Reaction>...</Reaction>`), and `fields` (e.g. `{"Chances": 0.22,
    "Distance": 8.5}`). Optional `expected_count` (default `1`).
  - Formatting and line endings are preserved, and the resulting XML is validated.
- **Weapon tuning** (`common/data/ai/weapons.meta`, archive `update/update.rpf`):
  - The build starts from the vanilla root `update/update.rpf` file.
  - `weapon`: `WEAPON_*` name matching a `<Item type="CWeaponInfo">` entry.
  - `fields`: object mapping direct child field names to replacement values
    (e.g. `{"Damage": 32.0, "AccuracySpread": 2.4, "WeaponRange": 180.0}`).
    Existing numeric decimal precision and XML formatting are preserved, and
    the resulting XML is validated.
- **Population schedule** (`common/data/levels/gta5/popcycle.dat`, `base: overlay`):
  - The build starts from the saved overlay snapshot in `baseline/` so the
    owner's pre-existing population edits are preserved.
  - `op: clamp_max` with `caps`: caps numeric columns of schedule rows
    (`peds`, `scenario`, `cars`, `parked`, `low_parked`, `max_scen_peds`,
    `max_scen_vehs`).
  - `op: restore` discards earlier popcycle edits and returns to the
    unmodified base snapshot.
- **Ped relationships** (`common/data/relationships.dat`, `base: overlay`):
  - The build starts from the saved overlay snapshot in `baseline/` (the
    owner's pre-LucidV file) and keeps its formatting and line endings.
  - `op: remove_acquaintance` with `group`, `relation` (`Hate`, `Dislike`,
    `Like`, or `Respect`), and `targets`: removes those targets from the
    group's relation lines. Every target must be present, and a line is
    deleted when no targets remain.
- Patches are applied in order; if two iterations touch the same parameter, the
  later iteration wins.
- Superseded patches are moved to `scripts/patches/superseded/` and are not
  loaded by `build_src.py` or `install.py`. Their history remains in that folder
  and in Git.
