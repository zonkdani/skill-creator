---
name: automated-code-review
description: >-
  Mesin review kualitas kode otomatis untuk perangkat lunak milik pengguna:
  analisis mutu berbasis AST (impor tidak terpakai, nesting berlebih, fungsi
  terlalu besar, penanganan exception, manajemen resource), estimasi cyclomatic
  complexity, deteksi kode duplikat, analisis diff git dan estimasi risiko
  regresi, serta laporan terprioritas dengan perbandingan sebelum/sesudah.
  Setiap temuan memuat file, baris, severity, penjelasan, bukti, dan koreksi,
  serta membedakan defect terkonfirmasi vs peringatan heuristik.
license: Apache-2.0
compatibility: >-
  Python 3.10+ standard library only. Analisis statis; tidak mengeksekusi kode,
  tidak ada subprocess, tidak ada jaringan.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Automated Code Review

Review kualitas kode otomatis berbasis AST. Tidak pernah mengeksekusi kode
yang direview.

## Cara pakai

```sh
python3 scripts/static_analyzer.py src/ --json
python3 scripts/complexity.py src/ --threshold 10 --json
python3 scripts/duplicate_detector.py src/ --min-lines 6 --json
python3 scripts/diff_reviewer.py change.diff --json
python3 scripts/quality_report.py review src/ --out report.json
python3 scripts/quality_report.py compare before.json after.json --json
```

## Modul

- `static_analyzer.py` — impor tak terpakai, nesting berlebih, fungsi terlalu
  besar, exception handling (bare except, swallow), resource management,
  maintainability.
- `complexity.py` — cyclomatic complexity per fungsi (McCabe via AST).
- `duplicate_detector.py` — deteksi blok duplikat (dalam & lintas berkas)
  via hash AST yang dinormalisasi.
- `diff_reviewer.py` — parsing unified diff, pola baris berisiko, estimasi
  risiko regresi.
- `quality_report.py` — agregasi temuan, prioritas, rekomendasi, dan
  perbandingan sebelum/sesudah.

## Format temuan

Setiap temuan: `file`, `line`, `severity` (critical/high/medium/low/info),
`kind` (`confirmed` = defect pasti, `heuristic` = peringatan), `category`,
`explanation`, `evidence`, `correction`.

## Catatan

- `diff_reviewer.py` membaca teks diff dari berkas atau stdin (`-`), tanpa git
  subprocess.
- Rujuk [panduan review](references/review-guide.md).

## Uji

```sh
python3 -B -m unittest discover -s tests -v
```
