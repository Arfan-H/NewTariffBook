# Catatan: upload & revert data fase 5 di Supabase

Catatan ini khusus urusan **upload / hapus data ke Supabase** (folder `db_buku_tarif_phase 5/`).
Pekerjaan parsing buku tarif (PDF → JSON → Excel/CSV, harga, penggolongan) ada di luar folder ini
dan tidak dibahas di sini.

Status: **belum selesai** — revert tarif terhenti karena timeout (lihat bagian 4 dan 6).

---

## 1. Ringkasan

Data fase 5 (9 RS tarif, 4 RS golongan, tahun 2026) sudah ter-upload ke Supabase, tetapi sebagian
rusak / dobel. Keputusan: **revert semua data fase ini** (hanya nama RS + tahun yang cocok dengan
CSV), lalu upload ulang nanti dengan file dan script yang sudah diperbaiki.

Hapus lewat script (API Supabase) **gagal karena statement timeout**: setiap `DELETE` di `tarif_v2`
memicu trigger yang menghitung ulang filter seluruh database, dan trigger itu lebih lama dari batas
waktu API. Revert tarif harus lewat SQL dengan trigger dimatikan sementara.

## 2. Data yang terlibat

CSV di `db ready - tarif/` (9 file) dan `db ready - penggolongan/` (4 file), pemisah `;`, tahun 2026.

| RS | Tarif (CSV) | Golongan (CSV) | Shard tarif |
|---|---:|---:|---|
| Eka Hospital Pluit | 11.473 | – | 1 |
| Primaya Hospital Semarang | 17.811 | 2.188 | 1 |
| Mayapada Hospital Bandung | 25.721 | 2.140 | 2 |
| Mayapada Hospital Surabaya | 18.498 | 1.829 | 2 |
| RS Premier Jatinegara | 5.161 | 946 | 2 |
| RS Siloam Bangka Belitung | 29.291 | – | 2 |
| RS Siloam Banjarmasin | 25.353 | – | 2 |
| RS Siloam Surabaya | 25.617 | – | 2 |
| RS Siloam Sriwijaya Palembang | 31.420 | – | 2 |

## 3. Kronologi masalah

1. **CSV berisi koma di tengah data.** CSV pertama memakai pemisah `,`, sedangkan banyak nama layanan
   berisi koma. → CSV dibuat ulang dengan pemisah `;`, tanpa tanda kutip (`;` di data → `,`, `"`
   dibuang, 28 sel). `upload_tarif.py` / `upload_golongan.py` diperbaiki agar membaca `;` maupun `,`.
2. **Data versi lama ikut tersimpan (tahun 2026).** Cek `hapus_tarif.py --cek`:
   - Eka: database 12.251 baris vs CSV 11.473 → semua baris CSV ada + 778 baris format lama
     (kelas "UMUM", kategori "ADMINISTRASI - RAWAT JALAN").
   - Primaya: database 29.987 vs CSV 17.811 → + 12.176 baris format lama ("TARIF KAMAR - Perina", ...).
   - 7 RS lain cocok dengan CSV.
3. **Golongan dobel.** `UNIQUE_COLS = ""` di `upload_golongan.py` → tidak ada pengecekan baris kembar,
   upload ulang menambah baris yang sama (Primaya 2.235 + 2.188 = 4.423; Premier 137 + 947 = 1.084).
   Percobaan sebelumnya juga sempat error `42P10 there is no unique or exclusion constraint matching
   the ON CONFLICT specification` (kolom di `UNIQUE_COLS` tidak cocok dengan constraint mana pun).
4. **Golongan tidak punya tahun.** `upload_golongan.py` tidak mengirim kolom `tahun`, jadi golongan
   fase ini tersimpan dengan **tahun kosong**.
