# Domain: Activities (Ambient Gang & World Scenarios)

## Scope

Shapes faction-specific ambient activities across Los Santos under **Cinematic Realism + Adaptive** pacing: turf hangouts, HQ lookouts, BMX street riders, parked gang rides, and occupied neighborhood patrols with calibrated density limits so streets feel alive without arcade cloning or despawn pressure.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `common/data/ai/vehiclemodelsets.meta` | `modelsets_meta` | `vanilla` | `gangs`, `traffic` |
| `update/update.rpf` | `common/data/ai/ambientpedmodelsets.meta` | `modelsets_meta` | `vanilla` | `gangs`, `npc` |
| `update/update.rpf` | `common/data/ai/scenarios.meta` | `scenarios_meta` | `vanilla` | `gangs`, `npc` |
| `update/update.rpf` | `x64/levels/gta5/scenario/chamberlain_hills.ymt` | `scenario_ymt` (RSC7/parMeta) | `vanilla` (`x64a.rpf`) | `gangs` |
| `update/update.rpf` | `x64/levels/gta5/scenario/strawberry.ymt` | `scenario_ymt` (RSC7/parMeta) | `vanilla` | `gangs` |
| `update/update.rpf` | `x64/levels/gta5/scenario/davis.ymt` | `scenario_ymt` (RSC7) | `overlay` *(local hold)* | `gangs` |
| `x64a.rpf` | `levels/gta5/scenario/davis.ymt` | `scenario_ymt` (RSC7) | `overlay` *(local hold)* | `gangs` |

## Current Implementation Summary (`iter-124`, Phase A — Vanilla XML Foundation)

- **`vehiclemodelsets.meta` (vanilla-based):**
  - Expanded vanilla `LOWRIDERS_MODDED_BALLAS` (+`emperor`, `primo`), `LOWRIDERS_MODDED_FAMILY` (`iter-124`: +`emperor`, `voodoo2`; `iter-135`: replaced with clean classic `primo2` + `blade` in the Families green palette, using vanilla Blade accessory preset and Primo Custom exterior mods; `iter-136`/`iter-137`: rebalanced probabilities to `primo2` 1.0, `blade` 1.0, `buccaneer`/`MANANA`/`PEYOTE` 0.6, `TORNADO`/`tornado2` 0.3 each), `LOWRIDERS_MODDED_VAGOS` (+`emperor`, `voodoo2`), and `BIKER_GANG` (+`daemon`, `bagger` alongside `HEXER`).
  - Added distinct faction vehicle sets using base-game verified models: `LOWRIDERS_MODDED_ARMENIAN` (dark Euro sedans/SUVs: `schafter2`, `oracle`, `felon`, `dubsta`, `baller2`), `LOWRIDERS_MODDED_SALVA` (Marabunta street muscle/classics: `sabregt`, `vigero`, `picador`, `phoenix`, `ruiner`, `rebel2`), and `LUCIDV_VEH_KOREAN` (Little Seoul tuners/sedans: `sultan`, `futo`, `penumbra`, `schafter2`, `sentinel2`).
- **`ambientpedmodelsets.meta` (vanilla-based):**
  - Preserves all 18 vanilla gang ped sets and adds `GANG_AZTECA` (`G_M_Y_Azteca_01`), `GANG_FAMILY_MIXED`, `GANG_VAGOS_MIXED`, and `GANG_BIKER_MIXED` for varied street presence.
- **`scenarios.meta` (vanilla-based):**
  - Defines occupied gang vehicle patrol scenarios (`ProbabilityForPassengers=0.65–0.70`, `Min/MaxNumPassengers=1..3`, `SpawnProbability=0.60–0.70`, `MaxNoInRange=2–3`) and parked HQ vehicle scenarios (`ProbabilityForDriver=0.0`, `MaxNoInRange=3–5`) across Ballas, Families, Vagos, Lost MC, Marabunta/Salva, Armenian Mob, and Korean Mob.
  - Defines 7 faction-specific HQ lookout/guard scenarios (`WORLD_HUMAN_GANG_GUARD_*`, cloned from `WORLD_HUMAN_GUARD_STAND`).
  - Tunes vanilla `WORLD_VEHICLE_BIKER` (occasional passenger `0.35`, `MaxNoInRange=4`, `SpawnHistoryRange=100m`) and vanilla `WORLD_VEHICLE_BICYCLE_BMX_BALLAS/FAMILY/VAGOS` (`SpawnHistoryRange=65m`, `MaxNoInRange=3`).

## Engine Boundaries & Phased Roadmap

