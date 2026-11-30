# NewTariffBook

Ekstraksi buku tarif rumah sakit (PDF) → JSON → Excel lebar → Excel format panjang (normalized).

## Cara menjalankan

```bash
pip install pymupdf openpyxl pandas
python run_all.py            # semua PDF
python run_all.py siloam     # hanya PDF yang path-nya mengandung "siloam"
```

Hasil per PDF ada di folder `output/` milik masing-masing RS:

| File | Isi |
|---|---|
| `<nama>.json` | output parser (skema: `hospital, file, page, section, sales_item_type, item_code, item_name, prices, raw_price_text, remarks`; Mayapada + `golongan`) |
| `<nama>.xlsx` | format lebar (1 kolom per kelas kamar), dibuat oleh converter milik RS (`convert_*_to_xlsx.py` / `jsontoexcel.py`) |
| `<nama>_normalized.xlsx` | format panjang `kategori_harga | nama_layanan | kelas_kamar | tarif`, aturan sama dengan `normalize_tarifUpdate3.py` |

## Parser yang dipakai

| RS | PDF | Parser | Harga terbaca / harga terlihat di PDF |
|---|---|---|---|
| Primaya | Semarang | `Primaya Hospital/parser/primaya_parserv30.py` | 17.768 / 17.815 |
| Siloam | Bangka Belitung | `Siloam Hospitals/parser/siloam_parserv27.py` | 29.318 / 29.319 |
| Siloam | Banjarmasin | 〃 | 25.307 (hal. 31-44 angka tanpa titik ribuan) |
| Siloam | Surabaya | 〃 | 25.608 / 25.640 (hal. 70 = halaman ketentuan, dilewati) |
| Siloam | Sriwijaya Palembang | 〃 | 31.614 / 31.619 |
| Mayapada | Bandung | `Mayapada Hospital/parser/mayapada_parserv7.py` | 26.054 / 26.051 (+2.111 tindakan daftar golongan) |
| Mayapada | Surabaya | 〃 | 18.438 / 18.438 (+1.838 tindakan daftar golongan) |
| Eka | Pluit | `Eka Hospital/eka/eka_parser_v9.py` | 11.467 / 11.526 (v8: 954) |
| Premier | Jatinegara | `Premier/parser/premier_jatinegara_parserv1.py` | 5.111 / 5.153 (sisanya tarif rentang & catatan) |

- `primaya_parserv30.py` = v29 + 3 perbaikan (judul panjang menelan kolom "III", nomor halaman
  & blok tanda tangan "Semarang, 1 Januari 2026 … Direktur" menempel ke nama item).
- Siloam v27, Mayapada v7, Eka v9, Premier v1 memakai engine bersama `common/tariff_engine.py`
  (deteksi header multi-baris, halaman lanjutan tanpa header, nama wrap, kode/nomor urut,
  judul grup → `sales_item_type`, tarif rentang → 0 + teks di nama, induk bernomor → prefix nama).
  v26 (Siloam) dan v6 (Mayapada) tetap ada; pada PDF baru ini keduanya kehilangan banyak baris.

## Tidak dikerjakan

Folder `Mitra Keluarga`, `Siloam Hospitals/gambar` (Mampang), dan PDF yang perlu OCR.
Catatan: 23 nama item di Mayapada Bandung (hal. 62, 68, 70, 98, 100, 103) memakai font tanpa
pemetaan Unicode sehingga teksnya rusak — ditandai di `remarks` ("NAMA TIDAK TERBACA … perlu OCR"),
harganya tetap terbaca.
