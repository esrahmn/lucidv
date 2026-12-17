# LucidV

Mod grafis ringan untuk GTA V Legacy (build `1.0.3788.0`) yang berfokus pada
tampilan bersih, jernih, natural, dan *punchy* tanpa membebani iGPU.

Status: **Tahap 0 — setup dan ekstraksi**.

## Struktur

- `vanilla/` — ekstrak asli dari archive ROOT game (read-only, tidak di-commit).
- `src/` — file hasil edit dengan struktur folder sama seperti di dalam RPF.
- `scripts/` — skrip Python idempotent (ekstrak, patch, install, verify).
- `docs/` — catatan parameter dan referensi teknis.

## Prasyarat

- GTA V Legacy via Steam/Proton, build `1.0.3788.0`.
- `rage`, `openrage-cli`, `python3`, dan `~/gtav-tools/rpftool` (untuk injeksi).
- Environment variable `GTAV_PATH` (opsional; default Steam path).

## Ekstrak vanilla

```fish
python3 scripts/extract_vanilla.py
```

Skrip membaca `$GTAV_PATH/update/update.rpf` dan `$GTAV_PATH/common.rpf`,
bukan archive di `mods/`.

## Instalasi / pencabutan

Belum tersedia — akan diisi setelah Tahap 0 disetujui dan skrip
patch/install/verify dibuat.
