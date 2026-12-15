# Testing Guide — Test-Driven Development

Panduan siklus TDD dan integritas tes.

## RED

- Tentukan perilaku yang diharapkan secara eksplisit.
- Tulis tes yang meaningful dan gagal **untuk alasan yang dimaksud** (bukan
  karena impor rusak atau nama salah).
- Konfirmasi `tests_run > 0` dan ada failure/error. **0 tes bukan RED yang valid.**

## GREEN

- Implementasi terkecil yang benar.
- Jalankan tes yang sama: semua lulus, `tests_run > 0`.
- Verifikasi fungsionalitas lama tetap berjalan (regresi).

## REFACTOR

- Tingkatkan maintainability tanpa mengubah perilaku.
- Jalankan seluruh suite lagi; jumlah tes dan hasil harus preserved.

## Integritas tes (SHA-256)

- `snapshot` menyimpan hash SHA-256 tiap berkas tes.
- `compare` antar snapshot mendeteksi tes yang ditambah, dihapus, atau diubah.
- Pelemahan assertion dideteksi dengan membandingkan profil `assert*`
  (mis. `assertEqual` menurun atau diganti `assertTrue`).

## Deteksi

- **Missing**: tidak ada berkas tes yang mengacu nama modul.
- **Skipped**: decorator `@skip*` atau `self.skipTest(...)`.
- **Zero tests**: `result_analyzer` selalu menandai `tests_run == 0` sebagai
  `fail`, bukan sukses.
