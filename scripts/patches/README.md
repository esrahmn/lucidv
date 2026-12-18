# Format patch iterasi

Satu file JSON = satu iterasi. Nama file diurutkan alfabetis, mis.
`iter-001.json`, `iter-002.json`, dst. Semua nilai diubah dari baseline
vanilla; `src/` dibangun ulang oleh `scripts/build_src.py`.

```json
{
  "id": "iter-001",
  "description": "Ringkasan singkat perubahan",
  "edits": [
    {
      "file": "common/data/timecycle/w_extrasunny.xml",
      "tag": "postfx_exposure",
      "region": "BOTH",
      "samples": {"all": 0.05}
    },
    {
      "file": "common/data/timecycle/w_clear.xml",
      "tag": "postfx_correct_col_r",
      "region": "GLOBAL",
      "samples": {"4": 1.01, "5": 1.01}
    },
    {
      "file": "common/data/visualsettings.dat",
      "key": "misc.BloomIntensityClamp.HD",
      "value": "10"
    }
  ]
}
```

Aturan edit:

- `file` harus ada di `scripts/targets.json`, atau berupa glob seperti
  `common/data/timecycle/w_*.xml` yang cocok dengan target di manifest.
- `exclude` opsional (list path/glob) untuk melewati file tertentu dari
  hasil glob `file`, mis. edit massal dengan faktor khusus per cuaca.
- **Timecycle XML** (`w_*.xml`):
  - `tag`: nama elemen tanpa kurung siku, mis. `postfx_exposure`.
  - `region`: `GLOBAL`, `URBAN`, atau `BOTH` (default `BOTH`).
  - `op`: `"set"` (default) menimpa nilai; `"scale"` mengalikan nilai lama
    dengan faktor di `samples` (cocok untuk edit massal yang menjaga
    perbedaan antar-cuaca).
  - `samples`: `{"all": angka}` untuk semua 13 sampel, dan/atau indeks
    `0`–`12` sebagai key string (overrides diterapkan setelah `all`).
  - `min` / `max` opsional untuk clamp hasil (dipakai pada `op: scale`).
  - Nilai angka (mode `set`) ditulis dengan 4 desimal; string ditulis apa
    adanya. Mode `scale` selalu memformat 4 desimal.
- **Timecycle modifiers** (`timecycle_mods_*.xml`):
  - `modifier`: nama `<modifier name="...">`.
  - `tag`: nama elemen di dalam modifier, mis. `fog_density`.
  - `value`: angka pengganti nilai pertama (ditulis 3 desimal seperti file
    aslinya). Nilai kedua (bobot) yang sudah ada di file dipertahankan apa
    adanya.
- **visualsettings.dat**:
  - `key` dan `value`. `value` string ditulis apa adanya; angka dikonversi
    via `str()`.
  - Kalau key muncul lebih dari sekali, wajib tambah `"occurrence": 1`
    (atau `2`, dst., urut dari atas file).
- Patch diterapkan berurutan; kalau dua iterasi menyentuh parameter sama,
  iterasi belakangan menang.
- Patch yang sudah tidak dipertahankan (superseded) dipindah ke
  `scripts/patches/superseded/` dan tidak dimuat oleh `build_src.py` /
  `install.py`. Riwayatnya tetap ada di folder itu dan di Git.
