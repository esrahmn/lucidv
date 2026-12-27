# Domain: NPC (Civilians & General Ped Behavior)

## Scope

Balances ordinary civilian threat responses, defensive self-protection loadouts, and combat boundaries so Los Santos civilians feel reactive and grounded without jumping into every nearby gang shootout.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `x64/data/metadata/pedpersonality.ymt` | `pedpersonality_meta` (PSO) | `vanilla` | `gangs` |
| `update/update.rpf` | `common/data/ai/combatbehaviour.meta` | `combatbehaviour_meta` | `vanilla` | `gangs` |
| `update/update.rpf` | `common/data/ai/loadouts.meta` | `loadouts_meta` | `vanilla` | `gangs` |
| `update/update.rpf` | `common/data/ai/weapons.meta` | `weapons_meta` | `vanilla` | `gangs`, `police` |
| `update/update.rpf` | `common/data/pedperception.meta` | `pedperception_meta` | `vanilla` (`common.rpf`) | `gangs`, `police` |
| `common.rpf` | `data/ai/agitatedresponses.meta` | `agitated_responses` | `vanilla` | `gangs` |
| `update/update.rpf` | `common/data/ai/agitatedtriggers.meta` | `agitated_triggers` | `vanilla` (`common.rpf`) | `gangs`, `police` |
| `update/update.rpf` | `common/data/events.meta` | `events_meta` | `vanilla` | `gangs`, `traffic` |

## Current Implementation Summary

- **7 civilian bravery types (`iter-037`, `044`, `105`):** `Fight=0.8 / Flee=0.2` across unarmed, melee, and armed threats; `BF_REACT_ON_COMBAT`, `BF_BOOST_BRAVERY_IN_GROUP`, and `BF_ALLOW_CONFRONT_FOR_TERRITORY_REACTIONS` cleared so civilians do not pile into unrelated gang fights.
- **`DEFAULT` combat behaviour (`iter-038`, `041`, `042`, `109`):** Restored back to vanilla flags (`BF_AlwaysFight`, `BF_Aggressive`, and `BF_CanFightArmedPedsWhenNotArmed` removed).
- **`LOADOUT_CIVILIAN` (`iter-039`, `098`):** Assigned to 44 ordinary civilian personalities; capped at `WEAPON_BAT` + `WEAPON_PISTOL` (`InfiniteAmmo`) so street disputes stay proportional.
- **`agitatedtriggers.meta` & `agitatedresponses.meta` (`iter-118`, `iter-120`):** Built cleanly from vanilla `common.rpf` with natural-realistic trigger timers, territorial distances, 3.5s/3.0s `Confront` escalation pauses, 35% civilian `ThreatenToCallPolice` chance, and 5.0s territorial pursuit persistence.
- **`weapons.meta` (`iter-119`):** Built cleanly from vanilla `update/update.rpf` with balanced Cinematic Realism spread, recoil, effective range, and limb modifiers across 13 core firearms without inflating base damage.
- **`events.meta` (`iter-128`):** Built cleanly from vanilla `update/update.rpf` — limits `ValidInCar` driver panic radius on `SHOT_FIRED` (`<=40m`) and `BULLET_IMPACT` (`<=30m`), removes driver mid-road `STOP_AND_STARE` on `SEEN_WEAPON_THREAT` and trims `AGGRESSIVE_RUBBERNECK` (`100% -> 20%`) on `INJURED_PED`, adds safe-distance onlooker variety (`WATCH`/`BACK_AWAY`) for gang fights/confrontations/melee/crashes, enables civilian close-range `VISIBLE_WEAPON` caution (`BACK_AWAY`/`HURRY_AWAY`) and `GUN_AIMED_AT` `HANDS_UP` surrender variety (`35%`), keeps gang members composed on `VISIBLE_WEAPON` (`TURN_TO_FACE`), and focuses `SEEN_NICE_CAR` admiration on player vehicles (`60%` vs `10%` NPC traffic).

## Known Boundaries & Separate Work

- **Ambient dead-body reaction:** Data-driven flags (`BF_WillScanForDeadPeds`, wider perception) did not make idle peds react to corpses without a combat trigger (`RESEARCH`).
- **Euphoria / Ragdoll (`iter-079..094`):** Reverted from `main` and archived on branch `ragdoll-wip` (`RESEARCH`).

## Current Feature Status

- Natural-realistic agitation triggers & social escalation (`iter-118`, `iter-120`): **`VERIFIED`** *(confirmed in-game 2026-12-27)*
- Balanced Cinematic Realism firearm feel (`iter-119`): **`VERIFIED`** *(confirmed in-game 2026-12-27)*
- World-incident NPC & driver reactions (`events.meta`, `iter-128`): **`VERIFIED`** *(in-game verified by owner: calmer driver reactions and no mid-road freezing during gang fights; `HANDS_UP` rarely observed due to `SEEN_WEAPON_THREAT` / civilian bravery precedence)*
- Civilian bravery `0.8/0.2` & `LOADOUT_CIVILIAN` bat+pistol (`iter-098`, `105`, `109`): **`IMPLEMENTATION`** *(installed; awaiting final in-game confirmation)*
