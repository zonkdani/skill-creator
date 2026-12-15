---
name: test-driven-development
description: >-
  Alur kerja Test-Driven Development (RED, GREEN, REFACTOR) untuk proyek Python:
  perencanaan tes unit dan kasus batas dari AST, pembuatan tes yang gagal dengan
  alasan yang benar, verifikasi hasil tes (0 tes tidak pernah dianggap sukses), analisis
  hasil tes, integritas tes berbasis SHA-256, deteksi tes yang hilang/dilewati
  dan pelemahan assertion, serta riwayat dan laporan terstruktur. Mendukung
  unittest offline tanpa koneksi.
license: Apache-2.0
compatibility: >-
  Python 3.10+ standard library only. Tes dijalankan in-process via unittest;
  tidak ada subprocess, tidak ada jaringan, tidak ada dependensi eksternal.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Test-Driven Development

Siklus TDD lengkap: **RED → GREEN → REFACTOR**, dijalankan dengan `unittest`
secara offline (in-process, tanpa subprocess).

## Cara pakai

```sh
python3 scripts/test_planner.py plan shop/pricing.py --json
python3 scripts/result_analyzer.py run tests/ --root . --json
python3 scripts/tdd_workflow.py cycle tests/ --root . --json
python3 scripts/tdd_workflow.py green tests/ --root . --baseline snap.json --json
python3 scripts/test_integrity.py snapshot . --out snap.json
python3 scripts/test_integrity.py compare old.json new.json --json
```

## Siklus

1. **RED** — `tdd_workflow.py red <tests>`: tes harus berjalan dan minimal satu
   gagal untuk alasan yang dimaksud. `tests_run == 0` **bukan** RED yang valid.
2. **GREEN** — `tdd_workflow.py green <tests>`: implementasi terkecil yang benar;
   minimal satu tes benar-benar lulus (`passed > 0`; semua tes di-skip adalah
   GAGAL, bukan sukses) dan tidak ada kegagalan/error. Dengan
   `--baseline snap.json`, GREEN juga gagal bila assertion dihapus/dilemahkan/
   diubah atau berkas tes hilang dibanding snapshot baseline.
3. **REFACTOR** — `tdd_workflow.py refactor <tests>`: perbaiki maintainability;
   perilaku dipertahankan (seluruh suite lulus, jumlah tes sama).

## Modul

- `test_planner.py` — rencana tes + kasus batas dari AST (tanpa eksekusi).
- `result_analyzer.py` — menjalankan dan menganalisis hasil unittest; 0 tes
  atau semua tes di-skip selalu gagal (`passed > 0` wajib untuk sukses).
- `test_integrity.py` — hash SHA-256 + profil/fingerprint assertion tiap berkas
  tes; `compare` GAGAL (exit 1) bila berkas tes hilang, assertion
  dihapus/dilemahkan/diubah, atau perubahan tidak bisa diverifikasi.
- `tdd_workflow.py` — orkestrasi siklus RED/GREEN/REFACTOR + laporan.

## Catatan

- Tidak ada `eval`/`exec`/subprocess; tes dimuat via `unittest` in-process.
- Rujuk [panduan pengujian](references/testing-guide.md).

## Uji

```sh
python3 -B -m unittest discover -s tests -v
```
