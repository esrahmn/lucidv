# Domain: Gangs

## Scope

Shapes gang firearm discipline, tactical combat pacing, faction hostility boundaries, and ambient gang presence under the **Cinematic Realism** philosophy: believable gunfights without melee-charge brawling or arcade police/firefighter chaos.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `x64/data/metadata/pedpersonality.ymt` | `pedpersonality_meta` (PSO) | `vanilla` | `npc` |
| `update/update.rpf` | `common/data/ai/combatbehaviour.meta` | `combatbehaviour_meta` | `vanilla` | `npc` |
| `update/update.rpf` | `common/data/ai/loadouts.meta` | `loadouts_meta` | `vanilla` | `npc` |
| `update/update.rpf` | `common/data/ai/weapons.meta` | `weapons_meta` | `vanilla` | `npc`, `police` |
| `update/update.rpf` | `common/data/pedperception.meta` | `pedperception_meta` | `vanilla` (`common.rpf`) | `npc`, `police` |
| `common.rpf` | `data/ai/agitatedresponses.meta` | `agitated_responses` | `vanilla` | `npc` |
| `update/update.rpf` | `common/data/ai/agitatedtriggers.meta` | `agitated_triggers` | `vanilla` (`common.rpf`) | `npc`, `police` |
| `update/update.rpf` | `common/data/relationships.dat` | `relationships` | `vanilla` (`common.rpf`) | `police`, `npc` |
| `update/update.rpf` | `common/data/ai/vehiclemodelsets.meta` | `modelsets_meta` | `vanilla` | `activities`, `traffic` |
| `update/update.rpf` | `common/data/ai/ambientpedmodelsets.meta` | `modelsets_meta` | `vanilla` | `activities`, `npc` |
| `update/update.rpf` | `common/data/ai/scenarios.meta` | `scenarios_meta` | `vanilla` | `activities`, `npc` |
| `update/update.rpf` | `x64/levels/gta5/scenario/chamberlain_hills.ymt` | `scenario_ymt` (RSC7/parMeta) | `vanilla` (`x64a.rpf`) | `activities` |
| `update/update.rpf` | `x64/levels/gta5/scenario/strawberry.ymt` | `scenario_ymt` (RSC7/parMeta) | `vanilla` | `activities` |
| `update/update.rpf` | `x64/levels/gta5/scenario/davis.ymt` | `scenario_ymt` (RSC7) | `overlay` | `activities` |
| `x64a.rpf` | `levels/gta5/scenario/davis.ymt` | `scenario_ymt` (RSC7) | `overlay` | `activities` |

## Cross-Domain Gotchas (Verified on Build `1.0.3788.0`)

1. **`Streamed_Male_Gang` shares civilian bravery:** `Streamed_Male_Gang` has `IsGang=true` and now uses `LOADOUT_FAMILY` (`iter-109`), but still references `Bravery=AVERAGE`. Edits to civilian `AVERAGE` bravery affect streamed gang peds.
2. **Sub-gangs using `CombatInfo=default`:** Because `peds.ymt` is untouched vanilla, 5 `CULT` models, 3 `Marabunte` models (`G_M_M_Arm*`), and 1 `Family` model (`G_M_Y_StrPunk_01`) use `CombatInfo=default` rather than `GANG`. Edits to `DEFAULT` in `combatbehaviour.meta` affect them.
3. **Global perception table:** `DEFAULT_PERCEPTION` in `pedperception.meta` applies to gangs, civilians, and law enforcement alike (`SeeingRange=95.0f` as of `iter-110`).
4. **Anti-brawl invariants (`iter-109`):** Preserve `TakedownProbability=0.0`, no `BF_INTERVENE_ON_MELEE_ACTION`, `Keep=0/MatchTarget=0/EquipBest=1/DrawWhenLosing=1.0`, direct `WEAPON_MICROSMG` with `EquipThisWeapon InfiniteAmmo`, no `BF_CanCharge`/`BF_Aggressive`/`BF_CanFightArmedPedsWhenNotArmed` on `GANG`, and charge timers `10.0/20.0`.
5. **Pre-existing overlay files not managed here:** `weaponanimations.meta`, `pedaccuracy.meta`, `crimeinformation.meta`.

## Current Feature Status

- Anti-brawl firearm loadouts & wiring (`iter-099..109`): **`VERIFIED`** *(confirmed in-game 2026-12-23)*
- Natural-realistic agitation triggers & social escalation pacing (`iter-118`, `iter-120`): **`VERIFIED`** *(confirmed in-game 2026-12-27; built from vanilla)*
- Balanced Cinematic Realism firearm feel across 13 core weapons (`iter-119`): **`VERIFIED`** *(confirmed in-game 2026-12-27; built from vanilla)*
- Tactical advance, peek tempo, accuracy `0.50`, `SeeingRange=95m`, restored `CAgitatedActionFight` (`iter-110`): **`IMPLEMENTATION`** *(installed; awaiting in-game check)*
- Law/emergency neutrality toward gangs (`iter-096..097`, `iter-121`): **`IMPLEMENTATION`** *(installed; awaiting in-game check)*
- Vanilla inter-gang neutrality + mutual civilian & faction `PLAYER` respect (`iter-131`): **`VERIFIED`** *(in-game verified by owner 2026-12-28)*
- 24-hour Davis Ballas scenario points (`iter-040`): **`IMPLEMENTATION`** *(installed; awaiting in-game check)*
- Ambient gang reaction to dead bodies without active combat trigger (`iter-043`, `046`): **`RESEARCH`** *(confirmed not solvable with `BF_WillScanForDeadPeds` + perception metadata alone)*
