# Review Guide — Automated Code Review

Panduan pemakaian mesin review dan cara membaca temuan.

## Jenis temuan

- **confirmed (defect pasti)**: contoh `bare except:`, `except ...: pass` yang
  menelan error, kesalahan sintaks. Ini adalah defect yang hampir pasti salah.
- **heuristic (peringatan)**: impor tak terpakai (bisa jadi side-effect),
  nesting berlebih, fungsi besar, kompleksitas tinggi, kode duplikat, open()
  tanpa `with`. Perlu verifikasi manusia.

## Severity

`critical` > `high` > `medium` > `low` > `info`. Laporan diurutkan menurut
severity lalu lokasi.

## Checklist per kategori

| Kategori | Arti | Koreksi umum |
| --- | --- | --- |
| unused-import | impor tidak dipakai | hapus / jadikan eksplisit |
| excessive-nesting | nesting > 4 | ekstrak ke helper |
| oversized-function | fungsi > 60 baris | pecah fungsi |
| bare-except | `except:` tanpa tipe | tangkap tipe spesifik |
| swallowed-exception | exception ditelan | log / propagasi |
| broad-except | `except Exception` terlalu luas | perkecualkan tipe spesifik |
| resource-management | `open()` tanpa `with` | gunakan context manager |
| high-complexity | cyclomatic > threshold | kurangi percabangan |
| duplicate-code | blok duplikat | ekstrak fungsi bersama |
| long-line | baris > 120 | pecah baris |

## Analisis diff

- `diff_reviewer.py` mem-parse unified diff dari berkas/stdin.
- Risiko regresi dihitung dari jumlah berkas sumber yang berubah, jumlah baris
  tambah, dan ada/tidaknya perubahan tes.

## Perbandingan sebelum/sesudah

`quality_report.py compare before.json after.json` menunjukkan delta jumlah
temuan per severity dan apakah kualitas membaik.
