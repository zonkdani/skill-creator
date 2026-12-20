---
name: safe-refactoring
description: Gunakan untuk merencanakan rename variabel atau fungsi Python dengan AST, meninjau referensi dan konflik nama, memeriksa import lokal, serta membandingkan hasil unittest sebelum menulis satu file.
---

# Safe refactoring

Jalankan [CLI](scripts/refactor.py) dari folder skill dengan Python 3.12 dan pustaka standar. Pilih akar proyek kecil yang memuat modul dan direktori `tests/`. Gunakan path target relatif terhadap akar itu. Contoh berikut mengganti variabel lokal `result` milik fungsi `double` dalam `calc.py`.

## Tinjau dan terapkan

1. Mulai dengan simulasi. Tanpa opsi pun mode bawaan adalah `--dry-run`. Langkah ini menganalisis sumber tanpa mengimpor proyek atau menjalankan tes.

   ```sh
   python3 -B scripts/refactor.py rename /work/demo calc.py result total --scope double --dry-run
   ```

2. Periksa `edits`. Setiap entri berisi nomor baris mulai dari 1, kolom byte UTF-8 mulai dari 0, dan peran AST (`definition`, `store`, `load`, atau `del`). Tinjau baris terkait di sumber. Tanpa `--scope`, target berada di modul. Untuk variabel di fungsi bertingkat gunakan misalnya `--scope outer.inner`. Untuk mengganti nama fungsi itu sendiri pilih lingkup induknya.

3. Pada proyek tepercaya dengan tes offline, uji rencana tanpa mengganti file asli.

   ```sh
   python3 -B scripts/refactor.py rename /work/demo calc.py result total --scope double --check
   ```

4. Jika penulisan diminta dan hasil sesuai, ganti `PLAN_ID` dengan nilai `plan_id` yang ditinjau. Perintah ini menghitung ulang rencana, menjalankan kembali kedua suite, memeriksa ulang snapshot Python, lalu mengganti satu file secara atomik. Hentikan penulis lain selama proses. Jika muncul `stale_plan` atau `stale_project`, ulangi simulasi.

   ```sh
   python3 -B scripts/refactor.py rename /work/demo calc.py result total --scope double --apply PLAN_ID
   ```

Laporkan status JSON, jumlah edit dan angka tes yang benar-benar tersedia. Kode keluar 1 menandai kegagalan pemeriksaan. Hasil `dry_run` belum menguji perilaku. CLI menyembunyikan teks sumber, argumen, nama tes, pesan exception serta stdout dan stderr tes. Cara ini juga menyembunyikan token GitHub, Bearer, kunci API dan password yang muncul di sana. Jangan salin data sensitif dari sumber ke laporan.

## Pemeriksaan perilaku

Untuk dua pohon sumber terpisah dengan suite yang seharusnya sama, jalankan perintah berikut.

```sh
python3 -B scripts/refactor.py compare /work/sebelum /work/sesudah
```

- [Pemeriksa tes](scripts/verify.py) membandingkan AST file dalam direktori bernama `tests`, file berawalan `test`, dan file berakhiran `_test.py`. Perubahan AST tes diblokir meskipun jumlah assertion sama. Penurunan jumlah `assert`, pemanggilan metode `assert*` atau `fail` per file dan jenis juga diblokir. Penghapusan diketahui relatif terhadap versi awal. Pemeriksaan hitungan di luar file tes bisa melewatkan penggantian dengan jenis yang sama.
- Setiap versi dijalankan lewat discovery `unittest` di `tests/` pada salinan sementara file Python, dalam proses terpisah dengan batas 30 detik per versi. Suite kosong, semua skip, tanpa tes sukses, error, kegagalan, atau perbedaan daftar ID tes yang dimulai, lulus atau dilewati akan memblokir hasil. Versi kedua hanya berjalan bila versi pertama lolos.
- Gunakan hanya kode tepercaya. Proses tes dapat mengakses lingkungan, jaringan dan file lain dengan izin pengguna. Salinan sementara tidak mengisolasi efek samping. Tes yang lulus hanya memberi bukti untuk perilaku yang diuji. Tinjau pemanggil eksternal, refleksi, dan perubahan nama yang terlihat saat runtime secara manual.

## Batas analisis

- [Perencana AST](scripts/rename.py) mengubah posisi nama pada byte sumber dan membandingkan AST hasil dengan AST yang diharapkan. Mendukung variabel dan fungsi biasa atau async, termasuk referensi closure dan shadowing sederhana. Nama lama dan baru harus berupa identifier ASCII yang didukung. Nama bawaan, parameter sebagai target, alias import sebagai target, binding ambigu dan konflik penangkapan nama ditolak.
- Perencana menolak sejumlah konstruksi di seluruh file target, termasuk kelas, lambda, comprehension, `match`, `global`, `nonlocal`, `__all__` dan beberapa bentuk akses dinamis. Referensi berbasis string atau refleksi lain bisa terlewat. Untuk rename tingkat modul, kemunculan atribut senama di proyek diblokir meskipun objeknya mungkin berbeda. Referensi lintas file tidak ditulis ulang.
- [Pemeriksa proyek](scripts/project.py) membaca file `.py` UTF-8 tanpa BOM, melewati `.git` dan `__pycache__`, serta menolak symlink direktori dan file Python. Gunakan akar import sederhana tanpa dependensi pihak ketiga. Pemeriksaan mencakup modul lokal, import relatif dan nama lokal yang diimpor langsung. Import wildcard ditolak. Untuk pustaka standar hanya nama modul teratas yang diperiksa. Ekspor kondisional, siklus dan import dinamis memerlukan peninjauan tambahan.

## Uji skill secara offline

```sh
python3 -B scripts/refactor.py suite .
python3 -B -m unittest discover -s tests -v
```

Gunakan perintah pertama sebagai syarat kelulusan karena memeriksa suite kosong dan semua skip. Perintah kedua menampilkan rincian [tes regresi](tests/test_refactor.py) untuk diagnosis lokal.