- **Data-driven limits:** Scenario points spawn vehicles independently; coordinated multi-car leader-follower convoys require runtime scripting (`RESEARCH`) and are intentionally deferred until data-driven zone coverage is verified.
- **Phase B (`iter-125`, `iter-126`, `iter-129`, `iter-130`, `iter-133`):** Pure in-place + single-page RSC7 relocated-block binary patching (`scripts/scenario_ymt.py`, preserving all 5 native `parMeta` enums without `rage resource build`) applied to vanilla `chamberlain_hills.ymt` (15 active parked Families lowriders + 5 converted civilian vehicle park/drive points + BMX + 3-shift adaptive `06:00–14:00` / `13:00–21:00` / `19:00–02:00` `GANG_FAMILY` hangout pacing) and vanilla `strawberry.ymt` (`LOWRIDERS_MODDED_FAMILY` lookup + 22 parked Families lowriders across all 4 Strawberry hubs including the corner-store brick-wall lot + 7 converted civilian turf vehicle park/drive points including `#461/#573` + 44 active `GANG_FAMILY` hangouts: 26 extended + 12 upgraded + 6 appended, all parked lowriders flagged `IgnoreMaxInRange | NoVehicleSpawnMaxDistance | HighPriority`, plus `NoSpawn` on all 4 red-kiosk pillar-clipping vanilla points `#301/#302/#309/#311`).
- **Phase B follow-up (`iter-138`, `iter-139`, `iter-140`, `iter-141`):** Completed the 4-bay backed-in east-facing Families lowrider lineup at the Strawberry brick-wall lot (`iter-138` adds bay 3 in front of the ladder, `iter-139` aligns bays 1, 2, and 4 cleanly off the brick wall), expanded all Strawberry Families parked lowriders (23 bays), drive-ins, and hangouts (44 points) to 24-hour (`00:00–24:00`) schedules (`iter-140`), marked vanilla traffic parking attractors `#461`, `#230`, and `#84` as MP-only (`uAvailableInMpSp=2`) so ambient civilian vehicles never pull nose-in and displace parked Families lowriders in Single Player while preserving `ChainingGraph`, and added `ExtendedRange` (`bit 22`, synced in `AccelGrid`) to the 4 brick-wall bays (`iter-141`) so they claim scenario vehicle pool slots reliably across loops while preserving all 23 Strawberry bays.
- **Phase C (`RESEARCH`):** Expand vanilla-based adaptive gang & city scenario coverage to Davis (migrating off local overlay), Rancho, East Vinewood, Slab City, Little Seoul, La Puerta, El Burro Heights, and light urban spots (Downtown Vinewood, Vespucci Beach South, Del Perro).

## Current Feature Status

- Vanilla-based gang vehicle/ped model sets and scenario catalog (`iter-124`): **`VERIFIED`**
- Chamberlain Hills & Strawberry native Families parked lowriders + turf activity (`iter-125`, `iter-126`, `iter-129`, `iter-130`): **`VERIFIED`** *(in-game verified: Forum Drive HQ & Strawberry corner-store lowriders, hangouts, and clean red-kiosk/alley clearances)*
- Chamberlain Hills 3-shift adaptive `GANG_FAMILY` hangout pacing (`iter-133`): **`VERIFIED`** *(in-game verified by owner 2026-12-28)*
- Families clean classic lowrider roster (`iter-135`, `primo2` + `blade` replacing `EMPEROR` + `VOODOO2`) and probability rebalance (`iter-136`, `iter-137`): **`VERIFIED`** *(in-game verified by owner 2026-12-29)*
- Strawberry brick-wall 4-bay east-facing lineup (`iter-138`, `iter-139`): **`VERIFIED`** *(in-game verified by owner 2026-12-29)*
- Strawberry 24-hour Families schedules, MP-only disable on civilian traffic parking attractors `#461/#230/#84` (`iter-140`), and `ExtendedRange` priority on the 4 brick-wall bays (`iter-141`): **`VERIFIED`** *(in-game verified by owner 2026-12-29: 2–4 Families lowriders persist reliably across loops)*
- Strawberry brick-wall bay 3 `ChainingGraph` re-route (`iter-142`, nodes `156..161` moved across the street to `(7.53, -1416.03)` while keeping root `#573` intact): **`VERIFIED`** *(in-game verified by owner 2026-12-30: zero crash, bay 3 permanently clear of nose-in civilian traffic)*
- Strawberry `popcycle.dat` `#Cars` pool headroom tuning (`iter-143`, `80–100 → 75`) reverted and `WORLD_VEHICLE_EMPTY` `SpawnHistoryRange` restored to vanilla `150.0` (`iter-144`, all 23 Strawberry bays preserved untouched): **`VERIFIED`** *(in-game verified by owner 2026-12-30)*
- `davis.ymt` 24-hour Ballas points (`iter-040`): **`IMPLEMENTATION`** *(local overlay hold until Phase C)*
- Coordinated multi-vehicle convoys: **`RESEARCH`** *(requires runtime script evaluation)*
