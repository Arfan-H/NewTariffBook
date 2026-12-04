# NewTariffBook

Ekstraksi buku tarif rumah sakit (PDF; MIKA: Excel) → JSON → Excel lebar → Excel format panjang (normalized).

## Cara menjalankan

```bash
pip install pymupdf openpyxl pandas
python run_all.py            # semua PDF
python run_all.py siloam     # hanya PDF yang path-nya mengandung "siloam"
```

Hasil per PDF ada di folder `output/` milik masing-masing RS:

| File | Isi |
|---|---|
| `<nama>.json` | output parser (skema: `hospital, file, page, section, sales_item_type, item_code, item_name, prices, raw_price_text, remarks`; item penggolongan + `golongan`) |
| `<nama>.xlsx` | format lebar (1 kolom per kelas kamar), dibuat oleh converter milik RS (`convert_*_to_xlsx.py` / `jsontoexcel.py`) |
| `<nama>_normalized.xlsx` | format panjang `service_code | kategori_harga | nama_layanan | golongan | kelas_kamar | tarif`, aturan sama dengan `normalize_tarifUpdate3.py` |
| `db ready/<nama>_normalized_notDuplicate.xlsx` | **siap database**: hasil `common/db_ready.py` = cleaning awalan penomoran + `pipeline_buku_tarif.py` (mapping kelas, UPPERCASE/Title Case, kolom group, dedup; cek nilai kosong hanya di laporan) |
| `_laporan_db_ready_<nama>.xlsx` | laporan cek kualitas pipeline (sengaja di luar folder `db ready`) |

Di root: folder **`db ready - ALL/`** — salinan (bukan pindahan) semua file
`<RS>/output/db ready/*_normalized_notDuplicate.xlsx` dalam satu folder, diperbarui otomatis di
akhir `run_all.py`. Folder **`db ready - Tarif/`** (header acuan `tarif_semua.csv` + `pct_increase`)
dan **`db ready - Golongan/`** (header acuan `golongan.csv`) dipisah oleh user.

Di root juga: **`alert.txt`** — per RS: (A) perubahan besar yang sengaja dibuat berbeda dari PDF,
(B) flag mencurigakan yang dibiarkan sesuai PDF (harga janggal, konflik tarif, kode ganda, [NO TARIFF], catatan cek manual). **`solved.txt`** — semua keputusan user
dan hasil yang sudah diselesaikan (perubahan atas arahan user, nama yang dibedakan karena konflik,
tindakan di >1 golongan). Keduanya dibuat ulang otomatis oleh `common/build_alert.py` di akhir
`run_all.py`.

### Folder `db ready`
Kolom: `service_code | kategori_harga | nama_layanan | golongan | kelas_kamar | tarif | group_non_group | nama_group | rumah_sakit | pct_increase | tahun` (kolom `flag_nan` dihapus; cek nilai kosong ada di laporan, sheet `Baris_Flag_NaN`).
- **golongan**: tindakan di halaman penggolongan operasi (Primaya hal. 148-207, Premier hal.
  137-162, Mayapada daftar golongan) = baris baru, `kelas_kamar` UMUM/NON-KELAS, `tarif` 0,
  `golongan` = label apa adanya (`Kecil`, `Besar I`, `GOLONGAN II`, `SPECIAL I`, ...). Tabel bertarif
  yang juga menyebut golongan (Premier Bedah Saraf / Digestif) tetap bertarif + diisi golongannya.
  Baris tarif golongan itu sendiri (Sewa OK Gol Kecil, Operasi Gol 1, ...) tidak diubah, golongan kosong.
  Tindakan yang sama di 2 golongan berbeda = 2 baris (bukan duplikat).
- **service_code** (kolom paling kiri): kode item buku tarif (`DS113`, `S330400081`,
  `0402041381025`). Nomor urut (1-4 digit, romawi, huruf tunggal) dikosongkan; Siloam & Premier
  memang tanpa kode. Kunci dedup: `service_code, kategori_harga, nama_layanan, golongan,
  kelas_kamar, tarif` (baris hanya dihapus bila semua kolom sama persis). Konflik = kunci tanpa
  tarif & tanpa kode sama tetapi tarif beda.
