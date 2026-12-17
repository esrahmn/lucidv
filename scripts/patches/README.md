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

- `file` harus ada di `scripts/targets.json`.
- **Timecycle XML** (`w_*.xml`):
  - `tag`: nama elemen tanpa kurung siku, mis. `postfx_exposure`.
  - `region`: `GLOBAL`, `URBAN`, atau `BOTH` (default `BOTH`).
  - `samples`: `{"all": nilai}` untuk semua 13 sampel, dan/atau indeks
    `0`–`12` sebagai key string (overrides diterapkan setelah `all`).
  - Nilai angka ditulis dengan 4 desimal; string ditulis apa adanya.
- **visualsettings.dat**:
  - `key` dan `value`. `value` string ditulis apa adanya; angka dikonversi
    via `str()`.
  - Kalau key muncul lebih dari sekali, wajib tambah `"occurrence": 1`
    (atau `2`, dst., urut dari atas file).
- Patch diterapkan berurutan; kalau dua iterasi menyentuh parameter sama,
  iterasi belakangan menang.
