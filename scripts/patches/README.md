# Iteration Patch Format

One JSON file under `scripts/patches/` represents one chronological iteration (`iter-003.json`, `iter-004.json`, …, loaded in numeric order by `scripts/lucidv_lib.py`). Every patch is applied deterministically on top of each target's declared base (`vanilla/` by default, or `baseline/` only for targets explicitly marked `"base": "overlay"` in `scripts/targets.json`), and `src/<archive>/` is rebuilt by `scripts/build_src.py`.

## Quick Reference: Target Kind → Patcher → Ops

| `kind` (`targets.json`) | Typical Target File(s) | Patcher Module | Supported `op` / Mode |
|---|---|---|---|
| `timecycle` | `common/data/timecycle/w_*.xml` | `scripts/patchers/timecycle.py` | `set` (default), `scale` (+ `min`/`max`) |
| `timecycle_mods` | `common/data/timecycle/timecycle_mods_*.xml` | `scripts/patchers/timecycle.py` | modifier tag value replace |
| `visualsettings` | `common/data/visualsettings.dat` | `scripts/patchers/visualsettings.py` | `key` + `value` (+ optional `occurrence`) |
| `weather_xml` | `common/data/levels/gta5/weather.xml` | `scripts/patchers/weather.py` | `set_cycle_entries`, `set_weather_type_fields` |
| `cameras_meta` | `x64/data/metadata/cameras.ymt` | `scripts/cameras_pso.py` | binary PSO in-place (`set`, `add`) + `CHKS` |
| `pedpersonality_meta` | `x64/data/metadata/pedpersonality.ymt` | `scripts/pedpersonality_pso.py` | binary PSO in-place (`set`, `add`, `set_flags`, `clear_flags`) + `CHKS` |
| `combatbehaviour_meta` | `common/data/ai/combatbehaviour.meta` | `scripts/patchers/ai_xml.py` | `add_flags`, `remove_flags`, `fields` |
| `pedperception_meta` | `common/data/pedperception.meta` | `scripts/patchers/ai_xml.py` | `perception` + numeric `fields` |
| `loadouts_meta` | `common/data/ai/loadouts.meta` | `scripts/patchers/ai_xml.py` | replace or `create_after` loadout `items` |
| `weapons_meta` | `common/data/ai/weapons.meta` | `scripts/patchers/ai_xml.py` | `weapon` + scalar `fields` |
| `agitated_responses` | `data/ai/agitatedresponses.meta` (`common.rpf`) | `scripts/patchers/ai_xml.py` | `replace_action` (default), `set_reaction_field` |
| `agitated_triggers` | `common/data/ai/agitatedtriggers.meta` | `scripts/patchers/ai_xml.py` | reaction `timer` (`min`/`max`), set `fields` |
| `modelsets_meta` | `vehiclemodelsets.meta`, `ambientpedmodelsets.meta` | `scripts/patchers/scenarios.py` | `create_modelset`, `add_models`, `set_model_fields`, `remove_models`, `clone_modelset` |
| `scenarios_meta` | `common/data/ai/scenarios.meta` | `scripts/patchers/scenarios.py` | `clone_scenario`, `set_fields` |
| `scenario_ymt` | `x64/levels/gta5/scenario/*.ymt` | `scripts/scenario_ymt.py` | `in_place_patch` (`patch_indices`, `patch_matching` + `tiers`, `set_flags`/`clear_flags`, `add_lookups`, `append_points`) or legacy binary match |
| `popcycle` | `common/data/levels/gta5/popcycle.dat` | `scripts/patchers/text_tables.py` | `set_zone_schedule`, `clamp_max`, `restore` |
| `relationships` | `common/data/relationships.dat` | `scripts/patchers/text_tables.py` | `add_acquaintance`, `remove_acquaintance`, `add_mutual_acquaintance`, `remove_mutual_acquaintance` |
| `vehicle_ai_handling` | `data/ai/vehicleaihandlinginfo.meta` (`common.rpf`) | `scripts/patchers/traffic.py` | `set_profile` (`fields`, `curve_points`) |
| `events_meta` | `common/data/events.meta` | `scripts/patchers/events.py` | `set_decisions` (validated against `TaskRef`) |