- Awalan penomoran dihapus (hanya awalannya): `A. SEWA KAMAR` → `SEWA KAMAR`, `G. 1.2 HEMATOLOGY` → `HEMATOLOGY`,
  `... - a. Lama operasi` → `... - Lama operasi`. Pengecualian nama organisme (`H. Pylori`).
- **Tarif bukan angka** → `nama_layanan` = `nama (teks harga)`, `tarif` = 0, per kelas kamar:
  persen (`9.5% Dari Total Tagihan`, `Obsgyn Fee + 40%`), rentang (`575.000 s/d 975.000`),
  keterangan (`Sesuai kurs`, `Sesuai kebutuhan`, `Manual Input`). Kelas yang berisi angka tetap
  memakai nama & angka aslinya. Teks di sel gabungan (mis. selebar BASIC..SUITE) berlaku untuk
  semua kelas yang ditutupinya.
- **kategori_harga** = `section - sales_item_type`; bagian yang sama/berulang ditulis sekali
  (`OPERATING THEATRE (OT)` + `OPERATING THEATRE (OT) - UROLOGY SURGERY` → `OPERATING THEATRE (OT) - UROLOGY SURGERY`).
  Section yang tertinggal (`B. KIMIA` + `C1. HEPATITIS`) tidak dipakai; nomor grup (`2 MODERATE I`) dibuang.
- Aturan ini ada di `common/tariff_rules.py` dan dipakai juga oleh file `_normalized.xlsx`.
- Tambahan mapping kelas: `TARIF (RP)`, `TARIF (RP) PERHARI`, `TARIF (RP) PER 1 X PERTEMUAN`, `JUMLAH (RP)`, `HARGA (RP)` → `UMUM/NON-KELAS`.
- `rumah_sakit` mengikuti daftar nama master; `nama_group`: Primaya, Siloam, Mayapada, Eka, Premier; `tahun` 2026.

## Upload & hapus di Supabase (`db_buku_tarif_phase 5/`)
Folder `db_buku_tarif_phase 5/` di root = folder kerja upload, siap disalin apa adanya
(tambahkan `.env` sendiri): script `upload_tarif.py`, `upload_golongan.py`, `hapus_tarif.py`,
`hapus_upload.py` + salinan CSV `db ready - tarif` & `db ready - penggolongan` dari `csv/`.
Bedanya dengan `csv/`: specialty Mayapada Surabaya yang berisi koma ditulis dengan " / "
(`upload_golongan.py` menolak koma di specialty), mis. `GENERAL SURGERY - DR. ALEXANDER SURYA
AGUNG / SPB / FINACS / FICS`. Folder hasil parsing (`csv/`, `db ready - *`) tidak diubah.

```
db_buku_tarif_phase 5\
  .env  upload_tarif.py  upload_golongan.py  hapus_tarif.py  hapus_upload.py
  db ready - tarif\*.csv
  db ready - penggolongan\*.csv
```
Kredensial di `.env`: `SHARDS`, `SHARD_<n>_URL`, `SHARD_<n>_SERVICE_KEY`, `GOLONGAN_URL`,
`GOLONGAN_SERVICE_KEY`. Tanpa argumen path, script memakai kedua folder itu.

