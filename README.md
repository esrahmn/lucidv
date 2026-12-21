# LucidV

LucidV is a GTA V Legacy overhaul mod for build `1.0.3788.0`, focused on visual changes, AI behavior, and world immersion.

The visual direction balances natural-looking visuals with cinematic elements. Current work also includes changes to civilian and gang behavior. Broader gameplay changes are planned, but are not part of the current implementation.

## Current work

- **Visuals:** timecycle weather files (`w_*.xml`), timecycle modifiers (`timecycle_mods_*.xml`), `visualsettings.dat`, a trimmed EXTRASUNNY midday bloom in `w_extrasunny.xml` (`iter-045`), a full NEUTRAL 24-hour color/lighting rebuild in `w_neutral.xml` (`iter-047`–`iter-060`), proportional cloud reduction across daily weathers plus a crisp cool-neutral 07:00 morning standard and smoothed 06:00 dawn transitions (`iter-061`–`iter-065`), deep navy-blue night skies with balanced ambient fill and brighter city/vehicle lamp coronas (`iter-066`), a selective-bloom cool-white daytime standard across all 10 daily weathers (`iter-067`–`iter-070`), reduced wide-radius daytime bloom bleed over dark interiors via `visualsettings.dat` and 07:00–18:00 timecycle tuning (`iter-073`–`iter-074`), and a unified pink golden-hour standard (17:00–20:00) with glossy vehicle reflections, a 3-tier 17:00 sky gradient, storm whiteout fixes, and smooth atmospheric sun aura across all 10 daily weathers (`iter-075`–`iter-078`).
- **AI and NPC behavior:** civilian and gang bravery in `pedpersonality.ymt` (`iter-037`, `iter-044`), combat behavior in `combatbehaviour.meta` (`iter-038`, `iter-041`–`iter-043`), weapon loadouts in `loadouts.meta` (`iter-039`), and human perception ranges in `pedperception.meta` (`iter-046`). `iter-043` makes gangs scan for and react to dead peds; `iter-046` widens the default human vision arc and ranges.
- **World activity:** 24-hour Davis Ballas scenario points in `davis.ymt` (`iter-040`) and clamped overloaded gang-zone population ceilings in `popcycle.dat` to prevent on-screen corpse/vehicle despawning (`iter-071`).
- **Camera:** raised and pitched first-person vehicle camera metadata in `cameras.ymt` (`+0.03 m` Z, `-3°` pitch from vanilla across 125 standard vehicles; `iter-071`–`iter-072`).

The active patch series is currently through `iter-078`. This describes the changes present in the repository; it does not imply that every planned overhaul feature is implemented.

## Planned direction

Future work may cover broader gameplay changes and more varied world and NPC behavior. These are plans, not implemented features.

## Repository layout

- `vanilla/` — read-only extraction of original files from the game's root archives (ignored by Git).
- `baseline/` — snapshots of pre-existing overlay files for targets that must build on top of other mods (ignored by Git). Created automatically by `scripts/extract_vanilla.py` when missing.
- `src/` — generated files with the same folder structure as inside the RPF archives. Rebuilt deterministically from `vanilla/` (or the target's base snapshot) plus active patches.
- `scripts/` — Python utilities for extraction, patching, building, installation, verification, rollback, and screenshot analysis.
- `scripts/patches/` — one JSON patch file per iteration. The format is documented in `scripts/patches/README.md`. Superseded patches are kept under `scripts/patches/superseded/`.

## Requirements

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage` and `openrage-cli` available on `PATH`.
- `python3`.
- `numpy` and `Pillow` for `scripts/analyze_screenshots.py`.
- `GTAV_PATH` environment variable (optional; defaults to the standard Steam library path). In fish:

  ```fish
  set -gx GTAV_PATH /path/to/Grand Theft Auto V
  ```

## Extract vanilla files

```fish
python3 scripts/extract_vanilla.py
```

The script reads `$GTAV_PATH/update/update.rpf` and `$GTAV_PATH/common.rpf`, not archives under `mods/`. It is idempotent: running it again refreshes `vanilla/` from the game's root archives.

## Patch workflow

All value changes are stored as JSON patches in `scripts/patches/`. `src/` is always rebuilt from `vanilla/` plus active patches, so the build is deterministic and idempotent.

```fish
python3 scripts/build_src.py                      # vanilla + patches -> src/
python3 scripts/install.py                        # checkpoint + put into mods + verify
python3 scripts/install.py --only common/data/timecycle/w_clear.xml
python3 scripts/verify.py                         # check effective hashes + archive integrity
python3 scripts/rollback.py                       # restore all targets to vanilla
python3 scripts/install.py --through iter-024     # test an earlier iteration state
python3 scripts/install.py                        # return to the latest state
```

`install.py` and `rollback.py` automatically create a checkpoint under `~/gtav-checkpoints/` before writing. Only targets listed in `scripts/targets.json` are modified. The existing overlay archive `mods/update/update.rpf` is updated in place through `openrage-cli put` and is never replaced wholesale.

## Screenshot analysis

`scripts/analyze_screenshots.py` reports objective luminance, clipping, saturation, and warm/cool balance metrics for screenshots (defaults to all PNG files under `screenshots/`):

```fish
python3 scripts/analyze_screenshots.py
python3 scripts/analyze_screenshots.py screenshots/lucidv/lucidv_12.00after.png
```

## Compatibility and limitations

- LucidV targets GTA V Legacy build `1.0.3788.0`. Other game builds are not confirmed.
- Changes are delivered as an overlay under `mods/`. Only targets listed in `scripts/targets.json` are modified.
- Existing overlay files are used as the base for selected gameplay targets so compatible pre-existing changes can be preserved. The `loadouts.meta` patch is built from the vanilla root update file; conflicting third-party loadout edits may need to be removed or reapplied.
- The current tooling edits existing game data. It does not add shader injectors, ReShade, ENB, RTGI, replacement textures, or extra render passes.
- Ambient gang reaction to dead peds is bounded by the game's AI trigger behavior. `BF_WillScanForDeadPeds` (`iter-043`) and wider human perception (`iter-046`) make gang peds scan and notice dead peds more readily, but in testing they still require a trigger (such as being shot at or drawn into combat) before reacting to nearby bodies; this was not solved with metadata alone. `iter-046` remains installed.
- Results and compatibility can vary. The project is a work in progress, and changes may have bugs or unintended effects. Back up the game files and review the patch notes before installing.

## License

LucidV's original source code, documentation, and patch definitions are licensed under the [MIT License](LICENSE).

This license does not cover GTA V game files, modified game data, or related assets, which remain the property of Rockstar Games and Take-Two Interactive. LucidV is not affiliated with or endorsed by them.
