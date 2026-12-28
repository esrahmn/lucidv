# Domain: Population (and World Density Overlap)

## Scope

Manages zone/time pedestrian, scenario, and vehicle density budgets while staying within GTA V Legacy's *Population Manager* stability limits and shared-RAM iGPU performance constraints.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `common/data/levels/gta5/popcycle.dat` | `popcycle` | `vanilla` | `gangs`, `traffic`, `activities` |

## Cross-Domain Coupling

Every schedule row in `popcycle.dat` simultaneously controls:
- Pedestrian counts (`peds`, `scenario`, `max_scen_peds`)
- Vehicle counts (`cars`, `parked`, `low_parked`, `max_scen_vehs`)
- Faction/ped-group mix shares across 11 gang zones (`iter-122`, built cleanly from vanilla)

Changes to `popcycle.dat` therefore affect **Population**, **Gangs**, **Traffic**, and **Activities** together.

## Lessons Learned & Current State

- `iter-071` clamped overloaded ceilings (`peds<=26`, `scenario<=62`, `max_scen_peds<=10`) to reduce on-screen corpse/vehicle despawning in dense gang zones.
- `iter-095` executed `op: restore` after streets felt too empty.
- `iter-122` migrated `popcycle.dat` onto clean vanilla `update/update.rpf` with declarative `set_zone_schedule` rules across all 11 gang districts (Chamberlain, Davis, El Burro, East Vinewood, Little Seoul, Los Puerta, Murrieta Heights, Rancho, Slab, South Los Santos, Strawberry).
- `iter-127` expanded adaptive 24-hour density and sports/supercar-forward vehicle-mix pacing across 32 Los Santos urban, nightlife, upscale, coastal, airport, freeway, and gang zones (eliminating `VEH_POOR` while keeping `iter-122`/`iter-126` gang ped schedules and `SLAB` untouched).
- **Open research:** Finding a middle ground between dense streets and *Population Manager* despawn pressure (and measuring 1% low FPS impact on iGPU via MangoHud) remains in **`RESEARCH`**.

## Current Feature Status

- `popcycle.dat` vanilla-based 11-zone gang schedules (`iter-122`): **`VERIFIED`** *(in-game verified with zero semantic drift)*
- `popcycle.dat` 24-hour Los Santos urban/freeway/gang vehicle mix & rhythm (`iter-127`): **`VERIFIED`** *(in-game verified by owner)*
- Chamberlain Hills & Strawberry parked-car budget override (`parked=0`, `low_parked=0`, `max_pre_assigned_parked=0`, `max_scen_vehs=16`) (`iter-132`): **`VERIFIED`** *(in-game verified by owner 2026-12-28)*
