# Debugging Strategy — Advanced Debugging

Panduan strategi saat mendiagnosis kegagalan dengan bukti.

## Prinsip utama

1. **Bukti sebelum klaim.** Hipotesis tidak pernah `confirmed` tanpa bukti
   eksplisit. Field `confirmed` default `False`.
2. **Dedup dulu.** Signature menormalkan angka/path/string sehingga kegagalan
   berulang dikenali dan tidak didiagnosis ulang dari nol.
3. **Frame proyek vs bukan proyek.** Frame yang berada di bawah root proyek
   ditandai `is_project=True` dan diprioritaskan sebagai kandidat akar penyebab.
4. **Reproduksi minimal.** Kurangi input sampai hanya bagian gagal yang tersisa
   sebelum mengubah kode.
5. **Riwayat mencegah perulangan.** Jika signature yang sama gagal beberapa kali
   tanpa sukses, ubah hipotesis; jangan ulangi perbaikan yang sama.

## Kategori dan petunjuk

| Kategori | Ciri | Petunjuk awal |
| --- | --- | --- |
| http_403 | Status 403 / forbidden | Periksa kredensial, token kedaluwarsa, scope izin |
| http_429 | Status 429 / rate limit | Backoff eksponensial, kurangi frekuensi |
| http_500 | Status 500 | Kumpulkan log server; kesalahan sisi server |
| http_502 | Status 502 | Periksa layanan hulu dan proxy |
| timeout | "timed out" / deadline | Naikkan batas waktu, periksa latensi |
| json_parse | JSONDecodeError | Validasi payload dan skema |
| dependency_conflict | ImportError / ModuleNotFoundError | Periksa versi dan environment |
| async_error | asyncio / coroutine / event loop | Pastikan await dan event loop benar |
| logic_error | AssertionError, KeyError, dll | Reproduksi minimal; bandingkan aktual vs harapan |

## Redaksi

Sebelum menyimpan atau menampilkan teks apa pun, jalankan `redact()` untuk
mengganti token, key, dan kredensial dengan placeholder. Jangan pernah mencetak
rahasia.