All patchers are **strict fail-fast**: unknown `op`s, missing tags/items, failed `expected_count` / `expected_from` guards, or broken XML raise an error and abort the build.

---

## Patch Envelope & Target Matching

```json
{
  "id": "iter-NNN",
  "description": "Concise English summary of what this iteration changes and why.",
  "edits": [
    {
      "file": "common/data/timecycle/w_extrasunny.xml",
      "tag": "postfx_exposure",
      "region": "BOTH",
      "samples": {"all": 0.05}
    }
  ]
}
```

- `file` must match an entry in `scripts/targets.json` (by internal path when unique across archives, or qualified with the archive such as `common.rpf/data/ai/agitatedresponses.meta` or `update/update.rpf/common/data/visualsettings.dat`), or a glob such as `common/data/timecycle/w_*.xml`.
- Optional `archive` restricts matching to one archive (required when the same internal path exists in multiple archives, e.g. `davis.ymt`).
- Optional `exclude` is a list of paths/globs skipped from a `file` glob.
- Patches apply in numeric order (`iter-003` → latest); when two iterations edit the same parameter, the later iteration wins.
- Superseded patches live under `scripts/patches/superseded/` and are ignored by `build_src.py` and `install.py`.

---

## Per-Kind Schema & Examples

### Visuals & Environment

- **Timecycle XML (`timecycle` — `w_*.xml`):**
  - `tag`: element name without angle brackets (`postfx_exposure`).
  - `region`: `GLOBAL`, `URBAN`, or `BOTH` (default: `BOTH`).
  - `op`: `"set"` (default) overwrites values; `"scale"` multiplies existing values by factors in `samples` (optional `min`/`max` clamp).
  - `samples`: `{"all": number}` for all 13 samples and/or string indices `"0"`–`"12"` (specific indices override `all`). Numeric values format to 4 decimal places.
- **Timecycle modifiers (`timecycle_mods` — `timecycle_mods_*.xml`):**
  - `modifier` (`<modifier name="...">`), `tag` (e.g. `fog_density`), `value` (replaces the first numeric value at 3 decimal places while preserving weight).
- **Visual settings (`visualsettings` — `visualsettings.dat`):**
  - `key`, `value`, plus optional 1-based `occurrence` if a key repeats.
- **Weather cycles & physics (`weather_xml` — `common/data/levels/gta5/weather.xml`):**
  - `op: "set_cycle_entries"`: `entries` list of `{"index": int, "cycle_name": "<WeatherType>", "expected_from": "<CurrentName>", "time_mult": int}` (`expected_from` and `time_mult` optional; all names validated against `<WeatherTypes>`).
  - `op: "set_weather_type_fields"`: `weather` (`<WeatherTypes>` `<Name>`) + `fields` map of scalar/bool attributes (e.g. `{"OceanWaveAmplitude": 3.5, "Lightning": true}`).
  ```json
  {
    "file": "common/data/levels/gta5/weather.xml",
    "op": "set_cycle_entries",
    "entries": [
      { "index": 2, "expected_from": "SMOG", "cycle_name": "EXTRASUNNY" }
    ]
  }
  ```

### Binary PSO Metadata (`.ymt`)

Never use `rage resource build` on trailer-bearing PSO files — patchers edit `PSIN` in place, preserve file size and all sections (`PSIG`/`STRE`/`CHKS`), and recompute `CHKS`.

- **Vehicle cameras (`cameras_meta` — `x64/data/metadata/cameras.ymt`):**
  - `item_type` (e.g. `camCinematicMountedCameraMetadata`), `where` (exact field matches), `field` (scalar or `.x`/`.y`/`.z`), `value`, optional `op` (`"set"` default or `"add"`), optional `expected_count`.
