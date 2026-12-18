#!/usr/bin/env python3
"""Utilitas bersama untuk skrip LucidV.

Semua perubahan nilai visual didefinisikan sebagai patch JSON di
`scripts/patches/`. `src/` selalu dibangun ulang dari file vanilla di
`vanilla/` ditambah patch yang aktif, sehingga hasilnya idempotent.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parent.parent
VANILLA = REPO / "vanilla"
SRC = REPO / "src"
SCRIPTS = REPO / "scripts"
PATCH_DIR = SCRIPTS / "patches"
TARGETS_FILE = SCRIPTS / "targets.json"
DEFAULT_GAME = Path("/home/esra/.local/share/Steam/steamapps/common/Grand Theft Auto V")
CHECKPOINT_ROOT = Path.home() / "gtav-checkpoints"

VISUAL_PATTERN = re.compile(
    r"timecycle|visualsettings|weather|clouds|skydome|cloudhats|lensflare|"
    r"watertune|graphics\.ytd|update2|time\.xml"
)


class LucidVError(RuntimeError):
    """Kesalahan yang bisa dijelaskan ke pengguna."""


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
        raise LucidVError(f"Perintah gagal ({proc.returncode}): {' '.join(cmd)}\n{detail}")
    return proc


def load_targets() -> list[dict[str, Any]]:
    if not TARGETS_FILE.exists():
        raise LucidVError(f"Manifest target tidak ditemukan: {TARGETS_FILE}")
    data = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    targets = data.get("targets", [])
    if not targets:
        raise LucidVError("Manifest target kosong.")
    seen: set[str] = set()
    for t in targets:
        for key in ("path", "archive", "kind"):
            if key not in t:
                raise LucidVError(f"Target tidak lengkap (butuh {key}): {t}")
        if t["path"] in seen:
            raise LucidVError(f"Target ganda di manifest: {t['path']}")
        seen.add(t["path"])
    return targets


def select_targets(targets: list[dict[str, Any]], only: list[str] | None) -> list[dict[str, Any]]:
    if not only:
        return targets
    by_path = {t["path"]: t for t in targets}
    selected = []
    for rel in only:
        if rel not in by_path:
            raise LucidVError(
                f"Target tidak ada di scripts/targets.json: {rel}\n"
                f"Pilihan: {', '.join(by_path)}"
            )
        selected.append(by_path[rel])
    return selected


def vanilla_path(target: dict[str, Any]) -> Path:
    # update/update.rpf -> vanilla/update.rpf; common.rpf -> vanilla/common.rpf
    archive_dir = Path(target["archive"]).name
    return VANILLA / archive_dir / target["path"]


def src_path(target: dict[str, Any]) -> Path:
    return SRC / target["path"]


def virtual_path(target: dict[str, Any]) -> str:
    return f"{target['archive']}/{target['path']}"


def split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    if line.endswith("\r"):
        return line[:-1], "\r"
    return line, ""


def read_lines(path: Path) -> list[str]:
    with open(path, "r", encoding="utf-8", newline="") as f:
        return f.readlines()


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(lines)


def value_to_str(value: Any, *, timecycle: bool) -> str:
    if isinstance(value, bool):
        raise LucidVError(f"Nilai boolean tidak didukung: {value!r}")
    if isinstance(value, str):
        return value
    if timecycle and isinstance(value, (int, float)):
        return f"{float(value):.4f}"
    if isinstance(value, (int, float)):
        return str(value)
    raise LucidVError(f"Nilai tidak didukung: {value!r}")


def apply_timecycle_edit(lines: list[str], edit: dict[str, Any]) -> None:
    tag = edit.get("tag")
    if not tag:
        raise LucidVError(f"Edit timecycle tanpa 'tag': {edit}")
    region = edit.get("region", "BOTH")
    if region == "BOTH":
        region_names = ["GLOBAL", "URBAN"]
    elif region in ("GLOBAL", "URBAN"):
        region_names = [region]
    else:
        raise LucidVError(f"Region tidak dikenal: {region!r} (pakai GLOBAL/URBAN/BOTH)")

    sample_map = edit.get("samples")
    if not isinstance(sample_map, dict) or not sample_map:
        raise LucidVError(f"Edit timecycle butuh 'samples' berisi indeks 0-12 atau 'all': {edit}")
    for key in sample_map:
        if key == "all":
            continue
        try:
            idx = int(key)
        except ValueError as exc:
            raise LucidVError(f"Indeks sampel bukan angka: {key!r}") from exc
        if not 0 <= idx < 13:
            raise LucidVError(f"Indeks sampel di luar 0-12: {idx}")

    op = edit.get("op", "set")
    if op not in ("set", "scale"):
        raise LucidVError(f"Operasi timecycle tidak dikenal: {op!r} (pakai 'set' atau 'scale')")
    clamp_min = edit.get("min")
    clamp_max = edit.get("max")

    def finalize(number: float) -> str:
        if clamp_min is not None:
            number = max(float(clamp_min), number)
        if clamp_max is not None:
            number = min(float(clamp_max), number)
        return f"{number:.4f}"

    tag_re = re.compile(rf"^(\s*<{re.escape(tag)}>)(\s*)(.*?)(</{re.escape(tag)}>\s*)$")
    region_re = re.compile(r'<region\s+name="([^"]+)"')
    counts = {name: 0 for name in region_names}
    current_region: str | None = None

    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        rm = region_re.search(body)
        if rm:
            current_region = rm.group(1)
            continue
        if current_region not in region_names:
            continue
        m = tag_re.match(body)
        if not m:
            continue
        vals = m.group(3).split()
        if len(vals) != 13:
            raise LucidVError(
                f"Tag {tag} di region {current_region} punya {len(vals)} nilai, bukan 13"
            )
        if op == "scale":
            factors = [1.0] * 13
            if "all" in sample_map:
                try:
                    factors = [float(sample_map["all"])] * 13
                except (TypeError, ValueError) as exc:
                    raise LucidVError(f"Faktor scale tidak valid: {sample_map['all']!r}") from exc
            for key, factor in sample_map.items():
                if key == "all":
                    continue
                try:
                    factors[int(key)] = float(factor)
                except (TypeError, ValueError) as exc:
                    raise LucidVError(f"Faktor scale tidak valid: {factor!r}") from exc
            vals = [finalize(float(old) * factor) for old, factor in zip(vals, factors)]
        else:
            if "all" in sample_map:
                vals = [value_to_str(sample_map["all"], timecycle=True)] * 13
            for key, value in sample_map.items():
                if key == "all":
                    continue
                vals[int(key)] = value_to_str(value, timecycle=True)
        lines[i] = f"{m.group(1)}{m.group(2)}{' '.join(vals)}{m.group(4)}{ending}"
        counts[current_region] += 1

    for name in region_names:
        if counts[name] != 1:
            raise LucidVError(
                f"Tag {tag} di region {name}: ditemukan {counts[name]} baris, harus 1"
            )


def apply_tcmods_edit(lines: list[str], edit: dict[str, Any]) -> None:
    """Ubah satu baris tag di dalam <modifier name="..."> pada timecycle_mods_*.xml.

    Format tiap baris: `<tag>nilai bobot</tag>`; hanya nilai pertama yang
    diganti, bobot kedua dipertahankan apa adanya.
    """
    modifier = edit.get("modifier")
    tag = edit.get("tag")
    if not modifier or not tag:
        raise LucidVError(f"Edit timecycle_mods butuh 'modifier' dan 'tag': {edit}")
    if "value" not in edit:
        raise LucidVError(f"Edit timecycle_mods tanpa 'value': {edit}")

    start_tag = f'<modifier name="{modifier}"'
    start_re = re.compile(r'^(\s*)' + re.escape(start_tag) + r'(?=[\s>])')
    end_re = re.compile(r'^\s*</modifier>\s*$')
    self_close_re = re.compile(r'^\s*<modifier\b[^>]*/>\s*$')
    tag_re = re.compile(
        r'^(\s*<' + re.escape(tag) + r'>)(\s*)(\S+)(\s+)(\S+)(</' + re.escape(tag) + r'>\s*)$'
    )

    in_mod = False
    found_mod = False
    matches: list[tuple[int, re.Match[str]]] = []
    for i, line in enumerate(lines):
        body, _ending = split_ending(line)
        if not in_mod:
            if start_re.match(body):
                if found_mod:
                    raise LucidVError(
                        f"Modifier {modifier} muncul lebih dari sekali di file ini"
                    )
                found_mod = True
                if not self_close_re.match(body):
                    in_mod = True
            continue
        if end_re.match(body):
            in_mod = False
            continue
        m = tag_re.match(body)
        if m:
            matches.append((i, m))

    if not found_mod:
        raise LucidVError(f"Modifier tidak ditemukan: {modifier}")
    if len(matches) != 1:
        raise LucidVError(
            f"Tag {tag} di modifier {modifier}: ditemukan {len(matches)} baris, harus 1"
        )
    i, m = matches[0]
    _body, ending = split_ending(lines[i])
    value = edit["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LucidVError(f"Nilai timecycle_mods harus angka: {value!r}")
    new_value = f"{float(value):.3f}"
    lines[i] = f"{m.group(1)}{m.group(2)}{new_value}{m.group(4)}{m.group(5)}{m.group(6)}{ending}"


def apply_visualsettings_edit(lines: list[str], edit: dict[str, Any]) -> None:
    key = edit.get("key")
    if not key:
        raise LucidVError(f"Edit visualsettings tanpa 'key': {edit}")
    if "value" not in edit:
        raise LucidVError(f"Edit visualsettings tanpa 'value': {edit}")
    new_value = value_to_str(edit["value"], timecycle=False)
    occurrence = edit.get("occurrence")

    matches: list[tuple[int, str, str]] = []
    for i, line in enumerate(lines):
        body, ending = split_ending(line)
        stripped = body.lstrip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        parts = body.split(None, 2)
        if parts and parts[0] == key:
            matches.append((i, body, ending))

    if not matches:
        raise LucidVError(f"Key visualsettings tidak ditemukan: {key}")
    if occurrence is None:
        if len(matches) > 1:
            raise LucidVError(
                f"Key {key} muncul {len(matches)} kali; tambahkan 'occurrence' (1..{len(matches)})"
            )
        chosen = matches
    else:
        if not isinstance(occurrence, int) or not 1 <= occurrence <= len(matches):
            raise LucidVError(
                f"Key {key}: occurrence={occurrence!r} tidak valid (ada {len(matches)} kemunculan)"
            )
        chosen = [matches[occurrence - 1]]

    for i, body, ending in chosen:
        m = re.match(r"^(\s*\S+\s+)(.*?)(\s*)$", body)
        if not m:
            raise LucidVError(f"Format baris tidak dikenali untuk key {key}: {body!r}")
        lines[i] = f"{m.group(1)}{new_value}{m.group(3)}{ending}"


def load_patches(through: str | None = None) -> list[tuple[Path, dict[str, Any]]]:
    if not PATCH_DIR.exists():
        patches: list[tuple[Path, dict[str, Any]]] = []
    else:
        patches = []
        seen_ids: set[str] = set()
        for path in sorted(PATCH_DIR.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            pid = data.get("id")
            if not pid:
                raise LucidVError(f"Patch tanpa 'id': {path}")
            if pid in seen_ids:
                raise LucidVError(f"ID patch ganda: {pid}")
            seen_ids.add(pid)
            if not isinstance(data.get("edits"), list):
                raise LucidVError(f"Patch {pid}: 'edits' harus list")
            patches.append((path, data))
    if through is not None:
        ids = [data["id"] for _, data in patches]
        if through not in ids:
            raise LucidVError(f"Iterasi tidak dikenal: {through}. Tersedia: {', '.join(ids) or '(belum ada)'}")
        cutoff = ids.index(through)
        patches = patches[: cutoff + 1]
    return patches


def build_all(through: str | None = None, *, quiet: bool = False) -> dict[str, dict[str, Any]]:
    targets = load_targets()
    patches = load_patches(through)
    by_file: dict[str, list[dict[str, Any]]] = {t["path"]: [] for t in targets}
    for _, patch in patches:
        for edit in patch["edits"]:
            rel = edit.get("file")
            if not rel:
                raise LucidVError(f"Edit tanpa 'file' di patch {patch['id']}: {edit}")
            if rel in by_file:
                matched = [rel]
            elif any(ch in rel for ch in "*?["):
                matched = [p for p in by_file if fnmatch.fnmatchcase(p, rel)]
            else:
                matched = []
            if not matched:
                raise LucidVError(
                    f"Patch {patch['id']} menyentuh file di luar targets.json: {rel}"
                )
            excluded = edit.get("exclude") or []
            if not isinstance(excluded, list):
                raise LucidVError(
                    f"Patch {patch['id']}: 'exclude' harus list path/glob: {edit}"
                )
            for target_path in matched:
                if any(fnmatch.fnmatchcase(target_path, pattern) for pattern in excluded):
                    continue
                by_file[target_path].append(edit)

    summary: dict[str, dict[str, Any]] = {}
    for target in targets:
        rel = target["path"]
        vanilla = vanilla_path(target)
        if not vanilla.exists():
            raise LucidVError(f"File vanilla tidak ada: {vanilla}\nJalankan: python3 scripts/extract_vanilla.py")
        out = src_path(target)
        edits = by_file[rel]
        if not edits:
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(vanilla, out)
        else:
            lines = read_lines(vanilla)
            for edit in edits:
                if target["kind"] == "timecycle":
                    apply_timecycle_edit(lines, edit)
                elif target["kind"] == "timecycle_mods":
                    apply_tcmods_edit(lines, edit)
                elif target["kind"] == "visualsettings":
                    apply_visualsettings_edit(lines, edit)
                else:
                    raise LucidVError(f"Kind target tidak dikenal: {target['kind']}")
            write_lines(out, lines)
        same = sha256_file(out) == sha256_file(vanilla)
        summary[rel] = {
            "sha256": sha256_file(out),
            "vanilla_sha256": sha256_file(vanilla),
            "modified": not same,
        }
        if not quiet:
            label = "sama dengan vanilla" if same else "BERUBAH dari vanilla"
            print(f"src/{rel}: {summary[rel]['sha256'][:12]}… ({label})")
    return summary


def create_checkpoint(label: str) -> Path:
    game = game_dir()
    mods = game / "mods"
    if not mods.exists():
        raise LucidVError(f"Folder mods tidak ditemukan: {mods}")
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
    """Ambil isi efektif dari mods (overlay) atau root. Return (data, sumber, pesan)."""
    game = game_dir()
    for prefix, label in (("mods/", "mods overlay"), ("", "root (tanpa overlay)")):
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
    return None, "tidak ditemukan", "gagal ekstrak dari mods maupun root"


def tempfile_tempdir():
    import tempfile

    return tempfile.TemporaryDirectory(prefix="lucidv-verify-")


def list_deep_changes() -> list[str]:
    proc = run(
        ["openrage-cli", "mods", "--changes", "--deep", "--game", str(game_dir())],
        check=False,
        timeout=180,
    )
    if proc.returncode != 0:
        return []
    out = []
    for line in (proc.stdout or "").splitlines():
        if re.match(r"^\s*\[\d+/\d+\]", line):
            continue
        if VISUAL_PATTERN.search(line):
            out.append(line.rstrip())
    return out
