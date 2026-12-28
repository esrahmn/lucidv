<div align="center">

# LucidV

**An immersive, pure data-driven world overhaul mod for GTA V Legacy (`1.0.3788.0`).**

<p>
  <img src="https://img.shields.io/badge/GTA%20V-Legacy-FCAF17?style=for-the-badge&logo=rockstargames&logoColor=FCAF17" alt="GTA V Legacy" />
  <img src="https://img.shields.io/badge/Data--Driven-JSON-0969da?style=for-the-badge&logo=json&logoColor=white" alt="Data-Driven" />
  <img src="https://img.shields.io/badge/Overlay-mods%2F-6f42c1?style=for-the-badge&logo=steam&logoColor=white" alt="Overlay" />
  <br />
  <img src="https://img.shields.io/badge/Python-3-3776AB?style=for-the-badge&logo=python&logoColor=FFD43B" alt="Python 3" />
  <img src="https://img.shields.io/badge/License-MIT-2ea44f?style=for-the-badge&logo=opensourceinitiative&logoColor=white" alt="MIT License" />
</p>

</div>

LucidV transforms Los Santos into a more cohesive, reactive, and atmospheric city — covering 24-hour lighting, ambient gang turf life, traffic flow, NPC incident reactions, weapon feel, and driving camera framing — built **deterministically from vanilla game data patches** with **no ReShade, ENB, custom shaders, `.ymap` map hacks, or runtime script overhead**.

## Design Philosophy

- **Cinematic Realism:** Grounded in believable behavior, yet tuned so street encounters, lighting, and neighborhood presence feel dramatic and alive rather than sterile or arcade-like.
- **Adaptive World Pacing:** Traffic density, vehicle mix, ambient hangouts, and lighting shift organically by district, time of day, and weather instead of running at flat intensity everywhere.
- **Lightweight & Transparent:** Every change is expressed as a versioned, auditable JSON patch applied on top of vanilla files and installed cleanly into `mods/` with automatic checkpoints and one-command rollback.

## World Systems

Each domain guide under `systems/` tracks exact managed targets, technical invariants, and current verification status (`RESEARCH` / `IMPLEMENTATION` / `VERIFIED`):

| Domain | Scope | Guide |
|---|---|---|
| **Visuals & Atmosphere** | 24-hour lighting & weather across all daily weathers (`w_*.xml`, `timecycle_mods_*.xml`, `visualsettings.dat`), night & rainy-night road/headlight illumination, and raised first-person vehicle camera framing (`cameras.ymt`). | [systems/visuals](systems/visuals/README.md) |
| **Activities & Turf** | Vanilla-based faction vehicle/ped model sets, scenario catalog (`scenarios.meta`), and native RSC7 `parMeta` scenario region patching (`scenario/*.ymt`) for parked gang rides and adaptive neighborhood hangouts. | [systems/activities](systems/activities/README.md) |
| **Traffic** | Smoother AI braking and shallow-curve cornering (`vehicleaihandlinginfo.meta`) paired with adaptive 24-hour Los Santos district traffic rhythms and modern vehicle composition (`popcycle.dat`). | [systems/traffic](systems/traffic/README.md) |
| **NPC & Events** | Natural-realistic agitation triggers & confrontation pacing (`agitatedtriggers.meta`, `agitatedresponses.meta`), balanced firearm feel (`weapons.meta`), and grounded driver/onlooker incident reactions (`events.meta`). | [systems/npc](systems/npc/README.md) |
| **Gangs & Factions** | Anti-brawl firearm loadouts & tactical combat tuning (`loadouts.meta`, `combatbehaviour.meta`, `pedpersonality.ymt`, `pedperception.meta`) alongside organic inter-gang neutrality and faction relations (`relationships.dat`). | [systems/gangs](systems/gangs/README.md) |
| **Population** | District-aware pedestrian, scenario, and parked-vehicle budgets (`popcycle.dat`) balanced for Los Santos gang hubs, urban corridors, and iGPU-friendly streaming stability. | [systems/population](systems/population/README.md) |

## Quick Start (Installation)

### Requirements

- **GTA V Legacy** (Steam / Proton), build `1.0.3788.0`.
- `python3` (standard library only for build/install/verify; `numpy` + `Pillow` only if using `scripts/analyze_screenshots.py`).
- `rage` and `openrage-cli` available on `PATH`.
- Optional `GTAV_PATH` environment variable (defaults to the standard Steam library path). In `fish`:

  ```fish
  set -gx GTAV_PATH "/path/to/Grand Theft Auto V"
  ```

### Install in 3 Commands

