---
name: advanced-debugging
description: >-
  Sistem debugging berbasis bukti: parsing traceback Python dan stack trace
  JavaScript/Node, klasifikasi exception (HTTP 403/429/500/502, timeout, JSON,
  konflik dependensi, async, logika), hipotesis akar penyebab dengan tingkat
  keyakinan, dedup signature kegagalan, perbandingan pola kegagalan, identifikasi
  frame proyek, rencana reproduksi minimal, rencana verifikasi regresi, riwayat
  debugging, deteksi perbaikan berulang yang gagal, dan redaksi informasi sensitif.
  Tidak pernah mengklaim akar penyebab terkonfirmasi tanpa bukti.
license: Apache-2.0
compatibility: >-
  Python 3.10+ standard library only. Tidak ada dependensi eksternal dan tidak
  ada akses jaringan.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Advanced Debugging

Sistem debugging berbasis bukti. Semua parsing berbasis teks; kode yang
mengalami kegagalan tidak pernah dieksekusi. **Jangan pernah mengklaim akar
penyebab terkonfirmasi tanpa bukti eksplisit.**

## Cara pakai

```sh
python3 scripts/trace_parser.py parse traceback.txt --root /path/to/repo --json
python3 scripts/error_classifier.py traceback.txt --json
python3 scripts/root_cause.py traceback.txt --root /path/to/repo --json
python3 scripts/failure_history.py record history.json <signature> logic_error failed --hypothesis "..."
python3 scripts/failure_history.py repeated history.json --threshold 2
python3 scripts/failure_history.py redact "teks dengan rahasia"
```

## Alur kerja

1. **Parse** — `trace_parser.py` mengubah traceback Python / stack trace JS menjadi
   frame terstruktur (file, line, function, kode, penanda frame proyek).
2. **Klasifikasi** — `error_classifier.py` menentukan kategori, label, signature
   SHA-256 untuk dedup, dan petunjuk awal.
3. **Hipotesis** — `root_cause.py` menghasilkan hipotesis dengan bukti dan
   `confidence` (low/medium/high). Field `confirmed` selalu `False` kecuali
   `confirm_hypothesis()` dipanggil dengan bukti eksplisit.
4. **Riwayat** — `failure_history.py` menyimpan percobaan, mendeteksi perbaikan
   berulang yang gagal untuk signature yang sama, dan meredaksi rahasia sebelum
   menyimpan.

## Kategori yang didukung

HTTP 403, 429, 500, 502 (dan status 4xx/5xx lain), timeout, JSON parse error,
konflik dependensi, async error, syntax error, dan logic error.

## Catatan

- Signature menormalkan angka, path, dan string agar dedup stabil.
- Semua keluaran tersedia sebagai JSON (`--json`) dan format manusiawi.
- Rujuk [strategi debugging](references/debugging-strategy.md).

## Uji

```sh
python3 -B -m unittest discover -s tests -v
```