```bash
python hapus_tarif.py --cek              # tarif_v2 vs CSV: OK / BERMASALAH / TIDAK ADA (semua shard)
python hapus_tarif.py --cek --execute    # hapus hanya RS + tahun yang BERMASALAH
python hapus_tarif.py --rs "Mayapada Hospital Bandung" --tahun 2026 [--execute]   # manual per RS
python upload_tarif.py --dry-run         # lalu: python upload_tarif.py
python upload_golongan.py --dry-run      # lalu: python upload_golongan.py
python hapus_upload.py --tarif --golongan [--execute]   # hapus semua RS + tahun di CSV (tarif & golongan)
python hapus_upload.py --golongan --tahun-kosong [--execute]   # + golongan bertahun kosong yang isinya ada di CSV
```
`upload_*.py` membaca CSV `;` maupun `,`, dan menerima file, folder, atau pola glob.
Yang dihapus: baris `tarif_v2` RS + tahun itu (tahun lain tidak disentuh), filter
`layanan_ref` / `kategori_ref` / `kelas_kamar_ref` yang tidak dipakai lagi, RS di
`rumah_sakit_ref` & `rumahsakit` bila sudah tanpa data, lalu `refresh_filters()`.

## Parser yang dipakai

| RS | PDF | Parser | Harga terbaca / harga terlihat di PDF |
|---|---|---|---|
| Primaya | Semarang | `Primaya Hospital/parser/primaya_parserv30.py` (+ `primaya_penggolongan.py`) | 17.815 / 17.815 (+2.208 tindakan penggolongan) |
| Siloam | Bangka Belitung | `Siloam Hospitals/parser/siloam_parserv27.py` | 29.318 / 29.319 |
| Siloam | Banjarmasin | 〃 | 25.307 (hal. 31-44 angka tanpa titik ribuan) |
| Siloam | Surabaya | 〃 | 25.615 / 25.640 (hal. 70 = halaman ketentuan, dilewati) |
| Siloam | Sriwijaya Palembang | 〃 | 31.618 / 31.619 |
| Mayapada | Bandung | `Mayapada Hospital/parser/mayapada_parserv7.py` | 26.061 / 26.061 (+2.152 tindakan daftar golongan) |
| Mayapada | Surabaya | 〃 | 18.443 / 18.443 (+1.829 tindakan daftar golongan) |
| Eka | Pluit | `Eka Hospital/eka/eka_parser_v9.py` | 11.526 / 11.526 (v8: 954) |
| Premier | Jatinegara | `Premier/parser/premier_jatinegara_parserv1.py` (+ `premier_penggolongan.py`) | 5.131 / 5.153 (sisanya tarif rentang & catatan; +958 tindakan penggolongan) |

- `primaya_parserv30.py` = v29 + 3 perbaikan (judul panjang menelan kolom "III", nomor halaman
  & blok tanda tangan "Semarang, 1 Januari 2026 … Direktur" menempel ke nama item).
- Siloam v27, Mayapada v7, Eka v9, Premier v1 memakai engine bersama `common/tariff_engine.py`
  (deteksi header multi-baris, halaman lanjutan tanpa header, nama wrap, kode/nomor urut,
  judul grup → `sales_item_type`, tarif rentang → 0 + teks di nama, induk bernomor → prefix nama).
  v26 (Siloam) dan v6 (Mayapada) tetap ada; pada PDF baru ini keduanya kehilangan banyak baris.

### Konflik tarif & catatan dari sumber PDF
Item berbeda yang di db ready jatuh ke `kategori_harga + nama_layanan + golongan + kelas_kamar`
yang sama dengan tarif beda diberi pembeda nama (`common/tariff_rules.py: disambiguate`):
1. penanda di PDF dipakai parser lebih dulu: pita sub-judul (Premier Bedah Saraf hal. 116-117),
   kolom KAMAR OPERASI Eka (`… - MINOR/MODERATE/MAJOR/SPECIAL`, semua item), pola blok saudara
   (Mayapada Bandung hal. 86 `OT ROOM PLASTIC SURGERY MINOR`);
2. tanpa penanda → kode item: `Aff Kateter Kandung Kencing - DS113` / `- DS626`;
3. tanpa kode (nomor urut bukan kode) → `nama - duplikat 1`, `nama - duplikat 2`, ...
Daftar lengkapnya ada di `alert.txt`. Beberapa harga tampak janggal tetapi memang tertulis
begitu di PDF (Siloam Surabaya VVIP *Anti Leptospira* 178.000, Eka S430100209 VIP (B) 1.320.000).