- **Ped personality (`pedpersonality_meta` — `x64/data/metadata/pedpersonality.ymt`):**
  - `array` (`BraveryTypes`, `CriminalityTypes`, `PedPersonalityDataList`, etc.), `where` (fields or nested paths; hash fields accept plain names via joaat or `hash_XXXXXXXX`), `field`, `op` (`"set"`, `"add"`, `"set_flags"`, `"clear_flags"`), `value`, optional `expected_count`.

### AI, Combat, Weapons, Agitation & Events

- **Combat behaviour (`combatbehaviour_meta` — `common/data/ai/combatbehaviour.meta`):**
  - `combat_info` (`CCombatInfo` `<Name>`, e.g. `DEFAULT` or `GANG`), `add_flags`, `remove_flags`, `fields` (scalar/numeric child tags), optional `expected_count` (default `1`).
- **Ped perception (`pedperception_meta` — `common/data/pedperception.meta`):**
  - `perception` (`CPedPerceptionInfoData` `<Name>`, e.g. `DEFAULT_PERCEPTION`), `fields` (numeric values written as `%.1ff`), optional `expected_count` (default `1`).
- **Loadouts (`loadouts_meta` — `common/data/ai/loadouts.meta`):**
  - `loadout` (`LOADOUT_*`), optional `create_after`, and ordered `items` (direct `{"weapon", "ammo", "flags"}` or `{"random": [...]}`). Rejects `WEAPON_UNARMED` and duplicate weapons in one loadout.
- **Weapons (`weapons_meta` — `common/data/ai/weapons.meta`):**
  - `weapon` (`WEAPON_*` inside `<Item type="CWeaponInfo">`) and `fields` map (preserves numeric decimal precision and XML formatting).
- **Agitated responses (`agitated_responses` — `common.rpf/data/ai/agitatedresponses.meta`):**
  - `op: "replace_action"` (default): `response`, `state`, `from`, `to` (`CAgitated*` names), optional `expected_count`.
  - `op: "set_reaction_field"`: `response`, `reaction` (`<Reactions>/<Item key="...">`), `field` (`Time`, `Chances`), `value`, optional `expected_count`.
- **Agitated triggers (`agitated_triggers` — `common/data/ai/agitatedtriggers.meta`):**
  - Reaction timer: `reaction`, `timer`, `min` and/or `max`.
  - Set trigger: `set`, `reaction`, `fields`, optional `expected_count`.
- **World incident reactions (`events_meta` — `common/data/events.meta`):**
  - `op: "set_decisions"`: `response` (`CEventDecisionMakerResponse` `<Name>`) + `decisions` list of validated `Decision/Item` specs. Each item requires `task` (validated against defined `<TaskRef>` names) and a non-empty `flags` list; optional fields default to `chance_player`/`chance_friend`/`chance_threat`/`chance_other` (`1.0`) and `min_dist_sq`/`max_dist_sq` (`-1.0`).
  ```json
  {
    "file": "common/data/events.meta",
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
        "flags": ["ValidInCar", "ValidInHeli", "InvalidIfFriendlyWithTarget"]
      }
    ]
  }
  ```

### Activities, Scenarios & Binary Scenario Regions

