# Domain: NPC (Civilians & General Ped Behavior)

## Scope

Balances ordinary civilian threat responses, defensive self-protection loadouts, and combat boundaries so Los Santos civilians feel reactive and grounded without jumping into every nearby gang shootout.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `x64/data/metadata/pedpersonality.ymt` | `pedpersonality_meta` (PSO) | `overlay` | `gangs` |
| `update/update.rpf` | `common/data/ai/combatbehaviour.meta` | `combatbehaviour_meta` | `overlay` | `gangs` |
| `update/update.rpf` | `common/data/ai/loadouts.meta` | `loadouts_meta` | `vanilla` | `gangs` |
| `update/update.rpf` | `common/data/pedperception.meta` | `pedperception_meta` | `overlay` | `gangs`, `police` |
| `common.rpf` | `data/ai/agitatedresponses.meta` | `agitated_responses` | `vanilla` | `gangs` |

## Current Implementation Summary

- **7 civilian bravery types (`iter-037`, `044`, `105`):** `Fight=0.8 / Flee=0.2` across unarmed, melee, and armed threats; `BF_REACT_ON_COMBAT`, `BF_BOOST_BRAVERY_IN_GROUP`, and `BF_ALLOW_CONFRONT_FOR_TERRITORY_REACTIONS` cleared so civilians do not pile into unrelated gang fights.
- **`DEFAULT` combat behaviour (`iter-038`, `041`, `042`, `109`):** Restored back to vanilla flags (`BF_AlwaysFight`, `BF_Aggressive`, and `BF_CanFightArmedPedsWhenNotArmed` removed).
- **`LOADOUT_CIVILIAN` (`iter-039`, `098`):** Assigned to 44 ordinary civilian personalities; capped at `WEAPON_BAT` + `WEAPON_PISTOL` (`InfiniteAmmo`) so street disputes stay proportional.
- **`agitatedresponses.meta` (`iter-106`, `110`):** Restored to vanilla `CAgitatedActionFight` once `iter-109` resolved gang brawling.

## Known Boundaries & Separate Work

- **Ambient dead-body reaction:** Data-driven flags (`BF_WillScanForDeadPeds`, wider perception) did not make idle peds react to corpses without a combat trigger (`RESEARCH`).
- **Euphoria / Ragdoll (`iter-079..094`):** Reverted from `main` and archived on branch `ragdoll-wip` (`RESEARCH`).

## Current Feature Status

- Civilian bravery `0.8/0.2` & `LOADOUT_CIVILIAN` bat+pistol (`iter-098`, `105`, `109`): **`IMPLEMENTATION`** *(installed; awaiting final in-game confirmation)*
