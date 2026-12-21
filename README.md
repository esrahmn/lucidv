# LucidV

LucidV is a lightweight visual, AI, camera, and world overhaul mod for **GTA V Legacy** (build `1.0.3788.0`). All changes are built deterministically from pure game data patches (`timecycle`, `visualsettings.dat`, metadata, and population files) with no ReShade, ENB, custom shaders, or extra GPU overhead.

## What's included

- **24-hour lighting & weather overhaul:** unified color, sky, and exposure balance across all 10 daily weathers (`w_*.xml`, `timecycle_mods_*.xml`, `visualsettings.dat`) — crisp cool-neutral mornings, clean cool-white midday with controlled bloom bleed, pink golden hour with glossy vehicle reflections and smooth sun aura, and deep navy-blue nights with brighter street and vehicle lamp coronas.
- **AI & NPC behavior:** rebalanced civilian and gang bravery (`pedpersonality.ymt`), combat behavior (`combatbehaviour.meta`), weapon loadouts (`loadouts.meta`), and widened human perception ranges (`pedperception.meta`).
- **World activity & population:** 24-hour Davis Ballas scenario points (`davis.ymt`) and balanced gang-zone population caps (`popcycle.dat`) to reduce on-screen ped/vehicle despawning.
- **First-person vehicle camera:** raised eye height (`+0.03 m`) and `-3°` pitch across 125 standard vehicles (`cameras.ymt`) for cleaner road visibility.

Current patch level: **`iter-078`** (per-iteration patch definitions live in `scripts/patches/`).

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
