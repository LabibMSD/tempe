# Tempe Forecast — FTS Cheng

Aplikasi web untuk mencatat penjualan harian dan membuat peramalan menggunakan
Fuzzy Time Series metode Cheng. Data penjualan, parameter, hasil peramalan, dan
evaluasi disimpan permanen di SQLite.

## Menjalankan aplikasi

Disarankan menggunakan Python 3.10 atau lebih baru.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Buka `http://127.0.0.1:5000`. Database otomatis dibuat di `data/tempe.db`.
Aplikasi mulai dengan database kosong agar tidak mencampur data contoh dengan
catatan toko. Tambahkan atau impor data historis untuk memulai. Untuk memakai
lokasi database lain, atur variabel `DATABASE_PATH` sebelum menjalankan aplikasi.

## Alur penggunaan

1. Masukkan data harian lewat menu **Data penjualan** atau unggah CSV/XLSX.
2. Pada menu **Peramalan**, tentukan jumlah hari uji dan parameter D1/D2.
   Mode dinamis mencoba kombinasi D1/D2 dari 1–10 berdasarkan MAPE data latih.
3. Hasil, MAPE latih/uji, dan evaluasi tersimpan di **Histori peramalan**.
4. Tinjau detail serta perbandingan parameter pada **Evaluasi akurasi**.

CSV dan Excel menggunakan dua kolom: `tanggal` dan `jumlah_terjual`.
Tanggal yang didukung: `YYYY-MM-DD` dan `DD/MM/YYYY`. Jumlah penjualan harus
bilangan bulat positif. Pada mode tambah, tanggal yang sudah ada akan diperbarui.
Workbook hasil olah data dengan sheet `FUZZIFIKASI` juga didukung; aplikasi
mengambil kolom `Tanggal` dan `Data Aktual` dari sheet tersebut.

## Struktur database

- `data_penjualan`: data aktual, satu baris per tanggal.
- `parameter_sistem`: parameter untuk setiap proses peramalan.
- `hasil_peramalan`: hasil prediksi per tanggal dan nilai APE.
- `evaluasi_akurasi`: MAPE latih/uji dan kategori akurasi untuk setiap proses.

SQLite cocok untuk aplikasi lokal atau penggunaan satu toko. Jika aplikasi
nantinya dipakai banyak pengguna secara bersamaan atau dipublikasikan sebagai
layanan, PostgreSQL dapat menggantikan SQLite.

## Menjalankan pengujian

```bash
python -m unittest discover -s tests -v
```