```fish
# 1. Extract clean read-only vanilla base files from root RPFs (never touches mods/)
python3 scripts/extract_vanilla.py

# 2. Build all managed targets from vanilla + active patches and install into mods/
#    (automatically creates a rollback checkpoint under ~/gtav-checkpoints/ and verifies hashes + RPF integrity)
python3 scripts/install.py

# 3. Verify installed hashes and archive health at any time
python3 scripts/verify.py
```

### Partial Installs & Rollback

```fish
# Install only specific target(s)
python3 scripts/install.py --only update.rpf/common/data/timecycle/w_clear.xml

# Test an earlier patch milestone
python3 scripts/install.py --through iter-NNN

# Restore all managed targets back to their pre-LucidV baseline (with automatic checkpoint)
python3 scripts/rollback.py
```

`install.py` and `rollback.py` update overlay archives (`mods/update/update.rpf`, `mods/common.rpf`, `mods/x64a.rpf`) in place via `openrage-cli put` — only targets declared in `scripts/targets.json` are ever touched.

## Architecture & Developer Workflow

### Repository Layout

```text
lucidv/
├── systems/                 # Domain guides (activities, gangs, npc, population, traffic, visuals)
├── scripts/
│   ├── targets.json         # Manifest of archive-scoped targets (update.rpf, common.rpf, x64a.rpf)
│   ├── compatibility.json   # Known third-party overlay boundaries & shared files
│   ├── patchers/            # Modular XML, text-table, traffic, events, and modelset patchers
│   ├── patches/             # Chronological JSON patches + superseded/ archive
│   ├── cameras_pso.py       # In-place binary PSO patcher for cameras.ymt (recomputes CHKS)
│   ├── pedpersonality_pso.py# In-place binary PSO patcher for pedpersonality.ymt
│   ├── scenario_ymt.py      # Native RSC7 parMeta patcher (in-place + single-page append_points)
│   ├── build_src.py         # Deterministic builder: vanilla/baseline + patches -> src/<archive>/
│   ├── install.py           # Checkpoint + overlay installer + post-install verifier
│   ├── verify.py            # Effective hash + deep RPF integrity verification
│   └── rollback.py          # Restores all targets to baseline
├── src/                     # Deterministic build output grouped by archive (src/update.rpf/, common.rpf/, x64a.rpf/)
├── tests/                   # Automated unittest suite (patchers, binary round-trips, manifests, rollback)
├── docs/                    # Historical notes and technical references
├── vanilla/                 # Local read-only extraction of root game files (gitignored)
└── baseline/                # Local snapshots for overlay-held targets (gitignored)
```

### Build & Test Locally (Offline)

```fish
# Rebuild src/<archive>/ deterministically without touching the game installation
python3 scripts/build_src.py

# Run the full automated test suite
python3 -m unittest discover -s tests -v
```

### Screenshot Analysis Tool

`scripts/analyze_screenshots.py` computes objective luminance, highlight clipping, saturation, and warm/cool balance metrics for timecycle tuning:

```fish
python3 scripts/analyze_screenshots.py
python3 scripts/analyze_screenshots.py path/to/screenshot.png
```

## Roadmap

- **Citywide Turf & Scenario Expansion:** Expand adaptive native gang and ambient scenarios across Los Santos districts (migrating remaining overlay-held scenario regions onto clean vanilla).
- **Police & World Ecosystem:** Evaluate data-driven law-enforcement escalation, ambient patrols, and dispatch pacing under Cinematic Realism.
- **Showcase Media:** Add dedicated before/after visual and neighborhood showcase screenshots.

## Compatibility & Limitations

- **Game Build:** Tested on **GTA V Legacy `1.0.3788.0`** (Steam/Proton on Linux). Other game builds are not confirmed.
- **Overlay Delivery:** All managed targets are written into `mods/`. Targets are built cleanly from vanilla root archives unless explicitly marked as an overlay hold in `scripts/targets.json`.
- **Pure Data-Driven Scope:** LucidV does not inject shaders, ReShade, ENB, RTGI, replacement textures, or runtime scripts. Behaviors hardcoded in `GTA5.exe` (such as spontaneous lane-change heuristics, leader-follower vehicle convoys, or ambient gang reactions to corpses without a combat trigger) remain bounded by the engine.
- **Work in Progress:** Back up your game files and inspect the domain guides under `systems/` before installing alongside other gameplay or visual mods.

## License

LucidV's original source code, documentation, and patch definitions are licensed under the [MIT License](LICENSE).

This license does not cover GTA V game files, modified game data, or related assets, which remain the property of Rockstar Games and Take-Two Interactive. LucidV is not affiliated with or endorsed by them.
