---
name: autonomous-developer
description: Build, debug, test and package software projects in Muse. Gunakan saat pengguna meminta membuat proyek, mengembangkan script, memperbaiki bug, melanjutkan pekerjaan coding atau mengirim hasil yang sudah diuji. Jalankan siklus implementasi hingga verifikasi dengan bukti yang bisa diperiksa.
compatibility: Python 3.8+ standard library for local text projects. Running reviewed tests requires subprocess support. No GitHub or model API required.
---

# Autonomous Developer

Kerjakan tugas sebagai pengembang. Tulis implementasi yang berfungsi dan tes yang bisa dijalankan. Muse mengambil keputusan desain serta menulis kode. Gunakan [develop.py](scripts/develop.py) untuk menyiapkan salinan, mengukur perubahan, memeriksa sintaks, menjalankan tes dan membuat arsip. Jawab dalam bahasa pengguna.

## Siklus kerja

1. Ringkas tujuan, masukan, keluaran dan syarat lulus dari permintaan pengguna. Cari bukti di proyek. Pilih asumsi sederhana yang dapat dibatalkan. Klarifikasi hanya bila ada pilihan penting yang belum bisa diputuskan dari konteks.
2. Siapkan ruang kerja dengan `start`. Untuk proyek baru, hilangkan opsi `--source`. Gunakan folder privat baru di luar proyek sumber dan instalasi skill. Jika pengguna meminta melanjutkan, baca `status` terlebih dahulu. Jangan memulai ulang proyek yang sama.
3. Baca konvensi yang ada. Untuk bug, buat kasus yang mereproduksinya sebelum memperbaiki kode. Untuk fitur baru, definisikan contoh normal, batas dan kondisi gagal. Tulis kode beserta tes di `work/`. Pertahankan antarmuka yang tidak diminta berubah. Tambahkan petunjuk penggunaan singkat pada proyek.
4. Jalankan pemeriksaan statis. Sebelum menjalankan tes, tinjau kode, impor, dependensi dan efek samping. Gunakan lingkungan terisolasi yang disediakan host untuk kode yang belum dipercaya. Direktori sementara dan pengurangan variabel lingkungan hanya membatasi efek samping biasa.
5. Perbaiki kegagalan berdasarkan bukti. Uji lagi perubahan kecil. Jika dua percobaan dengan penyebab dan hasil sama gagal, ubah hipotesis. Hentikan pengulangan tanpa bukti baru. Simpan keadaan terakhir dan laporkan hambatan yang spesifik.
6. Tinjau `changes.diff` dan daftar file di `report.json`. Cocokkan hasil dengan setiap kriteria di `plan.json`. Periksa penghapusan dan perubahan tak terkait. Jalankan ulang setelah perubahan apa pun. Ekspor ZIP baru tanpa menimpa keluaran lama.
7. Berikan hasil, cara menjalankan, ringkasan tes dan batas verifikasi. Jangan mengunggah, memasang global atau menerbitkan proyek kecuali pengguna meminta tindakan itu.

## Perintah

Jalankan dari folder skill. Gunakan argumen terpisah saat program memanggil CLI. Di bawah ini nama direktori contoh untuk tugas membuat parser. Untuk tugas nyata, sesuaikan dengan ruang kerja yang tersedia.

```sh
python3 scripts/develop.py start ../job-parser --goal "Parser respons HTTP" --accept "204 kosong diterima" --accept "200 rusak ditolak"
python3 scripts/develop.py status ../job-parser
```

Sesudah menulis implementasi dan `tests/test_parser.py` di `../job-parser/work/`, jalankan pemeriksaan berikut.

```sh
python3 scripts/develop.py check ../job-parser
python3 scripts/develop.py check ../job-parser --run-tests --timeout 30
python3 scripts/develop.py export ../job-parser --out ../parser.zip
```

Untuk proyek yang sudah ada, gunakan misalnya `start ../job-fix --source ../parser --goal "Perbaiki parser" --accept "Nilai 0 dipertahankan"`. Perubahan hanya terjadi pada salinan. Jika diminta memperbarui proyek asli, pastikan sumber masih cocok dengan versi awal, gabungkan perubahan yang relevan melalui editor host, lalu uji kembali.

## Menilai hasil

- `check` memeriksa sintaks Python dan JSON. Mode `--run-tests` menjalankan Python unittest dari `tests/test*.py` di salinan sementara. Jalankan tes yang sudah ditinjau saja. Tes yang semuanya dilewati atau tidak ditemukan tidak dapat meluluskan ekspor.
- Kode keluar 0 berarti perintah selesai. Periksa juga `status`. `static-only` belum meluluskan tes. Kode 1 berarti pemeriksaan gagal. Kode 2 berarti ada kendala masukan, izin atau kondisi kerja.
- Untuk bahasa lain, gunakan alat uji resmi proyek melalui host jika tersedia. Laporkan bukti terpisah. Ekspor tanpa verifikasi internal dengan `export ../job-parser --draft --out ../parser-draft.zip`. Pertahankan label draf.
- Batas salinan adalah 500 file teks UTF-8, 1 MiB per file dan 12 MiB total. Berkas rahasia, biner dan tautan simbolis ditolak. Folder cache, dependensi umum dan metadata Git dilewati. Untuk sumber lebih besar, kerjakan komponen yang relevan dan sebutkan cakupannya. Jangan menganggap ZIP sebagai cadangan penuh.
- Cek rahasia secara manual juga. Jangan memuat seluruh repo ke penyedia eksternal. Bila diminta review banyak model, gunakan multi-model-orchestrator untuk potongan yang disetujui. Tinjau saran dan uji implementasinya sendiri.
- Bila Python atau penyimpanan tidak tersedia, kerjakan bagian yang bisa dilakukan di host. Tandai bagian yang belum dijalankan.

Uji skill ini secara lokal dengan `python3 -B -m unittest discover -s tests -v`. Tes bawaan memakai proyek sementara.
