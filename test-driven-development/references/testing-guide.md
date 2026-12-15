# Testing Guide — Test-Driven Development

Panduan siklus TDD dan integritas tes.

## RED

- Tentukan perilaku yang diharapkan secara eksplisit.
- Tulis tes yang meaningful dan gagal **untuk alasan yang dimaksud** (bukan
  karena impor rusak atau nama salah).
- Konfirmasi `tests_run > 0` dan ada failure/error. **0 tes bukan RED yang valid.**
- RED otomatis mengambil snapshot baseline berkas tes. Untuk fase GREEN/
  REFACTOR yang dijalankan terpisah, simpan dengan `--baseline-out snap.json`.

## GREEN

- Implementasi terkecil yang benar.
- Jalankan tes yang sama: semua lulus, `passed > 0`.
- `--baseline snap.json` **wajib**: tanpa baseline GREEN gagal (fail closed)
  walaupun semua tes lulus. Integritas bukan lagi opt-in.
- Verifikasi fungsionalitas lama tetap berjalan (regresi).

## REFACTOR

- Tingkatkan maintainability tanpa mengubah perilaku.
- Jalankan seluruh suite lagi; jumlah tes dan hasil harus preserved.

## Integritas tes (SHA-256)

- `snapshot` menyimpan hash SHA-256, profil assertion, dan fingerprint tiap
  assertion untuk tiap berkas tes.
- `compare` antar snapshot mendeteksi tes yang ditambah, dihapus, atau diubah,
  dan GAGAL (`integrity_ok: false`, exit 1) bila berkas tes hilang atau
  assertion dihapus/dilemahkan/diubah — termasuk mengubah nilai yang
  diharapkan. Menambah tes/assertion tetap lolos. Snapshot lama yang hanya
  berisi hash: berkas yang berubah tidak bisa diverifikasi dan menggagalkan
  integritas (fail closed); ambil snapshot baru.
- `tdd_workflow.py green/refactor --baseline snap.json` menegakkan integritas
  yang sama di dalam fase GREEN/REFACTOR; `cycle` memakai baseline otomatis
  dari RED-nya (atau `--baseline` eksplisit bila diberikan).

## Eksekusi tes: subprocess + timeout, hanya kode tepercaya

- Suite dijalankan di subprocess terisolasi dengan timeout keras (bawaan
  120 detik, `--timeout` untuk mengubah). Timeout membunuh seluruh process
  group anak dan hasilnya **gagal**, bukan menggantung selamanya.
- Isolasi ini membatasi hang dan pencemaran proses induk, **bukan sandbox
  keamanan**: menjalankan tes tetap mengeksekusi kode proyek. **Hanya
  jalankan tes dari kode tepercaya** yang sudah direview.

## Deteksi

- **Missing**: tidak ada berkas tes yang mengacu nama modul.
- **Skipped**: decorator `@skip*` atau `self.skipTest(...)`.
- **Zero tests / all skipped**: `result_analyzer` selalu menandai
  `tests_run == 0` maupun run dengan `passed == 0` (semua di-skip) sebagai
  `fail`, bukan sukses.
