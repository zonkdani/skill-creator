# Analysis Guide — Codebase Intelligence

Detail yang dimuat sesuai kebutuhan saat menganalisis codebase.

## Indeks

- Setiap berkas Python di-hash dengan SHA-256. Jika hash tidak berubah saat
  index dijalankan ulang, data lama dipakai (indexing inkremental).
- Simbol: `function`, `method`, dan `class` dengan nama terkualifikasi
  (`Class.method`), nomor baris awal/akhir, dan penanda `async`.
- Impor: `module`, daftar nama yang diimpor, `level` (untuk impor relatif),
  dan nomor baris.

## Grafik dependensi

- Sisi `A -> B` berarti `A` mengimpor `B` (terresolusi ke berkas di repo).
- Impor relatif (`from . import x`, `from ..pkg import y`) di-resolve relatif
  terhadap direktori berkas pengimpor.
- Impor stdlib dan paket eksternal tidak dianggap sisi internal; impor
  non-stdlib yang tak teresolusi dicatat di `external`.
- Dependensi terbalik: `reverse[B]` = daftar berkas yang mengimpor `B`.
- Siklus terdeteksi via Strongly Connected Components (Tarjan). Siklus berarti
  refactor harus memutus salah satu sisi.

## Analisis dampak

- **Blast radius** = semua dependen transitif dari berkas yang berubah.
- **Tes terkait** = berkas tes yang mengimpor modul target atau yang namanya
  cocok `test_<stem>` / `<stem>_test`.
- **Ranking** = berkas dengan blast radius terbesar diprioritaskan.

## Pemilihan konteks

- Skor relevansi: kecocokan nama simbol (bobot tertinggi), kecocokan path,
  kecocokan nama modul impor.
- Prioritas muat: berkas berubah > berkas terdampak > tes terkait > kecocokan
  query > fallback entry-point.
- Anggaran token dihitung kira-kira 4 karakter per token; berkas yang melewati
  anggaran dilewati kecuali bundle masih kosong.

## Batas

- Hanya berkas `.py` yang dianalisis.
- Analisis statis; tidak ada eksekusi kode, tidak ada pemanggilan API.
