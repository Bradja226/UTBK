# Kelas Persiapan UTBK — PK & PM

Aplikasi Streamlit: halaman **Pendaftaran** (form + QRIS + upload bukti) dan **Admin** (dashboard, verifikasi, data, daftar peserta).

## Harga
| Paket | Harga | Pertemuan |
|---|---|---|
| PK saja | Rp20.000 | 4x |
| PM saja | Rp20.000 | 4x |
| PK + PM | Rp30.000 | 8x |

Ubah di dict `PAKET` dalam `app.py`. Nominal bayar = harga + kode unik 1–99 (supaya pembayaran ke QRIS yang sama mudah dicocokkan). Matikan dengan `PAKAI_KODE_UNIK = False`.

## Setup
1. Taruh gambar QRIS kamu sebagai `qris.png` di folder yang sama dengan `app.py`.
2. Push `app.py`, `requirements.txt`, `qris.png` ke GitHub → deploy di Streamlit Community Cloud.
3. Isi **Secrets** di Streamlit Cloud pakai contoh `secrets.toml.example`.

## Penyimpanan data
- **Google Sheets (disarankan)**: buat service account di Google Cloud, aktifkan Google Sheets API, share spreadsheet ke email service account (Editor), lalu isi `sheet_url` + `[gcp_service_account]` di secrets. Tab `pendaftar` dibuat otomatis.
- **Tanpa Sheets**: data tersimpan di `data/pendaftar.csv`. Di Streamlit Cloud file ini bisa hilang saat app restart/redeploy, jadi pakai hanya untuk uji coba.

## Jalankan di laptop
```
pip install -r requirements.txt
streamlit run app.py
```