- **Model sets (`modelsets_meta` — `vehiclemodelsets.meta`, `ambientpedmodelsets.meta`):**
  - `op: "create_modelset"`: `modelset` (new unique `<Name>`) and non-empty `models` list appended before `</ModelSets>`.
  - `op: "add_models"`: `modelset` (existing `<Name>`) and non-empty `models` list appended before `</Models>`.
  - `op: "set_model_fields"`: `modelset`, `model` (existing `<Name>`), plus `probability` and/or `variations` (`null` resets to `<Variations type="NULL" />`). When the model name repeats in the set, pass 1-based `occurrence`.
  - `op: "remove_models"`: `modelset`, non-empty `models` list. A string name removes every matching entry; `{"name": "...", "occurrence": n}` removes one entry. Refuses to remove every model in a set.
  - `op: "clone_modelset"`: `from` (existing set) and `modelset` (new unique `<Name>`); copies the whole set and renames only the set-level `<Name>`.
  - Each `models` entry takes `name` (required), optional `probability` (default `1.0`), and optional `variations` (`null` or object with `color1..4`, `window_tint`, `colour_combination`, `livery`, `mod_kit`, `extras`, `mods`).
    - `extras`: `"Either"` / `"CantUse"` (applies to `Extra1..10`), or an object keyed `"1"`..`"10"` / `"extra1"`..`"extra10"` defaulting unspecified extras to `"Either"`.
    - `mods`: list of `{"type": "VMT_...", "index": n}` (`index` defaults to `0`). Allowed types are the vanilla enum values `VMT_BONNET`, `VMT_BUMPER_F`, `VMT_BUMPER_R`, `VMT_CHASSIS`, `VMT_EXHAUST`, `VMT_GRILL`, `VMT_ROOF`, `VMT_SKIRT`, `VMT_SPOILER`, `VMT_SUSPENSION`, `VMT_WHEELS`, `VMT_WING_L`, `VMT_WING_R`.
  ```json
  {
    "file": "common/data/ai/vehiclemodelsets.meta",
    "op": "set_model_fields",
    "modelset": "CARS_GANG",
    "model": "buccaneer",
    "probability": 0.6,
    "variations": {
      "color1": 12,
      "color2": 4,
      "window_tint": 1,
      "mods": [
        { "type": "VMT_WHEELS", "index": 7 },
        { "type": "VMT_SUSPENSION", "index": 3 }
      ],
      "extras": { "1": "CantUse", "extra3": "CantUse" }
    }
  }
  ```
- **Scenario catalog (`scenarios_meta` — `common/data/ai/scenarios.meta`):**
  - `op: "clone_scenario"`: `from`, `name`, plus optional `refs`, `fields`, `flags`, `clear_condition`.
  - `op: "set_fields"`: `scenario`, plus optional `refs`, `fields`, `flags`, `clear_condition`.
- **Scenario regions (`scenario_ymt` — `x64/levels/gta5/scenario/*.ymt`):**
  - Never use `rage resource build` on scenario `.ymt` files (`rage 0.29.0` drops 3 of 5 `EnumInfos`). `scripts/scenario_ymt.py` patches native RSC7 `parMeta` binaries directly and verifies relocated outputs via `rage resource dump` (`structs=13, enums=5, data_blocks=11`, `AccelGrid` cell membership, and `ExtendedRange` bit-15 integrity).
  - **Preferred mode (`op: "in_place_patch"` with `rules` list):**
    - `add_lookups`: append JOAAT hashes to `LookUps` tables (e.g. `{"action": "add_lookups", "VehicleModelSetNames": ["LOWRIDERS_MODDED_FAMILY"]}`).
    - `patch_indices`: `indices` (0-based vanilla `Region.MyPoints` indices), optional `set_type`, `set_ped_modelset` / `set_vehicle_modelset`, `set_flags` / `clear_flags`, `set_available_in_mp_sp` (`0`=Both, `1`=SP only, `2`=MP only), `set_pos` (single index, same `AccelGrid` cell), `start` / `end`. Refuses to change `iType`, move, or clear `NoSpawn` on `ChainingGraph` points.
    - `patch_appended`: update points added by earlier `append_points` rules in the same target — either per-point `points` matching `from_pos` (within `1e-4`) to update `pos`, `start`/`end`, and/or `set_flags`/`clear_flags`, or bulk `start`/`end` filtered by `types`, `vehicle_modelset`, `ped_modelset` (+ optional `expected_count`).
    - `patch_matching`: filter by `types`, `ped_modelset` / `vehicle_modelset`, `standalone_only`, optional `expected_count` / `limit`, and apply `start`/`end` or round-robin `tiers: [{"start": 6, "end": 14}, ...]`, plus optional `set_flags`/`clear_flags`.
    - `append_points`: append new 64-byte `CScenarioPoint` records via Method A single-page RSC7 relocation (`type`, `vehicle_modelset` or `ped_modelset`, `pos: [x, y, z, heading_rad]`, `start`, `end`, `flags`).
    - `patch_appended`: update appended points either per-point (`points: [{"from_pos": [...], "pos"?, "start"?, "end"?, "set_flags"?, "clear_flags"?}]`) or in bulk (`start`/`end` filtered by `types`, `vehicle_modelset`, `ped_modelset`, optional `expected_count`).
    - `move_chained_nodes`: synchronously relocate `ChainingGraph/Nodes` (`0xC71EC7F7`, 32-byte records) and their paired `MyPoints` records (`nodes: [{"node_index": int, "point_index": int, "pos": [x, y, z, heading_rad]}]`), validating exact pre-move coordinate pairing and automatically re-sorting `AccelGrid` (`hash_E529D603`).
  - **Legacy mode** (used by `iter-040` on overlay-held `davis.ymt`): `model_set_id`, `type_ids`, `start`, `end`, `expected_count`.
  ```json
  {
    "file": "x64/levels/gta5/scenario/strawberry.ymt",
    "op": "in_place_patch",
    "rules": [
      { "action": "add_lookups", "VehicleModelSetNames": ["LOWRIDERS_MODDED_FAMILY"] },
      { "action": "patch_indices", "indices": [302, 309], "set_flags": ["NoSpawn"] },
      {
        "action": "append_points",
        "points": [
          {
            "type": "WORLD_VEHICLE_EMPTY",
            "vehicle_modelset": "LOWRIDERS_MODDED_FAMILY",
            "pos": [-17.94, -1412.62, 28.35, 1.54],
            "start": 6,
            "end": 2,
            "flags": ["IgnoreMaxInRange", "NoVehicleSpawnMaxDistance", "HighPriority"]
          }
        ]
      }
    ]
  }
  ```

