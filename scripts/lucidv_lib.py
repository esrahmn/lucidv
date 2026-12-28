#!/usr/bin/env python3
"""Shared utilities and build orchestration for LucidV scripts.

All value changes are defined as JSON patches in ``scripts/patches/``.
``src/`` is always rebuilt from vanilla/baseline files plus active patches,
so builds are deterministic and idempotent. Format-specific text/XML patchers
live under ``scripts/patchers/`` and are re-exported here for compatibility.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import cameras_pso
import pedpersonality_pso
import scenario_ymt
from patchers import (
    LucidVError,
    apply_agitated_responses_edit,
    apply_agitated_triggers_edit,
    apply_combatbehaviour_edit,
    apply_events_edit,
    apply_loadouts_edit,
    apply_modelsets_edit,
    apply_pedperception_edit,
    apply_popcycle_edit,
    apply_relationships_edit,
    apply_scenarios_edit,
    apply_tcmods_edit,
    apply_timecycle_edit,
    apply_vehicle_ai_handling_edit,
    apply_visualsettings_edit,
    apply_weapons_edit,
    apply_weather_xml_edit,
    split_ending,
    value_to_str,
)

REPO = Path(__file__).resolve().parent.parent
VANILLA = REPO / "vanilla"
BASELINE = REPO / "baseline"
SRC = REPO / "src"
SCRIPTS = REPO / "scripts"
PATCH_DIR = SCRIPTS / "patches"
TARGETS_FILE = SCRIPTS / "targets.json"
COMPATIBILITY_FILE = SCRIPTS / "compatibility.json"
DEFAULT_GAME = Path.home() / ".local/share/Steam/steamapps/common/Grand Theft Auto V"
CHECKPOINT_ROOT = Path.home() / "gtav-checkpoints"

VALID_DOMAINS = frozenset(
    {
        "npc",
        "gangs",
        "population",
        "traffic",
        "police",
        "activities",
        "environment",
        "visuals",
    }
)

VISUAL_PATTERN = re.compile(
    r"timecycle|visualsettings|weather|clouds|skydome|cloudhats|lensflare|"
    r"watertune|graphics\.ytd|update2|time\.xml|cameras\.ymt"
)

XML_TARGET_KINDS = frozenset(
    {
        "timecycle",
        "timecycle_mods",
        "combatbehaviour_meta",
        "pedperception_meta",
        "loadouts_meta",
        "agitated_responses",
        "agitated_triggers",
        "weapons_meta",
        "modelsets_meta",
        "scenarios_meta",
        "vehicle_ai_handling",
        "events_meta",
        "weather_xml",
    }
)

TEXT_PATCHERS = {
    "timecycle": apply_timecycle_edit,
    "timecycle_mods": apply_tcmods_edit,
    "visualsettings": apply_visualsettings_edit,
    "combatbehaviour_meta": apply_combatbehaviour_edit,
    "pedperception_meta": apply_pedperception_edit,
    "loadouts_meta": apply_loadouts_edit,
    "agitated_responses": apply_agitated_responses_edit,
    "agitated_triggers": apply_agitated_triggers_edit,
    "weapons_meta": apply_weapons_edit,
    "modelsets_meta": apply_modelsets_edit,
    "scenarios_meta": apply_scenarios_edit,
    "relationships": apply_relationships_edit,
    "vehicle_ai_handling": apply_vehicle_ai_handling_edit,
    "events_meta": apply_events_edit,
    "weather_xml": apply_weather_xml_edit,
}

__all__ = [
    "LucidVError",
    "split_ending",
    "value_to_str",
    "apply_timecycle_edit",
    "apply_tcmods_edit",
    "apply_visualsettings_edit",
    "apply_combatbehaviour_edit",
    "apply_pedperception_edit",
    "apply_loadouts_edit",
    "apply_agitated_responses_edit",
    "apply_agitated_triggers_edit",
    "apply_weapons_edit",
    "apply_modelsets_edit",
    "apply_scenarios_edit",
    "apply_popcycle_edit",
    "apply_relationships_edit",
    "apply_vehicle_ai_handling_edit",
    "apply_events_edit",
]


def game_dir() -> Path:
    raw = os.environ.get("GTAV_PATH")
    return Path(raw).expanduser() if raw else DEFAULT_GAME


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd: list[str], check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise LucidVError(f"Command failed ({proc.returncode}): {' '.join(cmd)}\n{detail}")
    return proc


def archive_dir(archive: str) -> Path:
    """Local archive directory under src/, vanilla/, and baseline/.

    Top-level archives and ``update/update.rpf`` use their archive filename
    (``update.rpf``, ``common.rpf``, ``x64a.rpf``). Nested DLC archives such as
    ``update/x64/dlcpacks/<pack>/dlc.rpf`` preserve their relative path so
    multiple ``dlc.rpf`` archives never collide.
    """
    p = Path(archive)
    if p.name == "dlc.rpf" or len(p.parts) > 2 or (len(p.parts) == 2 and p.parts[0] != "update"):
        return p
    return Path(p.name)


def virtual_path(target: dict[str, Any]) -> str:
    return f"{target['archive']}/{target['path']}"


def target_id(target: dict[str, Any]) -> str:
    """Canonical target identifier combining archive and internal path."""
    return virtual_path(target)


def src_rel_path(target: dict[str, Any]) -> str:
    """Path of a target relative to ``src/`` (archive directory + internal path)."""
    return f"{archive_dir(target['archive']).as_posix()}/{target['path']}"


def load_targets() -> list[dict[str, Any]]:
    if not TARGETS_FILE.exists():
        raise LucidVError(f"Target manifest not found: {TARGETS_FILE}")
    data = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    targets = data.get("targets", [])
    if not targets:
        raise LucidVError("Target manifest is empty.")
    seen_ids: set[str] = set()
    seen_src: set[str] = set()
    for t in targets:
        for key in ("path", "archive", "kind"):
            if key not in t:
                raise LucidVError(f"Incomplete target (missing {key}): {t}")
        tid = target_id(t)
        if tid in seen_ids:
            raise LucidVError(f"Duplicate target in manifest: {tid}")
        seen_ids.add(tid)
        srel = src_rel_path(t)
        if srel in seen_src:
            raise LucidVError(f"Duplicate src path in manifest ({srel}): {tid}")
        seen_src.add(srel)
        if "domains" in t:
            domains = t["domains"]
            if not isinstance(domains, list) or not domains or any(
                not isinstance(d, str) or d not in VALID_DOMAINS for d in domains
            ):
                raise LucidVError(
                    f"Invalid 'domains' for {tid}: {domains!r} (valid: {sorted(VALID_DOMAINS)})"
                )
    return targets


def select_targets(targets: list[dict[str, Any]], only: list[str] | None) -> list[dict[str, Any]]:
    if not only:
        return targets
    by_vpath = {target_id(t): t for t in targets}
    by_srel = {src_rel_path(t): t for t in targets}
    by_path: dict[str, list[dict[str, Any]]] = {}
    for t in targets:
        by_path.setdefault(t["path"], []).append(t)
    selected: list[dict[str, Any]] = []
    for rel in only:
        if rel in by_vpath:
            selected.append(by_vpath[rel])
        elif rel in by_srel:
            selected.append(by_srel[rel])
        elif rel in by_path:
            matches = by_path[rel]
            if len(matches) > 1:
                choices = ", ".join(target_id(t) for t in matches)
                raise LucidVError(
                    f"Ambiguous target path {rel!r}; specify archive explicitly: {choices}"
                )
            selected.append(matches[0])
        else:
            raise LucidVError(
                f"Target not found in scripts/targets.json: {rel}\n"
                f"Available: {', '.join(by_vpath)}"
            )
    return selected


def vanilla_path(target: dict[str, Any]) -> Path:
    if target.get("vanilla_from"):
        return VANILLA / target["vanilla_from"]
    return VANILLA / archive_dir(target["archive"]) / target["path"]


def base_path(target: dict[str, Any]) -> Path:
    """Build input for a target.

    Normally this is the root-archive vanilla file. Targets with
    ``"base": "overlay"`` build on a snapshot of the pre-existing mods overlay
    file (saved under ``baseline/``) so changes from other gameplay mods are
    preserved instead of overwritten.
    """
    if target.get("base") == "overlay":
        return BASELINE / archive_dir(target["archive"]) / target["path"]
    return vanilla_path(target)


def src_path(target: dict[str, Any]) -> Path:
    return SRC / archive_dir(target["archive"]) / target["path"]


def read_lines(path: Path) -> list[str]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.readlines()


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)


def build_cameras_meta(
    target: dict[str, Any],
    edits: list[dict[str, Any]],
    vanilla: Path,
    out: Path,
) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = cameras_pso.apply_edits(vanilla.read_bytes(), edits)
    except cameras_pso.PsoPatchError as exc:
        raise LucidVError(f"cameras.ymt: {exc}") from exc
    out.write_bytes(patched)


def build_pedpersonality_meta(
    target: dict[str, Any],
    edits: list[dict[str, Any]],
    base: Path,
    out: Path,
) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = pedpersonality_pso.apply_edits(base.read_bytes(), edits)
    except pedpersonality_pso.PsoPatchError as exc:
        raise LucidVError(f"pedpersonality.ymt: {exc}") from exc
    out.write_bytes(patched)


def build_scenario_ymt(base: Path, edits: list[dict[str, Any]], out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        patched = scenario_ymt.apply_edits(base.read_bytes(), edits)
    except scenario_ymt.ScenarioPatchError as exc:
        raise LucidVError(f"scenario ymt: {exc}") from exc
    out.write_bytes(patched)


def _patch_sort_key(path: Path) -> tuple[int, int, str]:
    match = re.fullmatch(r"iter-(\d+)\.json", path.name)
    if match:
        return (0, int(match.group(1)), path.name)
    return (1, 0, path.name)


def _validate_xml_lines(lines: list[str], label: str) -> None:
    text = "".join(lines)
    try:
        ET.fromstring(text[1:] if text.startswith("\ufeff") else text)
    except ET.ParseError as exc:
        raise LucidVError(f"{label}: invalid XML after edits: {exc}") from exc


def load_patches(through: str | None = None) -> list[tuple[Path, dict[str, Any]]]:
    if not PATCH_DIR.exists():
        patches: list[tuple[Path, dict[str, Any]]] = []
    else:
        patches = []
        seen_ids: set[str] = set()
        for path in sorted(PATCH_DIR.glob("*.json"), key=_patch_sort_key):
            data = json.loads(path.read_text(encoding="utf-8"))
            pid = data.get("id")
            if not pid:
                raise LucidVError(f"Patch is missing 'id': {path}")
            if pid in seen_ids:
                raise LucidVError(f"Duplicate patch ID: {pid}")
            seen_ids.add(pid)
            if not isinstance(data.get("edits"), list):
                raise LucidVError(f"Patch {pid}: 'edits' must be a list")
            patches.append((path, data))
    if through is not None:
        ids = [data["id"] for _, data in patches]
        if through not in ids:
            raise LucidVError(f"Unknown iteration: {through}. Available: {', '.join(ids) or '(none)'}")
        cutoff = ids.index(through)
        patches = patches[: cutoff + 1]
    return patches


def _archive_matches(target: dict[str, Any], archive_filter: str) -> bool:
    return (
        target["archive"] == archive_filter
        or archive_dir(target["archive"]).as_posix() == archive_filter
    )


def _resolve_edit_targets(
    targets: list[dict[str, Any]], edit: dict[str, Any], patch_id: str
) -> list[dict[str, Any]]:
    rel = edit.get("file")
    if not isinstance(rel, str) or not rel:
        raise LucidVError(f"Edit is missing 'file' in patch {patch_id}: {edit}")

    archive_filter = edit.get("archive")
    if archive_filter is not None:
        if not isinstance(archive_filter, str) or not archive_filter:
            raise LucidVError(f"Patch {patch_id}: invalid 'archive': {archive_filter!r}")
        candidates = [t for t in targets if _archive_matches(t, archive_filter)]
        if not candidates:
            raise LucidVError(
                f"Patch {patch_id} references unknown archive {archive_filter!r}: {edit}"
            )
    else:
        candidates = targets

    matched: list[dict[str, Any]] = []
    matched_via_bare_path = False
    if archive_filter is None:
        exact_qualified = [
            t for t in candidates if target_id(t) == rel or src_rel_path(t) == rel
        ]
        if exact_qualified:
            matched = exact_qualified

    if not matched:
        exact_path = [t for t in candidates if t["path"] == rel]
        if exact_path:
            if len(exact_path) > 1:
                choices = ", ".join(target_id(t) for t in exact_path)
                raise LucidVError(
                    f"Patch {patch_id} target {rel!r} is ambiguous across archives ({choices}); "
                    "add 'archive' or use full archive/path"
                )
            matched = exact_path
        elif any(ch in rel for ch in "*?["):
            matched = [t for t in candidates if fnmatch.fnmatchcase(t["path"], rel)]
            if matched:
                matched_via_bare_path = archive_filter is None
            elif archive_filter is None:
                matched = [
                    t
                    for t in candidates
                    if fnmatch.fnmatchcase(target_id(t), rel)
                    or fnmatch.fnmatchcase(src_rel_path(t), rel)
                ]

    if not matched:
        raise LucidVError(
            f"Patch {patch_id} touches a file outside targets.json: {rel}"
        )

    excluded = edit.get("exclude") or []
    if not isinstance(excluded, list):
        raise LucidVError(
            f"Patch {patch_id}: 'exclude' must be a list of paths/globs: {edit}"
        )
    filtered: list[dict[str, Any]] = []
    for t in matched:
        keys = (t["path"], target_id(t), src_rel_path(t))
        if any(fnmatch.fnmatchcase(k, pattern) for pattern in excluded for k in keys):
            continue
        filtered.append(t)

    if matched_via_bare_path:
        seen_paths: dict[str, list[str]] = {}
        for t in filtered:
            seen_paths.setdefault(t["path"], []).append(target_id(t))
        ambiguous = {p: ids for p, ids in seen_paths.items() if len(ids) > 1}
        if ambiguous:
            detail = "; ".join(f"{p} -> {', '.join(ids)}" for p, ids in ambiguous.items())
            raise LucidVError(
                f"Patch {patch_id} glob {rel!r} is ambiguous across archives ({detail}); "
                "add 'archive' or qualify with archive path"
            )
    return filtered


def build_all(through: str | None = None, *, quiet: bool = False) -> dict[str, dict[str, Any]]:
    targets = load_targets()
    patches = load_patches(through)
    by_target: dict[str, list[dict[str, Any]]] = {target_id(t): [] for t in targets}
    for _, patch in patches:
        for edit in patch["edits"]:
            for target in _resolve_edit_targets(targets, edit, patch["id"]):
                by_target[target_id(target)].append(edit)

    summary: dict[str, dict[str, Any]] = {}
    for target in targets:
        tid = target_id(target)
        srel = src_rel_path(target)
        kind = target["kind"]
        vanilla = vanilla_path(target)
        base = base_path(target)
        if not vanilla.exists():
            raise LucidVError(f"Vanilla file not found: {vanilla}\nRun: python3 scripts/extract_vanilla.py")
        if not base.exists():
            raise LucidVError(
                f"Build base file not found: {base}\nRun: python3 scripts/extract_vanilla.py"
            )
        out = src_path(target)
        edits = by_target[tid]
        if not edits:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base, out)
        elif kind == "cameras_meta":
            build_cameras_meta(target, edits, base, out)
        elif kind == "pedpersonality_meta":
            build_pedpersonality_meta(target, edits, base, out)
        elif kind == "scenario_ymt":
            build_scenario_ymt(base, edits, out)
        elif kind == "popcycle":
            lines = read_lines(base)
            base_lines = list(lines)
            for edit in edits:
                apply_popcycle_edit(lines, edit, base_lines)
            write_lines(out, lines)
        elif kind in TEXT_PATCHERS:
            patcher = TEXT_PATCHERS[kind]
            lines = read_lines(base)
            for edit in edits:
                patcher(lines, edit)
            if kind in XML_TARGET_KINDS:
                _validate_xml_lines(lines, tid)
            write_lines(out, lines)
        else:
            raise LucidVError(f"Unknown target kind: {kind}")

        same = sha256_file(out) == sha256_file(base)
        summary[tid] = {
            "src_path": srel,
            "sha256": sha256_file(out),
            "vanilla_sha256": sha256_file(vanilla),
            "base_sha256": sha256_file(base),
            "modified": not same,
        }
        if not quiet:
            label = "same as base" if same else "CHANGED from base"
            print(f"src/{srel}: {summary[tid]['sha256'][:12]}… ({label})")
    return summary


def create_checkpoint(label: str) -> Path:
    game = game_dir()
    mods = game / "mods"
    if not mods.exists():
        raise LucidVError(f"mods folder not found: {mods}")
    CHECKPOINT_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = datetime_now()
    dest = CHECKPOINT_ROOT / f"pre-lucidv-{label}-{stamp}"
    n = 1
    while dest.exists():
        dest = CHECKPOINT_ROOT / f"pre-lucidv-{label}-{stamp}-{n}"
        n += 1
    run(["cp", "-r", "--reflink=auto", str(mods), str(dest)])
    return dest


def datetime_now() -> str:
    from datetime import datetime

    return datetime.now().strftime("%Y%m%d_%H%M%S")


def put_file(local_file: Path, target: dict[str, Any]) -> str:
    proc = run(
        [
            "openrage-cli",
            "put",
            "--game",
            str(game_dir()),
            str(local_file),
            virtual_path(target),
        ]
    )
    return (proc.stdout or "").strip()


def extract_effective(target: dict[str, Any]) -> tuple[bytes | None, str, str]:
    """Read effective content from mods (overlay) or root. Return (data, source, message)."""
    game = game_dir()
    for prefix, label in (("mods/", "mods overlay"), ("", "root (no overlay)")):
        rel = f"{prefix}{virtual_path(target)}"
        with tempfile_tempdir() as td:
            out_dir = Path(td)
            proc = run(
                [
                    "openrage-cli",
                    "extract",
                    "--game",
                    str(game),
                    "-o",
                    str(out_dir),
                    rel,
                ],
                check=False,
            )
            if proc.returncode != 0:
                continue
            wanted = Path(target["path"]).name
            candidate = out_dir / wanted
            if not candidate.exists():
                found = list(out_dir.rglob(wanted))
                candidate = found[0] if found else None
            if candidate and candidate.is_file():
                return candidate.read_bytes(), label, ""
    return None, "not found", "failed to extract from mods or root"


def tempfile_tempdir():
    import tempfile

    return tempfile.TemporaryDirectory(prefix="lucidv-verify-")


def list_deep_changes(
    targets: list[dict[str, Any]] | None = None, *, visual_only: bool = False
) -> list[str]:
    proc = run(
        ["openrage-cli", "mods", "--changes", "--deep", "--game", str(game_dir())],
        check=False,
        timeout=180,
    )
    if proc.returncode != 0:
        return []
    target_vpaths: tuple[str, ...] = ()
    if not visual_only:
        resolved_targets = targets if targets is not None else load_targets()
        target_vpaths = tuple(virtual_path(t) for t in resolved_targets)
    out = []
    for line in (proc.stdout or "").splitlines():
        if re.match(r"^\s*\[\d+/\d+\]", line):
            continue
        if VISUAL_PATTERN.search(line) or any(vp in line for vp in target_vpaths):
            out.append(line.rstrip())
    return out
