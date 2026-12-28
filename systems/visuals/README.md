# Domain: Visuals (and Environment Overlap)

## Scope

Controls 24-hour lighting, color grading, tonemapping, atmospheric fog/haze, night lighting, interior/situational modifiers, and first-person vehicle camera framing using pure game data (`~0%` extra GPU pass overhead; no ReShade, ENB, RTGI, or replacement textures).

## Managed Targets

| Archive | Internal Path | Kind | Base | Shared With |
|---|---|---|---|---|
| `update/update.rpf` | `common/data/visualsettings.dat` | `visualsettings` | `vanilla` | `environment` |
| `update/update.rpf` | `common/data/timecycle/w_*.xml` (14 files) | `timecycle` | `vanilla` | `environment` |
| `update/update.rpf` | `common/data/timecycle/timecycle_mods_1..4.xml` | `timecycle_mods` | `vanilla` | `environment` |
| `update/update.rpf` | `common/data/levels/gta5/weather.xml` | `weather_xml` | `vanilla` | `environment` |
| `update/update.rpf` | `x64/data/metadata/cameras.ymt` | `cameras_meta` (PSO) | `vanilla` | — |

## Unmanaged Neighbor Files (Do Not Touch Without Approval)

- `update/update.rpf/common/data/clouds.xml` (pre-existing overlay)
- `update/update.rpf/common/data/levels/gta5/weather/*.xml` (pre-existing overlay particles)
- `cloudkeyframes.xml`, `settings.xml`

## Key Technical Invariants

1. **13 time samples per region (`GLOBAL` & `URBAN`):** Verified in-game on build `1.0.3788.0` via `time.xml` + RGB index test (`0=00:00`, `1=05:00`, `2=06:00`, `3=07:00`, `4=10:00`, `5=12:00`, `6=16:00`, `7=17:00`, `8=18:00`, `9=19:00`, `10=20:00`, `11=21:00`, `12=22:00`). Never assume 24 hourly slots or VisualV's old index table.
2. **Keep `GLOBAL` and `URBAN` aligned** across transitions so leaving/entering Los Santos does not visually snap.
3. **Safehouse/home `postfx_*` rule (`iter-116`):** Do not edit `postfx_*` tags on safehouses/apartments/houses so daytime window sunlight glare stays intact.
4. **Binary PSO rule (`cameras.ymt`):** Always patch in place via `scripts/cameras_pso.py` and recompute `CHKS`. Never use XML roundtrip rebuild (`rage resource build`).

## Current Feature Status

- Timecycle 13-sample index mapping: **`VERIFIED`**
- Night & rainy-night road illumination (`iter-117`: headlight projection, distant city lights, night `light_falloff_mult`, `reflection_tweak_emissive`, rain/thunder night exposure): **`VERIFIED`** *(confirmed in-game 2026-12-26)*
- Dynamic `WeatherCycles` rebalance (`iter-134`: `EXTRASUNNY 33.3%`, `CLEAR 33.6%`, `CLOUDS 15.9%`, `RAIN 3.9%`, `CLEARING 3.1%`, slashing hazy `SMOG 26.8% -> 1.8%` and `FOGGY 2.1% -> 0.8%`): **`VERIFIED`** *(in-game verified by owner 2026-12-29)*
- 24h lighting & weather (`iter-003..078`, `111..112`): **`IMPLEMENTATION`** *(early cycles through `iter-074` visually reviewed; final `iter-078`/`112` rollout and MangoHud FPS benchmarks still pending)*
- `timecycle_mods_1..4.xml` overhaul (`iter-113..116`): **`IMPLEMENTATION`** *(installed; awaiting in-game check)*
- First-person vehicle camera (`iter-030..036`, `071..072`): **`IMPLEMENTATION`** *(`iter-036` accepted in-game; `iter-071..072` `+0.03 m / -3°` awaiting confirmation)*