### Population, Relationships & Traffic

- **Population schedules (`popcycle` — `common/data/levels/gta5/popcycle.dat`):**
  - `op: "set_zone_schedule"`: `zone` (exact `POP_SCHEDULE:` name) and `rows` list of `{"slots": [0..11], "cols": {...}, "peds": {...}, "cars": {...}}`. Valid `cols` keys: `peds`, `scenario`, `cars`, `parked`, `low_parked`, `perc_cop_cars`, `perc_cop_ped`, `max_scen_peds`, `max_scen_vehs`, `max_pre_assigned_parked`. Weight dicts (`peds`, `cars`) must sum to `100`.
  - `op: "clamp_max"` with `caps`: caps numeric columns across all rows.
  - `op: "restore"`: resets lines to the unmodified base file.
  ```json
  {
    "file": "common/data/levels/gta5/popcycle.dat",
    "op": "set_zone_schedule",
    "zone": "STRAWBERRY",
    "rows": [
      {
        "slots": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
        "cols": { "parked": 0, "low_parked": 0, "max_scen_vehs": 16, "max_pre_assigned_parked": 0 }
      }
    ]
  }
  ```
- **Faction relationships (`relationships` — `common/data/relationships.dat`):**
  - `relation`: `Hate`, `Dislike`, `Like`, or `Respect`.
  - `op: "add_acquaintance"` / `"remove_acquaintance"`: `group`, `relation`, `targets` (plus optional `allow_missing_remove: true`).
  - `op: "add_mutual_acquaintance"` / `"remove_mutual_acquaintance"`: `relation`, `groups` (symmetric across every distinct pair; deletes empty relation lines on removal).
- **Traffic AI handling (`vehicle_ai_handling` — `common.rpf/data/ai/vehicleaihandlinginfo.meta`):**
  - `op: "set_profile"`: `profile` (`SPORTS_CAR`, `AVERAGE`, `CRAP`, `TRUCK`), optional `fields` (e.g. `MinBrakeDistance`, `MaxBrakeDistance`, `AbsoluteMinSpeed`), and optional `curve_points` list (`[{"angle": ..., "speed": ...}, ...]`).
