# Domain: Traffic (AI Driving Behavior & Urban Traffic Flow)

## Scope

Shapes ambient traffic flow, vehicle class distribution, and AI driving smoothness across Los Santos under **Cinematic Realism + Adaptive** pacing — reducing abrupt AI braking on gentle curves and tailoring vehicle mix and density by district and time of day without inflating iGPU vehicle budgets.

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `common.rpf` | `data/ai/vehicleaihandlinginfo.meta` | `vehicle_ai_handling` | `vanilla` | — |
| `update/update.rpf` | `common/data/levels/gta5/popcycle.dat` | `popcycle` | `vanilla` | `population`, `gangs`, `activities` |
| `update/update.rpf` | `common/data/ai/vehiclemodelsets.meta` | `modelsets_meta` | `vanilla` | `activities`, `gangs` |

## Current Implementation Summary (`iter-127`)

- **`vehicleaihandlinginfo.meta` (vanilla-based):**
  - Slightly extended `MinBrakeDistance` (`10 m -> 12–14 m`) and `MaxBrakeDistance` (`80–100 m -> 90–110 m`) across `SPORTS_CAR`, `AVERAGE`, `CRAP`, and `TRUCK` for earlier, smoother deceleration.
  - Smoothed `AICurvePoints` speed falloff on shallow curves — most notably fixing vanilla `CRAP` and `TRUCK` dropping from `45 m/s -> 20 m/s` at a `3°` bend, and raising `AbsoluteMinSpeed` (`1.0 -> 1.8–2.5 m/s`) so AI traffic keeps flowing through corners instead of stalling.
- **`popcycle.dat` (32 Los Santos urban, nightlife, upscale, coastal, airport, freeway, and gang districts):**
  - Established adaptive 24-hour `#Cars` rhythm: quiet late-night/pre-dawn (`00:00–06:00`), busy commute peaks (`06:00–10:00`, `16:00–20:00`), active nightlife corridors (`20:00–24:00` in Vinewood/West Vinewood/Eclipse/Del Perro), and quieter overnight business/residential streets.
  - Eliminated `VEH_POOR` across all 32 tuned Los Santos districts (including the 10 urban gang districts while keeping `iter-122`/`iter-126` gang ped schedules and `SLAB` `VEH_LOST 100` intact), cut box trucks (`VEH_LARGE_CITY`) to `0%` during daytime/evening (restricted to a `5%` pre-dawn `04:00–06:00` delivery window in commercial cores), and lowered daytime freeway haulage (`VEH_HAULAGE: 10% -> 5%`, `10%` overnight).
  - Promoted sports/supercars (`VEH_RICH: 40–80%`) as the primary Los Santos street mix alongside modern SUVs/sedans (`VEH_MID: 15–40%`) and bikes (`VEH_BIKES: 5–10%`).

## Known Engine Boundaries

- Hardcoded C++ traffic lane-switching and intersection bias (`GTA5.exe`) cannot be eliminated purely via XML/text metadata; data-driven tuning focuses on smoother cornering/braking curves, realistic time-of-day density, and vehicle composition.

## Current Feature Status

- Smooth AI braking/cornering (`vehicleaihandlinginfo.meta`, `iter-127`): **`VERIFIED`** *(in-game verified by owner)*
- Adaptive 24-hour Los Santos traffic & sports/supercar-forward vehicle mix (`popcycle.dat`, `iter-127`): **`VERIFIED`** *(in-game verified by owner)*