5. **Golongan Mayapada Surabaya ditolak** karena specialty berisi koma
   ("GENERAL SURGERY - DR. ALEXANDER SURYA AGUNG, SPB, FINACS, FICS", "PLASTIC SURGERY - DR. BETA
   SUBAKTI NATA'ATMADJA, SP. BP-RE (K), FICS"). → di CSV folder ini koma diganti " / " (143 baris).
6. **CSV lokal sempat versi lama.** Golongan Premier ter-upload 947 baris (termasuk 1 baris catatan
   "• Tindakan Bedah Mata Selain Yang Disebutkan Di Atas, Maka Tarif Mengacu Pada "Tarif Operasi"");
   versi baru 946 baris.
7. **Revert tarif kena timeout.**
   - Hapus sekaligus / per kategori → `canceling statement due to statement timeout` (57014).
   - Hapus per potongan adaptif → sempat jalan (7.489 dari 12.251 baris Eka terhapus), lalu
     timeout terus walau potongan kecil; dengan coba-ulang + jeda pun tetap gagal.
   - Penyebab: trigger `tarif_v2_refresh_filters_delete` (`AFTER DELETE ... FOR EACH STATEMENT`
     → `refresh_filters_after_delete()`) menghitung ulang cache filter di setiap DELETE.
     Waktunya melebihi statement timeout API, jadi hapus 1 baris pun dibatalkan. Dari API (service
     key) trigger tidak bisa dimatikan dan timeout tidak bisa dinaikkan.

## 4. Kondisi database (cek terakhir)

**Tarif (`tarif_v2`)** — yang akan dihapus: nama RS + tahun 2026.

| Shard | RS | Sisa tahun 2026 | Catatan |
|---|---|---:|---|
| 1 | Eka Hospital Pluit | 4.762 | 7.489 baris sudah terhapus di percobaan pertama |
| 1 | Primaya Hospital Semarang | 29.987 | termasuk 12.176 baris format lama |
| 2 | RS Premier Jatinegara | 5.161 | + 4.888 baris **tahun 2025, tidak disentuh** |
| 2 | Mayapada Hospital Bandung | 25.721 | |
| 2 | Mayapada Hospital Surabaya | 18.498 | |
| 2 | RS Siloam Bangka Belitung | 29.291 | |
| 2 | RS Siloam Banjarmasin | 25.353 | |
| 2 | RS Siloam Surabaya | 25.617 | |
| 2 | RS Siloam Sriwijaya Palembang | 31.420 | |

**Golongan (`golongan_operasi`)** — belum ada yang dihapus (script berhenti di tarif).

| RS | Tahun 2026 | Tahun kosong (cocok CSV) | Lainnya |
|---|---:|---:|---|
| Mayapada Hospital Bandung | 0 | 2.140 (100%) | |
| Mayapada Hospital Surabaya | – | – | belum pernah ter-upload |
| Primaya Hospital Semarang | 2.235 | 2.188 (100%) | |
| RS Premier Jatinegara | 0 | 946 | + 1 baris catatan (tahun kosong, tidak cocok CSV); **137 baris tahun 2025, tidak disentuh** |

## 5. Keputusan user

- Revert **semua** data fase 5, tetapi **hanya nama RS + tahun yang cocok dengan CSV** (2026).
  Data tahun lain (Premier 2025: tarif 4.888, golongan 137) tidak disentuh.
- Golongan bertahun kosong ikut dihapus (`--tahun-kosong`), **hanya yang isinya cocok dengan CSV**
  (specialty, golongan, nama_layanan, service_code).
- Filter (`layanan_ref`, `kategori_ref`, `kelas_kamar_ref`) yang hanya dipakai data yang dihapus ikut
  dihapus; RS yang tidak punya data lagi dihapus dari `rumah_sakit_ref` dan `rumahsakit`.
- Data versi lama Eka & Primaya (tahun 2026) ikut dihapus (dianggap bagian fase ini).
- Specialty berkoma diganti " / " hanya di CSV folder ini (file parsing tidak diubah).
- Upload ulang dilakukan nanti, setelah revert selesai.

## 6. Yang masih harus dikerjakan

1. **Hapus tarif lewat SQL** (trigger dimatikan sementara): jalankan `hapus_tarif_2026.sql` di SQL
   Editor shard 1, lalu shard 2 (atau script koneksi database langsung — perlu connection string +
   password database, belum dibuat). Hasil: `sisa = 0`.
2. **Bersihkan filter milik 7.489 baris Eka yang sudah terhapus.** `hapus_tarif_2026.sql` hanya
   membersihkan filter dari baris yang dihapus saat SQL itu dijalankan, jadi filter yang khusus
   dipakai baris Eka yang sudah terhapus lebih dulu bisa tertinggal. Perlu langkah tambahan
   (belum dibuat).
3. **Hapus golongan** (tidak kena trigger ini):
   `python hapus_upload.py --golongan --tahun-kosong --execute`
4. **Hapus 1 baris catatan golongan Premier** (tahun kosong, "• Tindakan Bedah Mata Selain ...").
5. **Perbaiki `upload_golongan.py` sebelum upload ulang:**
   - isi `UNIQUE_COLS` dengan kolom constraint unik `golongan_operasi` — cek dengan
     `SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint
      WHERE conrelid = 'golongan_operasi'::regclass AND contype = 'u';`
   - kirim kolom `tahun` (sekarang tidak dikirim → tahun kosong).
6. **Upload ulang** dengan CSV terbaru di folder ini, selalu `--dry-run` dulu:
   `python upload_tarif.py --dry-run`, `python upload_golongan.py --dry-run`.
7. **Cek ulang** setelah upload: `python hapus_tarif.py --cek` (semua harus OK) dan
   `python hapus_upload.py --golongan --tahun-kosong` (cek saja).

## 7. Isi folder & script

| File | Fungsi |
|---|---|
| `upload_tarif.py` | upload tarif ke shard; baca CSV `;`/`,`, file/folder/glob; default folder `db ready - tarif` |
| `upload_golongan.py` | upload golongan; baca CSV `;`/`,`; default folder `db ready - penggolongan` |
| `hapus_tarif.py` | `--cek`: bandingkan `tarif_v2` dengan CSV (OK / BERMASALAH / TIDAK ADA); `--cek --execute` hapus yang bermasalah; `--rs "<nama>" [--tahun]` hapus manual |
| `hapus_upload.py` | hapus semua RS + tahun di CSV: `--tarif`, `--golongan`, `--tahun-kosong`, `--execute` |
| `hapus_tarif_2026.sql` | hapus tarif 9 RS tahun 2026 di SQL Editor dengan trigger dimatikan sementara + bersihkan filter + `refresh_filters()` |
| `.env` (tidak di-commit) | `SHARDS`, `SHARD_<n>_URL`, `SHARD_<n>_SERVICE_KEY`, `GOLONGAN_URL`, `GOLONGAN_SERVICE_KEY` |

Semua script: tanpa `--execute` hanya cek; dengan `--execute` minta ketik `HAPUS`.

## 8. Pelajaran untuk upload berikutnya

- Selalu `--dry-run` / `--cek` dulu, dan bandingkan jumlah baris dengan CSV.
- Upload golongan harus punya kunci unik yang benar (`UNIQUE_COLS`) dan mengirim `tahun`.
- Hapus data besar di `tarif_v2` tidak bisa lewat API selama trigger refresh filter berjalan per
  DELETE; pertimbangkan fungsi SQL khusus (RPC) untuk hapus per RS + tahun yang mematikan trigger dan
  me-refresh filter sekali, agar revert berikutnya bisa lewat script.
- CSV untuk upload: pemisah `;`, tanpa koma di kolom filter (specialty, golongan, rumah_sakit).