## Mitra Keluarga (MIKA) — sumber Excel

22 buku tarif Excel (`Mitra Keluarga/Buku Tarif Batch 1-5 (excel)/*.xlsx`, banyak sheet per RS),
dijalankan terpisah dari `run_all.py`:

```bash
python "Mitra Keluarga/parser/run_mika.py"              # semua workbook
python "Mitra Keluarga/parser/run_mika.py" bekasi waru  # filter kata di nama file
```

| Hasil | Isi |
|---|---|
| `Mitra Keluarga/output/2027_<rumah_sakit>.json` | output `mika_excel_parser.py` (skema sama + `sheet`; `page` = nomor sheet) |
| `Mitra Keluarga/output/log/2027_<rumah_sakit>.json` | sheet yang dilewati / catatan parser (masuk `alert.txt` bagian C) |
| `…_normalized.xlsx`, `db ready/…_normalized_notDuplicate.xlsx` | sama seperti RS lain (format lebar tidak dibuat; sumbernya sudah Excel) |
| root `db ready - Tarif/`, `db ready - Golongan/`, `csv/db ready - tarif/`, `csv/db ready - penggolongan/` | dipecah otomatis oleh `common/split_tarif_golongan.py` (hanya file 2027_*; file fase 5 tidak dibuat ulang) |

- `tahun` 2027 (dari awalan nama file), `nama_group` MIKA, `rumah_sakit` = nama di database
  (`RS_NAMES` di parser: Bekasi → Mitra Keluarga Bekasi Barat, Jati Asih → Rs Mitra Keluarga
  Jatiasih, Deltamas → Rs Mitra Keluarga Deltamas, lainnya `Mitra Keluarga <kota>`).
- Sheet tersembunyi & bukan tarif (cover, daftar isi, ketentuan/aturan, uang muka, perkiraan
  biaya, surat, catatan, kenaikan/persen, fasilitas kamar, PBO, coba/SheetN) dilewati.
- Per sheet: baris header dicari (KODE/SERVICE, NAMA/KETERANGAN/PELAYANAN, GOLONGAN, kolom kelas),
  header 2 baris, tabel berdampingan, header ulangan, sel gabungan; judul sheet → `section`, baris
  grup (kode …0000 / tebal / tanpa harga / judul di kolom kode atau kolom kelas) → `sales_item_type`.
  Kolom pembanding di kanan (tarif tahun lalu, RS lain, "PERUBAHAN") diabaikan.
- Kolom KELAS berisi nama kelas per baris (visit dokter) → satu item dengan harga per kelas.
- Daftar penggolongan (tanpa harga) → `golongan` apa adanya + `specialty` (judul pita/sheet);
  tabel tarif per golongan → nama `<tindakan> - <golongan>`; baris TOTAL paket →
  `<paket> - Total`; angka kecil yang di-merge selebar kolom kelas (jumlah fraksi) bukan tarif.
- Fasilitas Kamar dibaca hanya untuk Bekasi Timur & Jatiasih (tarif kamarnya tidak ada di sheet
  lain); sheet `TARIF PBO ...` Bekasi Timur dibaca (`<sub header> - <item>`, kategori = nama sheet).
- Kolom komponen biaya (DOKTER OBSGYN, SEWA VK, KAMAR OPERASI, TOTAL, ...) → `<nama> - <komponen>`,
  kelas UMUM/NON-KELAS. Nama kelas lain apa adanya (tidak diseragamkan).
- File Tarif: baris yang kembar persis setelah `service_code` dibuang (kode beda di buku) disisakan satu.

## Tidak dikerjakan

`Siloam Hospitals/gambar` (Mampang), dan PDF yang perlu OCR.
Catatan: 23 nama item di Mayapada Bandung (hal. 62, 68, 70, 98, 100, 103) memakai font tanpa
pemetaan Unicode; namanya dibaca dari gambar halaman (remarks "NAMA DARI OCR …"), harganya dari teks PDF.
