# LucidV

LucidV is an owner-directed overhaul for GTA V Legacy (build `1.0.3788.0`). It began as a graphics project and has intentionally expanded into a broader visual and gameplay-feel overhaul. The goal is a more grounded, immersive, lively, and less repetitive experience than vanilla GTA V, while keeping the visual style clean, clear, natural, and punchy.

Performance matters because the project is developed and tested on an integrated GPU. LucidV aims to keep its extra graphics cost low, but no performance claim is guaranteed without a measured vanilla-versus-LucidV comparison.

## Project scope

The active patch series currently runs through `iter-044`. Its changes fall into three related areas:

- **Visuals:** weather timecycles, timecycle modifiers, lighting, color, fog, clouds, bloom, rain, and night presentation.
- **Camera and comfort:** first-person vehicle camera framing and other presentation changes that make play more comfortable.
- **Gameplay and world feel:** civilian and gang behavior, combat behavior, loadouts, and Davis scenario activity. These are intentional parts of LucidV's direction, not accidental scope changes.

Only files listed in `scripts/targets.json` are eligible for installation. Do not change unrelated gameplay systems, existing overlays, or files outside that manifest without the owner's approval. The owner sets the project's direction and decides whether a proposed gameplay change fits the goal.

## Working principles

- Make small, traceable iterations. Store edits as JSON patches under `scripts/patches/` and describe the intended player-facing effect.
- Rebuild `src/` from the correct source for each target: root-archive vanilla data by default, or a saved overlay baseline when the manifest marks a target with `base: "overlay"`.
- Work through the `mods/` overlay only. Never edit the game's root archives in place or replace an archive wholesale.
- Preserve unrelated installed mods. Create a checkpoint before installation, verify the archive and target hashes afterward, and keep rollback available.
- Keep graphics changes compatible with the project's integrated-GPU performance goal. Warn the owner before applying changes that may lower performance; do not claim performance is unchanged without measurements.
- Avoid external shader injectors, ReShade, ENB, RTGI, replacement texture packs, and new render passes unless the owner explicitly changes that boundary.
- Verify parameter names and source values from the user's installed game files. Do not invent keys, values, or file locations.
- The owner tests the game and judges whether visuals or gameplay feel right. Do not claim an in-game result without a matching test or user-provided evidence.

## Repository layout

- `vanilla/` — read-only extractions from the game's root archives; ignored by Git.
- `baseline/` — snapshots of existing overlay files for targets marked `base: "overlay"`; ignored by Git.
- `src/` — generated target files rebuilt from vanilla or the appropriate overlay baseline plus active patches.
- `scripts/` — extraction, build, install, verification, rollback, and screenshot-analysis tools.
- `scripts/patches/` — one JSON patch file per iteration. Superseded patches are kept under `scripts/patches/superseded/`.

## Requirements

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage` and `openrage-cli` available on `PATH`.
- `python3`.
- `numpy` and `Pillow` for `scripts/analyze_screenshots.py`.
- `GTAV_PATH` environment variable (optional; defaults to the standard Steam library path). In fish:

  ```fish
  set -gx GTAV_PATH /path/to/Grand Theft Auto V
  ```

## Extract vanilla files and overlay baselines

```fish
python3 scripts/extract_vanilla.py
```

The extraction script reads root archives, not archives under `mods/`: `$GTAV_PATH/update/update.rpf`, `$GTAV_PATH/common.rpf`, and `$GTAV_PATH/x64a.rpf`. It extracts only the paths requested by the script. For targets marked `base: "overlay"`, it also saves an existing `mods/` file as a local baseline when no baseline snapshot exists yet. `vanilla/` and `baseline/` are local working data and are not committed.

## Build, install, verify, and roll back

All edits are stored as JSON patches in `scripts/patches/`. `src/` is rebuilt deterministically from the active patches and each target's declared base.

```fish
python3 scripts/build_src.py                      # source data + active patches -> src/
python3 scripts/install.py                        # checkpoint + install targets + verify
python3 scripts/install.py --only common/data/timecycle/w_clear.xml
python3 scripts/verify.py                         # check effective hashes + archive integrity
python3 scripts/rollback.py                       # restore targets to their declared base
python3 scripts/install.py --through iter-024     # install an earlier patch state
python3 scripts/install.py                        # return to the latest state
```

`install.py` and `rollback.py` create a checkpoint under `~/gtav-checkpoints/` before writing. Installation is limited to paths in `scripts/targets.json`. Current targets span `mods/update/update.rpf` and `mods/x64a.rpf`; the installer updates individual entries through `openrage-cli put` and never replaces either archive wholesale.

## Test visuals, gameplay, and performance

The owner tests changes in-game. Agents can prepare test steps, inspect screenshots or logs the owner provides, and report objective image metrics, but they cannot judge the live game without evidence.

`scripts/analyze_screenshots.py` reports luminance, clipping, saturation, and warm/cool balance for PNG screenshots under `screenshots/`:

```fish
python3 scripts/analyze_screenshots.py
python3 scripts/analyze_screenshots.py screenshots/lucidv/example.png
```

Test gameplay changes separately from visual changes when possible. Record the iteration, location, time, weather, and observed result so it is clear which patch caused an effect. Use the rollback commands to compare against an earlier state.

Before claiming that LucidV has no measurable performance cost, compare vanilla and LucidV with the same game settings, location, time, and weather. Record average FPS and 1% lows over comparable runs. Keep the measurements with the release notes or project documentation; screenshots and local benchmark data are ignored by Git by default.

## Current target files

The manifest includes visual targets under `common/data/timecycle/` and `common/data/visualsettings.dat`, first-person vehicle camera metadata (`x64/data/metadata/cameras.ymt`), civilian/gang behavior and loadout metadata (`pedpersonality.ymt`, `combatbehaviour.meta`, and `loadouts.meta`), and Davis scenario files (`davis.ymt`). The exact archive and path for every target are defined in `scripts/targets.json`.

Gameplay targets that build on an existing overlay use local baseline snapshots so unrelated owner changes can be preserved. `loadouts.meta` is built from the root-archive vanilla file; remove or revert a conflicting third-party loadout overlay before applying that target.

## License

LucidV's original source code, documentation, and patch definitions are licensed under the [MIT License](LICENSE).

This license does not cover GTA V game files, modified game data, or related assets, which remain the property of Rockstar Games and Take-Two Interactive. LucidV is not affiliated with or endorsed by them.
