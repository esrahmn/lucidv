# Domain: Population (and World Density Overlap)

## Scope

Manages zone/time pedestrian, scenario, and vehicle density budgets while staying within GTA V Legacy's *Population Manager* stability limits and shared-RAM iGPU performance constraints.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `common/data/levels/gta5/popcycle.dat` | `popcycle` | `overlay` | `gangs`, `traffic`, `activities` |

## Cross-Domain Coupling

Every schedule row in `popcycle.dat` simultaneously controls:
- Pedestrian counts (`peds`, `scenario`, `max_scen_peds`)
- Vehicle counts (`cars`, `parked`, `low_parked`, `max_scen_vehs`)
- Faction/ped-group mix shares across 11 modified gang zones (from pre-existing overlay baseline)

Changes to `popcycle.dat` therefore affect **Population**, **Gangs**, **Traffic**, and **Activities** together.

## Lessons Learned & Current State

- `iter-071` clamped overloaded ceilings (`peds<=26`, `scenario<=62`, `max_scen_peds<=10`) to reduce on-screen corpse/vehicle despawning in dense gang zones.
- `iter-095` executed `op: restore` after streets felt too empty, returning `popcycle.dat` to the unmodified overlay baseline (`src=baseline`).
- **Open research:** Finding a middle ground between dense streets and *Population Manager* despawn pressure (and measuring 1% low FPS impact on iGPU via MangoHud) remains in **`RESEARCH`**.

## Current Feature Status

- `popcycle.dat` pipeline management (`iter-071` → `095` restored): **`IMPLEMENTATION`** *(net-neutral vs overlay baseline; future density tuning requires MangoHud + despawn testing)*
