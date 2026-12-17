#!/usr/bin/env python3
"""Verifikasi hash file efektif di mods/root terhadap `src/` dan vanilla."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lucidv_lib as lib


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", action="append", metavar="REL", help="Hanya target rel tertentu (bisa berulang)")
    parser.add_argument("--skip-archive-verify", action="store_true", help="Lewati openrage-cli verify archive")
    parser.add_argument("--changes", action="store_true", default=True, help="Tampilkan perubahan visual dari mods --changes --deep")
    args = parser.parse_args()

    try:
        targets = lib.select_targets(lib.load_targets(), args.only)
    except lib.LucidVError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    failures = 0
    print(f"{'target':58} {'src':14} {'terpasang':14} {'status'}")
    print("-" * 110)
    for target in targets:
        src = lib.src_path(target)
        vanilla = lib.vanilla_path(target)
        if not src.exists():
            print(f"{target['path']:58} {'(belum ada)':14} {'-':14} ERROR src belum dibuild")
            failures += 1
            continue
        src_hash = lib.sha256_file(src)
        vanilla_hash = lib.sha256_file(vanilla)
        data, source_label, _msg = lib.extract_effective(target)
        src_tag = "src" if src_hash != vanilla_hash else "src=vanilla"
        if data is None:
            print(f"{target['path']:58} {src_tag:14} {'-':14} MISSING ({source_label})")
            failures += 1
            continue
        installed_hash = lib.sha256_bytes(data)
        if installed_hash == src_hash:
            status = "OK (sesuai src)"
        elif installed_hash == vanilla_hash:
            status = "VANILLA (src belum terpasang)"
        else:
            status = "MISMATCH"
            failures += 1
        print(
            f"{target['path']:58} {src_tag:14} {installed_hash[:12] + '…':14} "
            f"{status} [{source_label}]"
        )

    if not args.skip_archive_verify:
        rpf = lib.game_dir() / "mods" / "update" / "update.rpf"
        if rpf.exists():
            proc = lib.run(
                ["openrage-cli", "verify", str(rpf)],
                check=False,
                timeout=180,
            )
            tail = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
            if proc.returncode != 0:
                failures += 1
                print("Archive verify GAGAL:")
                print("\n".join(tail[-5:]))
                print((proc.stderr or "").strip())
            else:
                print("Archive verify: " + (tail[-1] if tail else "OK"))
        else:
            print(f"Archive verify dilewati: {rpf} tidak ada")

    changes = lib.list_deep_changes()
    print("Perubahan konten visual di mods (--changes --deep):")
    if changes:
        for line in changes:
            print("  " + line)
    else:
        print("  (tidak ada yang cocok dengan filter visual)")

    if failures:
        print(f"HASIL: {failures} masalah ditemukan")
        return 1
    print("HASIL: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
