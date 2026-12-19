# LucidV

LucidV is a lightweight visual mod for GTA V Legacy (build `1.0.3788.0`) focused
on a clean, clear, natural, and punchy look without overloading integrated GPUs.

The active state is defined by the patch series in `scripts/patches/` (currently
through `iter-044`). Changes are limited to existing game parameters in
timecycle weather files (`w_*.xml`), timecycle modifiers
(`timecycle_mods_*.xml`), `visualsettings.dat`, first-person vehicle camera
metadata (`cameras.ymt`), civilian/gang bravery behavior in
`pedpersonality.ymt` (`iter-037`, `iter-044`), citizen combat behaviour in
`combatbehaviour.meta` (`iter-038`, `iter-041`–`iter-043`), gang/civilian
weapon loadouts in `loadouts.meta` with civilian loadout assignment in
`pedpersonality.ymt` (`iter-039`), and 24-hour Davis Ballas scenario points in
`davis.ymt` (`iter-040`).

## Repository layout

- `vanilla/` — read-only extraction of original files from the game's root
  archives (ignored by Git).
- `baseline/` — snapshots of pre-existing overlay files for targets that must
  build on top of other mods (ignored by Git). Created automatically by
  `scripts/extract_vanilla.py` when missing.
- `src/` — generated files with the same folder structure as inside the RPF
  archives. Rebuilt deterministically from `vanilla/` (or the target's base
  snapshot) plus active patches.
- `scripts/` — Python utilities for extraction, patching, building,
  installation, verification, rollback, and screenshot analysis.
- `scripts/patches/` — one JSON patch file per iteration. The format is
  documented in `scripts/patches/README.md`. Superseded patches are kept under
  `scripts/patches/superseded/`.

## Requirements

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage` and `openrage-cli` available on `PATH`.
- `python3`.
- `numpy` and `Pillow` for `scripts/analyze_screenshots.py`.
- `GTAV_PATH` environment variable (optional; defaults to the standard Steam
  library path). In fish:

  ```fish
  set -gx GTAV_PATH /path/to/Grand Theft Auto V
  ```

## Extract vanilla files

```fish
python3 scripts/extract_vanilla.py
```

The script reads `$GTAV_PATH/update/update.rpf` and `$GTAV_PATH/common.rpf`, not
archives under `mods/`. It is idempotent: running it again refreshes `vanilla/`
from the game's root archives.

## Patch workflow

All value changes are stored as JSON patches in `scripts/patches/`. `src/` is
always rebuilt from `vanilla/` plus active patches, so the build is
deterministic and idempotent.

```fish
python3 scripts/build_src.py                      # vanilla + patches -> src/
python3 scripts/install.py                        # checkpoint + put into mods + verify
python3 scripts/install.py --only common/data/timecycle/w_clear.xml
python3 scripts/verify.py                         # check effective hashes + archive integrity
python3 scripts/rollback.py                       # restore all targets to vanilla
python3 scripts/install.py --through iter-024     # test an earlier iteration state
python3 scripts/install.py                        # return to the latest state
```

`install.py` and `rollback.py` automatically create a checkpoint under
`~/gtav-checkpoints/` before writing. Only targets listed in
`scripts/targets.json` are modified. The existing overlay archive
`mods/update/update.rpf` is updated in place through `openrage-cli put` and is
never replaced wholesale.

## Screenshot analysis

`scripts/analyze_screenshots.py` reports objective luminance, clipping,
saturation, and warm/cool balance metrics for screenshots (defaults to all PNG
files under `screenshots/`):

```fish
python3 scripts/analyze_screenshots.py
python3 scripts/analyze_screenshots.py screenshots/lucidv/lucidv_12.00after.png
```

## Safety and scope

- Changes are delivered as an overlay under `mods/`; unrelated gameplay meta
  files and unrelated archives are left untouched. The gameplay files in the
  pipeline are `pedpersonality.ymt` (`iter-037` and `iter-044` bravery and
  `iter-039` civilian loadout assignment), `combatbehaviour.meta` (`iter-038`,
  `iter-041`–`iter-043`),
  `loadouts.meta` (`iter-039`) and `davis.ymt` (`iter-040`).
  `pedpersonality.ymt`, `combatbehaviour.meta` and both `davis.ymt` targets
  build on snapshots of the pre-existing overlay files so other gameplay mods
  are preserved; `loadouts.meta` builds from the vanilla root update file after
  removing the previous third-party loadout overlay.
- The tooling works from existing XML/DAT parameters and does not introduce
  shader injectors, ReShade, ENB, RTGI, replacement textures, or extra render
  passes.
- Local working notes, screenshots, extraction data, and build output are
  ignored by Git.

## License

LucidV's original source code, documentation, and patch definitions are
licensed under the [MIT License](LICENSE).

This license does not cover GTA V game files, modified game data, or related
assets, which remain the property of Rockstar Games and Take-Two Interactive.
LucidV is not affiliated with or endorsed by them.
