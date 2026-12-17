# LucidV

Mod grafis ringan untuk GTA V Legacy (build `1.0.3788.0`) yang berfokus pada
tampilan bersih, jernih, natural, dan *punchy* tanpa membebani iGPU.

Status: **Tahap 0 selesai**; Tahap 1 — setup tooling selesai, siap `iter-001`
(fondasi tonemap & warna).

## Struktur

- `vanilla/` — ekstrak asli dari archive ROOT game (read-only, tidak di-commit).
- `src/` — file hasil edit dengan struktur folder sama seperti di dalam RPF
  (dibangun ulang dari vanilla + patch di `scripts/patches/`).
- `scripts/` — skrip Python idempotent (ekstrak, patch, install, verify, rollback).
- `docs/` — catatan parameter, referensi teknis, dan ringkasan tiap tahap.
- `screenshots/` — screenshot tes in-game lokal (di-ignore, tidak di-commit).

## Prasyarat

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage`, `openrage-cli`, `python3`.
- Environment variable `GTAV_PATH` (opsional; default Steam path). Di fish:
  `set -gx GTAV_PATH /path/ke/Grand Theft Auto V`.

## Ekstrak vanilla

```fish
python3 scripts/extract_vanilla.py
```

Skrip membaca `$GTAV_PATH/update/update.rpf` dan `$GTAV_PATH/common.rpf`,
bukan archive di `mods/`.

## Alur kerja edit & pasang

Perubahan nilai didefinisikan sebagai patch JSON per iterasi di
`scripts/patches/` (format: `scripts/patches/README.md`). `src/` selalu
dibangun ulang dari `vanilla/` + patch, jadi idempotent.

```fish
python3 scripts/build_src.py            # vanilla + patch -> src/
python3 scripts/install.py              # checkpoint + put ke mods + verify
python3 scripts/verify.py               # cek hash efektif + integritas archive
python3 scripts/rollback.py             # balik ke vanilla (satu perintah)
python3 scripts/install.py --through iter-001   # bandingkan dengan iterasi lama
python3 scripts/install.py              # kembali ke state terbaru
```

`install.py` dan `rollback.py` otomatis membuat checkpoint di
`~/gtav-checkpoints/`. Hanya target di `scripts/targets.json` yang disentuh;
`mods/update/update.rpf` tidak pernah ditimpa utuh.

Catatan: `~/gtav-tools/rpftool` belum dipakai karena butuh runtime .NET 10;
injeksi memakai `openrage-cli put`.
