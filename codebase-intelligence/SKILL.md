---
name: codebase-intelligence
description: >-
  Analisis statis codebase agar Muse memahami proyek Python yang belum dikenal
  sebelum mengubahnya: struktur direktori, indeks simbol AST, grafik dependensi
  dan dependensi terbalik, deteksi siklus, pencarian simbol lintas file, analisis
  dampak perubahan, penemuan tes terkait, indeksing inkremental berbasis hash,
  pemilihan konteks untuk repo besar, serta laporan JSON dan manusiawi. Tidak
  pernah mengeksekusi kode yang dianalisis.
license: Apache-2.0
compatibility: >-
  Python 3.10+ standard library only. Tidak ada dependensi eksternal, tidak
  ada akses jaringan, tidak mengeksekusi kode proyek yang dianalisis.
metadata:
  author: vibe-code
  version: "1.0.0"
---

# Codebase Intelligence

Mesin analisis statis untuk memahami proyek perangkat lunak yang belum dikenal
sebelum memodifikasinya. Semua analisis memakai `ast` dan berkas; **jangan pernah
menjalankan kode proyek yang dianalisis**.

## Cara pakai

Jalankan dari direktori skill ini. Gunakan argumen terpisah saat dipanggil via CLI.

```sh
python3 scripts/indexer.py index /path/to/repo
python3 scripts/indexer.py index /path/to/repo --max-file-size 1048576
python3 scripts/indexer.py search /path/to/repo calculate_total --json
python3 scripts/indexer.py report /path/to/repo
python3 scripts/dependency_graph.py build /path/to/repo
python3 scripts/dependency_graph.py cycles /path/to/repo --json
python3 scripts/impact_analysis.py /path/to/repo pkg/pricing.py --json
python3 scripts/context_builder.py /path/to/repo --query pricing --changed pkg/pricing.py --budget 4000
```

## Alur kerja

1. **Index** — `scripts/indexer.py index <root>` membangun `.codebase_index.json`
   berisi hash SHA-256 tiap berkas, simbol (fungsi, class, method dengan nomor
   baris), dan impor. Mode inkremental otomatis memakai hash lama untuk berkas yang
   tidak berubah.
2. **Grafik dependensi** — `scripts/dependency_graph.py` menerjemahkan impor
   menjadi sisi antar berkas, membangun dependensi terbalik, dan mendeteksi
   siklus (SCC Tarjan).
3. **Dampak perubahan** — `scripts/impact_analysis.py` menghitung blast radius
   (dependen transitif) dari berkas yang berubah dan menemukan tes terkait.
4. **Konteks** — `scripts/context_builder.py` memilih berkas relevan untuk
   sebuah query/perubahan dalam batas anggaran token.

## Catatan

- Keluaran CLI tersedia dalam format manusiawi dan `--json`.
- Berkas yang rusak (SyntaxError) dilaporkan sebagai `parse_error`, tidak
  menghentikan proses.
- Berkas Python yang lebih besar dari batas ukuran (bawaan **1 MiB** =
  1.048.576 byte, dapat diubah dengan `--max-file-size`) **dilewati tanpa
  dibaca/dihash** dan dilaporkan sebagai `skipped` dengan `skip_reason`;
  ringkasan menampilkan jumlah `skipped oversized`. Naikkan batas hanya bila
  berkas raksasa itu memang perlu diindeks.
- Abaikan direktori umum (`__pycache__`, `node_modules`, `.git`, dll).
- Rujuk [panduan analisis](references/analysis-guide.md) untuk detail.

## Uji

```sh
python3 -B -m unittest discover -s tests -v
```
