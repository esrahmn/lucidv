# LucidV

LucidV is my overhaul for GTA V Legacy (build `1.0.3788.0`). I started it as a graphics mod, then expanded it into a broader overhaul of visuals, comfort, and gameplay feel. I want Los Santos to feel more grounded, immersive, lively, and less repetitive than vanilla GTA V, while keeping the look clean, clear, natural, and punchy.

## What LucidV changes

The active patch series currently runs through `iter-044`. So far, I have worked on:

- **Visuals:** weather timecycles, lighting, color, fog, clouds, bloom, rain, and night presentation.
- **Camera and comfort:** first-person vehicle camera framing and related presentation changes.
- **Gameplay and world feel:** civilian and gang behavior, combat behavior, loadouts, and Davis scenario activity.

I began with graphics, but the project is no longer graphics-only. The gameplay changes are part of the direction I chose for LucidV. I list every installable file in `scripts/targets.json` and add new systems there as I expand the mod.

## Design approach

I prefer small, traceable changes stored as JSON patches under `scripts/patches/`. Each iteration describes what I changed and what I want it to do in-game.

I build on existing game data and install through the `mods/` overlay. I do not replace whole archives or edit the game's root files. I also avoid external shader injectors, ReShade, ENB, RTGI, replacement texture packs, and new render passes. My visual approach uses the game's existing systems and keeps integrated-GPU hardware in mind.

For files that overlap with an existing gameplay mod, I preserve the current overlay as a local baseline where the target manifest calls for it. I keep other files and systems out of the install unless I deliberately add them to the target manifest.

## Repository layout

- `vanilla/` — local, read-only extractions from the game's root archives; ignored by Git.
- `baseline/` — local snapshots of existing overlay files for targets marked `base: "overlay"`; ignored by Git.
- `src/` — generated files rebuilt from each target's base and the active patches.
- `scripts/` — extraction, build, install, verification, rollback, and local analysis tools.
- `scripts/patches/` — JSON patches, with superseded iterations kept under `scripts/patches/superseded/`.

## Requirements

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage` and `openrage-cli` available on `PATH`.
- `python3`.
- `GTAV_PATH` environment variable (optional; defaults to the standard Steam library path). In fish:

  ```fish
  set -gx GTAV_PATH /path/to/Grand Theft Auto V
  ```

## Extract the base files

```fish
python3 scripts/extract_vanilla.py
```

This reads the game's root archives—not files under `mods/`: `$GTAV_PATH/update/update.rpf`, `$GTAV_PATH/common.rpf`, and `$GTAV_PATH/x64a.rpf`. It extracts only the paths requested by the script. For targets marked `base: "overlay"`, it saves an existing `mods/` file as a local baseline if one does not already exist. The `vanilla/` and `baseline/` directories are local working data and are not committed.

## Build, install, and roll back

I store edits as JSON patches in `scripts/patches/`. The build script recreates `src/` from the active patches and each target's declared base.

```fish
python3 scripts/build_src.py                      # source data + active patches -> src/
python3 scripts/install.py                        # checkpoint + install targets + verify
python3 scripts/install.py --only common/data/timecycle/w_clear.xml
python3 scripts/verify.py                         # check effective hashes + archive integrity
python3 scripts/rollback.py                       # restore targets to their declared base
python3 scripts/install.py --through iter-024     # install an earlier patch state
python3 scripts/install.py                        # return to the latest state
```

The install and rollback scripts create a checkpoint under `~/gtav-checkpoints/` before writing. Installation is limited to paths in `scripts/targets.json`. My current targets span `mods/update/update.rpf` and `mods/x64a.rpf`; the scripts update individual archive entries and never replace either archive wholesale.

## Current target files

My current targets include visual files under `common/data/timecycle/` and `common/data/visualsettings.dat`, first-person vehicle camera metadata (`x64/data/metadata/cameras.ymt`), civilian and gang behavior and loadout metadata (`pedpersonality.ymt`, `combatbehaviour.meta`, and `loadouts.meta`), and Davis scenario files (`davis.ymt`). The exact archive and path for each target are listed in `scripts/targets.json`.

Some gameplay targets build on a local snapshot of an existing overlay so I can preserve unrelated changes. `loadouts.meta` builds from the root-archive vanilla file, so I remove or revert a conflicting third-party loadout overlay before applying that target.

## License

I license LucidV's original source code, documentation, and patch definitions under the [MIT License](LICENSE).

The license does not cover GTA V game files, modified game data, or related assets. Those remain the property of Rockstar Games and Take-Two Interactive. LucidV is not affiliated with or endorsed by them.
