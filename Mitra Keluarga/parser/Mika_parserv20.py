"""
Mika_parserv20.py
==================
Parser untuk PDF Buku Tarif RS Mitra Keluarga (MIKA).

=== v20 (audit PDF "TARIF MIKA Kelapa Gading 2026 (PER MARET)", berdasarkan
hasil v19.1 "mikaKelapaGading19_1.json") ===

RINGKASAN: 7.290 -> 7.285 item. Semua kode item non-header di PDF tercakup;
15.926 angka harga di teks PDF seluruhnya cocok dengan JSON.

1. Nomor halaman header (x0~284, tepat di bawah batas lama 285) lolos jadi
   item hantu item_name="128" (25 item) -> rentang x0 dibuat relatif lebar
   halaman (40%-60%), header & footer.
2. Header sel "Kelas III / ODC Rajal" (Laboratorium hal. 136-149) terbaca
   2 kolom kembar -> kolom hantu selalu-null (731 item). ColMap.__post_init__
   memanggil _fix_price_cols_v20(): gabung kolom yg x-range-nya tumpang
   tindih >=60% + perbaiki label terpotong ("I/INT/IMC/ERINA/ISO").
3. Nama item wrap 2 baris, fragmen kepala di ATAS baris [kode+harga+ekor]
   (~96 item; hal. 34,49,89-92,130,150,156,162-164,170-171): dulu kepala
   jadi sales_item_type palsu & ekor jadi nama ("Stent)").
   _merge_wrapped_head_rows_v20() menggabungkannya (syarat ketat: tanpa
   kode/harga/bold, rata-kiri dgn kolom nama, jarak <=14pt).
   _merge_wrapped_subheader_rows_v20(): sub-header 2 baris (hal. 170).
   _merge_codeless_wrapped_price_rows_v20(): item tanpa kode, harga di
   tengah 2 baris nama (hal. 9, harga 550.000 yg dulu hilang).
4. Tabel 2 kolom nama (NAMA LAYAN SAP | NAMA LAYAN HIS): item_name = nama
   SAP saja; kolom HIS masuk field baru `item_name_his` (599 item). Header
   "NAMA LAYAN SAP/HIS/NAMA LAYAN" (tanpa "AN") dikenali; deteksi kolom
   ke-2 dipastikan >25pt di kanan kolom pertama.
5. Lampiran Penggolongan Operasi (hal. 175-232): label golongan masuk field
   `golongan` (KECIL/SEDANG/BESAR 1/KHUSUS 2 ...); prices & raw_price_text
   dikosongkan (bukan harga).
6. Baris persentase ("Honor Dokter Anestesi 34 %", "Administrasi 7 %")
   dulu tercatat {"HARGA": 0} -> kini {"PERSENTASE": 34.0}, dan nomor urut
   di depan nama dibuang.
7. Item berkode tapi TANPA harga di PDF (hal. 81 CSDA000465, hal. 82
   FRM0000001-9) dulu tertelan jadi sales_item_type -> kini item sendiri
   (semua kelas null). Dikecualikan: caption grup yg kodenya diulang di
   baris berikutnya (hal. 10 daftar dokter).
8. Judul section 2 baris dgn baris ke-2 bukan huruf kapital (hal. 24, 93,
   101) digabung: "<judul> - <nama dokter>".
9. Baris data dgn nilai lebih banyak dari kolom header (hal. 109, 4 item)
   -> nilai ke-2 di kolom terakhir disimpan di key "<label> (2)".

TIDAK DIUBAH (memang begitu di PDF sumber): kode duplikat di hal. 8, 180,
205, 206, 222; nama dgn kurung tak seimbang ("VEGF(R)", "Defi(R)",
"Cidezime)"); label "KELAS I/INT/ISO/PE" hal. 124; section hal. 10
tetap "TARIF KHUSUS".

=== v19 (audit PDF "Buku Tarif RS Mitra Keluarga Jatiasih Tahun 2026
(PRATAMA)", berdasarkan hasil v18.1 "mikaJatiasih18_1_new.json") ===

RINGKASAN DAMPAK: 2.199 → 2.371 item (+172); sel harga terisi 8.929 →
13.767 (+54%); sel harga null (dari total sel) turun dari 29% → 0,46%;
603 item dengan teks "Rp..." nyasar di item_name → 0; 395 item dengan
label "Rp" nyasar di ekor item_name → 0; 229 item bertanda
sales_item_type = "#" (watermark footer, BUKAN kategori sungguhan) → 0;
7 halaman tarif yang SEBELUMNYA 0 item sama sekali (hal. 14, 21, 45,
71-74) sekarang terekstrak penuh. Diverifikasi via diff (page,
item_code, item_name) v18.1→v19: SELURUH "item yang hilang" di diff
ternyata adalah versi RUSAK (nama kotor bercampur teks harga) dari item
yang PERSIS SAMA yang di v19 sudah bersih & lengkap — tidak ada item
sah yang hilang/berkurang.

1. FIX AKAR MASALAH TERBESAR: di PDF varian Jatiasih Pratama ini, prefix
   mata uang "Rp" TIDAK PERNAH dicetak sebagai span PDF terpisah dari
   angkanya (beda dari SEMUA varian MIKA lain yang pernah ditangani
   sebelumnya, di mana "Rp" & angka SELALU 2 span berbeda) — melainkan
   menyatu jadi SATU span PDF, mis. "Rp12,630,000" atau "Rp 150,000"
   (dengan spasi tunggal), bahkan kadang SATU BARIS PENUH 4-7 kolom
   harga menyatu jadi 1-2 span sekaligus (mis. hal. 71: "Rp 150,000  Rp
   140,000  Rp 140,000  Rp 140,000  Rp  130,000  Rp 120,000  Rp
   110,000" — perhatikan spasi antara "Rp" & angka TIDAK KONSISTEN,
   kadang 1 kadang 2 spasi, termasuk PERSIS di token yang seharusnya
   tetap 1 token). _PRICE_RE/is_price_text()/parse_price() lama semua
   mensyaratkan string dimulai dari DIGIT (via anchor caret-digit di
   regex) — token berawalan huruf "Rp" gagal cocok TOTAL, dikira BUKAN
   harga sama sekali. Dampak: (a) baris data yang SATU-SATUNYA kandidat
   "harga"-nya berformat begini gagal lolos is_data_row_mika() (butuh
   >=1 span match is_price_text) → baris utuh terbuang, KOSONG TOTAL di
   7 halaman (14,21,45,71-74, tabel dgn hanya 1 baris data — begitu
   baris itu gagal jadi "data row", seluruh halaman = 0 item); (b) di
   halaman lain yang msh py >=1 harga format LAMA (angka polos) di
   antara harga format BARU, baris masih lolos jadi data row tapi
   kolom2 berformat "Rp<angka>" ikut tersapu jadi bagian item_name
   (bukan diakui sbg harga) krn is_price_text() menolaknya duluan.
   FIX: `_strip_rp_prefix()` — buang prefix "Rp"/"RP"/"rp" (opsional
   ".", opsional spasi) di awal teks SEBELUM proses deteksi/parsing
   harga apa pun, dipanggil dari is_price_text() & parse_price() (jadi
   NO-OP total utk varian PDF lain yg "Rp"-nya sudah span terpisah —
   tidak ada risiko regresi ke PDF lama). Utk kasus span gabungan
   BANYAK harga sekaligus (v19 FIX TAMBAHAN #2 di bawah), whitespace
   run-2+-spasi split generik yang sudah ada (_split_multi_price_span)
   TIDAK CUKUP krn spasi internal antara "Rp" & angkanya sendiri kadang
   kebetulan 2+ juga (lihat contoh "Rp  130,000" di atas) — dibuatkan
   tokenizer regex khusus `_RP_MULTI_TOKEN_RE` yang menggabungkan "Rp"
   & angka SEBAGAI SATU TOKEN terlepas dari jumlah spasi di antaranya,
   dicoba LEBIH DULU sebelum jalur split generik lama.
2. FIX TERKAIT #1 (varian PENDEK): satu nama item (dipisah spasi NORMAL
   antar kata, bukan run 2+ spasi) yang "menabrak" TEPAT SATU nilai
   "Rp<angka>" di ujung kanan span yang sama, mis. hal. 74 "Infus dan
   Observasi Pemberian Stem Cell Rp1,648,000" (beda dari kasus generik
   lama yg butuh gap 2+ spasi utk memisah nama vs harga — di sini
   spasinya cuma 1, sama seperti spasi antar kata nama lain). Karena
   pola "Rp<digit>" sendiri sudah jadi penanda batas yang unik (kata
   nama biasa tidak pernah diawali begitu), dipisah aman tanpa perlu
   gap spasi berlebih: token sebelum match = nama, match = harga.
3. FIX TERKAIT #1: label "Rp" yang berdiri SENDIRI (kasus PDF varian ini
   di mana "Rp" & angka MASIH 2 span terpisah seperti biasa, tapi
   kebetulan x0 span "Rp"-nya sendiri jatuh di dalam zona kolom NAMA,
   < name_x_end+10 — umum terjadi di tabel 1-kolom-harga "TARIF"
   tunggal yang jarak visual kolom nama↔harga tidak lebar) ikut lolos
   filter is_price_text() (yang MEMANG benar menolak "Rp" sendirian
   sbg BUKAN angka) & tersapu jadi EKOR item_name, mis. "Ruang Rawat -
   Isolasi Rp", "Pasien baru (Termasuk Kartu) Rp" (395 item, hampir
   selalu di tabel TARIF tunggal). FIX: `_is_bare_currency_label()` —
   buang eksplisit span yang HANYA berisi "Rp"/"RP"/"Rp." dari kandidat
   nama, terpisah dari is_price_text() itu sendiri (supaya semantik
   is_price_text() tidak berubah — tetap dipakai jg oleh assign_prices_
   mika() utk memastikan HANYA angka sungguhan yang masuk kolom harga).
4. FIX BARU (tidak terkait #1-3): watermark klasifikasi dokumen
   "Internal" + simbol "#" dicetak sbg 2 baris fisik terpisah di pojok
   kiri-bawah SETIAP halaman (y0≈810-817, x0≈19-20 — di luar zona
   footer "Page <n>"/nomor halaman yang sudah difilter sejak v8, jadi
   lolos tanpa terdeteksi). Pola PERSIS SAMA dengan bug lama "Page 4"
   (v8): baris berdiri sendiri, TANPA kode/harga, rata kiri, ikut lolos
   ke heuristik deteksi sub-header/dept-name & "menular" jadi
   sales_item_type PALSU utk item2 berikutnya sampai sub-header asli
   ditemukan (229 item di 19 halaman bertanda sales_item_type = "#").
   FIX: `_INTERNAL_WATERMARK_RE` — dibuang tanpa syarat posisi di
   extract_spans() (diverifikasi: SATU-SATUNYA kemunculan token "#"
   atau "Internal" berdiri sendiri di seluruh dokumen ini adalah
   watermark footer ini, sepasang persis sama di tiap halaman).
5. TIDAK DIUBAH (by design, sesuai keputusan user): 22 halaman
   "GOLONGAN OPERASI ..." (kode+nama prosedur+label golongan KECIL/
   SEDANG/BESAR/KHUSUS, TANPA kolom harga Rupiah sama sekali) tetap
   sengaja dilewati dari ekstraksi item (guard lama di parse_page(),
   "kalau judul halaman diawali GOLONGAN/KETENTUAN/ATURAN, lewati").
   Section-nya tetap dilacak seperti biasa, hanya item di dalamnya yang
   tidak masuk output.

=== v19.1 (audit lanjutan, laporan user: hal. 9-11 "TARIF PEMAKAIAN
KAMAR OPERASI DAN HONOR DOKTER" banyak tidak ke-parse) ===

RINGKASAN DAMPAK: 2.371 → 2.423 item (+52); 3 halaman ini naik dari
2 item/halaman (rusak berat: kode & sebagian besar baris hilang total)
jadi 25/15/17 item/halaman (lengkap & cocok scan asli pengguna, jumlah
beda antar halaman krn jumlah tingkat golongan/KHUSUS memang beda2 di
PDF sumbernya sendiri — diverifikasi manual per halaman). TIDAK ADA
item yang berkurang dari versi sebelumnya (diverifikasi via diff
(page,item_code) menyeluruh 117 halaman) — beberapa item "hilang" saat
diff ternyata versi rusak dari item yang sama yang sekarang sudah utuh
(termasuk 1 item TAK TERDUGA di hal. 4 "TARIF ADMINISTRASI" yang ikut
membaik sbg efek samping positif dari fix #4 di bawah).

1. Root cause utama: kode item tabel ini TIDAK PERNAH dicetak per-baris
   — hanya SEKALI di caption grup, menyatu jadi SATU span PDF dgn nama
   grup-nya, mis. "Kamar Operasi (RUAB010002)". is_mika_item_code()
   gagal total pada gabungan begini (bukan pola kode murni), sehingga
   caption ini tidak pernah dikenali sbg sub-header berkode & baris
   golongan (KECIL/SEDANG 1/BESAR 1/BESAR 2/KHUSUS 1-3/KHUSUS 1-2
   UROLOGI/ORTHOPEDI) di bawahnya kehilangan SATU-SATUNYA sumber kode.
   FIX: `_split_name_paren_code_combo_span()` — pecah span gabungan
   "Nama (KODE)" jadi 2 token [nama][kode] di extract_spans() (persis
   mekanisme `_split_code_name_combo_span()` yg sudah ada, arah pattern
   dibalik), memakai `_split_by_tokens()` yg sudah ada tanpa perlu ubah
   apa pun di extract_item_code_and_name()/is_sales_item_type_with_code().
2. FIX TERKAIT #1: tabel ini jg TIDAK PUNYA kolom kode per-baris sama
   sekali (header cuma 1 kolom teks "KETERANGAN", tanpa "KODE"/
   "SERVICE"), sehingga code_x_end jatuh ke fallback default generik
   80.0 — SALAH di sini krn label golongan baris ("KECIL", dst.) x0-nya
   kebetulan < 80, tersapu jadi kandidat KODE (ditolak is_mika_item_code)
   BUKAN kandidat nama, sehingga item_name JUGA kosong total (bukan cuma
   kode) → baris dianggap "tidak py kode & tidak py nama" → dibuang. FIX
   di extract_item_code_and_name(): kalau nama & kode masih kosong total
   TAPI ada teks di code_spans yg BUKAN kode MIKA sungguhan, pakai teks
   itu sbg item_name (item_code baris ini sendiri tetap kosong, diisi
   belakangan lewat current_item_code dari caption grup fix #1). GUARD
   PENTING: fallback ini TIDAK berlaku kalau col_map.is_golongan True
   (tabel "GOLONGAN OPERASI ..." yg SENGAJA dikecualikan user — tanpa
   guard ini, label golongan berdiri sendiri di 12 dari 22 halaman itu
   ikut lolos jadi item palsu; sudah diverifikasi 0 lagi setelah guard
   ditambah).
3. Baris formula bagi-hasil ("Dokter Anestesi (OPRD990003) 40% dari
   Jasa Dokter Operator", "Dokter Asisten Operator (OPRD990002) 30%
   ...") tercetak dlm sel gabungan yg membentang 2-3 BARIS FISIK dgn
   urutan & pembagian konten [nama+kode] vs [nilai %] vs [lanjutan kata
   wrap] TIDAK KONSISTEN (2 varian nyata + 1 sub-varian wrap ditemukan).
   FIX: `_merge_caption_code_percent_rows()` — gabung PASANGAN baris
   fisik langsung (TIDAK chaining berantai — versi awal fix ini sempat
   salah menelan baris header kolom berikutnya krn jarak antar baris
   tabel normal jg kebetulan masuk ambang gap yg sama, sudah diperbaiki
   jadi pairwise-only + guard token header ≥3 hit), plus opsional
   menelan 1 baris ke-3 kalau itu murni kata sambungan wrap pendek tanpa
   kode/harga/persen (menangani "Dokter" yg wrap sendirian ke baris
   baru). Kode "(OPRD990002)" berkurung dibersihkan jadi teks polos
   sebelum digabung, supaya is_mika_item_code() di jalur _PERCENT_
   TEXT_RE yg sudah ada langsung mengenalinya.
4. FIX TERKAIT #3: guard posisi `s.x0 < col_map.code_x_end + 10` di
   jalur _PERCENT_TEXT_RE (deteksi kode utk item formula persen) DIBUANG
   — utk tabel tanpa kolom kode sama sekali (fix #2), code_x_end jatuh
   ke default 80.0 padahal kode sungguhan baris ini x0-nya jauh lebih
   kanan (posisi caption asli di PDF). Sama seperti alasan v16 lama di
   is_sales_item_type_with_code(): is_mika_item_code() sendiri sudah
   regex ketat, aman tanpa guard posisi tambahan. Efek samping POSITIF
   tak terduga: turut memperbaiki 1 item lain di hal. 4 "TARIF
   ADMINISTRASI" (kode "ADMB000001" utk baris "5% dari total tagihan"
   yg sebelumnya jg kehilangan kodenya krn guard posisi yg sama).
5. Item terakhir tiap halaman, "Dokter Anak (Melahirkan) (OPRD990006)",
   pola 3-baris-fisik [nama][harga][kode-berkurung] SERUPA fix #2 varian
   ke-3 yg sudah ada di _merge_split_wrapped_item_rows() — TAPI baris
   nama & kode-nya DI SINI SAMA-SAMA bold, sementara fungsi itu SENGAJA
   menolak klaster ber-baris-bold (valid utk mayoritas halaman lain,
   bold=banner sungguhan). Melonggarkan guard umum itu berisiko regresi
   luas, jadi dibuat FUNGSI TERPISAH yg jauh lebih sempit syaratnya:
   `_merge_wrapped_caption_price_rows()` — persis 3 baris, baris tengah
   HARUS murni harga tanpa teks nama apa pun, baris terakhir HARUS
   persis 1 span berpola "(KODE)".
6. FIX TERKAIT #5: guard `not item_code` di fallback nama fix #2
   DIBUANG — beda dari kasus "KECIL"/"SEDANG 1" dkk (item_code memang
   tetap kosong di situ), utk item "Dokter Anak (Melahirkan)" hasil
   merge fix #5, item_code JUSTRU sudah ketemu benar ("OPRD990006", dari
   span code_spans lain yg cocok is_mika_item_code()) — tapi nama
   grupnya sendiri x0-nya sama spt "KECIL" dkk (tersapu ke code_spans,
   tidak pernah masuk name_spans_raw), sehingga item_name tetap kosong
   walau item_code & harga sudah benar. Aman digeneralisasi krn leftover
   text yg dipakai sbg nama SUDAH otomatis mengecualikan span yg jadi
   item_code itu sendiri.

=== v15.3 (audit lanjutan, laporan user: hal. 10 kolom "KELAS III/RAWAT
JALAN" tidak terdeteksi) ===

RINGKASAN DAMPAK: ~1.900 nilai harga yang SEBELUMNYA HILANG TOTAL (bukan
salah, tapi TIDAK ADA SAMA SEKALI di output) di ~26 halaman — kolom
harga ke-5 "KELAS III/RAWAT JALAN" (654 item) & prefix "UTAMA/KELAS I/"
yang hilang dari nama kolom ICU-combo (692 item), plus varian serupa
"III/RAWAT JALAN" tanpa "KELAS" (547 item) — sekarang tertangkap benar.
Juga memperbaiki duplikasi item_name di halaman dgn 2x header "NAMA
LAYANAN SAP" (bukan pasangan NAMA+KETERANGAN spt v15.2 #2).

1. FIX AKAR MASALAH: header kolom multi-baris yang fragmennya digabung
   tanda "/" TANPA SPASI dalam SATU span PDF (mis. "UTAMA/KELAS I/" di
   satu baris fisik bersama "KELAS III/RAWAT" — beda dari pola "Kelas
   III," dgn KOMA yang SUDAH ditangani sejak versi lama via rstrip)
   tidak pernah cocok exact-match token manapun (fragmen UTUHnya bukan
   token tunggal), sehingga: (a) di upward-merge (mengumpulkan fragmen
   header yg tersebar di beberapa baris fisik) baris ini kena guard
   "baris bold panjang TANPA token kelas → kemungkinan judul, skip"
   (>25 char) → TIDAK PERNAH masuk header sama sekali, kolom terkait
   hilang TOTAL; (b) bahkan kalau lolos ke tahap grouping (mis. hal. 10
   "UTAMA/KELAS I/" — row 5 baris di atas header lain jadi cukup pendek
   utk lolos batas panjang), guard `_grp_is_class != _sp_is_class` yg
   menolak menggabungkan span "kelas" dgn span "bukan-kelas" tetap
   memblokirnya nyambung ke fragmen pasangannya (mis. "JALAN", yg
   TERNYATA is_class=True lewat MIKA_CLASS_SUFFIX_TOKENS krn "JALAN"
   adl kata akhir "RAWAT JALAN" — sedangkan "KELAS III/RAWAT" sbg
   fragmen UTUH tidak match apapun) — walau kedua fragmen itu jaraknya
   x0 SANGAT dekat (<1pt, jelas satu kolom yg sama). FIX: broadening
   is_class utk fragmen begini — pecah dulu jadi sub-kata (dipisah
   spasi/"/"/","), cek APAKAH ADA SATU SAJA sub-kata yg cocok
   MIKA_CLASS_PREFIX_TOKENS/SUFFIX_TOKENS (di 2 lokasi: fungsi lokal
   `_class_spans_in_zone()` utk keputusan upward/downward-merge, DAN
   `_is_class_token_span()` utk keputusan grouping) — DIBATASI KETAT
   HANYA utk fragmen yang mengandung tanda "/" (pembeda alami dari
   kompoun spasi-biasa spt "KODE GOLONGAN" yg TIDAK PERNAH py "/", jadi
   otomatis tidak ikut ter-broadening) — SENGAJA TIDAK menyertakan
   MIKA_CLASS_TOKENS penuh dlm broadening ini (token bare seumum
   "GOLONGAN"/"TARIF" nyaris pasti muncul sbg sub-kata di kompoun LAIN
   yg tidak terkait, high risk of false-positive merge).
2. FIX TERKAIT (ditemukan lewat regression-diff SAAT memvalidasi fix
   #1 di atas — bukan reproduksi laporan user, murni kebetulan efek
   samping guard panjang "> 25" yg TERNYATA sudah bermasalah dari versi
   SEBELUM sesi ini): caption spesialisasi tabel golongan "PENGGOLONGAN
   OPERASI <spesialisasi>" (dibaca terpisah oleh mekanisme
   _golongan_caption, BUKAN header kolom) kebetulan PERSIS 24-25
   karakter utk nama spesialisasi PENDEK ("MATA","THT") — pas di batas
   guard "len > 25" (25 BUKAN > 25, lolos), beda dari spesialisasi
   PANJANG ("...BEDAH ORTHOPAEDI", 38 char, otomatis aman). Caption
   yang lolos ikut ke-merge sbg header (all_bold=True) → membentuk
   kolom "GOLONGAN" KEMBAR (1 asli + 1 dari caption) → is_golongan
   (mensyaratkan TEPAT 1 kolom) jadi False → nilai golongan salah balik
   jadi angka "KODE GOLONGAN" mentah, bukan label teks "KECIL"/dst.
   Terdampak: hal. 101 (MATA), 116-118 (THT) — TIDAK terdampak di hal.
   95 dst. (Orthopaedi/Vaskuler/dll, nama spesialisasi lebih panjang).
   FIX: kecualikan eksplisit pola "PENGGOLONGAN OPERASI <kata lain>"
   (regex, BUKAN exact token kolom "PENGGOLONGAN OPERASI"/"KODE
   PENGGOLONGAN OPERASI" itu sendiri yg tetap is_class=True & aman)
   dari upward-merge, independen dari panjang teks sama sekali.
3. FIX MINOR TAMBAHAN: sebagian halaman py header "NAMA LAYANAN SAP"
   DUA KALI (kolom nama biasa + kolom versi huruf besar "SAP", isi
   teksnya cuma beda kapitalisasi, mis. "Aff CDL"+"AFF CDL", TANPA label
   kolom "TINDAKAN"/"KETERANGAN" sama sekali) — pola beda dari v15.2 #2
   (yang mensyaratkan pasangan label BEDA). FIX: deteksi kemunculan
   KEDUA label "NAMA LAYANAN SAP" (bukan cuma yang pertama) & perlakukan
   sama seperti kolom KETERANGAN (dibuang dari item_name).
   Diverifikasi via diff (page, item_code) v15.2→v15.3: 0 item
   bertambah/berkurang — HANYA konten (item_name/prices/sales_item_type)
   yang membaik, termasuk beberapa sub-header sah yang sebelumnya
   terlewat (mis. "KAMAR KHUSUS" hal. 9) ikut lebih akurat sbg efek
   samping perbaikan deteksi baris header.

=== v15.2 (audit lanjutan, laporan user: hal. 8 & kolom KETERANGAN
duplikat di item_name) ===

1. FIX BESAR: halaman 8 "TARIF TINDAKAN (IGD-RAWAT,RAWAT JALAN,RAWAT
   INAP, RUANG KHUSUS)" memakai layout kolom TERBALIK — "NAMA LAYANAN
   SAP" dicetak di KIRI, "KODE SAP" di KANANnya (kebalikan dari SEMUA
   varian PDF MIKA lain yang pernah ditangani, kode selalu di kiri).
   Model 2-zona code_x_end/name_x_end lama SELALU mengasumsikan urutan
   [KODE][NAMA] — code_x_end default (80.0) jatuh DI TENGAH teks nama
   sungguhan (x0≈59-225), sehingga: (a) teks nama asli (mis. "Hecting
   Luka Kecil") salah masuk kandidat "kode" (gagal cocok pola kode,
   dibuang diam-diam), (b) kode ASLI (mis. "IGDJ000015", x0≈238, JAUH
   di kanan) malah masuk kandidat "nama" & lolos jadi item_code lewat
   jalur fallback, menyisakan item_name KOSONG. item_name kosong lalu
   tertimpa current_type ("DOKTER UMUM", caption kolom kategori di atas
   tabel) lewat fallback baris "if not item_name and current_type".
   Terdampak: 57 item (SEMUA item di halaman 8), item_name-nya seragam
   salah jadi "DOKTER UMUM". FIX: ColMap.name_leading (True kalau header
   "NAMA LAYANAN SAP"/"NAMA PROSEDUR"/"NAMA ITEM" x0-nya JAUH di kiri
   drpd header "KODE SAP"/"SERVICE" — dideteksi via `context_rows`
   tambahan yg dikirim detect_column_map_zones() krn kedua baris header
   ini kadang TIDAK ter-merge ke all_header_spans lewat upward-merge
   biasa, lihat detect_column_map()) + jalur ekstraksi terpisah di
   extract_item_code_and_name() utk model 3-zona [NAMA][KODE][HARGA].
   Batas nyata antar zona dihitung dari x0 SPAN KODE ITEM SUNGGUHAN pada
   baris data (bukan x0 label header-nya, yang TIDAK sejajar dgn data).
2. FIX BESAR (dampak PALING LUAS di v15.2 — 30+ halaman): kolom
   "TINDAKAN"/"KETERANGAN" (uraian tambahan, dicetak SETELAH kolom
   "NAMA LAYANAN SAP" sungguhan, kadang duplikat persis teksnya — mis.
   "Homecare Exercise"+"EXERCISE" — kadang py detail tambahan, mis.
   "Transportasi Homecare"+"TRANSPORTASI HOMECARE 10 KM PERTAMA") ikut
   tersapu & digabung ke item_name (mis. "Homecare Exercise EXERCISE"
   alih-alih "Homecare Exercise" saja). Sebab: token "TINDAKAN"/
   "KETERANGAN" SUDAH lama dikenali sbg trigger name_x_end_raw (dibuat
   utk varian PDF LAIN yang HANYA py SATU kolom teks non-kode bernama
   "TINDAKAN", TANPA "NAMA LAYANAN SAP" terpisah) — di dokumen INI, KEDUA
   kolom itu ADA SEKALIGUS (3 kolom teks: KODE, NAMA, TINDAKAN/
   KETERANGAN), jadi name_x_end ikut melebar mencakup SELURUH kolom
   kedua juga. Terdampak: ratusan item di 30+ halaman (hal. 5, 7, 11,
   12, 14-16, 18-19, 22, 35-36, 60-64, 66-72, 75-79, 81-83 — daftar
   lengkap tergantung PDF, dicek via ColMap.name_only_x_end > 0). FIX:
   ColMap.name_only_x_end — kalau header "NAMA LAYANAN SAP"/"NAMA
   PROSEDUR"/"NAMA ITEM" DAN "TINDAKAN"/"KETERANGAN" SAMA-SAMA ada sbg
   kolom terpisah, hitung batas nyata antar keduanya dari DATA (posisi
   x0 "kandidat kedua" pada baris yang py PERSIS 2 teks non-kode
   non-harga — bukan dari x0 label header, yg lagi-lagi TIDAK sejajar
   dgn data) — dipakai HANYA oleh extract_item_code_and_name() saat
   membangun item_name, TIDAK mengubah name_x_end asli (tetap dipakai
   apa adanya oleh is_data_row_mika/assign_prices_mika utk batas zona
   harga, supaya tidak ada efek samping ke ekstraksi harga). GUARD
   PENTING: kalau pembatasan ini justru membuang SATU-SATUNYA kandidat
   teks suatu baris (baris yg TIDAK py pasangan [NAMA][KETERANGAN]
   dobel — mis. hal. 79 "Prolotheraphy USG Guided": baris label kelas
   kamar rowspan "VIP"/"UTAMA"/dst. YANG BERDIRI SENDIRI, kebetulan x0-
   nya jatuh di zona kanan), fallback ke zona penuh (perilaku SEBELUM
   fix ini) utk baris tsb — supaya data harga sah tidak ikut terbuang.
   Diverifikasi via diff (page, item_code) v15.1→v15.2: 0 item
   bertambah/berkurang di SELURUH dokumen — item_name-nya SAJA yang
   berubah (lebih pendek/bersih), jumlah & kode item identik persis.

=== v15.1 (audit terhadap PDF "Buku Tarif Mitra Keluarga Gading
Serpong Tahun 2026", berdasarkan hasil v14 "mikaGadingSerpong14.json")
===

RINGKASAN DAMPAK: 1.161 item bertanda sales_item_type = "NO KODE SAP
NAMA PROSEDUR" (baris header tabel yang bocor jadi kategori palsu) &
harga salah nyasar ke kolom warisan halaman jauh sebelumnya (mis.
"DOKTER OPERATOR": 1) → seluruh 1.161 item di 29 halaman "PENGGOLONGAN
OPERASI BEDAH <spesialisasi>" (hal. 95-124) kini py sales_item_type
caption spesialisasi yang benar (mis. "PENGGOLONGAN OPERASI BEDAH
ORTHOPAEDI") & prices berstruktur {"GOLONGAN": <label>} konsisten dgn
varian golongan cabang lain yang sudah tertangani.

1. FIX PALING BESAR: kolom klasifikasi golongan di dokumen ini memakai
   ejaan "KODE GOLONGAN" (angka urutan 1-7) + "JENIS GOLONGAN" (label
   teks "KECIL"/"SEDANG 1"/"BESAR 2"/dst.) — varian EJAAN LAIN LAGI dari
   pola yang sama sekali sudah dikenal utk cabang lain ("GOLONGAN" polos,
   "GOLONGAN OPERASI", "PENGGOLONGAN OPERASI"+"KODE PENGGOLONGAN
   OPERASI"), TAPI belum pernah ada di MIKA_CLASS_TOKENS/NON_CLASS_TOKENS
   sama sekali. PyMuPDF mencetak "KODE GOLONGAN" & "JENIS GOLONGAN"
   masing2 sbg SATU span PDF utuh (bukan 2 kata terpisah), sehingga
   _tokens_match_mika() (pencocokan token PERSIS thd MIKA_CLASS_TOKENS)
   gagal total mengenali baris header tabel ("NO"/"KODE SAP"/"NAMA
   PROSEDUR"/"KODE GOLONGAN"/"JENIS GOLONGAN") sbg kandidat col_map SAMA
   SEKALI → detect_column_map() balik None di SEMUA 29 halaman ini →
   col_map ke-inherit dari tabel HARGA Rupiah halaman jauh sebelumnya
   (struktur sama sekali tidak relevan) → 2 akibat sekaligus: (a) baris
   header tabel yg tidak pernah dikenali sbg y_header lolos tak
   ter-skip & bocor jadi sales_item_type palsu "NO KODE SAP NAMA
   PROSEDUR" di SEMUA item berikutnya di halaman itu, DAN (b) nilai
   golongan asli ("1"/"KECIL"/"SEDANG 1"/dst.) salah tertempel ke kolom
   harga SISA dari col_map warisan yang tidak relevan (mis. "DOKTER
   OPERATOR": 1 — angka urutan golongan disangka harga). FIX: tambah
   "JENIS GOLONGAN" ke MIKA_CLASS_TOKENS (collapse ke label canonical
   "GOLONGAN" di detect_column_map(), sama seperti varian "PENGGOLONGAN
   OPERASI"), + tambah "KODE GOLONGAN" ke NON_CLASS_TOKENS (dibuang
   bersih tanpa membentuk kolom kembar — companion numeriknya tidak
   perlu disertakan krn label teksnya sudah cukup deskriptif & posisi
   x0 kedua kolom terlalu jauh utk lolos deduplikasi <35px, yang kalau
   dipaksakan collapse keduanya jadi "GOLONGAN" justru akan mematikan
   is_golongan krn mensyaratkan TEPAT 1 kolom). Setelah fix ini,
   col_map.is_golongan aktif dgn benar → mekanisme _golongan_caption
   yang SUDAH ADA (generik, dibuat utk Kenjeran di v13) otomatis
   mendeteksi caption spesialisasi ("PENGGOLONGAN OPERASI BEDAH
   ORTHOPAEDI" dst, tercetak di ATAS baris header kolom) sbg
   sales_item_type per halaman TANPA perlu kode tambahan apapun.
2. FIX DEFENSIF: tambah kata "PROSEDUR" ke _NON_CLASS_LABEL_WORDS
   (dipakai _is_non_class_label_row()) — dokumen ini memakai label kolom
   nama "NAMA PROSEDUR" (bukan "NAMA LAYANAN SAP"/"NAMA ITEM" spt varian
   cabang lain yang sudah dikenal kosakatanya). Lapis pertahanan kedua
   di luar fix #1 di atas, berjaga-jaga kalau baris header serupa lolos
   ke jalur deteksi sales_item_type lewat jalur lain.
3. DIVERIFIKASI (bukan bug): halaman 107 "PENGGOLONGAN OPERASI OBGYN"
   (0 item, tanpa fix ini maupun sesudahnya) dicek manual via render
   halaman — tabel memang KOSONG di PDF sumber (cuma header tabel +
   blok tanda tangan direktur, tanpa satu baris data pun). Bukan bug
   parser.
4. FIX TAMBAHAN (ditemukan saat audit lanjutan pasca-fix #1, di luar
   laporan awal user):
   a) Nomor halaman running FOOTER (beda dari running HEADER yang sudah
      dikenali versi lama) bocor jadi item palsu (item_code kosong,
      item_name = angka halaman itu sendiri, mis. "96"/"119"/"120",
      kadang bahkan menimpa kode item ASLI di dekatnya jadi harga fiktif
      mis. "RADA030000": prices={"SUITE": 33}) — 19 item di seluruh
      dokumen. Dokumen ini JUGA mencampur ukuran halaman (A4/Letter/
      landscape) antar halaman, jadi FIX memakai margin RELATIF thd
      page.rect.height/width (bukan angka mutlak) supaya konsisten di
      semua orientasi/ukuran.
   b) FIX BESAR: jendela pencarian 15-baris di detect_column_map_zones()
      bisa "melompati" baris kandidat header SENDIRI kalau tabel
      BERIKUTNYA (dalam radius 15 baris) py skor token-kelas lebih
      tinggi — kasus nyata: hal. 18 "TARIF VISIT DOKTER RAWAT JALAN DAN
      RAWAT INAP" py 2 mini-tabel berkolom TUNGGAL ("TARIF" saja, 5+2
      baris) SEBELUM tabel utama 7-kolom (Suite/Eksekutif VIP/dst.) —
      mini-tabel pertama gagal jadi zona sendiri (col_map-nya "diambil
      alih" oleh tabel 7-kolom di bawahnya), sehingga: (i) baris header
      mini-tabel bocor jadi sales_item_type palsu "NO KODE SAP NAMA
      LAYANAN SAP KETERANGAN TARIF", DAN (ii) harga 5 item pertamanya
      salah tertempel ke kolom "SUITE" tabel 7-kolom yg TIDAK relevan
      (nilai kebetulan sama krn posisi x mirip, tapi key salah & 6 kolom
      lain kosong). FIX: kalau best_row hasil jendela lebar melompat
      >20pt dari baris kandidat awal, coba ulang dgn jendela sempit
      (4 baris, dipaksa mulai dari kandidat) — dipakai HANYA kalau
      jendela sempit itu SENDIRI mengonfirmasi kandidat awal sbg header
      valid (tidak ikut melompat lagi), supaya varian PDF lain yang
      sudah tertangani via jendela lebar tidak berubah perilakunya.
   c) FIX: halaman "PERATURAN TINDAKAN MEDIS (OPERASI/ ENDOSCOPY
      /ANGIOGRAFI)" (hal. 94 — judul section itu sendiri) berisi ATURAN
      bagi-hasil dokter operator/anestesi (tabel persentase "Tindakan
      I/II/III"), BUKAN tabel tarif — pola sama persis dgn "ATURAN
      TINDAKAN MEDIS" (Sidoarjo)/"KETENTUAN ..." yang SUDAH dikecualikan
      versi lama, tapi kata kuncinya ("PERATURAN") belum dikenali →
      14 item palsu berharga fiktif "HARGA": 0 (col_map warisan dari
      tabel SEWA SET TINDAKAN sebelumnya). FIX: tambah "PERATURAN" ke
      daftar prefix judul halaman non-tarif yang dikecualikan (guard ini
      HANYA memeriksa baris PALING ATAS halaman ybs, jadi 29 halaman
      "PENGGOLONGAN OPERASI BEDAH ..." berikutnya — section SAMA, judul
      halaman BEDA — tetap diekstrak normal, lihat fix #1).

RINGKASAN DAMPAK TOTAL v14→v15: 3.725 → 3.692 item bersih (19 item
nomor-halaman-palsu + 14 item aturan-non-tarif-palsu dibuang; item sah
TIDAK ADA yang hilang, diverifikasi via diff key (page, item_code,
item_name) v14 vs v15 — semua item yang hilang dikonfirmasi artefak).

KETERBATASAN YANG DIKETAHUI, BELUM DIPERBAIKI (di luar cakupan laporan
user, risiko regresi terlalu besar utk diubah tanpa audit lebih luas):
- 7 item di hal. 18 ("Konsultasi ... OnCall di IGD" dkk.) py
  sales_item_type = kode item itu sendiri (mis. "KONA000016") alih-alih
  kosong — pola KODE SAP ber-rowspan yang mencakup 2 baris nama
  sekaligus (limitasi is_orphan_code_row()/_resolve_orphan_codes() yang
  SUDAH didokumentasikan sejak versi lama: "kode ber-rowspan hanya
  ter-assign ke SATU baris terdekat"). Item_name-nya sendiri BENAR (teks
  memang tercetak dobel oleh PDF sumber di kolom NAMA LAYANAN SAP +
  KETERANGAN — bukan artefak parser).
- 33 item di hal. 33 "TARIF JASA DOKTER CATH LAB" py nama kolom
  "1/IMC/ICU/ISO/UTAMA" (kurang prefix "KELAS ", seharusnya "KELAS
  I/IMC/ICU/ISO/UTAMA") — fragmen "Kelas" yang dicetak PDF di ATAS baris
  header utama gagal ter-merge utk kolom spesifik ini (varian serupa di
  section lain SUDAH benar). Nilai harga di kolom ini tetap benar, cuma
  labelnya kurang lengkap.

=== v14 (audit PDF "Buku Tarif Mitra Keluarga Waru Tahun 2026") ===
Lihat komentar inline "v14 FIX (BUKU TARIF WARU)" tersebar di file ini
(halaman KONSULTASI RAWAT INAP ber-kolom RANK, halaman HOMECARE 2-kolom
bersebelahan, halaman DAFTAR ISI, guard is_golongan pada filter exclusion
"GOLONGAN" section title, dll — tidak ada ringkasan naratif terpisah
saat v14 dibuat, catatan lengkap ada di lokasi masing-masing fix).

=== v13 (audit terhadap PDF "Buku Tarif Mitra Keluarga Kenjeran Tahun
2026", berdasarkan hasil v12 "mikaKenjeran12.json") ===

RINGKASAN DAMPAK: 2.810 item (SEMUA bertanda section = "TARIF", salah
total) → 4.915 item, 56 section bersih & benar, 0 halaman (dari 239)
yang kehilangan data tarif/golongan riil.

1. FIX PALING BESAR: SEMUA item bertanda section = "TARIF" (bukan nama
   section sungguhan spt "ADMINISTRASI"/"LABORATORIUM"/dst). Sebab: varian
   PDF Kenjeran mencetak urutan judul halaman TERBALIK dari semua varian
   MIKA lain yang sudah ditangani parser ini — "TARIF MITRA KELUARGA
   KENJERAN" lalu "TAHUN 2026" DULU, BARU judul section-nya sendiri di
   baris ke-3 (mis. "ADMINISTRASI"). detect_page_headers() lama hanya
   mencari sinyal tanggal SETELAH baris judul; di sini sinyalnya ada
   SEBELUM baris judul, sehingga baris pertama ("TARIF MITRA KELUARGA
   KENJERAN") sendiri salah lolos jadi judul (dipangkas clean_section_
   title() jadi cuma "TARIF") dan judul asli di baris ke-3 TIDAK PERNAH
   terdeteksi. FIX: _TARIF_BRANCH_ONLY_RE mengenali & meng-skip baris
   pertama ini sbg non-judul, + sinyal posisi MUNDUR baru
   (is_title_by_preceding_date) yg mencari baris "TAHUN <tahun>"/"PER ..."
   SEBELUM baris kandidat (bukan sesudah) utk varian urutan terbalik ini.
2. FIX BESAR: token kelas harga GENERIK yang di varian PDF MIKA lain
   adalah LABEL KOLOM sungguhan (mis. "KAMAR OPERASI" kolom di tabel
   Cibubur, "OBSGYN" kolom di tabel lain) ternyata di Kenjeran adalah
   TEKS BARIS BIASA (judul section, sales_item_type dalam tabel, ATAU
   caption nama departemen/spesialisasi) yang KEBETULAN sama persis
   dengan token itu. Karena posisinya jauh di zona kiri (No./Service/
   Nama), bukan di zona kolom kelas harga, baris ini salah ke-merge jadi
   "kolom" palsu di detect_column_map()/detect_column_map_zones(),
   merusak code_x_end/name_x_end atau membuat is_golongan gagal aktif —
   berdampak ke SELURUH halaman terkait (0 item sama sekali). FIX: guard
   posisi x0 (_class_spans_in_zone, relatif thd batas kiri kolom kelas
   harga SUNGGUHAN di baris header asli — bukan cuma token tunggal exact-
   match, tapi SEMUA span bukan label No./Service/Nama) di detect_column_
   map(), + guard serupa (tolak zona baru berkolom SATU yang x0-nya jauh
   di kiri zona sebelumnya) di detect_column_map_zones(), + tie-break
   kedua (jumlah span dalam baris, bukan cuma jumlah hit token) saat >=2
   baris kandidat header py skor SAMA (mis. "OBSGYN" 1 hit vs baris
   header kolom asli "No/Service/.../Golongan" jg 1 hit — versi lama
   pilih yg PERTAMA/lebih atas scr keliru).
   Halaman yg diperbaiki lewat fix ini termasuk: hal. 17 "KAMAR OPERASI"
   (0→16 item, kolom Suite/Eksekutif/dst sebelumnya cuma 1 dari 5 terisi
   dgn key salah), hal. 5 "ADMINISTRASI" (kolom kombo ICU hilang total,
   harga 64.000 nyasar ke kolom salah), dan ~90 halaman "PENGGOLONGAN
   PROSEDUR OPERASI" ber-caption spesialisasi yg kebetulan match token
   kelas dari hospital lain (OBSGYN, dll — sebelumnya 0 item).
3. FIX: halaman "LAMPIRAN PROSEDUR OPERASI TARIF KHUSUS" (hal. 15, 0→6
   item) — salah kena jalur khusus tabel "Jasa Dokter Operasi"
   (ColMap.is_dept_grade, dirancang utk varian PDF lain yg TIDAK PERNAH
   punya kode item sama sekali), padahal halaman ini py kode item asli
   ("OPRD990001") sbg baris orphan. FIX: jalur is_dept_grade HANYA aktif
   kalau halaman benar2 TIDAK punya satupun kode item MIKA di manapun
   (_page_has_any_mika_code) — kalau ada, jatuh ke jalur ekstraksi biasa.
4. PERUBAHAN KEBIJAKAN (permintaan user saat ini): section "PENGGOLONGAN
   PROSEDUR OPERASI" (appendix klasifikasi golongan operasi, ~93 dari 239
   halaman PDF, kode+nama prosedur+label golongan spt "Besar 1"/"Kecil" —
   BUKAN harga Rupiah) SEBELUMNYA dibuang total oleh filter v9.1 (dibuat
   utk permintaan user branch RS lain). Filter itu DIMATIKAN di v13 —
   data ini signifikan & sah utk Kenjeran, jadi TETAP disertakan (prices
   = {"GOLONGAN": None}, raw_price_text = {"GOLONGAN": "<label>"}).
5. FIX: is_golongan_text() belum kenal label "Canggih" (level di atas
   Khusus) & "non grade" (section ENDOSKOPI, hal. 239) — 1 section
   (ENDOSKOPI, 18 item) gagal total tanpa fix ini.
6. FIX: baris yang MEMICU event judul section (row_y persis sama dgn y0
   event) tidak lagi ikut diproses ULANG sbg kandidat sales_item_type
   biasa sesudahnya (bisa MENIMPA current_type yg baru di-set, mis.
   caption spesialisasi golongan, dgn teks section itu sendiri).
7. FIX: caption nama spesialisasi (mis. "OBSGYN", "BEDAH UROLOGI") pada
   halaman "PENGGOLONGAN PROSEDUR OPERASI" — dicetak DI ATAS baris header
   kolom (zona judul halaman), tidak pernah lewat jalur is_section_header_
   mika() biasa (yg cuma proses baris DI BAWAH y_header) — sales_item_type
   selalu kosong/generik tanpa fix ini. FIX: _golongan_caption dideteksi
   eksplisit & dipakai sbg sales_item_type default utk seluruh halaman.

Keterbatasan yang diketahui & belum diperbaiki di v13 (dampak kecil,
terisolasi):
- Kode item ber-rowspan (1 kode berlaku utk BANYAK baris GOL KECIL..
  CANGGIH, mis. hal. 17 & 15) hanya ter-assign ke SATU baris terdekat,
  bukan ke semua baris dalam grupnya.
- 1 item formula persentase ("ADMB000001 Administrasi ... 8% dari Total
  Tagihan", hal. 5) tidak ikut terekstrak (item lain berpola sama di
  seluruh dokumen semuanya baris catatan kaki, bukan item tarif — sudah
  benar dikecualikan).

Riwayat perubahan dari v1/v2 asli (audit terhadap PDF "Mika - Kemayoran
2026 (V1)"):

=== v3 ===
1. FIX kolom "PRESIDENT SUITE" hilang / tertimpa kolom "SUITE" lain.
   Header 2-kata (mis. "PRESIDENT SUITE") sering dicetak PDF dalam 2 baris
   terpisah ("PRESIDENT" di atas, "SUITE" di bawah). Kode lama menolak
   menggabungkan keduanya karena kata pertama ("PRESIDENT") sendirian
   tidak dikenali sebagai token kelas harga → kolom "PRESIDENT SUITE"
   hilang total dan harganya nyasar/menimpa kolom "SUITE" asli. Terdampak
   di 17 halaman. Diperbaiki dengan MIKA_CLASS_PREFIX_TOKENS + merge
   baris/kolom multi-baris berdasarkan y0 aktual.
2. FIX section title yang tidak diawali kata "TARIF" tidak pernah
   dikenali (mis. "POLI SPESIALIS BEDAH UMUM"). Section lama pun
   "menempel" keliru ke banyak halaman berikutnya. Diperbaiki dengan
   deteksi posisi: judul MIKA selalu diikuti baris "PER <bulan> <tahun>".
3. FIX baris "TOTAL" yang jadi item kosong (tanpa kode & nama).
4. Rapikan label kolom gabungan ICU: "INT,ICU,PERINA,NICU,ISO,KELAS,I"
   → "INT/ICU/PERINA/NICU/ISO/KELAS I".

=== v4 (perubahan terbaru) ===
1. FIX BESAR: sales_item_type sebelumnya KOSONG di seluruh item. Sebabnya:
   deteksi sub-header mengandalkan flag *bold* PDF, padahal flag itu nyaris
   tidak pernah dipakai di dokumen ini (termasuk baris berkode seperti
   "CATA010001 Angiografi Koroner"). Diganti berbasis struktur: baris di
   dalam kolom tabel, boleh punya atau tidak item code, TAPI PASTI TIDAK
   punya harga sama sekali → sales_item_type. Baris tanpa kode & tanpa
   bold hanya dianggap sub-header kalau diawali huruf kapital (supaya
   tidak menelan lanjutan nama item yang wrap / baris footnote).
2. Item code sekarang "turun" ke item-item di bawah sales_item_type-nya
   kalau item itu tidak punya kode sendiri (mis. "CATA010001 Angiografi
   Koroner" → "Jasa dr Operator" & "Ruang Angiografi" di bawahnya sama-
   sama dapat item_code CATA010001), sampai ketemu kode baru.
3. Pola "X% ..." (mis. "34% dari Dokter Angiografi") BUKAN sales_item_type,
   melainkan item tersendiri dengan harga berupa formula persentase.
   Nama + teks "X% ..."-nya digabung jadi satu item_name, prices null.
4. Baris "Total" (subtotal, mis. halaman ESWL/Angiografi) dihapus di
   SEMUA section (bukan cuma yang eksplisit diminta).
5. Efek samping yang ditemukan & ditangani saat memperlonggar deteksi
   sub-header:
   - Baris footnote bernomor ("1. Biaya tersebut...") dikecualikan
     eksplisit (sempat salah tertangkap jadi item gara-gara memuat "X%").
   - Halaman "KETENTUAN ..." (aturan bagi hasil dokter) dan "GOLONGAN
     OPERASI ..." (tabel klasifikasi kecil/sedang/besar) bukan tabel
     tarif — dikecualikan total dari ekstraksi item (section tetap
     dilacak), karena strukturnya beda dan bisa "meminjam" col_map tabel
     tarif sebelumnya sehingga menghasilkan item palsu.
   - Baris "PER <bulan> <tahun>" berdiri sendiri kini dikecualikan
     eksplisit dari jalur sales_item_type di loop utama juga (dulu cuma
     dikecualikan di detect_page_headers), karena bisa lolos jadi
     sales_item_type palsu "PER 1 JANUARI 2026" di banyak section.
   - Nomor halaman running header/footer (angka murni di zona x0
     ~288-295, dekat batas atas halaman) dibuang total di extract_spans,
     karena kadang ikut ke-gabung ke baris sub-header di dekat batas atas
     (mis. "MSCT SCAN KONTRAS 103").
   - Baris di mana nama item + semua harganya menyatu jadi SATU span PDF
     (gagal ke-split oleh _split_multi_price_span) dikenali lewat pola
     angka beruntun (2+ kelompok "1,234,000") dan diperlakukan sebagai
     baris berharga (bukan sub-header), supaya tidak mencemari
     sales_item_type — item itu sendiri tetap tidak terekstrak (lihat
     catatan keterbatasan di bawah).
   - Fallback: kalau item_name hasil ekstraksi kosong tapi sales_item_type
     tersedia (mis. halaman paket Sleep Clinic di mana judul paket &
     baris kode+harga terpisah oleh bullet fasilitas), item_name memakai
     sales_item_type.

Ringkasan dampak v4 pada PDF "Mika - Kemayoran 2026 (V1)":
  - sales_item_type: 0/4480 item → 4.412/4.454 item terisi
  - 27 item pola "X% ..." terekstrak dengan benar, tersebar di banyak
    section (bukan cuma Angiografi Jantung)
  - Total item: 4.480 → 4.454 (26 baris "Total"/subtotal tambahan dihapus)

=== v5 (audit terhadap PDF "3400 - Sidoarjo 2026 (V1)") ===
1. FIX BESAR: kolom "Eksekutif" (ejaan Indonesia) tidak dikenali sama
   sekali (parser lama cuma tahu "EXECUTIVE" versi Inggris) → kolom itu
   dibuang total saat deteksi header, lalu SEMUA harga di kanannya salah
   tertempel ke kolom tetangga (mis. harga Suite nyasar ke Eksekutif,
   dst). Mencemari ribuan item di puluhan halaman. FIX: tambah
   "EKSEKUTIF" ke MIKA_CLASS_TOKENS.
2. FIX SANGAT BESAR: 33 halaman "PROSEDUR BEDAH ORTHOPEDI/PLASTIK/SARAF/
   THORAKS/UMUM/UROLOGI", "PROSEDUR MATA/OBSGYN/THT/GIGI DAN BEDAH MULUT/
   BEDAH DIGESTIF" (≈1.596 baris kode+nama prosedur) HILANG TOTAL dari
   hasil ekstraksi. Sebabnya: halaman-halaman ini pakai kolom "GOLONGAN"
   berisi label klasifikasi teks ("Kecil"/"Sedang 1-3"/"Besar 1-3"/
   "Khusus 1-3"), BUKAN kolom harga Rupiah, sehingga parser lama sama
   sekali tidak mengenali strukturnya (tidak ada kolom kelas harga yang
   cocok → col_map gagal terbentuk → semua baris di-skip). FIX: kenali
   "GOLONGAN" sebagai kolom sah (ColMap.is_golongan) + fungsi
   is_golongan_text() yang men-scope pengecekan nilai "Kecil/Sedang/
   Besar/Khusus" HANYA ke halaman yang col_map-nya memang terdeteksi
   sebagai tabel golongan satu-kolom (supaya tidak salah tangkap kata
   yang sama saat muncul sebagai bagian nama item biasa, mis. "Golongan
   Kecil" di halaman TARIF KAMAR OPERASI). Nilai golongan disimpan di
   raw_price_text (prices tetap None, karena bukan angka).
3. FIX BESAR: pada sebagian halaman ber-layout 6 kolom (Suite/Eksekutif/
   ICU-combo/Kelas II/Kelas III,ODC/Rawat Jalan), PDF menyatukan 2 label
   header kolom jadi SATU span PDF (mis. "Kelas III, ODC Rawat Jalan"
   yang seharusnya 2 kolom terpisah) — kolom "Rawat Jalan" pun hilang
   total dari col_map. FIX: split_merged_header_span() memecah span
   begini SEBELUM grouping kolom, khusus pola "<label kombo yang sah>
   RAWAT JALAN" di akhir span (dipersempit ke pola ini saja setelah
   pendekatan titik-potong generik terbukti merusak kombo ICU lain,
   mis. "PICU" ikut terpisah sendiri dari "ICU, ICCU, NICU, PICU").
4. FIX BESAR: assign_prices_mika() diganti dari "cari kolom ber-cx
   (titik tengah) terdekat" jadi "cari kolom yang rentang [x0_kolom,
   x0_kolom_berikutnya) memuat cx nilai". Nilai harga MIKA rata-KANAN
   dalam kolomnya sementara label header sering jauh lebih pendek dari
   lebar kolom → cx angka (mepet ke tepi kanan kolom) acap kali lebih
   dekat ke cx HEADER KOLOM SEBELAH KANAN ketimbang cx header kolomnya
   sendiri, khususnya di tabel 6-kolom yang sempit. Ini bikin
   nearest-cx lama SISTEMATIS salah taruh nilai Suite ke kolom
   Eksekutif, dst — bukan cuma di halaman ber-Eksekutif-hilang (poin 1),
   tapi berpotensi di semua tabel 6-kolom. Pendekatan rentang jauh lebih
   stabil karena batas kiri kolom tidak terpengaruh rata kanan/kiri isi
   selnya.
5. FIX: halaman "ATURAN TINDAKAN MEDIS" (hal. 3, khusus Sidoarjo — tabel
   aturan bagi hasil dokter operator/anestesi berupa persentase Operasi
   I/II/III, aturan CITO, dll., BUKAN tabel tarif) sebelumnya tertangkap
   jadi 16 item palsu berharga null. Dikecualikan total dari ekstraksi
   item, sama seperti pola KETENTUAN/GOLONGAN yang sudah ada
   sebelumnya (section tetap dilacak).
6. FIX: baris sub-header DI DALAM tabel yang kebetulan juga berawalan
   kata "TARIF" (mis. "TARIF TINDAKAN MEDIS KHUSUS" tepat di bawah tabel
   "TARIF TINDAKAN MEDIS", hal. 14-15) salah dikira JUDUL SECTION baru
   (menimpa section asli) alih-alih diisi ke sales_item_type — karena
   regex judul section ("^TARIF ...") tidak membedakan posisi baris.
   FIX: baik di detect_page_headers() maupun di loop utama, judul
   section baru HANYA diterima kalau baris itu posisinya di ATAS baris
   header kolom (row_y < col_map.y_header); tidak lagi "dilewatkan"
   hanya karena kebetulan bold. Memperbaiki sales_item_type kosong pada
   56 item (hal. 14-15).
7. FIX kecil: pada baris item dengan harga berupa formula persentase
   (mis. "Administrasi Rawat Inap" hal. 4, harga = "8% dari Total
   Tagihan Maksimal"), nomor urut baris ("1") ikut bocor jadi awalan
   item_name → "1 Administrasi Rawat Inap 8% dari...". FIX: buang span
   angka nomor urut (posisinya di kiri kolom kode) sebelum digabung jadi
   item_name.

Ringkasan dampak v5 pada PDF "3400 - Sidoarjo 2026 (V1)":
  - Total item: 2.525 → 4.104 (+1.579, terutama dari 33 halaman
    PROSEDUR/GOLONGAN yang sebelumnya 0 item sama sekali)
  - Item dengan harga yang KETUKAR/HILANG akibat bug kolom (poin 1,3,4)
    dan sekarang terverifikasi cocok dengan angka asli di PDF: ±2.126
    item berubah nilai harganya dibanding v4
  - 16 item palsu dari halaman ATURAN TINDAKAN MEDIS dihapus
  - sales_item_type terisi untuk 56 item tambahan (hal. 14-15)

=== v6 (audit terhadap PDF "Buku Tarif Mitra Keluarga Cibubur Tahun 2026") ===
1. FIX: nama rumah sakit salah terekstrak "Mitra Keluarga Cibubur TAHUN"
   (kata "Tahun" ikut kebawa dari nama file "..._Cibubur_Tahun_2026.pdf",
   beda dari cabang lain yang nama filenya langsung diakhiri angka tahun
   tanpa kata "Tahun"). FIX: get_hospital_name() sekarang membuang suffix
   "Tahun <tahun>" MAUPUN "<tahun>" saja di akhir nama file.
2. FIX PALING BESAR: seluruh dokumen Cibubur TIDAK PERNAH memakai baris
   "PER <bulan> <tahun>" sebagai baris tanggal berlaku halaman (beda dari
   Kemayoran/Sidoarjo/Slawi) — selalu "TAHUN <tahun>" berdiri sendiri,
   terpisah dari baris "MITRA KELUARGA <cabang>". Akibatnya
   detect_page_headers() (yang deteksi posisinya bergantung total pada pola
   "PER ...") GAGAL TOTAL mendeteksi section baru untuk semua judul halaman
   yang tidak diawali kata "TARIF" (mis. "PENGGOLONGAN OPERASI BEDAH UMUM")
   di SELURUH dokumen — section lama "menempel" keliru puluhan halaman ke
   depan, dan bahkan tanda tangan direktur di footer ("dr. Sri
   Widiyaningsih, MARS" / "Direktur") sempat ikut ke-capture jadi
   sales_item_type di sejumlah item. FIX: tambah _TAHUN_LINE_RE (pola
   "TAHUN <tahun>" berdiri sendiri) sebagai sinyal posisi alternatif,
   dipakai di detect_page_headers() maupun di pengecualian baris
   judul/tanggal pada loop utama. Sebagai efek samping baik, ini juga
   memperbaiki 262 item di 20 halaman (mis. TARIF LABORATORIUM, TARIF
   RADIOLOGI, TARIF TINDAKAN POLI GIGI, dll.) yang sales_item_type-nya
   sebelumnya keliru terisi literal string "TAHUN 2026" (bug v5 yang baru
   ketahuan lewat audit dokumen ini — baris "TAHUN 2026" belum pernah
   dikecualikan eksplisit di loop utama sebelum v6).
3. FIX: pencarian posisi baris tanggal (poin 2) tadinya patah kalau jarak
   piksel antar-baris judul→"TAHUN ..." > 40px dari baris judul ASLI, atau
   kalau judul section wrap ke 2 baris (mis. "PENGGOLONGAN OPERASI
   KEBIDANAN DAN" / "PENYAKIT KANDUNGAN", hal. 122-124). FIX: jarak sekarang
   dihitung ROLLING (dari baris sebelumnya, bukan dari baris judul asli),
   dan baris lanjutan judul (huruf kapital semua, tanpa harga/kode/token
   kelas) ikut digabung ke judul section serta ditandai "sudah dipakai"
   supaya tidak diproses ulang jadi judul section-nya sendiri yang keliru
   (cuma potongan baris ke-2, mis. section jadi "PENYAKIT KANDUNGAN" saja).
4. FIX SANGAT BESAR: 37 halaman "PENGGOLONGAN OPERASI BEDAH <spesialisasi>"
   (≈1.303 baris kode+nama+golongan prosedur, hal. 105-141) HILANG TOTAL.
   Sebabnya GANDA:
   a) Filter pengecualian halaman non-tarif ("KETENTUAN ...", "GOLONGAN
      ...", "ATURAN ...") di v5 memindai 12 baris pertama halaman (asal
      y0<250) — ini SALAH menangkap sel header kolom "GOLONGAN" (satu kata
      saja, bagian dari header 2-baris "GOLONGAN\nOPERASI") sebagai kalau
      itu JUDUL halaman "GOLONGAN OPERASI ...", padahal judul halaman
      sesungguhnya adalah "PENGGOLONGAN OPERASI BEDAH ..." (kata BEDA,
      bukan diawali "GOLONGAN"). FIX: filter sekarang HANYA memeriksa baris
      PALING PERTAMA halaman (judul asli selalu di situ) DAN mewajibkan
      lebih dari 1 kata (judul selalu berupa frasa, beda dari label kolom
      satu-kata).
   b) Nilai golongan "MINOR" tidak dikenali sama sekali oleh
      _GOLONGAN_VALUE_RE (cuma kenal Kecil/Sedang N/Besar N/Khusus N), dan
      "SEDANG" tanpa angka di belakangnya (varian tanpa sub-level) juga
      gagal cocok karena regex mewajibkan digit. FIX: tambah "Minor", dan
      digit sub-level jadi opsional untuk Sedang/Besar/Khusus.
   c) Urutan kolom tabel TERBALIK dari asumsi umum parser MIKA: nilai
      GOLONGAN dicetak PALING KIRI, baru KODE, baru NAMA prosedur (bukan
      kode+nama di kiri lalu kelas/harga di kanan seperti tabel MIKA
      lainnya) — kalau lewat pipeline zona kode/nama/harga standar,
      name_x_end jadi sangat sempit (mepet ke kolom GOLONGAN) sehingga kode
      & nama yang sebenarnya ada di sebelah KANAN salah terklasifikasi.
      FIX: tambah ColMap.golongan_leading (dideteksi lewat
      _is_golongan_leading()) + jalur ekstraksi khusus di parse_page() yang
      membaca tiap baris data sebagai [GOLONGAN][KODE][NAMA] berdasarkan
      urutan x0 kiri-ke-kanan, bukan lewat is_data_row_mika/
      assign_prices_mika/extract_item_code_and_name generik.
5. FIX SANGAT BESAR: 3 halaman (92 "TARIF TINDAKAN OBSGYN DI KAMAR
   BERSALIN", 93 "TARIF TINDAKAN INSEMINASI", 142 "TARIF TINDAKAN OPERASI
   BEDAH PLASTIK (ESTETIKA)") memakai header kolom "DOKTER OPERATOR"/
   "DOKTER ANESTESI"/"KAMAR OPERASI"/"KAMAR BERSALIN" — BUKAN kolom kelas
   kamar (VIP/SUITE/dst) seperti tabel MIKA pada umumnya, melainkan
   komponen jasa tindakan (jasa dokter operator, jasa dokter anestesi, sewa
   kamar). Karena tidak satupun token ini dikenali MIKA_CLASS_TOKENS,
   detect_column_map() GAGAL TOTAL membentuk col_map lokal di 3 halaman ini
   → parser meng-inherit col_map dari halaman TARIF KAMAR sebelumnya yang
   SAMA SEKALI TIDAK RELEVAN → 66-81 nilai harga per halaman SALAH
   TERTEMPEL ke label kelas kamar yang salah (mis. harga "Dokter Operator"
   tertulis seolah harga kelas kamar "II", harga "Dokter Anestesi" tertulis
   seolah "EKSEKUTIF", dst — bukan cuma hilang, tapi SALAH LABEL) atau
   hilang total (hal. 93: 0 item, padahal ada 1 item "Inseminasi" dengan 2
   komponen harga). FIX:
   a) Tambah token "DOKTER OPERATOR", "DOKTER ANESTESI", "KAMAR OPERASI",
      "KAMAR BERSALIN" ke MIKA_CLASS_TOKENS.
   b) Header kolom ini dicetak 2-baris ("DOKTER" di atas, "OPERATOR" di
      bawah) di mana TIDAK SATUPUN dari kedua baris itu adalah token kelas
      berdiri sendiri (beda dari pola lama "PRESIDENT SUITE" yang baris
      keduanya, "SUITE", sudah token sah sendiri) — mekanisme deteksi &
      merge header lama sama sekali tidak bisa mengenali pola ini. FIX:
      tambah MIKA_CLASS_SUFFIX_TOKENS (kata TERAKHIR token kelas 2-kata,
      dibatasi >=4 huruf supaya tidak menangkap suffix pendek generik
      seperti "A"/"B" dari "DELUXE A/B") dan pakai di _tokens_match_mika()
      supaya baris kandidat header & proses merge multi-baris bisa
      mengenali BAIK kata pertama (prefix) MAUPUN kata kedua (suffix).
   c) Efek samping dari (b): token suffix baru ("OPERASI" dari "KAMAR
      OPERASI") sempat ikut ke-merge secara salah ke kolom "GOLONGAN" di
      tabel golongan (poin 4) lewat header 2-baris "GOLONGAN\nOPERASI" yang
      TIDAK terkait sama sekali — menghasilkan label kolom gabungan
      "GOLONGAN OPERASI" yang gagal lolos filter token kelas (jadi kolom
      GOLONGAN ikut hilang). FIX: normalisasi label "GOLONGAN OPERASI" ke
      "GOLONGAN" saja di detect_column_map().
   d) Efek samping lain dari (b): token suffix generik ("OPERASI",
      "BERSALIN") sempat ikut menyeret baris SUB-HEADER DATA yang kebetulan
      berada dekat header asli (mis. "RUAB010001 KAMAR BERSALIN" di hal.
      94, 22px dari header kolom kelas kamar yang sudah benar) jadi ikut
      ter-merge sebagai kolom harga PALSU (selalu kosong). FIX: baris yang
      mengandung kode item MIKA asli (is_mika_item_code) TIDAK PERNAH
      diproses sebagai bagian header saat merge (kode item cuma pernah
      muncul di baris data/sub-header, tidak pernah di baris header kolom).

=== v6 lanjutan (audit ulang setelah laporan user: hal. 7 "TARIF KONSULTASI
    DOKTER RAWAT JALAN DAN RAWAT INAP") ===
1. FIX BESAR: hal. 7 memuat DUA tabel independen bertumpuk vertikal dalam
   SATU halaman — "Konsultasi Rawat Jalan" (1 kolom "TARIF" saja) diikuti
   "Konsultasi Rawat Inap" (9 kolom kelas kamar) di bawahnya. Arsitektur
   parser lama HANYA membentuk SATU col_map per halaman (skor tertinggi =
   jumlah token kelas persis di seluruh halaman), sehingga header 9-kolom
   yang skornya jauh lebih tinggi "menimpa" tabel 1-kolom di atasnya —
   harga TARIF tunggal salah tertempel ke kolom kelas kamar PERTAMA (mis.
   "III/ODC"), kolom kelas lain kosong. FIX: tambah detect_column_map_
   zones() yang memindai SEMUA baris kandidat header (bukan cuma satu
   "terbaik") dan membangun BEBERAPA ColMap sekaligus untuk satu halaman,
   masing-masing dengan jendela pencarian TERBATAS (bukan seluruh sisa
   halaman, supaya tidak "melompat" ke tabel lain yang skornya lebih
   tinggi jauh di bawah). parse_page() sekarang berpindah col_map begitu
   baris yang diproses melewati y_header tabel berikutnya, dan me-reset
   sales_item_type di titik pergantian tabel.
2. FIX BESAR: label kelas "UTAMA A" dan "UTAMA B" (kelas kamar khas Mitra
   Keluarga Cibubur, di antara Eksekutif dan Kelas I — lihat hal. 5 "Ruang
   Rawat - Utama A/B") TIDAK ADA di MIKA_CLASS_TOKENS. Akibatnya, di HAMPIR
   SELURUH tabel 9-kolom di dokumen ini (975+ item terdampak), label kolom
   gabungan 2-baris yang menyertakan "UTAMA A"/"UTAMA B" (mis. header
   "UTAMA A,\nEKSEKUTIF" atau "I, UTAMA B ,\nISOLASI") kehilangan bagian
   "UTAMA A/B"-nya SECARA DIAM-DIAM — nama kolom akhir cuma "EKSEKUTIF"/
   "ISOLASI" saja, padahal kolom itu berlaku untuk 2 kelas kamar sekaligus.
   Efek sampingnya JAUH lebih parah dari sekadar nama kolom terpotong: pada
   tabel yang juga punya kolom "RJ/III/ODC" terpisah (mis. hal. 15), span
   "UTAMA B ,"/"UTAMA A," yang gagal dikenali menyeret proses grouping
   kolom lain jadi kacau, membuat kolom "II" yang sah HILANG TOTAL dan
   nilai "RJ/III/ODC" salah tertempel ke kolom "II" — 3.079 item di ~100
   halaman terdampak kombinasi kedua efek ini. FIX: tambah "UTAMA A"/
   "UTAMA B" ke MIKA_CLASS_TOKENS, plus penanganan khusus supaya keduanya
   tetap satu kesatuan saat digabung dengan token lain (mis. "I, UTAMA B ,
   ISOLASI" → label kolom lengkap "I/UTAMA B/ISOLASI", BUKAN dipersingkat
   jadi "ISOLASI" saja atau terpecah jadi "I/UTAMA/B/ISOLASI").
3. FIX: kata "KELAS" yang dipakai sebagai judul PAYUNG di ATAS satu blok
   9-kolom (bukan bagian dari kelas manapun — lihat header hal. 7: "KELAS"
   membentang di atas III/ODC...NICU) kebetulan posisinya (cx) sangat dekat
   dengan kolom SUITE pada tabel ini, sehingga ikut ke-gabung ke grup kolom
   SUITE dan mengotori labelnya jadi "KELAS SUITE" — gagal lolos filter
   token kelas → SELURUH kolom SUITE hilang total dari col_map (bukan cuma
   nama salah, harganya juga hilang). FIX: tambah "KELAS" (kata tunggal
   saja, bukan "KELAS I/II/III") ke NON_CLASS_TOKENS supaya selalu diabaikan
   saat membentuk label kolom, sama seperti "SERVICE"/"TINDAKAN".
4. FIX: kolom kode (code_x_end) SELALU jatuh ke nilai fallback default
   80px karena kode header di dokumen ini konsisten memakai kata "KODE"/
   "KODE LAYAN" (bukan literal "SERVICE" yang jadi satu-satunya trigger di
   kode lama). Pada tabel yang kolom kodenya mulai lebih jauh ke kanan dari
   80px (mis. hal. 7: kode "KONA000001" mulai di x0=153.7), ini bikin
   ekstraksi nama item gagal total (item_name kosong / balik ke sales_item_
   type). FIX: "KODE" dan "KODE LAYAN" sekarang juga jadi trigger code_x_end,
   sama seperti "SERVICE".
5. FIX: sejumlah tabel (mis. hal. 7 tabel Konsultasi Rawat Jalan) mengawali
   SETIAP nama item dengan "-  " (bullet dash + 2 spasi) — pola ini
   leksikal identik dengan filter bullet footnote yang sudah ada
   (_looks_like_facility_note), sehingga nama item ikut ter-filter habis
   jadi kosong. FIX: kalau filter facility-note membuat name_spans kosong
   total padahal ada kandidat span, tetap pakai kandidat tsb (lebih baik
   nama ber-"-" daripada kosong sama sekali); dan buang prefix "- "/"• "
   dari item_name final untuk kerapian.
6. FIX: baris kelanjutan header multi-baris yang isinya cuma label non-
   kelas (mis. "KODE" + "KONSULTASI RAWAT INAP :" tercetak sendirian di
   baris ATAS baris kolom kelas kamarnya) lolos dari header-zone-skip dan
   salah tertangkap jadi sales_item_type ("KODE KONSULTASI RAWAT INAP :").
   FIX: baris di zona header yang mengandung LABEL NON_CLASS_TOKENS apapun
   (KODE, KODE LAYAN, SERVICE, TINDAKAN, dst.) sekarang selalu di-skip juga,
   bukan cuma yang mengandung token kelas/harga/ICU.

Ringkasan TAMBAHAN dampak audit lanjutan (di atas ringkasan v6 sebelumnya):
  - 3.079 item di ~100 halaman: kolom "UTAMA A"/"UTAMA B" yang sebelumnya
    hilang diam-diam kini muncul lengkap di label kolom; sejumlah kolom
    "II" yang sebelumnya HILANG TOTAL (nilainya salah tertempel ke kolom
    lain) kini muncul dengan nilai benar (lihat contoh hal. 15)
  - Kolom SUITE di hal. 7 yang sebelumnya hilang total kini muncul
  - 19 item di hal. 7 (tabel Konsultasi Rawat Jalan & Rawat Inap): kolom
    harga & nama item yang sebelumnya salah/rusak total kini benar,
    terverifikasi cocok manual dengan PDF sumber
  - Total item tetap 4.434 (fix ini murni tentang KETEPATAN label kolom &
    nilai harga yang sudah terekstrak, bukan menambah/mengurangi item)

Ringkasan dampak v6 pada PDF "Buku Tarif Mitra Keluarga Cibubur Tahun 2026":
  - Total item: 3.129 → 4.434 (+1.305)
  - 1.303 item (37 halaman "PENGGOLONGAN OPERASI BEDAH ...") yang
    sebelumnya 0 total kini terekstrak lengkap dengan section per
    spesialisasi bedah yang benar
  - Harga di hal. 92 (22 item), 93 (1 item), 142 (27 item) yang sebelumnya
    salah label total (atau hilang) kini berlabel benar (DOKTER OPERATOR/
    DOKTER ANESTESI/KAMAR OPERASI/KAMAR BERSALIN)
  - 262 item di 20 halaman lain: sales_item_type yang sebelumnya keliru
    berisi literal "TAHUN 2026" kini benar (kosong, sesuai data asli)
  - Semua 3.081 item di halaman yang tidak terdampak bug di atas
    diverifikasi identik 100% dengan hasil v5.1 (regression-check penuh,
    tanpa perubahan)
  - Nama rumah sakit: "Mitra Keluarga Cibubur Tahun" → "Mitra Keluarga
    Cibubur"

=== v7 (audit terhadap PDF "Buku Tarif Mitra Keluarga Cikarang Tahun 2026",
    diminta user setelah menemukan kolom POLI nyasar ke ISOLASI) ===
1. FIX BESAR (laporan user): kolom "POLI" (kolom ke-11, rawat jalan/
   poliklinik, khusus hal. 9 "TARIF JASA VISIT/KONSULTASI DOKTER") TIDAK
   ADA sama sekali di MIKA_CLASS_TOKENS. Akibatnya detect_column_map()
   gagal total mengenali kolom itu → nilainya nyasar/tertempel ke kolom
   ISOLASI (kolom terakhir yang DIKENALI, tepat di sebelah kirinya) lewat
   assign_prices_mika(). Bukan cuma hilang: 19 item "Jasa Konsul Rawat
   Jalan" (Klinik Dokter Spesialis, Klinik Dokter Umum, IGD, dst) SALAH
   LABEL sebagai tarif kelas kamar ISOLASI, padahal aslinya tarif POLI.
   FIX: tambah "POLI" ke MIKA_CLASS_TOKENS.
2. FIX BESAR: baris "orphan" — SATU kode item SAP berdiri sendiri, tanpa
   nama & tanpa harga sama sekali — muncul saat satu sel KODE SAP
   di-merge (rowspan) mencakup 2 baris NAMA LAYANAN atau lebih sekaligus
   (kode tercetak PDF vertically-centered di tengah sel gabungan, jadi
   TIDAK sejajar y dengan baris nama manapun → group_into_rows() selalu
   memisahkannya jadi baris sendiri). Kode lama SALAH mengira baris ini
   sub-header baru (is_section_header_mika() True krn ada kode tanpa
   harga) → teks kode itu sendiri (mis. "KONA000001") malah nyasar jadi
   ISI sales_item_type — menimpa ("Jasa Konsul Rawat Jalan KONA000001")
   atau bahkan MENGGANTI TOTAL ("KONA000015" doang) — SEKALIGUS kodenya
   sendiri tidak pernah terpakai jadi item_code item manapun. Terdampak
   24 item di 2 halaman (hal. 9, 68). FIX: is_orphan_code_row() mendeteksi
   pola ini SEBELUM sempat diproses jalur section/sub-header (baris
   dilewati, cuma dicatat posisi+kode+sales_item_type aktif saat itu ke
   `orphan_events`, TANPA menyentuh current_type/current_item_code sama
   sekali) — lalu _resolve_orphan_codes() menjodohkan tiap item TANPA
   kode ke kode orphan TERDEKAT (jarak y0) yang sales_item_type-nya sama,
   dijalankan SEKALI di akhir setelah SELURUH baris halaman selesai
   diproses. Pendekatan post-hoc ini penting karena jumlah baris yang
   dicakup satu rowspan TIDAK bisa dipastikan di awal (2 baris di hal. 9,
   4 baris di hal. 68 "RUAB010004" — diverifikasi visual lewat render
   halaman); assign langsung saat baris ditemukan (baik cuma mundur, cuma
   maju, atau keduanya dengan heuristik "kode keras/lunak") TERBUKTI
   SELALU salah di salah satu dari 2 pola tsb saat diuji.
3. FIX BESAR: label kolom kode/nama "gaya SAP" milik dokumen Cikarang
   ("KODE SAP", "NAMA LAYANAN SAP", bahkan pecahan "SAP" berdiri sendiri
   akibat artefak render PDF di hal. 53-54, serta "KODE SERVICE"/"NAMA
   SERVICE" di halaman golongan) TIDAK ADA di NON_CLASS_TOKENS lama (yang
   cuma kenal frasa generik "KODE"/"NAMA ITEM"). Baris label ini ikut
   "menempel"/menimpa sales_item_type di 70 dari 126 halaman dokumen
   (mis. "KODE SAP NAMA LAYANAN SAP Jasa Visit Rawat Inap" alih-alih
   "Jasa Visit Rawat Inap" saja). Terdampak 44 item di 7 halaman (hal. 9,
   51, 53, 54, 64, 66, 69). FIX: _is_non_class_label_row() — deteksi
   berbasis KOSAKATA KATA (bukan frasa persis), jauh lebih tahan
   terhadap variasi spasi/pemenggalan span PDF yang tak terduga.
4. FIX SANGAT BESAR (ditemukan lewat audit, di luar laporan awal user):
   blok tanda tangan direktur RS di footer SETIAP halaman ("dr. Dumarnisa
   Br Ginting, MARS" + baris jabatan "Direktur") ikut tertempel ke
   item_name item TERAKHIR pada masing-masing halaman. Sebab: baris nama
   dokter SELALU diawali huruf kecil ("dr.") sehingga lolos dari
   is_section_header_mika() (dikira lanjutan nama item yang wrap, bukan
   footer) dan jatuh ke jalur "orphan continuation" yang menggabungkannya
   ke item_name. Bug ini SISTEMIK — mengenai 57 item di hampir SEMUA
   halaman tabel tarif dokumen ini (mis. hal. 9: "Dokter Spesisalis Gigi
   On call IGD dr. Dumarnisa Br Ginting, MARS"). FIX: _is_footer_
   signature_line() — regex generik pola "dr. <Nama>, <gelar>" (bukan
   hardcode satu nama direktur, supaya tetap berfungsi kalau direktur RS
   berganti di update dokumen berikutnya) + baris jabatan "(Wakil )
   Direktur( Utama)?" — di-skip TOTAL di awal loop baris, sebelum sempat
   diproses jalur manapun.
5. FIX BESAR: hal. 51 "TARIF TINDAKAN DI RUANG VK" memakai 3 kolom harga
   komponen tindakan ("JASA DOKTER"+"OBSGYN", "JASA DOKTER"+"ANESTHESI",
   "RUANG"+"VK", header 2-baris) — TIDAK SATUPUN token ("OBSGYN"/
   "ANESTHESI"/"VK") dikenali MIKA_CLASS_TOKENS, sehingga
   detect_column_map_zones() gagal total membentuk col_map lokal di
   halaman ini → col_map ke-inherit dari halaman sebelumnya (struktur tak
   relevan) → 2 dari 3 kolom harga PER ITEM (14 item) HILANG TOTAL secara
   diam-diam (cuma kolom pertama yang tersisa, dilabeli "TARIF" oleh
   fallback). Diverifikasi lewat pemindaian seluruh 52 halaman ber-kolom-
   tunggal "TARIF": hal. 51 SATU-SATUNYA yang punya >1 angka harga per
   baris data di PDF sumber (yang lain genuinely tabel 1-kolom, jadi
   tidak disentuh). FIX: tambah "OBSGYN", "ANESTHESI", "VK" ke
   MIKA_CLASS_TOKENS.

Ringkasan dampak v7 pada PDF "Buku Tarif Mitra Keluarga Cikarang Tahun
2026" (dibandingkan v6.1, exact same 2.326 item total — murni perbaikan
ketepatan, bukan tambah/kurang item):
  - 124 dari 2.326 item berubah (58 halaman terdampak), rinciannya:
    57 item_name (footer direktur terbuang), 68 sales_item_type (label
    SAP/kode orphan terbuang), 12 item_code (kode orphan yang sebelumnya
    kosong kini terisi benar), 39 prices+raw_price_text (kolom POLI hal.
    9 + 3-kolom komponen hal. 51)
  - Diverifikasi: TIDAK ADA item hilang/bertambah di halaman manapun
    (jumlah item per halaman identik dengan v6.1); seluruh 124 perubahan
    terklasifikasi rapi ke salah satu dari 4 kategori fix di atas (tidak
    ada perubahan "misterius" yang tak bisa dijelaskan)

CATATAN KETERBATASAN YANG BELUM DIPERBAIKI (di luar scope audit ini):
  - Sejumlah kecil baris di mana PDF menyatukan nama item + SEMUA
    harganya jadi satu span teks tunggal (fungsi pemisah multi-harga
    gagal memecahnya). Baris ini sudah TIDAK LAGI mencemari
    sales_item_type (v4), tapi datanya sendiri masih belum ikut
    terekstrak sebagai item (silently dropped, sama seperti sebelumnya).
    Contoh: "Reposisi Tertutup Dislokasi Jari Tangan" di halaman 49.
    Perbaikan penuh butuh logika pemisahan multi-harga yang lebih pintar.

=== v8 (perubahan tanpa changelog naratif terpisah — lihat komentar "v8:"
    tersebar di kode: token "DEPARTMENT"/"UNIT"/"GRADE" + jalur ekstraksi
    tabel "Jasa Dokter Operasi", token header 2-kata "SERVICE CODE"/
    "DESCRIPTION SERVICE", dan beberapa guard kecil lain) ===

=== v9 (audit terhadap PDF "Buku Tarif Mitra Keluarga Bekasi Tahun 2026") ===
1. FIX PALING BESAR: 38 halaman "PENGGOLONGAN OPERASI KEBIDANAN/BEDAH
   UMUM/DIGESTIVE/ORTHOPEDI/UROLOGI/ONKOLOGI/PLASTIK/ANAK/VASKULER/MULUT/
   THT/MATA/NYERI (IPM)/BEDAH SYARAF" (≈1.780 baris kode+nama+golongan
   prosedur, hal. 5-42+49-50) HILANG TOTAL dari hasil ekstraksi. Sebab
   GANDA:
   a) _GOLONGAN_VALUE_RE lama cuma kenal format "Kecil"/"Sedang N"/
      "Besar N"/"Khusus N"/"Minor" (gaya Sidoarjo/Cibubur) — PDF Bekasi
      memakai format SAMA SEKALI BEDA: "GOL. I (KECIL)", "GOL. III A
      (BESAR 1)", "GOL. KHUSUS I", dst. Tidak satupun baris golongan
      cocok → col_map gagal terbentuk di 38 halaman. FIX: perluas regex
      menangani pola "GOL. <angka romawi>[ <A/B>][ (<label>)]" dan
      "GOL. KHUSUS <angka romawi>".
   b) Bahkan setelah (a), header kolom "GOLONGAN OPERASI" tetap tidak
      dikenali di dokumen ini karena dicetak dalam SATU span PDF utuh
      ("GOLONGAN OPERASI"), beda dari cabang lain yang mencetaknya 2
      baris terpisah ("GOLONGAN"/"OPERASI", sudah dinormalisasi sejak
      v6). Token gabungan 2-kata ini tidak pernah cocok dgn token
      tunggal "GOLONGAN" di MIKA_CLASS_TOKENS (pencocokan persis, bukan
      substring). FIX: tambah "GOLONGAN OPERASI" sbg token tersendiri.
   Dampak gabungan (a)+(b): 2.944 → 4.728 item (+1.784, +60%).
2. FIX BESAR: kolom harga ke-3 dari 5 ("I/ RUANG KHUSUS *" — gabungan
   kelas I & ruang khusus ICU/ICCU/IMC/NICU/Perina/Isolasi) HILANG TOTAL
   di 33 halaman "TARIF PEMAKAIAN KAMAR OPERASI, HONOR DOKTER BEDAH &
   ANESTHESI" dan tabel sejenis (hal. 46-126) — 1.226 nilai harga
   terbuang diam-diam (bukan cuma hilang dari output, TIDAK ADA jejak di
   4 kolom sisanya bahwa kolom ke-5 ini pernah ada). Sebab: regex
   _I_R_KHUSUS_RE lama cuma kenal singkatan "I & R.KHUSUS"/"I/R.KHUSUS"
   (kata "Ruang" disingkat "R."); PDF Bekasi mengeja penuh "I/ RUANG
   KHUSUS *" (kata "RUANG" utuh + tanda bintang footnote). FIX: perluas
   regex menerima kata "RUANG" penuh & tanda "*" opsional; tambah
   jalur penamaan kolom khusus supaya label akhir tetap bersih
   ("I/R.KHUSUS", bukan "I/RUANG/KHUSUS/*" hasil tokenizer generik).
3. FIX: judul section yang SAMA tapi beda jumlah spasi di sekitar tanda
   baca (mis. "KAMAR OPERASI ,  HONOR  DOKTER" vs "KAMAR OPERASI, HONOR
   DOKTER" — 2 varian spasi tercetak berselang-seling di halaman
   berbeda) dianggap 2 section BERBEDA (string compare persis), memecah
   1 tabel jadi 2 section palsu. FIX: clean_section_title() sekarang
   mengolaps semua whitespace beruntun + spasi sebelum tanda baca.
4. FIX: hal. 44 "TARIF JASA VISIT/KONSULTASI DOKTER" — kode
   ("KOND000001") + label departemen ("Spesialis"/"SubSpesialis/
   Konsultan") yang berlaku utk BLOK 9 baris kelas kamar sekaligus
   (SUITE/EXECUTIVE/I,ISOLASI/II/III/ICU/INT/NICU/PERINA) dicetak
   VERTICALLY CENTERED persis di baris kelas kamar TENGAH blok (bukan di
   baris pertama) — group_into_rows() menyatukannya jadi 1 baris fisik
   dgn baris kelas-tengah itu, sehingga item_code cuma menempel di 1
   dari 9 baris (8 lainnya kosong) & label departemen nyasar jadi bagian
   item_name baris tengah ("Spesialis III" alih-alih "III"). FIX: fungsi
   post-process baru _fix_rowspan_dept_kelas_blocks() mendeteksi pola
   "<dept> <label kelas murni>" berkode + tetangga baris kelas TANPA
   kode, lalu menyebar kode & label departemen (dipindah ke
   sales_item_type, mis. "Jasa Visit Rawat Inap - Spesialis") ke SELURUH
   baris blok. Juga naikkan max_dist _resolve_orphan_codes() 60px→130px
   sbg pengaman tambahan utk pola rowspan besar serupa.

Ringkasan dampak v9 pada PDF "Buku Tarif Mitra Keluarga Bekasi Tahun
2026": 2.944 → 4.728 item total (+1.784, +60,6%); 1.226 nilai harga
tambahan terisi di kolom I/R.KHUSUS yang sebelumnya kosong; 2 section
"KAMAR OPERASI ..." palsu digabung jadi 1 (50 item); 18 item hal. 44
mendapat item_code & item_name yang benar (sebelumnya 16/18 item_code
kosong).

=== v9.1 (audit lanjutan, laporan user: hal. 49) ===
1. FIX: kolom "I/R.KHUSUS" MASIH hilang di 44 halaman "PENGGOLONGAN
   OPERASI BEDAH SYARAF" (hal. 49-50) & tabel sejenis (hal. 54-55,
   113-118) — 567 nilai harga terdampak. Beda dari fix v9 poin 2 (yang
   HANYA menangani kasus header "I/ RUANG "+"KHUSUS *" ke-merge lewat
   companion token lain, mis. "KELAS", di baris fisik yang sama): di
   halaman ini KEDUA fragmen header berdiri SENDIRI-SENDIRI tanpa
   companion token apapun, sehingga (a) upward/downward merge loop di
   detect_column_map() menilai keduanya BUKAN baris kelas (is_class=
   False) → di-skip, DAN (b) detect_column_map_zones() bahkan tidak
   pernah memasukkan baris "I/ RUANG " ke jendela pencarian tabel sama
   sekali (window dimulai dari baris kandidat PERTAMA yang lolos
   is_candidate, yaitu baris SUITE/EXECUTIVE/dst — baris "I/ RUANG " di
   ATASnya sudah terlewat sebelum window dibentuk). FIX: tambah regex
   khusus _I_R_KHUSUS_FRAGMENT_RE yang mengenali fragmen "I/ RUANG" atau
   "KHUSUS *" BERDIRI SENDIRI, dipakai di 3 titik: is_class() upward &
   downward merge loop, DAN is_candidate() di detect_column_map_zones().
2. PERUBAHAN PERMINTAAN USER: seluruh item dari tabel "PENGGOLONGAN
   OPERASI ..." yang HANYA berupa klasifikasi golongan (kolom GOLONGAN
   berisi label teks "GOL. I (KECIL)", dst — bukan harga Rupiah, lihat
   fix v9 poin 1) sekarang DIBUANG dari output (1.910 item). Section
   yang judulnya kebetulan sama ("PENGGOLONGAN OPERASI BEDAH SYARAF")
   tapi ISINYA tabel harga Rupiah sungguhan (hal. 49-50, 126 item) TETAP
   masuk — filter berbasis STRUKTUR prices (hanya key "GOLONGAN"), bukan
   judul section, supaya tidak salah buang.

Ringkasan dampak v9.1: 4.728 → 4.402 item net (2.944 baseline v8.1 →
+1.784 item PENGGOLONGAN harga-real bertahan, −1.910 item golongan-only
dibuang, +567 nilai harga I/R.KHUSUS tambahan terisi di item yang
tetap ada).

=== v11 (audit PDF "Buku Tarif Mitra Keluarga Kalideres Tahun 2026") ===
1. FIX PALING BESAR: banyak baris item di PDF ini mencetak KODE + NAMA
   ITEM MENYATU dalam SATU span PDF (mis. "LABA100100 Seri DHF "), pola
   yang TIDAK PERNAH ditangani versi sebelumnya (yang selalu asumsi kode &
   nama sbg 2 span terpisah). Span gabungan begini gagal masuk ke
   code_spans MAUPUN name_spans sekaligus -> baris HILANG TOTAL (bukan
   cuma kodenya). Terverifikasi 669 span begini di 23 halaman, termasuk
   menghapus 2 section SELURUHNYA ("TARIF TINDAKAN POLI BEDAH THORAX" &
   "TARIF HEMODIALISA") dan memangkas "TARIF LABORATORIUM" dari ratusan
   item jadi cuma 91. FIX: _split_code_name_combo_span() di extract_spans().
2. FIX: nama item PANJANG + SEMUA harganya (bukan cuma 1) menyatu jadi 1
   span (mis. halaman Poli Okupasi) - generalisasi _split_multi_price_span().
3. FIX AKURASI: split span gabungan sekarang pakai posisi kata ASLI PDF
   (page.get_text('words')) lewat _split_by_tokens(), bukan interpolasi
   proporsional karakter - cara lama bisa meleset 1 kolom kalau lebar
   karakter nama (huruf) beda jauh dari lebar karakter angka.
4. FIX: fragmen header 2-baris "EKSEKUTIF/"+"VIP" (gap y0 tidak seragam,
   kadang di ATAS baris header utama kadang di BAWAH) bocor jadi
   sales_item_type palsu "EKSEKUTIF/" di 131 item (halaman tanpa sub-header
   asli sebelum item pertama, mis. "TARIF ESWL"). FIX: 2 patch di
   parse_page() - exact-match token diperlonggar (buang tanda baca
   trailing) + skip eksplisit fragmen SATU-SPAN tepat di atas y_header.
5. FIX: formula persentase ("35% dari Operator") yang terpecah jadi 3
   baris fisik terpisah (angka % sendiri, kode+nama di tengah, lanjutan
   teks di bawah - hal. ESWL/Endoskopi) tidak pernah tertangkap sbg item
   sama sekali. FIX: _merge_orphan_percent_rows() sebelum loop utama.
6. FIX BESAR: 1.361 item di 12 section "PROSEDUR ..." (hal. 85-116) -
   tabel KLASIFIKASI GOLONGAN OPERASI (kode+nama+angka golongan+label teks
   KECIL/SEDANG/BESAR/KHUSUS, TANPA harga Rupiah sama sekali) - sebelumnya
   LOLOS filter exclude yang sudah ada dgn data RUSAK (item_name kosong,
   angka golongan nyasar jadi "harga" palsu di kolom kelas kamar yg salah)
   karena header kolomnya ("KODE PENGGOLONGAN OPERASI"/"PENGGOLONGAN
   OPERASI" - varian ejaan beda dari "GOLONGAN OPERASI" yg sudah dikenal)
   gagal dikenali col_map sama sekali, sehingga parser meng-inherit col_map
   tabel HARGA halaman sebelumnya (struktur beda total). FIX: kenali kedua
   varian token ini + normalisasi ke "GOLONGAN" (MIKA_CLASS_TOKENS +
   detect_column_map()), sehingga konsisten ter-exclude oleh filter v9.1
   yang sudah ada - SESUAI PERMINTAAN USER (golongan operasi tidak perlu
   masuk output karena bukan harga, cuma angka klasifikasi biasa).
7. FIX: halaman "TARIF PROSEDUR OPERASI" (hal. 84) - SATU-SATUNYA halaman
   berlayout TRANSPOSED (baris = golongan operasi, kolom = kelas kamar)
   YANG BERISI TARIF RUPIAH ASLI (SEWA KAMAR OPERASI & HONOR DOKTER
   OPERATOR), beda dari poin 6 di atas (itu klasifikasi tanpa harga, ini
   harga sungguhan) - header 2 kolom kirinya tersebar di 3-4 baris fisik
   dgn gap TIDAK SERAGAM, di luar jangkauan algoritma merge header standar
   -> 0 item. FIX: handler khusus _extract_tarif_prosedur_operasi_page(),
   dipanggil langsung dari parse_pdf() berdasarkan deteksi judul halaman,
   bekerja langsung dari page.get_text('words') (posisi kata presisi,
   bypass total dari pipeline ColMap umum). +36 item tarif Rupiah asli.
8. PERUBAHAN PERMINTAAN USER: item dengan harga formula persentase (mis.
   "34% dari Dokter Angiografi") sebelumnya prices=None/"-" di semua kelas
   tarif (v10), sempat direvisi jadi 0 di SEMUA kelas tarif, lalu
   direvisi LAGI oleh user: sekarang cukup SATU field generik "HARGA": 0
   saja (bukan diulang di tiap kolom kelas kamar VIP/I/II/III/RJ, karena
   formula persentase tidak punya nilai per-kelas-kamar yang berbeda).

Ringkasan dampak v11 pada PDF "Buku Tarif Mitra Keluarga Kalideres Tahun
2026": 3.470 -> 2.822 item net (+969 item dari fix #1-5,7 yang sebelumnya
hilang/rusak akibat bug ekstraksi, -1.361 item golongan-only exclude sesuai
poin 6, +36 item tarif Rupiah asli hal. 84 exclude poin 7). 0 item_name
kosong tersisa (dulu 860). 0 kebocoran sales_item_type "EKSEKUTIF/" tersisa
(dulu 130+). Semua section tarif dari DAFTAR ISI PDF (di luar section
golongan-klasifikasi yg memang di-exclude) terverifikasi lengkap lewat
cross-check kode item vs DAFTAR ISI PDF.
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

import pymupdf as fitz  # pymupdf ≥ 1.24

# ─────────────────────────────────────────────────────────────
# KONSTANTA MIKA
# ─────────────────────────────────────────────────────────────

# Token kelas harga yang dikenali di header kolom MIKA
MIKA_CLASS_TOKENS = {
    # Kelas kamar standar
    "VIP", "VVIP",
    "I", "II", "III",
    "KELAS I", "KELAS II", "KELAS III",
    "KELAS 1", "KELAS 2", "KELAS 3",
    # ICU / ruang khusus
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC", "INT",
    "PERINA", "ISOLASI", "ODC", "UGD", "IGD", "OPD",
    # Rawat jalan
    "RJ", "RAWAT JALAN",
    # v18 FIX (audit Kelapa Gading, hal. 33 "TINDAKAN POLI FISIOTERAPI &
    # PAKET MODALITAS"): "RAJAL" — singkatan "Rawat Jalan" khas cabang
    # ini, dicetak sbg bagian kolom kombo "Kelas III / ODC/ Rajal" (beda
    # dari singkatan "RJ" yg sudah dikenal). Tanpa token literal ini,
    # _is_class_combo() menolak SELURUH kombo ("KELAS III"/"ODC" lolos,
    # tapi "RAJAL" tidak — all() gagal krn satu bagian gagal), sehingga
    # kolom harga PALING KANAN di banyak tabel cabang ini (nilainya
    # genuine ada di PDF, mis. 211.000 utk "Electrikal Stimulation")
    # gagal lolos filter validasi kolom & hilang total dari col_map.
    "RAJAL",
    # Kolom poliklinik (rawat jalan tunggal) — mis. hal. 9 "TARIF JASA
    # VISIT/KONSULTASI DOKTER": tabel "Jasa Konsul Rawat Jalan" memakai
    # kolom "POLI" sebagai kolom harga ke-11 (setelah ISOLASI). Token ini
    # TIDAK ADA di v6.1 sama sekali, sehingga kolom POLI gagal terdeteksi
    # total oleh detect_column_map() → harganya nyasar/tertempel ke kolom
    # ISOLASI (kolom terakhir yang DIKENALI, tepat di sebelah kirinya)
    # lewat assign_prices_mika() (nilai tanpa kolom sah jatuh ke kolom
    # rentang x0 terdekat yang valid). BUKAN cuma hilang: setiap tarif
    # "Jasa Konsul Rawat Jalan" (Klinik Dokter Spesialis, Klinik Dokter
    # Umum, IGD, dst — 19 item di hal. 9) SALAH LABEL sebagai tarif kelas
    # kamar ISOLASI, padahal aslinya tarif POLI (rawat jalan).
    "POLI",
    # Kolom komponen jasa tindakan VK (khusus hal. 51 "TARIF TINDAKAN DI
    # RUANG VK"): header 2-baris "JASA DOKTER"/"OBSGYN" & "JASA
    # DOKTER"/"ANESTHESI" & "RUANG"/"VK" — TIDAK SATUPUN token bawahnya
    # ("OBSGYN"/"ANESTHESI"/"VK") dikenali sebagai kelas harga, sehingga
    # detect_column_map_zones() GAGAL TOTAL membentuk col_map lokal di
    # halaman ini → col_map ke-inherit dari halaman sebelumnya (struktur
    # sama sekali tidak relevan) → 2 dari 3 kolom harga per item (14 item)
    # HILANG TOTAL secara diam-diam (cuma kolom pertama, "TARIF", yang
    # tersisa; nilai Jasa Dokter Anesthesi & Ruang VK terbuang).
    "OBSGYN", "ANESTHESI", "VK",
    # Suite / executive
    "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE",
    "EXECUTIVE", "EXECUTIVE SUITE", "EKSEKUTIF",
    "DELUXE", "DELUXE A", "DELUXE B",
    "BASIC", "STANDARD", "STANDAR",
    # Kelas "Utama A"/"Utama B" (khas Mitra Keluarga Cibubur, di antara
    # Eksekutif dan Kelas I — lihat hal. 5 "Ruang Rawat - Utama A/B").
    # Tanpa token ini, label kolom gabungan 2-baris yang menyertakan
    # "UTAMA A"/"UTAMA B" (mis. header "UTAMA A,\nEKSEKUTIF" atau "I, UTAMA
    # B ,\nISOLASI") kehilangan bagian "UTAMA A/B"-nya — bukan cuma
    # dipersingkat, TAPI DIBUANG DIAM-DIAM — nama kolom akhir jadi cuma
    # "EKSEKUTIF"/"ISOLASI" saja, padahal kolom itu sebenarnya berlaku untuk
    # 2 kelas sekaligus.
    "UTAMA A", "UTAMA B",
    # v10 FIX: label "R. KHUSUS" (singkatan "Ruang Khusus") dipakai di
    # kolom kombo 3-baris "KELAS I"/"UTAMA B"/"R. KHUSUS" (hal. 10 "TARIF
    # TINDAKAN DI IGD DAN BANGSAL" Depok, dst — 1 kolom harga berlaku utk
    # ketiga kelas sekaligus). Tanpa token ini, span "R. KHUSUS" (baris
    # ke-3 header, TIDAK py companion token kelas apapun sendirian) tidak
    # dikenali is_class_token_span() → guard "kelas vs bukan-kelas tak
    # boleh gabung" di grouping cx MENOLAK menyatukannya dgn grup
    # "KELAS I"/"UTAMA B" di sebelahnya (walau cx-nya persis sama) →
    # kolom pecah jadi 2 grup (satu cuma "R. KHUSUS" sendirian, gagal
    # lolos filter kolom sah krn bukan combo yg dikenal; satu lagi
    # "KELAS I UTAMA B" kehilangan komponen "R. KHUSUS"-nya). Beda akar
    # masalah dari _I_R_KHUSUS_RE/_I_R_KHUSUS_FRAGMENT_RE yang sudah ada
    # (itu utk pola "I & R.KHUSUS" SATU kolom mandiri; di sini "R. KHUSUS"
    # cuma salah satu dari 3 baris label combo yang py "KELAS I"/"UTAMA B"
    # sbg companion di baris lain).
    "R. KHUSUS",
    # Kolom harga tunggal
    "TARIF", "HARGA", "BIAYA",
    # Kolom klasifikasi golongan operasi/prosedur (non-uang, mis. halaman
    # "PROSEDUR BEDAH ..." di Sidoarjo: nilai selnya bukan Rp melainkan
    # label "Kecil"/"Sedang 1"/"Besar 2"/"Khusus 3", lihat is_golongan_text())
    "GOLONGAN",
    # v9 FIX: pada PDF Bekasi, label kolom "GOLONGAN OPERASI" dicetak dalam
    # SATU span PDF utuh (bukan 2 baris terpisah "GOLONGAN"/"OPERASI"
    # seperti varian cabang lain yang sudah tertangani lewat normalisasi
    # "GOLONGAN OPERASI"→"GOLONGAN" di detect_column_map()). Karena
    # _tokens_match_mika() mencocokkan token PERSIS terhadap
    # MIKA_CLASS_TOKENS, teks gabungan "GOLONGAN OPERASI" (dengan spasi,
    # satu token) TIDAK PERNAH cocok dengan "GOLONGAN" saja → baris header
    # tabel ("KODE SERVICE"/"NAMA LAYANAN SAP"/"GOLONGAN OPERASI") gagal
    # jadi kandidat sama sekali → detect_column_map_zones() GAGAL TOTAL
    # membentuk col_map di halaman ini → SELURUH 14 halaman "PENGGOLONGAN
    # OPERASI BEDAH/KEBIDANAN/MATA/THT/dll ..." (>1.500 baris kode+nama+
    # golongan prosedur) HILANG TOTAL dari hasil ekstraksi. FIX: kenali
    # juga varian token gabungan 2-kata ini secara langsung; normalisasi
    # "GOLONGAN OPERASI"→"GOLONGAN" di bawah tetap dipertahankan untuk
    # kasus 2-baris varian cabang lain.
    "GOLONGAN OPERASI",
    # v11 FIX (audit PDF Kalideres): varian EJAAN LAIN dari kolom
    # klasifikasi golongan yang sama persis fungsinya — dokumen ini
    # memakai "PENGGOLONGAN OPERASI" (awalan "PENG-", bukan "GOLONGAN
    # OPERASI" polos) sbg label kolom teks (nilai "KECIL"/"SEDANG 1"/
    # "BESAR 2"/dst.), DIDAMPINGI kolom terpisah "KODE PENGGOLONGAN
    # OPERASI" berisi angka urutan golongannya (1/2/5/6/8/9/10 — BUKAN
    # harga Rupiah). Tanpa token ini, header tabel ("KODE SERVICE"/
    # "SERVICE"/"KODE PENGGOLONGAN OPERASI"/"PENGGOLONGAN OPERASI") gagal
    # dikenali sbg col_map SAMA SEKALI di 30 section "PROSEDUR ..." (hal.
    # 85-116, 1.361 baris kode+nama+golongan) → parser lalu meng-inherit
    # col_map dari TABEL HARGA halaman sebelumnya (struktur sama sekali
    # beda) → 860 item item_name-nya HILANG/KOSONG & angka golongan-nya
    # (mis. "1") nyasar disimpan sbg "harga" palsu di kolom kelas kamar yg
    # salah. FIX: kenali kedua varian label ini sbg token kelas kamar
    # (mengaktifkan is_golongan sama seperti "GOLONGAN" polos), sehingga
    # nilainya konsisten disimpan sbg {"GOLONGAN": <label>} lalu ikut
    # ter-exclude oleh filter v9.1 yang sudah ada (item golongan-only
    # tanpa harga Rupiah TIDAK dimasukkan ke output, sesuai permintaan
    # user).
    "PENGGOLONGAN OPERASI",
    "KODE PENGGOLONGAN OPERASI",
    # v15 FIX (audit PDF Gading Serpong, berdasarkan hasil v14
    # "mikaGadingSerpong14.json"): varian EJAAN LAIN LAGI dari kolom
    # klasifikasi golongan yang sama persis fungsinya dgn "PENGGOLONGAN
    # OPERASI"/"KODE PENGGOLONGAN OPERASI" (v11) — dokumen ini memakai
    # "JENIS GOLONGAN" (label teks "KECIL"/"SEDANG 1"/"BESAR 2"/dst.)
    # DIDAMPINGI kolom terpisah "KODE GOLONGAN" (angka urutan golongan
    # 1-7, BUKAN harga Rupiah, lihat NON_CLASS_TOKENS utk kolom ini).
    # PyMuPDF mencetak "KODE GOLONGAN" & "JENIS GOLONGAN" sbg SATU span
    # utuh masing2 (bukan 2 kata terpisah), sehingga _tokens_match_mika()
    # (pencocokan token PERSIS) gagal total mengenali baris header tabel
    # ("NO"/"KODE SAP"/"NAMA PROSEDUR"/"KODE GOLONGAN"/"JENIS GOLONGAN")
    # sbg kandidat col_map SAMA SEKALI → detect_column_map() balik None
    # di 29 halaman "PENGGOLONGAN OPERASI BEDAH <spesialisasi>" (hal.
    # 95-124, 1.161 baris kode+nama+golongan) → col_map ke-inherit dari
    # tabel HARGA halaman jauh sebelumnya (struktur sama sekali beda) →
    # SELURUH baris header tabel ini lolos tak dikenali & bocor jadi
    # sales_item_type palsu ("NO KODE SAP NAMA PROSEDUR") di SEMUA 1.161
    # item, SEKALIGUS nilai golongan asli ("1"/"KECIL"/dst.) salah
    # tertempel ke kolom harga sisa dari tabel lama itu (mis. "DOKTER
    # OPERATOR": 1). FIX: kenali "JENIS GOLONGAN" sbg token kelas
    # (mengaktifkan is_golongan + collapse ke "GOLONGAN" di bawah, lihat
    # detect_column_map()); companion "KODE GOLONGAN" SENGAJA TIDAK
    # ditambahkan di sini (lihat NON_CLASS_TOKENS) supaya tidak
    # menghasilkan 2 kolom "GOLONGAN" kembar (x0 kedua kolom terlalu jauh
    # utk lolos deduplikasi <35px) yang akan mematikan is_golongan (yang
    # mensyaratkan TEPAT 1 kolom).
    "JENIS GOLONGAN",
    # Kolom komponen jasa tindakan/operasi (bukan kelas kamar) — dipakai di
    # halaman "TARIF TINDAKAN <X> DI KAMAR BERSALIN/OPERASI" Cibubur, mis.
    # hal. 92 ("DOKTER OPERATOR"/"DOKTER ANESTESI"/"KAMAR BERSALIN") & hal.
    # 142 ("DOKTER OPERATOR"/"KAMAR OPERASI"/"DOKTER ANESTESI"). Tanpa token
    # ini, halaman begini TIDAK PUNYA satupun token kelas yang dikenali →
    # detect_column_map() gagal total membentuk col_map lokal → col_map
    # ke-inherit dari halaman TARIF KAMAR sebelumnya yang sama sekali tidak
    # relevan → harga salah tertempel ke label kelas kamar yang salah
    # (mis. "Dokter Operator" tertulis sebagai "II") atau hilang total.
    "DOKTER OPERATOR", "DOKTER ANESTESI", "KAMAR OPERASI", "KAMAR BERSALIN",
    # v10 FIX: halaman "TARIF TINDAKAN BEDAH PLASTIK ESTETIKA" (Depok, hal.
    # 30) & "TARIF TINDAKAN KEBIDANAN DI KAMAR BERSALIN" (Depok, hal. 33)
    # memakai token komponen tindakan lain yang belum dikenal:
    # - "TOTAL TARIF UMUM" (kolom ke-4 tabel Bedah Plastik, dicetak "TOTAL
    #   TARIF" 1 baris + "UMUM" di baris bawahnya; grouping cx-nya SUDAH
    #   benar tapi kolom dibuang karena labelnya belum dikenal → kolom
    #   TOTAL TARIF UMUM hilang total dari 27 item Bedah Plastik).
    # - "DOKTER OBSGYN" & "SEWA VK" (2 dari 3 kolom komponen tabel
    #   Kebidanan di Kamar Bersalin; header "DOKTER"/"OBSGYN" tergrup jadi
    #   "DOKTER OBSGYN" & "SEWA"/"VK" jadi "SEWA VK" — grouping cx-nya juga
    #   SUDAH benar, tapi kedua label gabungan ini belum dikenal → dibuang,
    #   menyisakan cuma kolom DOKTER ANESTESI; SEWA VK & DOKTER OBSGYN
    #   (2/3 harga per item, 28 item) hilang diam-diam.
    "TOTAL TARIF UMUM", "DOKTER OBSGYN", "SEWA VK",
    # v18 FIX (audit Kelapa Gading, hal. 86-87/122-123 "TARIF JASA
    # PROSEDUR ANGIOGRAFI ..."): tabel prosedur angiografi di cabang ini
    # SELALU py 2 kolom harga — "TARIF (RP)" (jasa prosedur, sudah
    # dikenal via token "TARIF") DAN "Sewa Ruang Angio (RP)" (komponen
    # biaya sewa ruang angiografi terpisah, wrap 2 baris: "Sewa Ruang" +
    # "Angio (RP)"). Token gabungan ini belum dikenal sama sekali →
    # seluruh kolom "Sewa Ruang Angio" (komponen biaya KEDUA per item,
    # mis. Rp 6.000.000 utk "Angiografi Koroner" hal. 86) gagal lolos
    # is_candidate/_class_spans_in_zone & hilang total dari output —
    # hanya kolom "TARIF" yang tersisa, harga sewa ruangnya diam-diam
    # terbuang (bukan nyasar ke kolom lain, karena assign_prices_mika()
    # cuma punya 1 kolom sah utk ditempeli).
    "SEWA RUANG ANGIO",
    # v18 FIX (audit Kelapa Gading, hal. 106 "TARIF JASA OPERASI DOKTER
    # KULIT DAN KELAMIN"): varian LAIN dari pola sama di atas, tercetak
    # SEBAGAI 1 SPAN UTUH (tidak wrap) "Sewa Ruang OK" ("OK" = Operasi
    # Kulit/kamar operasi minor dermatologi) — beda literal dari "Sewa
    # Ruang Angio" di atas, jadi ditambah eksplisit sbg token TERSENDIRI
    # (bukan diperluas jadi suffix generik "OK" yg cuma 2 huruf, terlalu
    # pendek & generik utk aman dipakai spt "ANGIO"/"RAJAL").
    "SEWA RUANG OK",
    # Label kolom kode / nama (NON-harga, digunakan untuk skip)
    # (tidak dimasukkan ke MIKA_CLASS_TOKENS, cukup di NON_CLASS)
}

# Prefix kata pertama dari token kelas multi-kata (mis. "PRESIDENT SUITE" →
# "PRESIDENT"). Header PDF MIKA sering mencetak label kelas 2-kata dalam DUA
# baris terpisah ("PRESIDENT" di baris atas, "SUITE" di baris bawah). Tanpa
# ini, kata pertama ("PRESIDENT") tidak dikenali sebagai token kelas sehingga
# proses grouping menolak menggabungkannya dengan "SUITE" di bawahnya →
# kolom "PRESIDENT SUITE" hilang / harganya nyasar ke kolom "SUITE" lain.
# v10 FIX: dulu cuma ambil KATA PERTAMA token multi-kata (tok.split()[0]),
# jadi untuk token 3-kata seperti "TOTAL TARIF UMUM" hanya "TOTAL" yang
# dikenal sbg prefix. Padahal di PDF, 2 kata pertamanya ("TOTAL TARIF")
# sering tercetak berdekatan dan ke-extract jadi SATU span/kata gabungan
# ("TOTAL TARIF"), bukan 2 span terpisah. Span gabungan ini tidak pernah
# match "TOTAL" (persis), sehingga _is_class_token_span() menilainya BUKAN
# token kelas → grouping menolak menyatukannya dgn span "UMUM" di baris
# bawahnya (guard "kelas vs bukan-kelas tak boleh gabung") → kolom
# "TOTAL TARIF UMUM" pecah jadi 2 grup terpisah & keduanya gagal lolos
# filter kolom sah → kolom TOTAL TARIF UMUM hilang total (27 item Bedah
# Plastik, hal. 30). FIX: generate SEMUA prefix parsial (1..n-1 kata
# pertama) dari tiap token multi-kata, bukan cuma kata pertama.
MIKA_CLASS_PREFIX_TOKENS = {
    " ".join(words[:i])
    for tok in MIKA_CLASS_TOKENS
    for words in [tok.split()]
    if len(words) > 1
    for i in range(1, len(words))
}

# Kata TERAKHIR dari token kelas multi-kata (mis. "DOKTER OPERATOR" →
# "OPERATOR", "KAMAR BERSALIN" → "BERSALIN"). Beberapa header 2-kata MIKA
# tidak punya kata pertama ATAU kata kedua yang berdiri sendiri sebagai
# token kelas yang sudah dikenal (beda dengan "PRESIDENT SUITE" yang kata
# keduanya, "SUITE", sudah valid sendiri) — mis. "DOKTER OPERATOR" dicetak
# 2 baris terpisah ("DOKTER" atas, "OPERATOR" bawah) dan TIDAK SATUPUN dari
# "DOKTER" atau "OPERATOR" adalah token kelas berdiri sendiri. Tanpa
# suffix-set ini, baris kedua ("OPERATOR"/"ANESTESI"/"BERSALIN"/"OPERASI")
# tidak pernah dikenali sebagai bagian header saat proses merge multi-baris.
# Dibatasi ke kata >=4 huruf supaya tidak menangkap suffix pendek & generik
# (mis. "A"/"B" dari "DELUXE A"/"DELUXE B") yang berisiko salah tangkap di
# banyak halaman lain.
MIKA_CLASS_SUFFIX_TOKENS = {
    tok.split()[-1] for tok in MIKA_CLASS_TOKENS
    if " " in tok and len(tok.split()[-1]) >= 4
}
# v18 FIX (audit Kelapa Gading, hal. 33 "TINDAKAN POLI FISIOTERAPI & PAKET
# MODALITAS"): kolom kelas harga TERAKHIR di banyak tabel cabang ini
# dicetak sbg kombo panjang "Kelas III / ODC/ Rajal" yang wrap jadi 2
# baris fisik terpisah ("Kelas III /" lalu "ODC/ Rajal" di baris
# berikutnya) — beda dari token gabungan biasa yg sudah dikenal
# (MIKA_CLASS_TOKENS py "ODC" HANYA sbg bagian combo panjang "KELAS
# III/ODC/ RAJAL" dst, TIDAK PERNAH sbg entri tersendiri berakhiran
# "ODC"/"RAJAL"), dan kolom "...PERINA / ISO" (varian gabungan
# "KELAS I/INT/IMC/IMA/NINT/PERINA/ISO") wrap jadi baris terpisah "/
# ISO". Karena "ODC" (3 huruf) dan "ISO" (3 huruf) di BAWAH ambang
# panjang ≥4 huruf yg dipakai auto-derive di atas (sengaja dibatasi
# supaya tidak menangkap suffix pendek generik spt "A"/"B" — lihat
# catatan di atas), sub-kata ini TIDAK PERNAH otomatis masuk suffix set
# walau SUDAH ada varian token gabungan panjang yang memuatnya.
# Ditambahkan MANUAL (bukan lewat pelonggaran ambang panjang generik,
# supaya cabang PDF lain yg sudah diaudit & stabil tidak ikut
# terdampak) — "ODC", "ISO" cukup spesifik istilah tarif RS (Outpatient
# Day Care / Isolasi), risiko salah tangkap di teks lain sangat kecil.
# "RAJAL" (5 huruf, singkatan "Rawat Jalan" khas cabang ini) juga
# ditambah eksplisit krn belum ada varian MIKA_CLASS_TOKENS yang
# berakhiran persis kata itu (yang ada "RAWAT JALAN"/"RJ" utuh, bukan
# singkatan "RAJAL"). TANPA fix ini, ketiga fragmen wrap ini gagal
# match _is_class_token_span()/_class_spans_in_zone() → salah dianggap
# grup KOLOM BARU terpisah² (bukan bagian kolom kelas terakhir yang
# sama), sehingga kolom harga PALING KANAN ("Kelas III/ODC/Rajal", DAN
# label "/ISO" di kolom sebelumnya) hilang total dari col_map — nilai
# harganya (mis. 211.000 utk "Electrikal Stimulation" hal. 33) tidak
# pernah tersimpan ke field manapun.
MIKA_CLASS_SUFFIX_TOKENS |= {"ODC", "ISO", "RAJAL"}

NON_CLASS_TOKENS = {
    "SERVICE", "TINDAKAN", "KETERANGAN", "DESCRIPTION",
    "NAMA ITEM", "ITEM", "CODE", "KODE", "KODE LAYAN", "NO", "NO.",
    "PELAYANAN", "JENIS", "JENIS LAYANAN", "SERVICE RUANG  PERAWATAN TARIF",
    "MITRA", "KELUARGA", "KELAS",
    # v8: label kolom "Department"/"Unit"/"Grade" dipakai di tabel "Jasa
    # Dokter Operasi" (hal. 86-89) — tanpa ini, baris header "Unit" (satu
    # kata, bukan token kelas) memutus loop downward-merge header 3-baris
    # kolom ICU-combo ("ICU, ICCU, NICU," / "NINT, IMC, ISO," / "Perina,
    # Kelas 1") SEBELUM sempat mencapai baris ke-3 → header combo ter-
    # merge cuma 2 dari 3 baris, DAN baris ke-3 ("Perina, Kelas 1") lolos
    # jadi kandidat TABEL BARU sendiri di detect_column_map_zones() —
    # memecah 1 tabel 5-kolom jadi 2 "zona" palsu (5 kolom asli + 1 kolom
    # "PERINA/KELAS 1" doang) yang aktif bergantian di baris data, bikin 4
    # dari 5 kolom harga di seluruh halaman hilang total (lihat juga fix
    # di loop downward header merge, & _is_dept_grade_header_row()).
    "DEPARTMENT", "UNIT", "GRADE",
    # v8: varian header 2-kata dipakai di 113/162 halaman PDF Surabaya 2026
    # ("Service Code" utk kolom kode, "Description Service" utk kolom nama)
    # — TIDAK PERNAH cocok dgn token tunggal "SERVICE"/"CODE"/"DESCRIPTION"
    # di atas (equality persis, bukan substring), jadi span header ini dulu
    # sama sekali tidak dikenali (bukan NON_CLASS_TOKENS, bukan pula token
    # kelas harga) → TIDAK PERNAH men-set code_x_end/name_x_end_raw. Akibat
    # BESAR: code_x_end jatuh ke fallback default 80.0 di SEMUA 113 halaman
    # ini, padahal kolom kode sungguhan ada di x0≈97-103 (di LUAR 80+10) →
    # kode item (mis. "LABA420000") gagal dikenali sbg kode oleh
    # is_sales_item_type_with_code()/is_section_header_mika() di baris
    # sub-header, ikut memicu 2 bug turunan: (a) baris "No" (kolom paling
    # kiri, x0≈67-70, mis. "108"/"451"/"452") ikut ke-gabung jd bagian teks
    # sales_item_type ("108 LABA210000 Fungsi Ginjal", "451 LABA420000
    # Napza 452 LABA500000 FESES" alih-alih 2 sub-header terpisah "Fungsi
    # Ginjal" & "Napza"/"FESES"), dan (b) 2 sub-header berurutan yang
    # masing2 py kode SENDIRI salah dikira 1 sub-header wrap 2-baris
    # (krn has_code jadi False keduanya) sehingga teksnya ke-concat jadi
    # satu string sampah. FIX: kenali juga varian 2-kata ini.
    "SERVICE CODE", "DESCRIPTION SERVICE",
    # v13: varian header gabungan "Service Description"/"Short Text
    # (Service Description)" (Kenjeran) dicetak sbg SATU span PDF utuh —
    # tanpa token literal ini di NON_CLASS_TOKENS, span itu ikut terhitung
    # sbg "kolom kelas" saat menghitung batas kiri zona kolom harga
    # (_best_class_x0s di detect_column_map()), membuat batas itu jatuh
    # terlalu jauh ke kiri (mepet ke kolom Nama) → guard posisi jadi tidak
    # efektif membedakan sub-header/judul section palsu dari label kolom
    # kelas harga sungguhan.
    "SERVICE DESCRIPTION", "SHORT TEXT (SERVICE DESCRIPTION)",
    # v15: kolom "KODE GOLONGAN" (angka urutan golongan 1-7, dokumen Gading
    # Serpong) — companion NUMERIK dari kolom teks "JENIS GOLONGAN" (lihat
    # catatan panjang di MIKA_CLASS_TOKENS). Dicetak sbg SATU span PDF utuh
    # "KODE GOLONGAN", BUKAN 2 kata terpisah "KODE"+"GOLONGAN" — sehingga
    # TIDAK match cabang khusus `u in ("SERVICE","KODE",...)` di bawah
    # (yg mencocokkan token "KODE" TUNGGAL sbg trigger code_x_end; span
    # gabungan ini aman, tidak akan salah mengubah code_x_end). Ditambahkan
    # ke NON_CLASS_TOKENS supaya kolom ini dibuang bersih (bukan Rupiah,
    # murni angka referensi) — tanpa ini, "KODE GOLONGAN" gagal dikenali
    # SEBAGAI kelas MAUPUN sbg non-class, sehingga lolos jadi kandidat
    # kolom "harga" bernama "KODE GOLONGAN" sendiri, membuat is_golongan
    # (mensyaratkan TEPAT 1 kolom bernama "GOLONGAN") gagal aktif.
    "KODE GOLONGAN",
    # v16 FIX (audit PDF Pondok Tjandra): label kolom "gaya SAP" dicetak
    # sbg SATU span PDF gabungan "KODE SAP" (kolom kode) / "NAMA LAYANAN"
    # / "NAMA LAYANAN SAP" / "NAMA LAYANAN OPERASI" (kolom nama) — bukan
    # kata tunggal "KODE"/"SERVICE"/"TINDAKAN" yang SUDAH ada di atas.
    # _is_non_class_label_row() (berbasis kata, bukan frasa persis) sudah
    # cukup mengenali baris header PENUH ini sbg "murni label kolom" —
    # tapi NON_CLASS_TOKENS di atas dipakai TERPISAH oleh loop grouping
    # kolom di detect_column_map() (exact-phrase match per SPAN, bukan
    # per BARIS) utk (a) memicu code_x_end/name_x_end_raw (lihat trigger
    # `u in (...)` di bawah loop ini) & (b) MENGECUALIKAN span ini dari
    # _best_class_x0s (batas kiri zona kolom kelas harga, dipakai
    # _class_spans_in_zone() utk upward/downward header merge). Tanpa
    # entry ini, KEDUA fungsi itu gagal: code_x_end/name_x_end SELALU
    # jatuh ke fallback default (kode & nama item salah terpotong 2 bug
    # turunan — lihat catatan v16 di is_sales_item_type_with_code() &
    # extract_item_code_and_name()), DAN _min_class_x0 jatuh terlalu jauh
    # ke KIRI (≈ x0 kolom "KODE SAP" itu sendiri, bukan x0 kolom kelas
    # harga pertama sungguhan) sehingga guard posisi all_bold di loop
    # downward-merge (lihat catatan v16 di sana) SALAH meloloskan baris
    # sub-departemen bold (mis. "POLI OBSGYN") sbg lanjutan header,
    # menciptakan kolom harga palsu & merusak seluruh baris data di
    # bawahnya (item_code/item_name hilang, tergantikan angka "No").
    "KODE SAP", "NAMA LAYANAN", "NAMA LAYANAN SAP", "NAMA LAYANAN OPERASI",
}

# Kosakata kata TUNGGAL yang cuma dipakai sebagai label kolom kode/nama
# (bukan token kelas harga, bukan pula bagian dari nama item/sales_item_type
# apapun). Dipakai oleh _is_non_class_label_row() untuk mengenali baris
# label kolom "gaya SAP" milik dokumen Cikarang — mis. "KODE SAP", "NAMA
# LAYANAN SAP", "KODE SERVICE", "NAMA SERVICE", bahkan pecahan "SAP" yang
# berdiri sendiri (artefak render PDF, lihat hal. 53-54) — TANPA perlu
# hardcode setiap kombinasi frasa persis seperti NON_CLASS_TOKENS di atas.
# Pendekatan berbasis KATA (bukan frasa persis) ini jauh lebih tahan
# terhadap variasi spasi/pemenggalan span PDF yang tak terduga.
_NON_CLASS_LABEL_WORDS = {
    "KODE", "SAP", "NAMA", "LAYANAN", "SERVICE", "ITEM", "CODE",
    "DESCRIPTION", "PELAYANAN", "JENIS", "NO", "TINDAKAN", "KETERANGAN",
    # v15 FIX (audit PDF Gading Serpong): kata "PROSEDUR" — dokumen ini
    # memakai label kolom nama "NAMA PROSEDUR" (bukan "NAMA LAYANAN SAP"
    # / "NAMA ITEM" spt varian cabang lain) di 29 halaman "PENGGOLONGAN
    # OPERASI BEDAH ...". Tanpa kata ini, _is_non_class_label_row() gagal
    # mengenali baris header "NO KODE SAP NAMA PROSEDUR" (kata "PROSEDUR"
    # tidak match kosakata lama) sbg baris label murni kalau baris ini
    # sampai lolos ke jalur deteksi sales_item_type (mis. sbg pertahanan
    # kedua di luar fix utama detect_column_map() — lihat catatan panjang
    # di MIKA_CLASS_TOKENS/NON_CLASS_TOKENS terkait "JENIS GOLONGAN"/"KODE
    # GOLONGAN").
    "PROSEDUR",
}


def _is_non_class_label_row(combined_text: str) -> bool:
    """
    True jika SEMUA kata dalam baris (gabungan semua span, dipisah spasi)
    berasal dari kosakata label kolom kode/nama (_NON_CLASS_LABEL_WORDS) —
    artinya baris ini murni label header kolom seperti "KODE SAP", "NAMA
    LAYANAN SAP", "SAP" (berdiri sendiri), "KODE SERVICE", dst., BUKAN
    sales_item_type/kategori sungguhan (yang pasti mengandung setidaknya
    satu kata di luar kosakata ini, mis. "Jasa", "Konsul", "Rawat").

    Root cause bug v6.1 yang diperbaiki: NON_CLASS_TOKENS lama cuma
    mencocokkan FRASA PERSIS ("KODE", "NAMA ITEM", dst.) — dokumen Cikarang
    memakai label "KODE SAP" / "NAMA LAYANAN SAP" (variasi "gaya SAP" yang
    tidak ada di NON_CLASS_TOKENS sama sekali) di ±70 dari 126 halaman,
    sehingga baris ini lolos deteksi & ikut "menempel"/menimpa
    sales_item_type (mis. "KODE SAP NAMA LAYANAN SAP Jasa Visit Rawat
    Inap" alih-alih "Jasa Visit Rawat Inap" saja). Terdampak 44 item di
    7 halaman (hal. 9, 51, 53, 54, 64, 66, 69).
    """
    words = [w for w in re.split(r"\s+", combined_text.strip().upper()) if w]
    if not words:
        return False
    return all(w.rstrip(":") in _NON_CLASS_LABEL_WORDS for w in words)


# ─────────────────────────────────────────────────────────────
# FOOTER / TANDA TANGAN DIREKTUR (bukan bagian tabel tarif)
# ─────────────────────────────────────────────────────────────
# Setiap halaman MIKA diakhiri blok tanda tangan direktur RS: nama cabang
# ("MITRA KELUARGA <cabang>", sudah dikecualikan lewat
# is_mitra_keluarga_title_line), lalu nama dokter direktur ("dr. <Nama>,
# <gelar>"), lalu jabatan ("Direktur"). BUG BESAR v6.1: baris nama dokter
# SELALU diawali huruf kecil ("dr.") sehingga lolos begitu saja dari
# is_section_header_mika() (dikira lanjutan nama item yang wrap, bukan
# section header) dan jatuh ke jalur "orphan continuation" → NAMA DOKTER
# INI IKUT TERTEMPEL ke item_name item TERAKHIR di halaman tsb. Baris
# "Direktur" sendiri (huruf besar di awal) kadang malah tertangkap sebagai
# sales_item_type baru yang salah. Bug ini SISTEMIK: mengenai 57 item di
# hampir SEMUA halaman tabel tarif dokumen ini (mis. "Dokter Spesisalis
# Gigi On call IGD dr. Dumarnisa Br Ginting, MARS" pada hal. 9).
#
# Pola nama dokter MIKA selalu "dr. <Nama Lengkap>, <gelar>" — diawali
# "dr." (dengan titik, huruf kecil, sesuai style penulisan gelar dokter
# Indonesia) dan diakhiri koma + singkatan gelar huruf besar (MARS, SpOG,
# M.Kes, dst). Regex generik (bukan hardcode satu nama direktur) supaya
# tetap berfungsi kalau direktur RS berganti di update dokumen berikutnya.
_DOCTOR_SIGNATURE_RE = re.compile(
    r"^dr\.\s+[A-Za-z][A-Za-z.,'\-\s]*,\s*[A-Za-z.]{2,15}\s*$"
)
# v18 FIX (audit Kelapa Gading): cabang ini SELALU mencetak nama
# direktur TANPA gelar akademik di belakangnya ("dr. Ronald Reagan"
# polos — beda dari cabang lain yg jadi acuan pola di atas, yg SELALU
# py ", MARS"/", SpOG(K)" dst di belakang nama). Dicocokkan lewat regex
# TERPISAH (bukan menjadikan bagian koma+gelar di atas opsional begitu
# saja) supaya presisinya tetap terjaga: pola ini mensyaratkan SELURUH
# span HANYA berisi huruf/spasi/tanda baca nama (TANPA angka sama
# sekali) — item/nama layanan MIKA tidak pernah diawali literal "dr. "
# jadi aman dipakai sbg penanda pasti baris ini signature, bukan data.
_DOCTOR_SIGNATURE_NO_TITLE_RE = re.compile(
    r"^dr\.\s+[A-Za-z][A-Za-z.,'\-\s]*$"
)
# Baris jabatan "Direktur" (kadang "Direktur Utama"/"Wakil Direktur") yang
# selalu tercetak persis di bawah tanda tangan direktur — bukan section
# header maupun sales_item_type.
_DIREKTUR_LINE_RE = re.compile(
    r"^(Wakil\s+)?Direktur(\s+Utama)?\.?$", re.IGNORECASE
)
# v18 FIX: baris stempel nama cabang RS ("RS MITRA KELUARGA KELAPA
# GADING", kadang cuma "MITRA KELUARGA" polos di halaman cover) yang
# SELALU tercetak tepat DI ATAS blok tanda tangan direktur (antara baris
# data terakhir & "dr. <nama>") — bagian dari blok footer yang sama,
# beda dari _MITRA_KELUARGA_LINE_RE (itu baris ke-2 JUDUL HALAMAN "MITRA
# KELUARGA ... PER ... 2026", konteks & posisi berbeda total).
_RS_BRANCH_FOOTER_RE = re.compile(
    r"^(RS\s+)?MITRA\s+KELUARGA(\s+[A-Za-z .]+)?$", re.IGNORECASE
)


def _is_footer_signature_line(
    combined_text: str, spans: Optional[list["Span"]] = None,
) -> bool:
    """True jika baris ini adalah bagian blok tanda tangan direktur RS
    (nama dokter direktur ATAU baris jabatan "Direktur") — harus di-skip
    TOTAL dari ekstraksi (bukan section, bukan sales_item_type, bukan
    lanjutan nama item).

    v18 FIX (audit Kelapa Gading, ±14 item tercemar di seluruh dokumen,
    mis. hal. 6/177/197/206/dst.): di cabang ini, baris "dr. Ronald
    Reagan" (TANPA gelar) dan/atau baris "Direktur" SERING menyatu 1
    baris fisik dgn KODE FOOTER pojok-halaman yang dicetak jauh di
    KANAN (mis. "dr. Ronald Reagan" + "RUAA", "Direktur" + "G.BTKD" —
    kode ini bukan section/item code, cuma stempel footer, bentuknya pun
    TIDAK KONSISTEN: kadang kode 4 huruf mirip kode MIKA, kadang malah
    frasa bebas spt "bdh std"/"ultrasonografi"). Mencocokkan teks
    GABUNGAN (spt versi lama) gagal total utk kasus begini krn regex
    manapun di atas mensyaratkan SELURUH baris cocok pola (jangkar `$`)
    — sisa teks kode footer di akhir selalu bikin match gagal, baris
    lolos & nyasar TERTEMPEL ke item_name TERAKHIR sebelum baris ini.
    FIX: kalau `spans` disediakan, cek HANYA span PALING KIRI baris ini
    (nama dokter/kata "Direktur" SELALU tercetak rata kiri margin
    halaman, kode footer SELALU lebih jauh ke kanan di span terpisah) —
    match di span itu SENDIRI sudah cukup utk memastikan baris ini
    signature, TANPA perlu tahu/memvalidasi bentuk kode footer di
    sisanya sama sekali (apapun bentuknya, ikut terbuang bersama baris).
    """
    if spans:
        _sorted = sorted(spans, key=lambda s: s.x0)
        lead = _sorted[0].text.strip()
        if lead and (_DOCTOR_SIGNATURE_RE.match(lead)
                     or _DOCTOR_SIGNATURE_NO_TITLE_RE.match(lead)
                     or _DIREKTUR_LINE_RE.match(lead)
                     or _RS_BRANCH_FOOTER_RE.match(lead)):
            return True
    t = combined_text.strip()
    if not t:
        return False
    return bool(_DOCTOR_SIGNATURE_RE.match(t)
                or _DOCTOR_SIGNATURE_NO_TITLE_RE.match(t)
                or _DIREKTUR_LINE_RE.match(t)
                or _RS_BRANCH_FOOTER_RE.match(t))


# v17 FIX BARU: nama item yang wrap ke 2 baris fisik sering DIPOTONG
# (baris lanjutannya nyasar jadi sales_item_type palsu via jalur fallback
# is_section_header_mika — "tanpa kode & tanpa bold, tapi diawali huruf
# kapital → dikira sub-header baru") KALAU kebetulan kata pertama baris
# lanjutan itu berupa kata berhuruf kapital (umum di nama item berbahasa
# Inggris/istilah medis, mis. "NIPPV (Nasal Intermittent Positive" lanjut
# "Pressure Ventilation)"). Diverifikasi: bug ini mencemari puluhan item
# di banyak section (Radiologi, Poli Spesialis, Alat, dll) — bukan cuma
# section Angiografi/golongan yang jadi fokus awal.
#
# Sinyal yang JAUH lebih andal drpd huruf besar/kecil: apakah nama item
# SEBELUMNYA terlihat "menggantung" scr sintaksis (kurung buka blm
# ditutup, atau diakhiri tanda baca/kata sambung yang jelas belum
# selesai). Sinyal ini SANGAT presisi (hampir tidak pernah salah positif
# pada nama kategori/sub-header sungguhan) krn nama kategori baru TIDAK
# PERNAH diawali dgn kalimat yg terpotong di tengah kurung/kata sambung.
_DANGLING_WORD_RE = re.compile(
    r"(?:\b(?:dan|di|ke|dengan|atau|yang|dari|pada|untuk|serta|tanpa|oleh|per)"
    r"|[-/&,])\s*$",
    re.IGNORECASE,
)


def _looks_incomplete_name(name: str) -> bool:
    t = name.strip()
    if not t:
        return False
    if t.count("(") > t.count(")"):
        return True
    return bool(_DANGLING_WORD_RE.search(t))

# Baris "MITRA KELUARGA <cabang> PER <bulan> <tahun>" (dan variasi cabang/bulan apa pun)
# adalah baris ke-2 dari judul halaman (bukan section, bukan sales_item_type).
# Dicocokkan secara generik agar tidak perlu hardcode tiap cabang/bulan.
_MITRA_KELUARGA_LINE_RE = re.compile(
    r"^MITRA\s+KELUARGA\b.*(\bPER\s+\S+.*\d{4}\s*)?$",
    re.IGNORECASE,
)
# v12: varian baris ke-2 judul MIKA di mana nama cabang & tanggal berlaku
# SUDAH menyatu dalam SATU baris fisik ("MITRA KELUARGA TEGAL PER JANUARI
# 2026", beda dari varian lain yang baris tanggalnya terpisah/"PER ..."
# berdiri sendiri). MEWAJIBKAN bagian "PER ... <tahun>"-nya ada (beda
# dari _MITRA_KELUARGA_LINE_RE yang membuatnya opsional) — dipakai sbg
# sinyal posisi MANDIRI di detect_page_headers() (lihat catatan di sana).
_MITRA_KELUARGA_WITH_DATE_RE = re.compile(
    r"^MITRA\s+KELUARGA\b.*\bPER\s+\S+.*\d{4}\s*$",
    re.IGNORECASE,
)

# Regex kode item MIKA: prefix huruf 2–8 char, diikuti campuran huruf/digit
# sepanjang 5–10 karakter yang WAJIB mengandung setidaknya satu digit.
# Contoh: PDMJ000003, ADMJ000001, RBMJ000001, OK000001, EN109O,
#         LABA342200, LABA34A000 (kode lab dengan huruf di tengah angka),
#         LABA3A1100.
# v18 FIX (audit Kelapa Gading): selain kode normal di atas, dokumen ini
# jg py sejumlah KECIL kode "PLACEHOLDER" utk prosedur yang belum
# ditetapkan nomor urutnya — bentuknya prefix departemen yang SAMA
# persis dgn kode biasa, TAPI SELURUH digit urutnya diganti huruf "X"
# (mis. "URODXXXXXX" utk "Sirkumsisi & Varikokelektomi" hal. 197,
# jg ditemukan varian "BDADXXXXX"/"BDGDXXXXXX"/"BOTDXXXXXX"/
# "THTDXXXXXX" — 17 baris tersebar di 5 section berbeda). Karena SELURUH
# badan kode ini huruf semua (tanpa SATU digit pun), pola utama di atas
# (yang WAJIB py ≥1 digit) menolaknya total → baris ybs kehilangan
# "kode"-nya sepenuhnya, sehingga jalur golongan_leading gagal
# mengenalinya sbg item BARU & nama+placeholder-code ini malah nyasar
# tertempel jadi lanjutan nama item SEBELUMNYA (mis. "Holmium Laser
# Prostat" jadi "Holmium Laser Prostat KHUSUS 2 URODXXXXXX Sirkumsisi &
# Varikokelektomi" — 2 item beda gabung jadi 1 kalimat rancu). FIX:
# tambah alternatif kode placeholder eksplisit (prefix huruf 2-8 char +
# 4-8 huruf "X" berturut-turut, TANPA digit) — kode aslinya sendiri
# TETAP disimpan apa adanya ("URODXXXXXX", bukan dikosongkan) supaya
# jelas di data bahwa procedure ini belum py kode final dari RS.
_MIKA_CODE_RE = re.compile(
    r"^[A-Za-z]{2,8}(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{5,10}$"
    r"|^[A-Za-z]{2,8}[Xx]{4,8}$"
)

_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$"
    r"|^\d{4,10}$"
    r"|^\d{1,3}[.,]\d{3}$"
)
# v19 FIX (audit PDF Jatiasih Pratama): di PDF varian ini, prefix mata uang
# "Rp" TIDAK dicetak sebagai span terpisah dari angkanya (beda dari SEMUA
# varian MIKA lain yang sudah ditangani, di mana "Rp" & angka SELALU span
# terpisah) — melainkan menyatu jadi SATU span PDF, mis. "Rp12,630,000"
# atau "Rp 150,000" (dengan spasi). _PRICE_RE lama mensyaratkan string
# dimulai dari digit (via ^-?[\d]) sehingga token begini gagal cocok TOTAL
# → is_price_text()/parse_price() mengira ini BUKAN harga sama sekali.
# Dampak: 30 halaman terdampak, 7 di antaranya (hal. 14,21,45,71-74) sampai
# 0 item terekstrak SELURUHNYA; ratusan sel harga lain hilang/nyasar jadi
# bagian item_name di halaman lain. FIX: buang prefix "Rp"/"RP"/"rp"
# (opsional diikuti ".", opsional spasi) di awal string SEBELUM proses
# deteksi/parsing harga apa pun, lewat _strip_rp_prefix().
_RP_PREFIX_RE = re.compile(r"^\s*[Rr][Pp]\.?\s*")
_BARE_RP_LABEL_RE = re.compile(r"^[Rr][Pp]\.?$")


def _is_bare_currency_label(text: str) -> bool:
    """True kalau teks HANYA berisi label mata uang "Rp"/"RP"/"Rp." tanpa
    angka menyertainya sama sekali (mis. span "Rp" yang berdiri sendiri,
    terpisah dari span angkanya sendiri "280,000" — lihat catatan panjang
    di _strip_rp_prefix soal kenapa "Rp" bisa muncul sbg span independen
    di PDF Jatiasih Pratama ini). v19 FIX: token begini x0-nya kadang
    kebetulan jatuh masih di dalam zona kolom NAMA (< name_x_end+10,
    krn jarak visual antara kolom nama & kolom harga pertama tidak selalu
    lebar) sehingga lolos filter is_price_text() biasa (yg BENAR menolak
    "Rp" sendirian sbg BUKAN angka harga) & ikut tersapu jadi bagian
    item_name — mis. "Ruang Rawat - Isolasi Rp", "Pasien baru Rp" (395
    item terdampak, HAMPIR SELALU di tabel 1-kolom harga "TARIF" tunggal).
    Dibuang eksplisit di sini, terpisah dari is_price_text(), supaya tidak
    perlu mengubah semantik is_price_text() itu sendiri (yg memang harus
    tetap False utk "Rp" sendirian — dipakai jg oleh has_price/assign
    price utk memastikan HANYA angka sungguhan yg masuk kolom harga)."""
    return bool(_BARE_RP_LABEL_RE.match(text.strip()))


def _strip_rp_prefix(text: str) -> str:
    """Buang prefix mata uang 'Rp'/'RP'/'rp' (opsional '.', opsional spasi)
    dari AWAL teks, kalau ada. Dipakai sebelum is_price_text()/parse_price()
    supaya token gabungan "Rp"+angka (varian PDF Jatiasih Pratama) tetap
    dikenali sebagai harga, sama seperti token angka polos di varian PDF
    MIKA lain (di mana "Rp" sudah span terpisah, jadi fungsi ini no-op)."""
    return _RP_PREFIX_RE.sub("", text, count=1)
_YEAR_RE    = re.compile(r"^20[012]\d$")
_SHORT_RE   = re.compile(r"^\d{1,3}$")
_PERCENT_RE = re.compile(r"^\d+%")
_ZERO_RE    = re.compile(r"^0[.,]?$")
_YEAR_HEADER_RE = re.compile(r"^20[2-3]\d$")

# Section title MIKA: "TARIF ... MITRA KELUARGA ..." atau "TARIF ..." saja
_PAGE_HEADER_RE = re.compile(
    r"^TARIF\s+.{2,}",
    re.IGNORECASE,
)
# Sub-pattern untuk menghapus suffix lokasi dari section title
# "TARIF TINDAKAN POLI PENYAKIT DALAM MITRA KELUARGA SLAWI PER JANUARI 2026"
# → "TARIF TINDAKAN POLI PENYAKIT DALAM"
_MIKA_SUFFIX_RE = re.compile(
    r"\s+MITRA\s+KELUARGA\b.*$",
    re.IGNORECASE,
)
_PER_DATE_RE = re.compile(r"\s+PER\s+\S.*$", re.IGNORECASE)

# Baris tanggal berlaku yang berdiri sendiri, mis. "PER 1 JANUARI 2026" atau
# "PER JANUARI 2026". Selalu muncul TEPAT di bawah judul halaman MIKA, dengan
# atau tanpa "TARIF" di depan judulnya. Dipakai sebagai sinyal posisi untuk
# mendeteksi baris judul halaman yang TIDAK diawali kata "TARIF" (mis.
# "POLI SPESIALIS BEDAH UMUM", "SEWA ALAT MEDIS & GAS MEDIS", dll.) — banyak
# halaman MIKA memakai judul tanpa prefix "TARIF" ini.
_PER_DATE_LINE_RE = re.compile(r"^PER\s+\S.*\d{4}\s*$", re.IGNORECASE)

# Sebagian varian PDF MIKA (mis. Cibubur) TIDAK PERNAH memakai baris
# "PER <bulan> <tahun>" sama sekali sebagai baris tanggal berlaku — baris
# ke-3 judul halamannya selalu "TAHUN <tahun>" saja (berdiri sendiri,
# terpisah dari baris ke-2 "MITRA KELUARGA <cabang>"). Tanpa pola ini,
# is_title_by_position() di detect_page_headers() TIDAK PERNAH menemukan
# sinyal posisi apapun di seluruh dokumen Cibubur → judul halaman yang tidak
# diawali kata "TARIF" (mis. "PENGGOLONGAN OPERASI BEDAH UMUM") tidak pernah
# dikenali sebagai section baru → section lama dari halaman jauh sebelumnya
# "menempel" keliru ke puluhan halaman berikutnya.
_TAHUN_LINE_RE = re.compile(r"^TAHUN\s+\d{4}\s*$", re.IGNORECASE)

# v8 FIX BESAR: varian PDF "Surabaya 2026" TIDAK PERNAH memakai "PER <bulan>
# <tahun>" MAUPUN "TAHUN <tahun>" sebagai baris tanggal — judul halamannya
# SELALU berpola "<Nama Section> <tahun>" (mis. "Administrasi 2026",
# "Laboratorium 2026", "Jasa Dokter Operasi 2026"), dengan TAHUN-nya kadang
# menyatu SATU SPAN dengan judul ("Administrasi 2026" — 1 span/1 baris),
# kadang terpisah jadi baris tersendiri tepat di bawah judul ("Jasa Dokter
# Operasi " lalu "2026" di baris berikutnya). TIDAK ADA pola lama
# (_PER_DATE_LINE_RE/_TAHUN_LINE_RE/is_mitra_keluarga_title_line) yang
# cocok dgn keduanya → is_title_by_position() GAGAL TOTAL di SELURUH 162
# halaman dokumen ini → section tidak PERNAH ter-update setelah section
# PERTAMA yang berhasil terdeteksi (kebetulan "ATURAN TINDAKAN MEDIS" dari
# hal. 3, satu2nya section yg terdeteksi lewat jalur exclusion KETENTUAN/
# GOLONGAN/ATURAN yang terpisah, bukan lewat detect_page_headers()) →
# SEMUA 3.742 item di v7.1 bertanda section = "ATURAN TINDAKAN MEDIS",
# padahal itu cuma section halaman ke-3 (halaman aturan bagi hasil dokter,
# BUKAN tabel tarif apapun). FIX: (1) baris berdiri sendiri berisi tahun
# murni ("2026") ditambahkan sbg sinyal posisi lain (mirip _TAHUN_LINE_RE),
# (2) baris judul yang tahunnya nempel di baris yang SAMA ("Administrasi
# 2026") dikenali langsung tanpa perlu baris berikutnya, dgn tahunnya
# di-strip lewat _TRAILING_YEAR_RE di clean_section_title().
_BARE_YEAR_LINE_RE = re.compile(r"^20[2-3]\d$")
_TITLE_TRAILING_YEAR_RE = re.compile(r"^.+\s20[2-3]\d$")
_TRAILING_YEAR_RE = re.compile(r"\s+20[2-3]\d\s*$")

# v13 FIX BESAR: varian PDF "Kenjeran" mencetak urutan blok judul halaman
# TERBALIK dibanding semua varian MIKA lain yang sudah ditangani di atas.
# Varian lain: <judul section> lalu (opsional) "MITRA KELUARGA <cabang>"
# lalu "PER <bulan> <tahun>"/"TAHUN <tahun>" — sinyal tanggal SELALU
# MENGIKUTI baris judul, sehingga is_title_by_position() mencari maju
# (forward). Kenjeran: "TARIF MITRA KELUARGA KENJERAN" dulu, lalu "TAHUN
# 2026", BARU judul section-nya sendiri di baris ke-3 (mis.
# "ADMINISTRASI", "LABORATORIUM"). Tanpa fix ini:
#   1. Baris pertama "TARIF MITRA KELUARGA KENJERAN" salah lolos jadi
#      is_title_by_prefix (diawali "TARIF") → dibersihkan
#      clean_section_title() (yang memotong semua teks mulai dari "MITRA
#      KELUARGA" dst) jadi HANYA "TARIF" — judul section palsu tanpa isi.
#   2. Karena baris palsu ini row_y-nya PALING ATAS (mendahului judul asli
#      di baris ke-3), ia terdaftar sbg section EVENT PERTAMA di halaman
#      → current_section jadi "TARIF" untuk semua item di halaman itu.
#   3. Judul asli di baris ke-3 (mis. "ADMINISTRASI") TIDAK PERNAH
#      terdeteksi: tidak diawali "TARIF" (bukan is_title_by_prefix), tidak
#      ada sinyal tanggal SETELAHNYA (baris berikutnya langsung header
#      tabel) sehingga is_title_by_position (yang mencari maju) juga
#      gagal.
#   Dampak: SELURUH 2.810 item dokumen Kenjeran bertanda section = "TARIF"
#   (seharusnya ADMINISTRASI/KONSULTASI RAWAT JALAN/LABORATORIUM/dst.).
# FIX: (a) _TARIF_BRANCH_ONLY_RE mengenali baris pertama "TARIF MITRA
# KELUARGA <cabang>" (TANPA teks section apapun di antara "TARIF" dan
# "MITRA KELUARGA" — beda dari varian lain mis. "TARIF TINDAKAN POLI
# PENYAKIT DALAM MITRA KELUARGA SLAWI PER..." yang MEMANG punya teks
# section di antaranya) sbg baris non-judul yang harus di-skip total,
# SAMA seperti is_mitra_keluarga_title_line/_TAHUN_LINE_RE; (b)
# is_title_by_preceding_date mencari MUNDUR: kalau 1-2 baris SEBELUM baris
# kandidat ini adalah "TAHUN <tahun>"/"PER <bulan> <tahun>" DAN baris
# sebelum itu lagi adalah "TARIF MITRA KELUARGA <cabang>"/"MITRA KELUARGA
# <cabang>", maka baris kandidat ini SAH judul section baru.
_TARIF_BRANCH_ONLY_RE = re.compile(
    r"^TARIF\s+MITRA\s+KELUARGA\s+[A-Za-z .]+$", re.IGNORECASE
)

# Pola "X% ..." (mis. "34% dari Dokter Angiografi") — baris begini BUKAN
# sales_item_type, melainkan item tersendiri yang harganya berupa formula
# persentase (bukan nilai kelas kamar). Teks "X% ..."-nya digabung jadi
# satu kesatuan dengan item_name.
_PERCENT_TEXT_RE = re.compile(r"\d+\s*%")

# Nilai kolom "GOLONGAN" (khusus halaman "PROSEDUR BEDAH ..." / "PROSEDUR
# MATA/OBSGYN/THT/GIGI/DIGESTIF" di Sidoarjo): bukan harga Rupiah, melainkan
# label klasifikasi golongan tindakan. Dicocokkan secara EXACT (fullmatch ke
# seluruh teks span) supaya TIDAK pernah salah tangkap kata "Kecil"/"Sedang"/
# "Besar"/"Khusus" yang muncul sebagai bagian nama item biasa di halaman lain
# (mis. "Golongan Kecil" di halaman TARIF KAMAR OPERASI, hal. 9-10 — di sana
# kata itu SELALU muncul sebagai satu span utuh "Golongan Kecil"/"KECIL" di
# kolom NAMA, bukan kolom harga, dan penggunaannya di-scope lewat
# ColMap.is_golongan sehingga hanya aktif di halaman yang col_map-nya memang
# terdeteksi sebagai tabel golongan satu-kolom).
_GOLONGAN_VALUE_RE = re.compile(
    r"^(Minor|Kecil|Sedang(?:\s*[1-9])?|Besar(?:\s*[1-9])?|Khusus(?:\s*[1-9])?"
    # v13 FIX: varian nilai golongan tambahan yang dipakai di halaman
    # "PENGGOLONGAN PROSEDUR OPERASI" Kenjeran — "Canggih" (setara level
    # di ATAS Khusus, dipakai jg sbg baris "GOL CANGGIH" di tabel KAMAR
    # OPERASI bertarif Rupiah, hal. 17) dan "non grade" (kode prosedur
    # ENDOSKOPI, hal. 235/239, yang tidak dikelompokkan ke golongan
    # manapun). Tanpa ini is_golongan_text() menolak keduanya → seluruh
    # halaman ber-golongan "non grade" (section ENDOSKOPI) gagal total
    # (0 item, col_map.is_golongan tidak pernah aktif krn tidak ada SATU
    # PUN baris yang lolos deteksi nilai golongan).
    r"|Canggih|non\s*grade)$"
    r"|^GOL\.?\s*(?:KHUSUS\s*[IVXLC]+|[IVXLC]+\s*[AB]?\s*(?:\([^)]*\))?)$",
    re.IGNORECASE,
)
# v18 FIX (audit Kelapa Gading, hal. 175-232 "Penggolongan Operasi
# <spesialisasi>"): batas angka level Sedang/Besar/Khusus di atas semula
# HANYA [123] (mis. "Khusus 1/2/3") — dokumen ini ternyata py level
# "KHUSUS 4" jg (6 baris, mis. hal. 206 "BTKD000232" / hal. 235 kode
# GBMD lain — tabel Bedah Thoraks Kardiovaskuler & lainnya py level
# golongan lebih tinggi drpd cabang lain yg jadi acuan awal pola [123]).
# Tanpa fix ini, is_golongan_text("KHUSUS 4") = False → baris golongan
# ini GAGAL dikenali sbg data BARU oleh cabang golongan_leading (lihat
# `col_map.is_golongan and col_map.golongan_leading` di parse_page),
# malah nyasar jadi "lanjutan nama" & DIGABUNG ke item SEBELUMNYA (mis.
# 3 item golongan KHUSUS 4 berturut-turut di hal. 206 salah menyatu jadi
# SATU item_name gado-gado berisi ketiga nama prosedur + kode + level
# sekaligus, alih2 3 item terpisah). FIX: perlebar rentang digit level
# dari [123] jadi [1-9] (mencakup levelnya sendiri berapapun, TANPA
# perlu tahu persis level tertinggi yg dipakai cabang ini) — aman krn
# is_golongan_text() sudah di-scope lewat ColMap.is_golongan (hanya
# aktif di halaman yg memang tabel golongan asli), jadi tidak berisiko
# salah tangkap teks lain.


def is_golongan_text(text: str) -> bool:
    return bool(_GOLONGAN_VALUE_RE.match(text.strip()))


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────

def is_price_text(text: str) -> bool:
    raw = text.strip()
    if not raw or raw == "-":
        return False
    # v19 FIX: buang prefix "Rp" (lihat _strip_rp_prefix) SEBELUM cek apa
    # pun lain — token "Rp" doang (tanpa angka menyertainya, mis. sisa
    # pemisahan token yang gagal) akan jadi string kosong & aman ditolak
    # oleh guard "not raw" di re-check bawah.
    raw = _strip_rp_prefix(raw).strip()
    if not raw or raw == "-":
        return False
    if _ZERO_RE.match(raw) and raw != "0":
        return True
    t = raw.rstrip(".,").replace(" ", "")
    if not t:
        return False
    if _YEAR_RE.match(t):
        return False
    if _SHORT_RE.match(t):
        return False
    if _PERCENT_RE.match(t):
        return False
    if t == "0":
        return False
    return bool(_PRICE_RE.match(t))


def parse_price(text: str) -> Optional[int]:
    # v19 FIX: sama seperti is_price_text() — buang prefix "Rp" dulu.
    t = _strip_rp_prefix(text.strip()).strip().rstrip(".,").replace(" ", "")
    if not t or t == "-":
        return None
    if _ZERO_RE.match(t):
        return 0
    clean = t.replace(".", "").replace(",", "")
    try:
        return int(clean)
    except ValueError:
        return None


def is_bold(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "Bold" in span.get("font", "")


def is_mika_item_code(text: str) -> bool:
    return bool(_MIKA_CODE_RE.match(text.strip()))


# v11 FIX BESAR (audit PDF "Buku Tarif Mitra Keluarga Kalideres Tahun 2026"):
# di PDF ini, BANYAK baris item dicetak dengan KODE + NAMA ITEM MENYATU
# dalam SATU span PDF (mis. "LABA100100 Seri DHF ", " BTKJ000001 Biopsi
# pleura") — dipisah cuma SATU spasi, beda dari pola 2-span (kode & nama
# terpisah) yang selama ini diasumsikan oleh extract_item_code_and_name().
# Span gabungan begini x0-nya jatuh di ZONA KODE (x0 kecil), sehingga LOLOS
# masuk ke code_spans TAPI GAGAL match is_mika_item_code() (karena ada teks
# nama menempel setelah kode) — dan karena x0-nya juga TIDAK memenuhi syarat
# name_spans_raw (x0 >= code_x_end - 5), span ini TIDAK MASUK ke name_spans
# SAMA SEKALI juga. Akibatnya baris ini HILANG TOTAL dari output (bukan cuma
# kodenya, tapi seluruh barisnya — nama & semua harga ikut hilang karena
# baris dianggap "tidak punya nama & tidak punya kode" → di-skip).
# Terverifikasi: 669 span kode+nama tergabung begini, tersebar di 23
# halaman — termasuk MENGHAPUS 2 section SELURUHNYA dari output
# ("TARIF TINDAKAN POLI BEDAH THORAX" & "TARIF HEMODIALISA", 0 item
# masing2 walau tabelnya berisi puluhan baris tarif Rupiah normal), serta
# memangkas section "TARIF LABORATORIUM" dari seharusnya ratusan item jadi
# cuma 91 item.
# FIX: split span begini SEBELUM masuk ke pipeline row-grouping (di
# extract_spans(), sejalan dengan _split_multi_price_span yang sudah ada),
# jadi 2 span terpisah: [KODE][NAMA], dengan x0/x1 baru diinterpolasi
# proporsional dari posisi karakter kode di teks asli (sama seperti
# _split_by_tokens). Setelah displit, code_spans/name_spans_raw yang sudah
# ada otomatis mengenalinya dengan benar tanpa perlu ubah apapun di
# extract_item_code_and_name().
_LEADING_CODE_COMBO_RE = re.compile(r"^([A-Za-z]{2,8}\d{3,10})\s+(\S.*)$")


def _split_code_name_combo_span(sp_dict: dict, page_words: Optional[list] = None) -> list[dict]:
    txt = sp_dict.get("text", "")
    stripped = txt.strip()
    m = _LEADING_CODE_COMBO_RE.match(stripped)
    if not m:
        return [sp_dict]
    code_part, rest = m.group(1), m.group(2)
    if not is_mika_item_code(code_part):
        return [sp_dict]
    # Jangan split kalau "rest" ternyata cuma teks harga murni (bukan
    # nama item) — kasus ini seharusnya tidak mungkin terjadi karena
    # code_part sudah diverifikasi diawali huruf, tapi dijaga untuk aman.
    if is_price_text(rest):
        return [sp_dict]
    return _split_by_tokens(sp_dict, txt, [code_part, rest], page_words)


# v19 FIX BARU (audit lanjutan PDF Jatiasih Pratama, hal. 9-11 "TARIF
# PEMAKAIAN KAMAR OPERASI DAN HONOR DOKTER" & 2 varian saudaranya, Bedah
# Plastik / Bedah Saraf & Thorax): pola KEBALIKAN dari
# _split_code_name_combo_span() di atas — di sini KODE dicetak di UJUNG
# KANAN nama, dibungkus kurung, MENYATU jadi SATU span PDF, mis. "Kamar
# Operasi (RUAB010002)", "Dokter Operator (OPRD990001)". Baris caption
# begini me-"header"-i SEKELOMPOK baris data di bawahnya yang HANYA
# berisi label kelas ("KECIL", "SEDANG 1", "BESAR 1", ... — TANPA kode
# apa pun per baris, beda dari pola sub-header MIKA umum lainnya) + 7
# kolom harga. Sebelum fix ini: (a) is_mika_item_code() gagal total pada
# span gabungan "Kamar Operasi (RUAB010002)" (bukan pola kode murni) →
# is_sales_item_type_with_code() tidak pernah mengenali baris ini sbg
# sub-header berkode (has_code=False) → current_item_code TIDAK PERNAH
# ter-set dari baris ini; (b) TANPA current_item_code ter-set, baris data
# di bawahnya ("KECIL", dst.) kehilangan SATU-SATUNYA sumber item_code yg
# mungkin (baris itu sendiri memang tidak py kode sama sekali, hanya
# caption group-nya yg py kode) → seluruh grup (11-13 baris x 3 halaman
# x beberapa grup/halaman) 100% HILANG dari output (lihat juga FIX
# terkait di extract_item_code_and_name(), _looks_like_group_class_label
# — baris "KECIL" dkk kehilangan item_NAME juga, bukan cuma kode, krn
# code_x_end default 80.0 kebetulan menyapu label kelasnya ke zona kode).
# FIX: split span gabungan ini jadi 2 span [NAMA][KODE] (persis mekanisme
# _split_code_name_combo_span di atas, cuma arah pattern-nya dibalik),
# supaya code_spans/is_sales_item_type_with_code yang SUDAH ADA otomatis
# mengenalinya dgn benar sbg sub-header berkode TANPA perlu ubah logika
# is_sales_item_type_with_code() itu sendiri — current_item_code lalu
# terisi dari sini & "diwariskan" ke baris "KECIL"/dst. di bawahnya lewat
# mekanisme fallback current_item_code yang sudah ada (lihat catatan v12
# di parse_page()).
_TRAILING_CODE_PAREN_RE = re.compile(r"^(.+?)\s*\(([A-Za-z]{2,8}\d{3,10})\)\s*$")


def _split_name_paren_code_combo_span(sp_dict: dict, page_words: Optional[list] = None) -> list[dict]:
    txt = sp_dict.get("text", "")
    stripped = txt.strip()
    m = _TRAILING_CODE_PAREN_RE.match(stripped)
    if not m:
        return [sp_dict]
    name_part, code_part = m.group(1).strip(), m.group(2)
    if not is_mika_item_code(code_part):
        return [sp_dict]
    if not name_part or is_price_text(name_part):
        return [sp_dict]
    return _split_by_tokens(sp_dict, txt, [name_part, code_part], page_words)


def normalize_col_name_mika(raw: str) -> str:
    """
    Normalisasi nama kolom MIKA.

    Aturan utama:
    - Buang suffix "(Rp)" / "(RP.)"
    - Gabungkan multi-token ICU menjadi satu label canonical:
      "I, ICU, INT, NICU, PICU, PERINA, ISOLASI" → label aslinya dipertahankan
      (karena PDF mencetaknya sebagai SATU kolom gabungan)
    - Strip whitespace / normalisasi spasi
    """
    u = raw.strip().upper()
    # Buang suffix "(Rp)"
    u = re.sub(r"\(\s*RP\.?\s*\)", "", u).strip()
    u = re.sub(r"\s+", " ", u).strip()
    if not u:
        return raw.strip().upper()

    # Nomor kelas
    m = re.match(r"^KELAS\s+([123])$", u)
    if m:
        return {"1": "I", "2": "II", "3": "III"}[m.group(1)]

    # DELUXE variant
    if re.match(r"^DELUXE", u) or u.startswith("DELIX"):
        return "DELUXE"

    return u


def _is_icu_related(text: str) -> bool:
    """True jika token (atau kumpulan token) mengandung kata ICU-family."""
    _ICU_EXACT = {"ICU", "ICCU", "HCU", "NICU", "PICU", "IMC", "INT",
                  "PERINA", "ISOLASI"}
    words = re.split(r"[\s,./&\-]+", text.strip().upper())
    return any(w in _ICU_EXACT for w in words if w)


_I_R_KHUSUS_RE = re.compile(
    r"^I\s*[&/]\s*(?:R\.?|RUANG)\s*KHUSUS\s*\*?$"
    # v9: PDF Bekasi mengeja kolom ini "I/ RUANG KHUSUS *" (kata "RUANG"
    # dieja penuh, bukan disingkat "R.", plus tanda bintang footnote di
    # akhir) — beda dari semua varian singkatan ("I & R.KHUSUS", dst.)
    # yang sudah dikenali versi lama. Tanpa perluasan ini, kolom "I/RUANG
    # KHUSUS" di halaman "TARIF PEMAKAIAN KAMAR OPERASI, HONOR DOKTER
    # BEDAH & ANESTHESI" (24+ halaman: hal. 46-51, 54-126) HILANG TOTAL —
    # nilai kolom ke-3 dari 5 (mis. "10,775,000" di antara EXECUTIVE dan
    # KELAS II) tidak pernah ter-assign ke kolom manapun & terbuang diam-
    # diam (bukan cuma HILANG dari output, tapi TIDAK ADA cara mengetahui
    # dari output saja bahwa kolom itu pernah ada).
)
# v9 FIX (lanjutan, audit hal. 49 "PENGGOLONGAN OPERASI BEDAH SYARAF"):
# fix di atas HANYA menangani kasus di mana teks header "I/ RUANG " &
# "KHUSUS *" (dicetak 2 baris terpisah) kebetulan ikut ter-merge ke
# header via companion token lain di baris fisik yang sama (mis. "KELAS"
# di hal. 46). Kalau kedua potongan ini BERDIRI SENDIRI di baris fisiknya
# masing-masing (tanpa companion token kelas apapun — persis kasus hal.
# 49, di mana baris "I/ RUANG " maupun "KHUSUS *" TIDAK punya token lain
# apapun), upward/downward merge loop di detect_column_map() menilai
# is_class() = False utk KEDUANYA (karena "RUANG" & "KHUSUS *" sendirian
# bukan token kelas yg dikenal) → loop BERHENTI (break) sebelum sempat
# memasukkan keduanya ke header → kolom I/RUANG KHUSUS hilang total lagi,
# kali ini di 44 halaman "PENGGOLONGAN OPERASI BEDAH ..." yang memakai
# variasi 3-kolom-kelas (SUITE/EXECUTIVE/I,RUANG KHUSUS/II/III,ODC) tanpa
# kolom "KELAS" companion. FIX: kenali FRAGMEN baris tunggal "I/ RUANG"
# (baris pertama) maupun "KHUSUS *" (baris kedua) SENDIRI-SENDIRI sebagai
# is_class=True di loop merge, lewat regex khusus di bawah — supaya
# proses merge tetap jalan walau tidak ada companion token apapun.
_I_R_KHUSUS_FRAGMENT_RE = re.compile(
    r"^I\s*[&/]\s*RUANG\.?,?$|^KHUSUS\s*\*?,?$", re.IGNORECASE
)


def _is_class_combo(text: str) -> bool:
    """
    True jika teks adalah gabungan 2+ token kelas dalam satu span,
    dipisah koma/slash. Mis: "I, ICU, INT, NICU, PICU, PERINA, ISOLASI"

    Kasus khusus: kolom gabungan "Kelas I & Ruang Khusus" — dicetak dalam
    BANYAK variasi ejaan/spasi di seluruh dokumen ("I & R.KHUSUS", "I/R.
    KHUSUS", "I&R.KHUSUS", "I & KHUSUS", "I / R.KHUSUS", "I/R.KHUSUS" —
    ditemukan di 31 halaman, mis. hal. 46 "TARIF KLINIK REHABILITASI
    MEDIS", hal. 68 "TARIF ESWL"). TIDAK SATUPUN varian ini lolos
    pengecekan parts-based di bawah, karena "R.KHUSUS"/"R"/"KHUSUS" bukan
    token kelas yang dikenal berdiri sendiri di MIKA_CLASS_TOKENS —
    akibatnya kolom ini gagal total terdeteksi & nilainya HILANG TOTAL
    (bukan nyasar ke kolom lain, cuma dibuang diam-diam oleh
    assign_prices_mika() karena tidak ada kolom manapun yang x-range-nya
    mencakup posisi nilai tsb). FIX: regex generik _I_R_KHUSUS_RE
    menangani SEMUA variasi ejaan sekaligus tanpa perlu hardcode tiap
    kombinasi spasi/tanda baca satu per satu.
    """
    if _I_R_KHUSUS_RE.match(text.strip().upper()):
        return True
    parts = [p.strip() for p in re.split(r"[,/]", text.strip()) if p.strip()]
    if len(parts) < 2:
        return False
    return all(
        p.upper() in MIKA_CLASS_TOKENS
        or normalize_col_name_mika(p) in MIKA_CLASS_TOKENS
        or _is_icu_related(p)
        for p in parts
    )


def split_space_separated_class_combo(text: str) -> Optional[list[str]]:
    """
    v10: pecah label kolom kombo yang dipisah SPASI (bukan koma/slash
    seperti _is_class_combo di atas), mis. "KELAS I UTAMA B R. KHUSUS"
    atau "EKSEKUTIF VIP UTAMA A" (hal. 10 "TARIF TINDAKAN DI IGD DAN
    BANGSAL" Depok — 1 kolom harga berlaku utk 3 kelas sekaligus, label
    3-baris ter-gabung jadi satu teks setelah proses merge header).

    Kenapa perlu fungsi terpisah dari _is_class_combo(): builder kolom
    kombo yang sudah ada (blok "elif _is_icu_related(...) or
    _is_class_combo(...)" di detect_column_map()) memecah teks pakai
    regex "[\\s,./&\\-]+" yang IKUT memecah spasi & titik — tanpa
    penanganan khusus, "R. KHUSUS" pecah jadi "R"/"KHUSUS" terpisah
    (cuma "KELAS"+angka & "UTAMA"+A/B yang py penggabung khusus di
    builder itu), dan hasil label kombo jadi berantakan/tidak
    presisi. Match GREEDY kata demi kata dari kiri terhadap token kelas
    1-2 kata yang SUDAH dikenal (MIKA_CLASS_TOKENS), case/titik-tidak-
    sensitif. Return None kalau ADA satu kata pun yang gagal terserap
    (supaya tidak salah tangkap sembarang teks/judul sbg kolom kelas).

    v18 FIX (audit Kelapa Gading, hal. 109 "TARIF JASA DOKTER TINDAKAN
    PERSALINAN"): kolom kombo terakhir kadang wrap ke 3 baris fisik
    terpisah dengan urutan PECAHAN CAMPURAN slash+spasi (mis. "Kelas
    III /" lalu "Rajal" lalu "ODC" di baris berbeda — beda dari hal. 33
    yang urutannya "Kelas III /" + "ODC/ Rajal", py "/" eksplisit di
    antara ODC & Rajal). Setelah digabung jadi satu teks
    ("KELAS III / RAJAL ODC"), split HANYA berdasar spasi (yg lama)
    membuat karakter "/" berdiri sendiri jadi "kata" tersendiri yang
    tidak match token kelas manapun → seluruh fungsi return None
    (gagal total, walau "KELAS III"/"RAJAL"/"ODC" masing2 SAH sbg token
    kelas kalau saja "/" tunggal itu tidak ikut dihitung sbg kata).
    FIX: split jg berdasar "/" (bukan cuma spasi) — karakter "/" TIDAK
    PERNAH jadi bagian LITERAL nama kolom manapun di dokumen ini
    (selalu cuma pemisah visual antar sub-kelas), jadi aman dibuang
    total dari hasil split (celah kosong hasil "/ /"-berturut-turut
    otomatis tersaring oleh filter `if w` di list comprehension).
    """
    words = [w for w in re.split(r"[\s/]+", text.strip()) if w]
    if len(words) < 2:
        return None
    multi_tokens = sorted(
        (t for t in MIKA_CLASS_TOKENS if " " in t),
        key=lambda t: -len(t.split()),
    )

    def _norm(s: str) -> str:
        return s.rstrip(",.").upper().replace(".", "")

    out: list[str] = []
    i, n = 0, len(words)
    while i < n:
        matched_tok: Optional[str] = None
        matched_len = 0
        for tok in multi_tokens:
            tw = tok.split()
            L = len(tw)
            if i + L > n:
                continue
            if [_norm(w) for w in words[i:i + L]] == [_norm(w) for w in tw]:
                matched_tok, matched_len = tok, L
                break
        if matched_tok is None:
            w0 = words[i]
            w0_up = w0.rstrip(",.").upper()
            if (w0_up in MIKA_CLASS_TOKENS
                    or normalize_col_name_mika(w0_up) in MIKA_CLASS_TOKENS
                    or _is_icu_related(w0_up)):
                matched_tok, matched_len = w0_up, 1
            else:
                return None
        out.append(matched_tok)
        i += matched_len
    return out


def _tokens_match_mika(texts: list[str], min_hits: int = 1) -> bool:
    hits = sum(
        1 for t in texts
        if (t.upper() in MIKA_CLASS_TOKENS
            or normalize_col_name_mika(t) in MIKA_CLASS_TOKENS
            or _is_icu_related(t)
            or _is_class_combo(t)
            or t.upper().rstrip(",") in MIKA_CLASS_PREFIX_TOKENS
            or t.upper().rstrip(",") in MIKA_CLASS_SUFFIX_TOKENS)
    )
    return hits >= min_hits


def get_hospital_name(filename: str) -> str:
    name = Path(filename).stem
    # Mis: "Buku_Tarif_Mitra_Keluarga_Slawi_2026" → "Mitra Keluarga Slawi"
    name = re.sub(r"(?i)buku[_\s]tarif[_\s-]+", "", name).strip("_- ")
    name = re.sub(r"[_]+", " ", name)
    # Buang suffix "Tahun <tahun>" atau "<tahun>" saja di akhir nama file.
    # Sebagian file MIKA (mis. "..._Cibubur_Tahun_2026.pdf") menyisipkan kata
    # "Tahun" sebelum angka tahun, sementara file lain langsung diakhiri
    # angka tahun saja (mis. "...Kemayoran 2026.pdf"). Tanpa varian "Tahun"
    # ini, kata itu ikut tertinggal di nama RS (mis. "Mitra Keluarga Cibubur
    # Tahun" alih-alih "Mitra Keluarga Cibubur").
    name = re.sub(r"(?i)\s*(?:tahun\s+)?\d{4}$", "", name).strip()
    return name


def clean_section_title(raw: str) -> str:
    """Hapus suffix lokasi/tanggal dari judul section MIKA."""
    s = _MIKA_SUFFIX_RE.sub("", raw).strip()
    s = _PER_DATE_RE.sub("", s).strip()
    # v8: hapus suffix tahun polos ("Administrasi 2026" → "Administrasi") —
    # lihat catatan panjang di _TRAILING_YEAR_RE.
    s = _TRAILING_YEAR_RE.sub("", s).strip()
    # v9 FIX: pada PDF Bekasi, judul yang sama ("TARIF PEMAKAIAN KAMAR
    # OPERASI, HONOR DOKTER BEDAH & ANESTHESI") tercetak dengan JUMLAH SPASI
    # antar-kata yang TIDAK KONSISTEN di halaman berbeda (kadang 1 spasi,
    # kadang 2 spasi di sekitar tanda baca " , " / "  &  ") — beda halaman
    # PDF, beda kerning/justifikasi teks sumbernya. Tanpa normalisasi,
    # dua ejaan spasi ini dianggap 2 section BERBEDA (string compare persis)
    # padahal semestinya SATU section yang sama — memecah tabel jadi 2
    # section palsu di output. FIX: kolaps semua whitespace beruntun jadi
    # satu spasi tunggal supaya section title konsisten di seluruh halaman.
    s = re.sub(r"\s+", " ", s).strip()
    # v9: juga kolaps spasi SEBELUM tanda baca (mis. "OPERASI , HONOR" vs
    # "OPERASI, HONOR" — 2 varian spasi-sebelum-koma yang sama-sama muncul
    # di dokumen ini) supaya benar-benar 1 section, bukan cuma spasi
    # BERUNTUN yang sudah ditangani di atas.
    s = re.sub(r"\s+([,.;:])", r"\1", s)
    return s


# ─────────────────────────────────────────────────────────────
# SPAN & ROW EXTRACTION
# ─────────────────────────────────────────────────────────────

@dataclass
class Span:
    text: str
    x0:   float
    y0:   float
    x1:   float
    y1:   float
    bold: bool
    font: str
    size: float

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


_RP_MULTI_TOKEN_RE = re.compile(r"[Rr][Pp]\.?\s*-?\d[\d.,]*")


def _split_multi_price_span(sp_dict: dict, page_words: Optional[list] = None) -> list[dict]:
    """Pecah span yang berisi beberapa harga (dipisah 2+ spasi atau 1 spasi)."""
    txt = sp_dict.get("text", "")

    # v19 FIX (audit PDF Jatiasih Pratama): kalau prefix "Rp" menyatu
    # LANGSUNG dengan angkanya (lihat catatan panjang di _strip_rp_prefix
    # dekat _PRICE_RE), satu baris tarif yang punya BANYAK kolom harga
    # kadang tercetak sbg SATU span PDF berisi beberapa "Rp<angka>"
    # berturutan (mis. hal. 71: "Rp 150,000  Rp 140,000  Rp 140,000  Rp
    # 140,000  Rp  130,000  Rp 120,000  Rp 110,000") — dan SPASI ANTAR
    # "Rp" & angkanya SENDIRI TIDAK KONSISTEN (kadang 1 spasi, kadang 2
    # spasi, mis. "Rp  130,000" di tengah contoh di atas), sehingga split
    # naif berbasis run spasi 2+ di bawah bisa SALAH memecah "Rp" dan
    # "130,000" jadi 2 token terpisah (token "Rp" doang lolos ke
    # is_price_text() → False → seluruh deteksi "semua token harga" gagal,
    # span ini tidak ter-split sama sekali, SEMUA harga di dalamnya hilang
    # total). FIX: kalau teks mengandung >= 2 kemunculan pola "Rp<spasi
    # opsional><angka>", ekstrak token LANGSUNG dari pola itu (regex-nya
    # sendiri yang menggabungkan "Rp" & angka terlepas dari jumlah spasi di
    # antaranya) alih-alih split berbasis run-spasi — jalur PALING SPESIFIK
    # ini dicek LEBIH DULU drpd split generik di bawah supaya tidak
    # terganggu variasi spasi internal.
    _rp_matches = list(_RP_MULTI_TOKEN_RE.finditer(txt))
    if len(_rp_matches) >= 2:
        _rp_tokens = [m.group(0) for m in _rp_matches]
        if all(is_price_text(t) for t in _rp_tokens):
            return _split_by_tokens(sp_dict, txt, _rp_tokens, page_words)
    # v19 FIX TAMBAHAN: varian PENDEK dari kasus di atas — SATU nama item
    # (beberapa kata, dipisah SATU spasi normal antar kata, bukan run 2+
    # spasi) "menabrak" TEPAT SATU nilai "Rp<angka>" langsung di ujung
    # kanan span yang sama (mis. hal. 74 "Infus dan Observasi Pemberian
    # Stem Cell Rp1,648,000") — beda dari kasus generik lama (yg
    # mengandalkan gap 2+ spasi utk memisah nama vs harga, TIDAK match di
    # sini krn spasi antara "Cell" & "Rp1,648,000" cuma satu spasi biasa,
    # sama seperti spasi antar kata lain di nama itu sendiri) TAPI di sini
    # batasnya justru tidak ambigu sama sekali karena pola "Rp<angka>"
    # SENDIRI sudah jadi penanda awal token harga yang unik (kata nama
    # biasa tidak pernah diawali "Rp<digit>"). Hanya dipicu kalau PERSIS 1
    # match & match itu ada di UJUNG string (bukan di tengah kalimat) &
    # ada teks non-harga sebelum match itu (kalau span HANYA berisi 1
    # angka harga saja, tanpa nama apa pun, biarkan lolos apa adanya
    # tanpa split — sudah tertangani jalur is_price_text() biasa).
    if len(_rp_matches) == 1:
        m = _rp_matches[0]
        if m.end() == len(txt.rstrip()) and m.start() > 0:
            _lead = txt[:m.start()].strip()
            if _lead and not is_price_text(_lead):
                return _split_by_tokens(sp_dict, txt, [_lead, m.group(0)], page_words)

    # Coba split 2+ spasi
    tokens = [t.strip() for t in re.split(r"\s{2,}", txt.strip()) if t.strip()]
    if len(tokens) >= 2:
        # Cek: apakah semua token adalah harga/kelas?
        all_prices = all(is_price_text(t) or t == "-" for t in tokens)
        if all_prices:
            return _split_by_tokens(sp_dict, txt, tokens, page_words)
        # Cek: apakah semua token adalah kelas kamar (merged header)?
        all_class = sum(
            1 for t in tokens
            if t.upper() in MIKA_CLASS_TOKENS or normalize_col_name_mika(t) in MIKA_CLASS_TOKENS
        ) >= 2
        if all_class:
            return _split_by_tokens(sp_dict, txt, tokens, page_words)

        # Kasus lain: nama item PANJANG "menabrak" nilai harga kolom
        # pertama jadi SATU span PDF (jarak antar keduanya, walau berupa
        # banyak spasi, tidak cukup lebar utk ke-split alami oleh
        # extractor PDF) — mis. "Laparoskopi Cholesistektomi/ Obgyn (2
        # Foto...)                              13.422.000". Token
        # TERAKHIR adalah harga sah, token sebelumnya BUKAN harga (nama
        # item) → pisah jadi 2 span: [nama, harga]. Tanpa split ini nilai
        # harga di kolom pertama (biasanya Suite) hilang total karena
        # is_price_text() gagal pada teks gabungan nama+harga.
        # v11 FIX: generalisasi kasus di atas ke NAMA + BANYAK harga
        # sekaligus (bukan cuma 1 harga terakhir) menyatu dalam satu span
        # — mis. "Asesmen Ergonomi: Manual Handling Assessment Chart
        # 281.000  281.000  281.000  281.000  281.000" (nama panjang +
        # SEMUA 5 harga kelas tarifnya menyatu jadi 1 span PDF karena nama
        # terlalu panjang hingga menabrak seluruh kolom harga). Kasus lama
        # (di atas) cuma menangani token TERAKHIR sebagai harga & sisanya
        # digabung balik jadi "nama" (masih membawa 4 harga lain nyasar
        # nempel di nama, hilang total sebagai harga) — di sini kalau
        # SEMUA token SETELAH token pertama adalah harga, pisah token demi
        # token (nama tetap 1 span, tiap harga jadi span sendiri) supaya
        # tidak ada satupun kolom harga yang hilang.
        if len(tokens) >= 2 and not (is_price_text(tokens[0]) or tokens[0] == "-"):
            rest = tokens[1:]
            if all(is_price_text(t) or t == "-" for t in rest):
                return _split_by_tokens(sp_dict, txt, tokens, page_words)

        if (is_price_text(tokens[-1]) or tokens[-1] == "-") and len(tokens) >= 2:
            lead = " ".join(tokens[:-1])
            if not (is_price_text(lead) or lead == "-"):
                return _split_by_tokens(sp_dict, txt, [lead, tokens[-1]], page_words)

    # Coba split 1 spasi (semua harga)
    tokens1 = [t.strip() for t in txt.strip().split() if t.strip()]
    if len(tokens1) >= 2:
        all_prices = all(is_price_text(t) or t == "-" for t in tokens1)
        if all_prices:
            return _split_by_tokens(sp_dict, txt, tokens1, page_words)

    return [sp_dict]


def _get_line_words(page_words: list, y0: float, tol: float = 2.5) -> list:
    """Ambil kata-kata mentah (dari page.get_text('words')) yang y0-nya
    dekat dengan y0 baris span ini, diurutkan kiri-ke-kanan. Dipakai supaya
    hasil split span gabungan bisa memakai bbox kata ASLI dari PDF (jauh
    lebih akurat) alih-alih interpolasi proporsional karakter."""
    cand = [w for w in page_words if abs(w[1] - y0) <= tol]
    return sorted(cand, key=lambda w: w[0])


def _match_tokens_to_words(tokens: list[str], words: list) -> Optional[list[tuple]]:
    """Cocokkan tiap `tok` di `tokens` dgn 1+ kata BERTURUTAN di `words`
    (words = list tuple page.get_text('words'): x0,y0,x1,y1,text,...) yang
    gabungan teksnya (dipisah 1 spasi) PERSIS sama dgn `tok`. Return list
    bbox (x0,y0,x1,y1) sepanjang tokens, atau None kalau ada 1 saja token
    yang gagal cocok persis (supaya caller fallback ke cara lama)."""
    result: list[tuple] = []
    wi = 0
    n = len(words)
    for tok in tokens:
        tok_norm = re.sub(r"\s+", " ", tok.strip())
        if wi >= n or not tok_norm:
            return None
        acc = ""
        x0 = words[wi][0]
        x1 = y1 = None
        y0 = words[wi][1]
        j = wi
        found = False
        while j < n and j < wi + 20:
            acc = (acc + " " + words[j][4]).strip() if acc else words[j][4]
            x1 = words[j][2]
            y1 = words[j][3] if y1 is None else max(y1, words[j][3])
            if acc == tok_norm:
                found = True
                j += 1
                break
            if not tok_norm.startswith(acc):
                break
            j += 1
        if not found:
            return None
        result.append((x0, y0, x1, y1))
        wi = j
    return result


def _split_by_tokens(sp_dict: dict, txt: str, tokens: list[str],
                      page_words: Optional[list] = None) -> list[dict]:
    # v11: coba dulu pakai posisi kata ASLI dari PDF (page.get_text
    # ("words")) — jauh lebih presisi drpd interpolasi proporsional
    # karakter di bawah, yang bisa meleset kalau lebar karakter nama item
    # (huruf campur besar/kecil) beda jauh dari lebar karakter angka harga
    # (mis. kolom harga ke-3 dari 5 nyasar terhitung masuk kolom ke-2
    # karena proporsi karakter meleset sedikit, walau urutan & jumlah
    # token-nya sudah benar).
    if page_words:
        x0t_orig, x1t_orig = sp_dict["bbox"][0], sp_dict["bbox"][2]
        line_words = _get_line_words(page_words, sp_dict["bbox"][1])
        line_words = [w for w in line_words
                      if w[0] >= x0t_orig - 2 and w[2] <= x1t_orig + 2]
        matched = _match_tokens_to_words(tokens, line_words)
        if matched is not None:
            result = []
            for tok, (wx0, wy0, wx1, wy1) in zip(tokens, matched):
                ns = dict(sp_dict)
                ns["text"] = tok
                ns["bbox"] = (wx0, sp_dict["bbox"][1], wx1, sp_dict["bbox"][3])
                result.append(ns)
            return result

    # Fallback lama: interpolasi proporsional posisi karakter dlm span asli.
    x0t = sp_dict["bbox"][0]
    x1t = sp_dict["bbox"][2]
    w   = x1t - x0t
    n   = len(txt)
    if n == 0 or w <= 0:
        return [sp_dict]
    result = []
    search = 0
    for tok in tokens:
        pos = txt.find(tok, search)
        if pos < 0:
            return [sp_dict]
        r0 = pos / n
        r1 = (pos + len(tok)) / n
        ns = dict(sp_dict)
        ns["text"] = tok
        ns["bbox"] = (x0t + r0 * w, sp_dict["bbox"][1],
                      x0t + r1 * w, sp_dict["bbox"][3])
        result.append(ns)
        search = pos + len(tok)
    return result


_PAGE_NUMBER_RE = re.compile(r"^\d{1,4}$")
# v8 FIX: footer "Page <n>" (mis. "Page 4", "Page 84") dicetak di HAMPIR
# SETIAP halaman PDF ini (font kecil ~7pt, posisi macam-macam — kadang dekat
# bawah tabel, bukan cuma zona 285-298/y<50 seperti nomor halaman murni di
# atas). Diverifikasi: SATU-SATUNYA kemunculan kata "page" di seluruh teks
# PDF adalah pola persis ini (158 baris di 162 halaman) — aman dibuang
# tanpa syarat posisi. Sebelum di-filter, teks ini lolos ke jalur deteksi
# sub-header (tanpa kode, tanpa harga, diawali huruf kapital) dan
# "menempel" jadi sales_item_type palsu untuk SEMUA item berikutnya sampai
# sub-header asli ditemukan lagi (mis. 1.347 item bertanda sales_item_type
# = "Page 4" pada hasil v7.1, halaman 8-... walau teks itu sendiri cuma
# footer halaman 7).
_PAGE_FOOTER_RE = re.compile(r"^Page\s+\d{1,4}$", re.IGNORECASE)
# v19 FIX (audit PDF Jatiasih Pratama): watermark klasifikasi dokumen
# "Internal" + simbol "#" dicetak sbg 2 baris fisik TERPISAH di pojok
# kiri-bawah SETIAP halaman (y0≈810-817, x0≈19-20 — jauh di bawah tabel
# tarif manapun, tapi TIDAK di zona footer "Page <n>"/nomor halaman yang
# sudah difilter di atas, jadi lolos tanpa terdeteksi sebelumnya). Karena
# posisinya rata kiri & TANPA kode item/harga menyertai, baris "#" (mis.
# ikut ke dalam pemindaian baris bold pendek non-kelas) atau "Internal"
# kadang lolos ke heuristik deteksi sub-header/dept-name (mis. jalur
# resolusi sales_item_type utk tabel "Jasa Dokter Operasi", lihat
# _resolve_dept_names()) & "menular" jadi sales_item_type PALSU utk item
# berikutnya (229 item bertanda sales_item_type = "#" di 19 halaman) —
# pola persis sama dgn bug lama "Page 4" yg sudah diperbaiki v8 (lihat
# catatan _PAGE_FOOTER_RE di atas), cuma beda simbolnya. FIX: buang tanpa
# syarat posisi (sudah diverifikasi SATU-SATUNYA kemunculan token "#"
# atau "Internal" berdiri sendiri di seluruh dokumen ini adalah watermark
# footer ini, satu pasang persis sama di tiap halaman).
_INTERNAL_WATERMARK_RE = re.compile(r"^(Internal|#)$", re.IGNORECASE)


def extract_spans(page: fitz.Page) -> list[Span]:
    spans = []
    try:
        dict_blocks = page.get_text("dict")["blocks"]
    except Exception:
        return spans
    # v11: ambil posisi kata mentah sekali per halaman (dipakai sbg sumber
    # posisi yang lebih akurat saat split span gabungan — lihat
    # _split_by_tokens). Kalau gagal (mis. halaman rusak), tetap lanjut
    # tanpa itu — semua jalur split punya fallback proporsional lama.
    try:
        page_words = page.get_text("words")
    except Exception:
        page_words = []
    for block in dict_blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue
                # v8 FIX: footer "Page <n>" — lihat catatan panjang di
                # _PAGE_FOOTER_RE di atas. Dibuang tanpa syarat posisi
                # (sudah diverifikasi tidak ada pemakaian lain kata "page"
                # di dokumen ini).
                if _PAGE_FOOTER_RE.match(txt):
                    continue
                # v19 FIX: watermark "Internal"/"#" — lihat catatan panjang
                # di _INTERNAL_WATERMARK_RE di atas.
                if _INTERNAL_WATERMARK_RE.match(txt):
                    continue
                # Nomor halaman running header/footer MIKA: selalu berupa
                # angka murni, di zona x0 sempit ~288-295, dekat batas atas
                # halaman (y0 < 50). Buang di sini supaya tidak pernah
                # mencemari teks section/sales_item_type/nama item di baris
                # manapun ia kebetulan ter-gabung (mis. "MSCT SCAN KONTRAS
                # 103" akibat nomor halaman "103" ikut tergabung ke baris
                # sub-header yang posisinya kebetulan dekat batas atas).
                bbox = sp["bbox"]
                # v10 FIX: rentang x0 nomor halaman running header sebelumnya
                # cuma 285-298, padahal di PDF Depok ini nomor halaman
                # tercetak di x0~299.8-302.6 (SEDIKIT di luar batas atas
                # lama) — lolos filter dan bocor jadi baris data palsu (mis.
                # nomor halaman "27" di hal. 30 nyasar jadi item_name="27"
                # dengan harga KAMAR OPERASI=27, masih membawa section/
                # sales_item_type dari halaman sebelumnya karena section
                # baru di halaman itu belum sempat terdeteksi). Diverifikasi
                # rentang x0 nomor halaman di SELURUH dokumen ini: 291.4-
                # 302.6 → perlebar ke 285-305 supaya mencakup semua varian.
                # v20 FIX (audit Kelapa Gading): nomor halaman header di PDF ini
                # x0=284.x (tepat di bawah batas lama 285) -> lolos jadi item
                # hantu item_name="128" (25 item, hal. 124,136-149,157,160,...).
                # Rentang dibuat RELATIF thd lebar halaman (40%-60%).
                if (bbox[1] < 50
                        and 0.40 * page.rect.width <= bbox[0] <= 0.60 * page.rect.width
                        and _PAGE_NUMBER_RE.match(txt)):
                    continue
                # v15 FIX (audit PDF Gading Serpong): nomor halaman
                # running footer (BUKAN header) — beda dari guard di atas
                # (yg cuma menangani nomor di ATAS halaman, y0<50), varian
                # ini dicetak di BAWAH halaman (dekat batas bawah), sama
                # persis x0-nya (285-305) & pola teksnya (angka murni
                # 1-4 digit) dgn nomor header, TAPI y0-nya dekat batas
                # BAWAH (page.rect.height, bukan 0 — PDF ini juga
                # mencampur ukuran halaman A4/Letter antar halaman, jadi
                # threshold dihitung RELATIF ke tinggi halaman aktual,
                # bukan angka mutlak). Tanpa fix ini, nomor footer bocor
                # jadi baris item palsu (item_code kosong, item_name =
                # nomor halaman itu sendiri, mis. "96"/"119"/"120") di
                # halaman "PENGGOLONGAN OPERASI ..." yang isinya sedikit
                # (tabel pendek, shg baris terakhir + blok tanda tangan
                # direktur tidak memenuhi seluruh halaman — nomor footer
                # jadi baris "sendirian" tak tertutup teks lain di
                # bawahnya). Margin 60pt diverifikasi aman: baris data
                # ASLI terakhir di halaman terpadat (mis. hal. 123, 42
                # baris) masih berhenti >70pt dari batas bawah.
                if (bbox[1] > page.rect.height - 60
                        and 0.40 * page.rect.width <= bbox[0] <= 0.60 * page.rect.width
                        and _PAGE_NUMBER_RE.match(txt)):
                    continue
                # v15 FIX (audit PDF Gading Serpong, lanjutan): 7 halaman di
                # dokumen ini dicetak LANDSCAPE (width > height, mis. hal.
                # 6, 18, 21, 32, 57-58) — nomor halaman footer-nya TETAP
                # dicetak kira-kira di TENGAH lebar halaman (x0 ≈ 0.49-0.52
                # x page width, BUKAN x0 mutlak 285-305 spt varian portrait
                # di atas, krn lebar halaman landscape jauh lebih besar).
                # Tanpa guard terpisah ini, nomor halaman bocor jadi baris
                # item palsu di halaman landscape (mis. hal. 58 "TARIF
                # TINDAKAN KEBIDANAN DI KAMAR BERSALIN": item_code kosong,
                # item_name="54"). Guard x0 relatif + margin bawah sama
                # (60pt dari page.rect.height) supaya konsisten dgn fix
                # portrait di atas.
                if (page.rect.width > page.rect.height
                        and bbox[1] > page.rect.height - 60
                        and 0.47 * page.rect.width <= bbox[0] <= 0.55 * page.rect.width
                        and _PAGE_NUMBER_RE.match(txt)):
                    continue
                # v11: split span kode+nama tergabung DULU (lihat
                # _split_code_name_combo_span), baru tiap hasilnya dicoba
                # split multi-harga seperti biasa — urutan ini aman karena
                # bagian "nama" hasil split code+name tidak pernah berupa
                # deretan harga murni.
                combo_sps: list[dict] = []
                for pre_sp in _split_name_paren_code_combo_span(sp, page_words):
                    for pre_sp2 in _split_code_name_combo_span(pre_sp, page_words):
                        combo_sps.extend(_split_multi_price_span(pre_sp2, page_words))
                sub_sps = combo_sps
                for sub_sp in sub_sps:
                    sub_txt = sub_sp.get("text", "").strip()
                    if not sub_txt:
                        continue
                    spans.append(Span(
                        text=sub_txt,
                        x0=round(sub_sp["bbox"][0], 1),
                        y0=round(sub_sp["bbox"][1], 1),
                        x1=round(sub_sp["bbox"][2], 1),
                        y1=round(sub_sp["bbox"][3], 1),
                        bold=is_bold(sp),
                        font=sp.get("font", ""),
                        size=round(sp.get("size", 0), 1),
                    ))
    return spans


def group_into_rows(spans: list[Span], y_tol: float = 4.0) -> list[list[Span]]:
    if not spans:
        return []
    srt = sorted(spans, key=lambda s: (round(s.y0 / y_tol), s.x0))
    rows: list[list[Span]] = []
    cur: list[Span] = [srt[0]]
    cy = srt[0].y0
    for sp in srt[1:]:
        if abs(sp.y0 - cy) <= y_tol:
            cur.append(sp)
        else:
            rows.append(sorted(cur, key=lambda s: s.x0))
            cur = [sp]
            cy = sp.y0
    rows.append(sorted(cur, key=lambda s: s.x0))
    return rows


_ORPHAN_PERCENT_ROW_RE = re.compile(r"^\d+\s*%$")


def _merge_orphan_percent_rows(rows: list[list[Span]]) -> list[list[Span]]:
    """
    v11 FIX: pola langka (2 kejadian, hal. "TARIF ESWL") di mana formula
    persentase satu item terpecah jadi 3 BARIS FISIK terpisah:
        [1] "35%"                                  (baris SENDIRI, y lebih kecil)
        [2] "ESWD990003  JASA DOKTER ANESTESI (Apabila diperlukan)"
        [3] "DARI OPERATOR"                         (lanjutan, y lebih besar)
    Deteksi _PERCENT_TEXT_RE di loop utama mengecek teks GABUNGAN satu
    baris fisik saja — karena "35%" berdiri di baris [1] sendirian (tidak
    sebaris dgn kode/nama di baris [2]), baris [2] TIDAK PERNAH cocok pola
    "X% ..." dan malah gagal ter-klasifikasi sbg item sama sekali (hilang
    total, karena tidak ada nama lengkap & tidak ada harga di kolom manapun
    — is_orphan_code_row juga tidak cocok karena ada teks nama).
    FIX: gabungkan baris "NN%" YATIM (tidak dalam bentuk % sebagai bagian
    baris kode/nama) ke baris item BERKODE berikutnya (dalam radius y
    wajar, ≤20pt — jarak antar baris tabel normal), dan baris lanjutan
    sesudahnya (tanpa kode & tanpa harga, teks pendek) ikut digabung juga
    kalau langsung berikutnya. Setelah gabung, jalur "_PERCENT_TEXT_RE"
    yang SUDAH ADA di loop utama otomatis mengenalinya dengan benar tanpa
    perlu ubah logic lain.
    """
    out: list[list[Span]] = []
    i = 0
    n = len(rows)
    while i < n:
        row = rows[i]
        texts = [s.text.strip() for s in row]
        is_orphan_pct = (
            len(row) == 1 and _ORPHAN_PERCENT_ROW_RE.match(texts[0])
        )
        if is_orphan_pct and i + 1 < n:
            next_row = rows[i + 1]
            next_y0 = next_row[0].y0
            has_code_next = any(
                is_mika_item_code(s.text.strip()) for s in next_row
            )
            if has_code_next and 0 < (next_y0 - row[0].y0) <= 20:
                # Urutan digabung: [kode+nama][%][lanjutan] — bukan urutan
                # x0/y0 fisik di PDF (baris "%" tercetak DI ATAS baris
                # kode+nama secara visual, tapi secara semantik formula
                # persentase-nya jatuh SETELAH nama item & SEBELUM teks
                # lanjutan "DARI ...") supaya item_name gabungan terbaca
                # wajar ("... (Apabila diperlukan) 35% DARI OPERATOR").
                merged = list(next_row) + list(row)
                consumed = 2
                # Cek baris lanjutan sesudahnya (mis. "DARI OPERATOR") —
                # tanpa kode, tanpa harga, teks pendek, jaraknya wajar.
                if i + 2 < n:
                    cont_row = rows[i + 2]
                    cont_y0 = cont_row[0].y0
                    cont_has_code = any(
                        is_mika_item_code(s.text.strip()) for s in cont_row
                    )
                    cont_has_price = any(is_price_text(s.text) for s in cont_row)
                    cont_text = " ".join(s.text.strip() for s in cont_row).strip()
                    if (not cont_has_code and not cont_has_price
                            and 0 < (cont_y0 - next_y0) <= 20
                            and len(cont_text) <= 40):
                        merged = merged + list(cont_row)
                        consumed = 3
                out.append(merged)
                i += consumed
                continue
        out.append(row)
        i += 1
    return out


_REAL_PRICE_NUM_RE = re.compile(r"\d{1,3}(?:[.,]\d{3})+")


def _merge_percent_wrap_rows(rows: list[list[Span]]) -> list[list[Span]]:
    """
    v12 FIX (diminta user, contoh: hal. 48/49 "TARIF TINDAKAN ENDOSKOPI" /
    "ENDOSKOPI SUB SPESIALIS"): pola 2-BARIS-FISIK untuk SATU item formula
    persentase, beda dari pola 3-baris yang sudah ditangani
    _merge_orphan_percent_rows(). Baris ATAS mencetak [fragmen nama]
    [fragmen formula % awal] (mis. "JASA DOKTER ANESTESI" ... "40%"),
    baris BAWAH tepat di bawahnya (gap kecil) mencetak [lanjutan nama,
    mis. "(Apabila Diperlukan)"][lanjutan formula, mis. "DARI JASA DOKTER
    OPERATOR"]. Aslinya SATU KALIMAT: "JASA DOKTER ANESTESI (Apabila
    Diperlukan) 40% DARI JASA DOKTER OPERATOR".

    Root cause bug lama: kedua baris ini dicetak BOLD di PDF (beda dari
    continuation biasa yang tidak bold) — is_section_header_mika() men-
    dahulukan `is_bold_row` SEBELUM sempat mengecek first_c "(" yang
    seharusnya menandai baris ini sbg lanjutan nama (bukan sub-header
    baru) → baris bawah salah tertangkap jadi sales_item_type palsu &
    teksnya hilang total dari item_name (hasil lama: item_name cuma
    "JASA DOKTER ANESTESI 40%", kehilangan "(Apabila Diperlukan)" dan
    "DARI JASA DOKTER OPERATOR").

    FIX: gabungkan KEDUA baris fisik SEBELUM col_map/loop utama, jadi 2
    span sintetis [nama gabungan][formula gabungan] — BUKAN sekadar
    concat-lalu-sort-by-x0 (itu akan salah urutan karena x0 baris atas &
    bawah saling silang, mis. "DARI..." x0=350 vs "40%" x0=396 akan
    tertukar kalau disortir bersama). Tiap baris dipisah dulu jadi
    klaster [nama]/[formula] lewat GAP x0 TERBESAR di baris itu sendiri
    (nama slalu di kiri gap, formula/nilai % di kanan gap — pola kolom
    "TINDAKAN" vs kolom kelas harga yang konsisten di seluruh dokumen
    MIKA), baru nama-gabungan & formula-gabungan digabung terpisah,
    dengan x0 span-formula-gabungan dijaga tetap > x0 span-nama-gabungan
    supaya jalur `_PERCENT_TEXT_RE` yang sudah ada di loop utama (yang
    sort by x0) tetap menghasilkan urutan "nama ... formula" yang benar
    tanpa perlu ubah apapun di sana.
    """
    out: list[list[Span]] = []
    i = 0
    n = len(rows)
    while i < n:
        row = rows[i]
        merged_ok = False
        if i + 1 < n and len(row) == 2:
            row_texts_up = " ".join(s.text for s in row).upper()
            has_pct = bool(_PERCENT_TEXT_RE.search(row_texts_up))
            has_code = any(is_mika_item_code(s.text.strip()) for s in row)
            has_real_price = any(_REAL_PRICE_NUM_RE.search(s.text) for s in row)
            # v12 FIX (pengetatan): batasi ke pola PERSIS yg diverifikasi
            # nyata di dokumen (hal. 48/49) supaya TIDAK salah tangkap
            # tabel lain yang kebetulan juga mengandung "%" berdekatan 2
            # baris fisik (mis. hal. 79 "PERATURAN TINDAKAN MEDIS" -
            # tabel aturan bagi hasil dokter dgn baris no. urut "1"/"2"/
            # dst DEKAT baris "% dari Tarif" lain, TIDAK terkait sama
            # sekali - sempat salah tergabung & mengacak-acak beberapa
            # item di halaman itu sebelum pengetatan ini). Pola asli SLALU
            # PERSIS 2 span per baris (nama-fragmen + persen-fragmen) DAN
            # KEDUANYA BOLD (ciri khas yg juga jadi akar bug asli di
            # is_section_header_mika, lihat catatan class di atas) -
            # tabel "PERATURAN ..." di hal. 79 semuanya TIDAK bold & 3-4
            # span per baris, jadi otomatis tidak lolos syarat ketat ini.
            row_all_bold = all(s.bold for s in row)
            if has_pct and not has_code and not has_real_price and row_all_bold:
                next_row = rows[i + 1]
                gap = next_row[0].y0 - row[0].y0
                next_texts_up = " ".join(s.text for s in next_row).upper()
                next_has_code = any(is_mika_item_code(s.text.strip()) for s in next_row)
                next_has_pct = bool(_PERCENT_TEXT_RE.search(next_texts_up))
                next_has_real_price = any(_REAL_PRICE_NUM_RE.search(s.text) for s in next_row)
                next_len = len(" ".join(s.text.strip() for s in next_row).strip())
                next_all_bold = all(s.bold for s in next_row)
                next_is_bare_number = (
                    len(next_row) == 1
                    and _ROW_NUMBER_RE.match(next_row[0].text.strip())
                )
                if (0 < gap <= 16 and len(next_row) in (1, 2)
                        and not next_has_code and not next_has_pct
                        and not next_has_real_price and not next_is_bare_number
                        and next_all_bold and next_len <= 80):

                    def _split_name_formula(r: list[Span]) -> tuple[list[Span], list[Span]]:
                        rs = sorted(r, key=lambda s: s.x0)
                        if len(rs) < 2:
                            return rs, []
                        best_gap, split_at = -1.0, 1
                        for k in range(1, len(rs)):
                            g = rs[k].x0 - rs[k - 1].x1
                            if g > best_gap:
                                best_gap, split_at = g, k
                        return rs[:split_at], rs[split_at:]

                    name_top, formula_top = _split_name_formula(row)
                    if len(next_row) >= 2:
                        name_bot, formula_bot = _split_name_formula(next_row)
                    else:
                        # Satu span saja di baris bawah — arahkan ke klaster
                        # nama/formula mana yang x0-nya lebih dekat.
                        s0 = next_row[0]
                        name_x  = name_top[-1].x1 if name_top else 0.0
                        form_x  = formula_top[0].x0 if formula_top else float("inf")
                        if abs(s0.x0 - name_x) <= abs(s0.x0 - form_x):
                            name_bot, formula_bot = [s0], []
                        else:
                            name_bot, formula_bot = [], [s0]

                    def _make_span(parts: list[Span], like: Span) -> Optional[Span]:
                        if not parts:
                            return None
                        txt = " ".join(p.text.strip() for p in parts).strip()
                        if not txt:
                            return None
                        return Span(
                            text=txt,
                            x0=min(p.x0 for p in parts), x1=max(p.x1 for p in parts),
                            y0=like.y0, y1=like.y1,
                            bold=any(p.bold for p in parts),
                            font=like.font, size=like.size,
                        )

                    name_span = _make_span(name_top + name_bot, row[0])
                    formula_span = _make_span(formula_top + formula_bot, row[-1])
                    merged_row = [s for s in (name_span, formula_span) if s is not None]
                    if merged_row:
                        out.append(merged_row)
                        i += 2
                        merged_ok = True
        if not merged_ok:
            out.append(row)
            i += 1
    return out


# ─────────────────────────────────────────────────────────────
# v17 FIX BARU: DEDUP KODE GANDA PER BARIS ("KODE SAP" rowspan bleed)
# ─────────────────────────────────────────────────────────────
# Sel "KODE SAP" ber-rowspan (mis. "RUAB010003 (Ruang Tindakan -
# Angiografi)", "CATA990001 (Dokter Operator Angiografi)", "OPRD990001
# (Jasa Dokter Operaror)") dicetak PDF VERTICALLY CENTERED di tengah
# rentang baris yang dicakupnya — sehingga fragmen tulisannya (kode dept
# + label dlm kurung, seringkali wrap 2-3 baris fisik) bisa jatuh PERSIS
# di baris fisik yang KEBETULAN juga berisi kode+nama item lain (baris
# data sungguhan). Karena kode departemen itu SENDIRI juga cocok pola
# is_mika_item_code(), baris gabungan begini jadi py 2 SPAN KODE
# sekaligus dlm 1 baris — mengacaukan is_section_header_mika() (salah
# kira baris data sbg sub-header baru krn "ada kode tanpa harga") DAN
# extract_item_code_and_name()/is_sales_item_type_with_code() (bisa
# salah pilih kode yg dipakai, atau fragmen teks kurung ikut ke nama).
#
# Pengamatan geometris yang KONSISTEN di semua contoh yang ditemukan:
# kode DEPARTEMEN (KODE SAP) SELALU tercetak lebih ke KIRI (x0 lebih
# kecil) drpd kode ITEM sungguhan (Kode Prosedur/SERVICE) pada baris yg
# sama. FIX generik, TIDAK butuh info col_map: kalau 1 baris fisik py
# 2+ span yg cocok is_mika_item_code(), SIMPAN cuma yang PALING KANAN
# (x0 terbesar) sbg kandidat kode asli baris itu; span kode lain yg
# lebih kiri (kode departemen bocor) DIBUANG TOTAL dari baris (teksnya
# tidak dipakai di field manapun, sesuai keputusan user: "buang saja").
# v19 FIX BARU (audit lanjutan PDF Jatiasih Pratama, hal. 9-11 "TARIF
# PEMAKAIAN KAMAR OPERASI DAN HONOR DOKTER", baris "Dokter Anestesi
# (OPRD990003)" / "Dokter Asisten Operator (OPRD990002)" — 40%/30% dari
# Jasa Dokter Operator): sel gabungan (merged cell) baris formula persen
# ini membentang 2 BARIS FISIK, dengan urutan & pemisahan konten [nama+
# kode] vs [nilai persen] TIDAK KONSISTEN antar baris (2 varian nyata
# ditemukan di dokumen ini):
#   Varian A ("Dokter Anestesi"): baris-1 = 7 span nilai persen ("40%
#     dari Jasa" x7, y0=522.4), baris-2 = [nama]["OPRD990003"] (y0=527.4,
#     SETELAH baris persen secara y walau secara SEMANTIK ia headernya).
#   Varian B ("Dokter Asisten Operator"): baris-1 = [nama] + 7 span
#     nilai persen SEKALIGUS dlm 1 baris fisik (y0=572.9), baris-2 = HANYA
#     kode sendirian dibungkus kurung "(OPRD990002)" + 7 lanjutan kata
#     wrap "Dokter" (y0=583.0, kode di kurung TIDAK match is_mika_item_
#     code() langsung krn ada tanda kurungnya).
# Baris "_PERCENT_TEXT_RE" yang SUDAH ADA di loop utama (elif di parse_
# page(), varian generik "X% ...") SEBENARNYA sudah bisa mengekstrak
# kode+nama+persen dgn BENAR asalkan semuanya ada dlm SATU baris fisik
# gabungan — tapi krn di sini kode/nama & nilai-persennya kepisah 2 baris
# fisik terpisah dgn urutan y TIDAK MENENTU (kadang kode duluan, kadang
# persen duluan), 2 pendekatan "current_item_code carry-over antar baris"
# yang sudah ada (dipakai jalur sub-header umum) TIDAK RELIABLE di sini
# (kode barunya belum tentu ke-set SEBELUM baris persennya diproses kalau
# urutan y-nya kebalik, seperti Varian A). FIX PALING ROBUST: gabungkan
# SEMUA baris fisik dlm SATU klaster-y (gap <=12pt antar baris berurutan)
# yang SECARA KOLEKTIF memuat TEPAT 1 kode MIKA (boleh polos atau
# dibungkus kurung) DAN >=1 span persen ("NN% ...") jadi SATU baris
# gabungan (semua span-nya, diurutkan (y0,x0) supaya urutan baca tetap
# benar) — SEBELUM col_map/loop utama. Kurung pembungkus kode dibuang
# (span kode diganti versi bersih tanpa kurung) supaya is_mika_item_code()
# di jalur _PERCENT_TEXT_RE yang sudah ada langsung mengenalinya tanpa
# perlu ubah logic apa pun di sana.
_PERCENT_CELL_RE = re.compile(r"^\d{1,3}\s*%")
_PAREN_CODE_ONLY_RE = re.compile(r"^\(([A-Za-z]{2,8}\d{3,10})\)$")


def _merge_caption_code_percent_rows(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    i = 0
    n = len(rows)
    while i < n:
        row = rows[i]
        if i + 1 < n:
            next_row = rows[i + 1]
            # v19 FIX: HANYA gabung PASANGAN langsung (i, i+1) — TIDAK
            # chaining/klaster berantai spt versi awal fix ini (yang
            # SALAH ikut menelan baris header kolom "KETERANGAN/
            # EKSEKUTIF/..." berikutnya krn jarak antar baris tabel
            # normal jg kebetulan <=12pt, bikin gabungan raksasa yang
            # justru MENGHILANGKAN baris kode/nama aslinya dari output).
            gap = next_row[0].y0 - row[0].y0
            if 0 < gap <= 12:
                pair_spans = list(row) + list(next_row)
                # Guard: jangan gabung kalau salah satu baris ternyata
                # baris HEADER KOLOM sungguhan (mis. "KETERANGAN
                # EKSEKUTIF UTAMA A ...") — dicirikan oleh banyak token
                # NON_CLASS_TOKENS/kelas SEKALIGUS (>=3) dalam satu baris,
                # pola yang TIDAK PERNAH muncul di baris caption/persen
                # target fix ini (yang isinya cuma 1-2 potong teks + span
                # persen/kode berulang).
                _hdr_hits = sum(
                    1 for s in pair_spans
                    if s.text.strip().upper() in NON_CLASS_TOKENS
                    or s.text.strip().upper() in MIKA_CLASS_TOKENS
                )
                if _hdr_hits < 3:
                    code_spans: list[tuple[Span, str]] = []
                    for s in pair_spans:
                        t = s.text.strip()
                        if is_mika_item_code(t):
                            code_spans.append((s, t.upper()))
                        else:
                            m = _PAREN_CODE_ONLY_RE.match(t)
                            if m and is_mika_item_code(m.group(1)):
                                code_spans.append((s, m.group(1).upper()))
                    has_pct = any(_PERCENT_CELL_RE.match(s.text.strip()) for s in pair_spans)
                    if len(code_spans) == 1 and has_pct:
                        code_sp, clean_code = code_spans[0]
                        merged_spans = []
                        for s in pair_spans:
                            if s is code_sp and s.text.strip() != clean_code:
                                merged_spans.append(Span(
                                    text=clean_code, x0=s.x0, y0=s.y0, x1=s.x1,
                                    y1=s.y1, bold=s.bold, font=s.font, size=s.size,
                                ))
                            else:
                                merged_spans.append(s)
                        consumed = 2
                        # v19 FIX TAMBAHAN (guard regresi kecil, hal. 10-11
                        # varian "Bedah Plastik"/"Bedah Saraf & Thorax"):
                        # formula "... dari Jasa Dokter" kadang wrap 1 kata
                        # terakhir ("Dokter") ke BARIS FISIK KE-3 terpisah
                        # (mis. 7x span "Dokter" berdiri sendiri) — pasangan
                        # (i, i+1) di atas TIDAK mencakup baris ke-3 ini
                        # sama sekali, jadi ia lolos sbg baris "orphan"
                        # tersendiri & salah tertangkap is_section_header_
                        # mika() jadi sales_item_type palsu ("Dokter
                        # Dokter") utk ITEM SETELAHNYA. FIX: kalau baris
                        # SETELAH pasangan yg baru digabung ini jaraknya
                        # wajar (<=12pt) & SEMUA span-nya teks pendek tanpa
                        # kode/harga/persen (murni kata sambungan wrap),
                        # ikut ditelan jg ke item_name gabungan.
                        if i + 2 < n:
                            cont_row = rows[i + 2]
                            cont_gap = cont_row[0].y0 - merged_spans[-1].y0
                            _cont_ok = (
                                0 < cont_gap <= 12
                                and not any(is_mika_item_code(s.text.strip()) for s in cont_row)
                                and not any(_PERCENT_CELL_RE.match(s.text.strip()) for s in cont_row)
                                and not any(is_price_text(s.text) for s in cont_row)
                                and all(len(s.text.strip()) <= 15 for s in cont_row)
                            )
                            if _cont_ok:
                                merged_spans = merged_spans + list(cont_row)
                                consumed = 3
                        merged_spans.sort(key=lambda s: (round(s.y0), s.x0))
                        out.append(merged_spans)
                        i += consumed
                        continue
        out.append(row)
        i += 1
    return out


# v19 FIX BARU (audit lanjutan PDF Jatiasih Pratama, hal. 9-11 "TARIF
# PEMAKAIAN KAMAR OPERASI DAN HONOR DOKTER", item terakhir tiap halaman
# "Dokter Anak (Melahirkan) (OPRD990006)"): pola 3-baris-fisik SERUPA
# varian ke-3 yang sudah ditangani _merge_split_wrapped_item_rows()
# ([nama-1][harga][nama-2/kode]) — TAPI baris nama DI SINI dicetak BOLD
# (mis. "Dokter Anak (Melahirkan)" & "(OPRD990006)" sama-sama bold),
# sementara _merge_split_wrapped_item_rows() SENGAJA menolak klaster yg
# ada baris bold-nya (guard `if any(_row_is_bold(r) ...): continue` —
# valid utk mayoritas halaman lain, di mana bold = banner/sub-header
# sungguhan, BUKAN bagian item yg wrap). Melonggarkan guard umum itu
# berisiko regresi luas; fix ini SENGAJA dibuat FUNGSI TERPISAH yg jauh
# lebih SEMPIT syaratnya (persis 3 baris, baris tengah HARUS murni harga
# tanpa teks nama apa pun, baris terakhir HARUS persis 1 span berpola
# "(KODE)") supaya tidak menyentuh/melonggarkan apa pun di fungsi umum.
def _merge_wrapped_caption_price_rows(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    i = 0
    n = len(rows)
    while i < n:
        if i + 2 < n:
            r1, r2, r3 = rows[i], rows[i + 1], rows[i + 2]
            gap1 = r2[0].y0 - r1[0].y0
            gap2 = r3[0].y0 - r2[0].y0
            _r3_txt = r3[0].text.strip()
            _paren_m = _PAREN_CODE_ONLY_RE.match(_r3_txt) if len(r3) == 1 else None
            if (0 < gap1 <= 12 and 0 < gap2 <= 12
                    and len(r3) == 1 and _paren_m
                    and is_mika_item_code(_paren_m.group(1))
                    and all(is_price_text(s.text) for s in r2)
                    and not any(is_mika_item_code(s.text.strip()) for s in r1)
                    and not any(_PERCENT_CELL_RE.match(s.text.strip()) for s in r1)):
                clean_code_sp = Span(
                    text=_paren_m.group(1).upper(), x0=r3[0].x0, y0=r3[0].y0,
                    x1=r3[0].x1, y1=r3[0].y1, bold=r3[0].bold,
                    font=r3[0].font, size=r3[0].size,
                )
                out.append(list(r1) + list(r2) + [clean_code_sp])
                i += 3
                continue
        out.append(rows[i])
        i += 1
    return out


def _dedupe_multi_code_spans_per_row(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    for row in rows:
        code_spans = [s for s in row if is_mika_item_code(s.text.strip())]
        if len(code_spans) <= 1:
            out.append(row)
            continue
        keep = max(code_spans, key=lambda s: s.x0)
        drop_ids = {id(s) for s in code_spans if s is not keep}
        out.append([s for s in row if id(s) not in drop_ids])
    return out


# ─────────────────────────────────────────────────────────────
# v17 FIX BARU: GABUNG ITEM YANG PECAH 3 BARIS FISIK (nama wrap 2-baris
# + kode/harga tidak sejajar salah satu baris nama)
# ─────────────────────────────────────────────────────────────
# Ketika nama item wrap ke 2 baris fisik, PDF MIKA kadang me-render
# baris "No"+kode item TIDAK sejajar baris PERTAMA nama (spt asumsi
# umum is_data_row_mika/orphan-continuation), melainkan sejajar baris
# KEDUA nama — atau malah baris harga nyempil DI ANTARA kedua baris
# nama. Pola yg ditemukan (urutan y0 top→bottom):
#   Varian A: [nama-1 (no kode/harga)] [harga murni] [No+kode+nama-2]
#   Varian B: [nama-1 (no kode/harga)] [kode+nama-2 (no harga)] [harga murni]
# Tanpa penanganan khusus, TIDAK SATUPUN dari 2-3 baris fragmen ini
# lolos is_data_row_mika (butuh kode DAN harga BERSAMAAN di baris yg
# sama) → item HILANG TOTAL dari output (bukan cuma salah label),
# fragmennya malah nyasar jadi sales_item_type palsu via
# is_section_header_mika(). Diverifikasi: >30 item hilang dgn pola ini
# di dokumen Pondok Tjandra (terkonsentrasi di hal. 15-22 "TARIF
# PROSEDUR OPERASI ANGIOGRAFI", tapi juga muncul sporadis di halaman
# lain, mis. hal. 13 "PROSEDUR ENDOSKOPI").
#
# Deteksi: klaster 2-3 baris FISIK berurutan di mana TIDAK SATUPUN baris
# secara mandiri py kode+harga sekaligus, TAPI GABUNGAN klaster py PERSIS
# 1 baris "harga murni" (SEMUA span-nya teks harga) & PERSIS 1 span kode
# item (setelah _dedupe_multi_code_spans_per_row() di atas, jadi kode
# departemen yg mungkin ikut nyasar sudah dibuang duluan). Baris berisi
# span bold (indikasi sub-header/banner biru sungguhan) ATAU baris
# orphan kode tunggal (1 span persis, ditangani jalur is_orphan_code_row
# terpisah) TIDAK PERNAH ikut disapu ke klaster ini. Baris-baris dalam
# klaster digabung jadi SATU baris sintetis (union semua span-nya) —
# posisi x0 tiap span TETAP APA ADANYA, jadi is_data_row_mika/
# extract_item_code_and_name/assign_prices_mika yang berbasis-x0 bisa
# langsung memprosesnya seperti baris normal biasa, TANPA perubahan lain.
def _is_pure_price_row(row: list[Span]) -> bool:
    texts = [s.text.strip() for s in row if s.text.strip()]
    if not texts:
        return False
    return all(is_price_text(t) for t in texts)


def _row_has_code(row: list[Span]) -> bool:
    return any(is_mika_item_code(s.text.strip()) for s in row)


def _row_has_price(row: list[Span]) -> bool:
    return any(is_price_text(s.text.strip()) for s in row)


def _row_is_bold(row: list[Span]) -> bool:
    return any(s.bold for s in row)


def _row_has_extra_name_text(row: list[Span]) -> bool:
    """True kalau baris ini py teks SELAIN nomor urut/kode/harga murni —
    penanda baris tsb SUDAH lengkap py nama sendiri (tidak butuh digabung
    dgn baris lain)."""
    return any(
        s.text.strip() and not is_price_text(s.text)
        and not is_mika_item_code(s.text.strip())
        and not _ROW_NUMBER_RE.fullmatch(s.text.strip())
        for s in row
    )



# ─────────────────────────────────────────────────────────────
# v20 FIX BARU: "KEPALA NAMA" YANG WRAP KE ATAS BARIS ITEM
# ─────────────────────────────────────────────────────────────
# Pola (42 kasus, hal. 34,49,89-92,130,150,156,162-164,170-171): nama item
# wrap ke 2 baris fisik; baris-1 (fragmen kepala) dicetak SENDIRI di atas
# baris [kode + harga + fragmen ekor]. Contoh hal. 90:
#   "Ekstremitas Angiografi Dengan Balon + Stent (1 Balon,1"   <- kepala
#   "CATA080017  Stent)   19,345,000 ..."                       <- kode+ekor
# Sebelumnya kepala dianggap SUB-HEADER (-> sales_item_type palsu yg
# "menular" ke item sesudahnya) dan ekor jadi nama ("Stent)").
# Syarat merge (ketat, supaya sub-header sungguhan tidak tersapu):
#   * baris kepala: tanpa kode, tanpa harga, tidak bold, semua span
#     rata-kiri dgn salah satu span NAMA baris item (|dx|<=4pt)
#   * baris berikutnya: kode + harga + teks nama
#   * jarak y kepala->item <= 14pt
#   * baris SEBELUM kepala adalah item lengkap (kode+harga) ATAU baris
#     header tabel -> memastikan kepala BUKAN lanjutan sub-header 2 baris
#     (mis. "Spesialis Pedodonsia/ Pediatric" + "Dentistry", hal. 170)

# v20: sub-header (tanpa kode/harga, tidak bold) yang wrap 2 baris, mis. hal.
# 170 "Spesialis Pedodonsia/ Pediatric" + "Dentistry" langsung di atas baris
# item. Sebelumnya hanya baris ke-2 ("Dentistry") yang jadi sales_item_type.

# v20: item TANPA KODE yg namanya wrap dgn harga di tengah:
#   [nama-1 sendiri] / [harga saja, vertically-centered] / [nama-2 sendiri]
# (hal. 9 "Konsultasi Sub Spesialis / Konsultan Senior (>10 thn)" / 550,000 /
# "via Telp"). _merge_split_wrapped_item_rows() mensyaratkan ada kode di
# klaster sehingga klaster ini lolos -> harga 550,000 hilang & "via Telp"
# menempel ke item KONA000009 di atasnya.
def _merge_codeless_wrapped_price_rows_v20(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    n = len(rows)
    i = 0
    def plain(r):
        return (r and all(s.text.strip() for s in r) and not _row_has_code(r)
                and not _row_has_price(r) and not _row_is_bold(r))
    while i < n:
        if i + 2 < n:
            a, b, c = rows[i], rows[i + 1], rows[i + 2]
            if (plain(a) and plain(c) and _is_pure_price_row(b)
                    and 0 < b[0].y0 - a[0].y0 <= 8.0
                    and 0 < c[0].y0 - b[0].y0 <= 8.0
                    and abs(min(s.x0 for s in a) - min(s.x0 for s in c)) <= 4.0
                    and len(c) == 1):
                out.append(list(a) + list(b) + list(c))
                i += 3
                continue
        out.append(rows[i])
        i += 1
    return out


def _merge_wrapped_subheader_rows_v20(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    n = len(rows)
    i = 0
    def plain(r):
        return (len(r) == 1 and r[0].text.strip() and not _row_has_code(r)
                and not _row_has_price(r) and not _row_is_bold(r))
    while i < n:
        if (i + 2 < n and plain(rows[i]) and plain(rows[i + 1])
                and abs(rows[i][0].x0 - rows[i + 1][0].x0) <= 4.0
                and 0 < rows[i + 1][0].y0 - rows[i][0].y0 <= 12.0
                and _row_has_code(rows[i + 2]) and _row_has_price(rows[i + 2])):
            a, b = rows[i][0], rows[i + 1][0]
            merged = Span(text=a.text.strip() + " " + b.text.strip(),
                          x0=a.x0, y0=a.y0, x1=max(a.x1, b.x1), y1=b.y1,
                          bold=a.bold, font=a.font, size=a.size)
            out.append([merged])
            i += 2
            continue
        out.append(rows[i])
        i += 1
    return out


def _merge_wrapped_head_rows_v20(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    n = len(rows)
    i = 0
    while i < n:
        r = rows[i]
        if (i + 1 < n and i > 0
                and not _row_has_code(r) and not _row_has_price(r)
                and not _row_is_bold(r)):
            c = rows[i + 1]
            prev = rows[i - 1]
            prev_is_item = _row_has_code(prev) and _row_has_price(prev)
            # baris sebelumnya juga sah kalau: sub-header berkode tanpa harga
            # (mis. "ENDB040000 Bronchoskopi", hal. 92) atau baris header
            # tabel (bold, tanpa kode, TIDAK rata-kiri dgn kepala; hal. 156)
            if not prev_is_item and not _row_has_price(prev):
                if _row_has_code(prev):
                    prev_is_item = True
                elif _row_is_bold(prev) and not any(
                        abs(ps.x0 - rs.x0) <= 4.0
                        for ps in prev for rs in r if rs.text.strip()):
                    prev_is_item = True
            if (prev_is_item and _row_has_code(c) and _row_has_price(c)
                    and _row_has_extra_name_text(c)
                    and 0 < c[0].y0 - r[0].y0 <= 14.0):
                c_name_x0 = [
                    s.x0 for s in c
                    if s.text.strip() and not is_price_text(s.text)
                    and not is_mika_item_code(s.text.strip())
                ]
                aligned = bool(c_name_x0) and all(
                    any(abs(s.x0 - cx) <= 4.0 for cx in c_name_x0)
                    for s in r if s.text.strip()
                )
                if aligned and any(s.text.strip() for s in r):
                    out.append([s for s in r if s.text.strip()] + list(c))
                    i += 2
                    continue
        out.append(r)
        i += 1
    return out


def _merge_split_wrapped_item_rows(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    n = len(rows)
    i = 0
    while i < n:
        merged = False
        for size in (3, 2):
            if i + size > n:
                continue
            cluster = rows[i:i + size]
            # Baris yg SENDIRI sudah lengkap (py kode+harga DAN nama
            # sendiri) bukan bagian dari klaster pecahan — jangan sentuh.
            # v17: guard lama cuma cek "kode+harga bersamaan" (tanpa
            # syarat py nama) — GAGAL menangkap varian ke-3 yg ditemukan
            # belakangan: [nama-1 SENDIRI] [No+kode+HARGA, tanpa teks nama
            # sama sekali] [nama-2 SENDIRI] (mis. hal. 37 "NIPPV (Nasal
            # Intermittent Positive" / "Pressure Ventilation)") — baris
            # tengah py kode+harga tapi TIDAK py nama apapun, jadi TETAP
            # harus ikut digabung, bukan dikira "sudah lengkap".
            if any(_row_has_code(r) and _row_has_price(r) and _row_has_extra_name_text(r)
                   for r in cluster):
                continue
            # Sub-header/banner biru sungguhan (bold) atau baris orphan
            # kode tunggal murni (1 span, ditangani jalur lain) tidak
            # boleh ikut disapu ke klaster ini.
            if any(_row_is_bold(r) for r in cluster):
                continue
            if any(len(r) == 1 and is_mika_item_code(r[0].text.strip()) for r in cluster):
                continue
            # v17: baris "harga" dlm klaster TIDAK HARUS murni-harga-saja
            # (bisa juga bercampur dgn No+kode, spt varian ke-3 di atas)
            # — yang penting cuma SATU baris fisik dlm klaster yg py span
            # harga.
            price_rows = [r for r in cluster if _row_has_price(r)]
            if len(price_rows) != 1:
                continue
            # v19 FIX (audit lanjutan PDF Jatiasih Pratama, hal. 9-11
            # "TARIF PEMAKAIAN KAMAR OPERASI DAN HONOR DOKTER", item
            # "Dokter Anak (Melahirkan) (OPRD990006)"): kluster serupa
            # varian ke-3 di atas (nama-1 / harga / kode-di-akhir), TAPI
            # TIDAK bisa lolos guard bold di atas (nama & kode-nya di
            # sini SAMA-SAMA bold, beda dari asumsi umum "bold = header/
            # banner sungguhan, bukan bagian item wrap") — ditangani
            # terpisah oleh fungsi khusus _merge_wrapped_caption_price_
            # rows() (dipanggil SEBELUM fungsi ini di parse_page(), lihat
            # catatan panjang di sana), bukan di sini, supaya guard bold
            # umum di atas (yang valid utk mayoritas halaman lain) tidak
            # perlu dilonggarkan & berisiko regresi di tempat lain.
            code_spans_total = [s for r in cluster for s in r if is_mika_item_code(s.text.strip())]
            if not code_spans_total:
                continue
            if len(code_spans_total) > 1:
                # v17: kode departemen (KODE SAP) yg bocor kadang jatuh di
                # BARIS FISIK BERBEDA dari kode item aslinya dlm klaster yg
                # sama (dedup per-baris di _dedupe_multi_code_spans_per_row
                # tidak menangkap ini krn masing2 baris fisik cuma py 1
                # kode sendiri2). Heuristik sama: kode PALING KANAN (x0
                # terbesar) = kode item asli; kode lain yg selisih x0-nya
                # jauh (>30pt, ciri kolom KODE SAP yg SELALU lebih ke kiri
                # dari kolom Kode Prosedur/SERVICE) dibuang dari klaster.
                # Kalau selisihnya tidak meyakinkan (ambigu), JANGAN merge
                # klaster ini — lebih aman drpd salah tebak kode.
                code_spans_total.sort(key=lambda s: s.x0)
                if code_spans_total[-1].x0 - code_spans_total[-2].x0 < 30:
                    continue
                _drop_ids = {id(s) for s in code_spans_total[:-1]}
                cluster = [[s for s in r if id(s) not in _drop_ids] for r in cluster]
                code_spans_total = code_spans_total[-1:]
            # Perlu ADA teks nama non-kode di klaster (selain No/kode/harga)
            # — kalau tidak, ini bukan pola item pecah, biarkan diproses
            # jalur lain spt biasa.
            _has_name_text = any(_row_has_extra_name_text(r) for r in cluster)
            if not _has_name_text:
                continue
            merged_row = [s for r in cluster for s in r]
            out.append(merged_row)
            i += size
            merged = True
            break
        if not merged:
            out.append(rows[i])
            i += 1
    return out


# ─────────────────────────────────────────────────────────────
# v18 FIX BARU: GABUNG ITEM YANG PECAH DI TABEL GOLONGAN_LEADING
# (halaman "Penggolongan Operasi <spesialisasi>", kolom [GOLONGAN]
# [KODE SAP][NAMA TINDAKAN] — GOLONGAN paling kiri, beda dari pola
# [KODE][NAMA][HARGA] standar yang jadi sasaran _merge_split_wrapped_
# item_rows() di atas)
# ─────────────────────────────────────────────────────────────
# Ketika NAMA satu item wrap ke 2 baris fisik di tabel golongan_leading
# (tidak py kolom harga Rupiah sama sekali, cuma GOLONGAN/KODE/NAMA),
# ditemukan 2 varian pemecahan:
#   Varian A (3 baris): [nama bagian-1, tanpa golongan/kode] /
#                        [GOLONGAN sendiri, dicetak vertically-centered
#                         di tengah rentang 2 baris nama] /
#                        [KODE + nama bagian-2, tanpa golongan]
#     mis. hal. 187 "Neural Response Imaging (NRI)/ ART Audiotory
#     Respons Telemtry" / "KHUSUS 2" / "THTD010159  (ART)/ Neural
#     Response Telemtry (NRT)".
#   Varian B (2 baris): [nama bagian-1, tanpa golongan/kode] /
#                        [GOLONGAN + KODE + nama bagian-2 SEKALIGUS]
#     mis. hal. 221 "Operasi Commanda (Hemiglosektomi + Hemimandibulektomi
#     Radikal" / "KHUSUS 2  BOND000102  Neck Diseksi)".
# Tanpa penanganan khusus, jalur golongan_leading (lihat cabang
# `col_map.is_golongan and col_map.golongan_leading` di parse_page)
# gagal total mengenali pola ini: fragmen²nya nyasar ke fallback
# "lanjutan nama" (kalau lolos guard) — pada Varian A, KODE ITEM
# ITU SENDIRI ikut tertempel sbg teks mentah ke item_name item
# SEBELUMNYA & item aslinya (mis. THTD010159) HILANG TOTAL dari
# output; pada Varian B, baris kedua (py gol+kode+fragmen nama
# sendiri) malah salah kebentuk jadi item TERSENDIRI dgn nama
# terpotong (mis. "Neck Diseksi)" tanpa "Operasi Commanda
# (Hemiglosektomi + Hemimandibulektomi Radikal" di depannya).
def _row_has_golongan(row: list[Span]) -> bool:
    return any(is_golongan_text(s.text) for s in row)


def _row_extra_text_after_gol_code(row: list[Span]) -> str:
    return " ".join(
        s.text.strip() for s in row
        if s.text.strip() and not is_golongan_text(s.text)
        and not is_mika_item_code(s.text.strip())
    ).strip()


def _looks_like_tail_fragment(text: str) -> bool:
    """True kalau teks ini kemungkinan besar POTONGAN AKHIR kalimat yang
    kelanjutan/pembukanya ada di baris SEBELUMNYA (bukan nama lengkap
    berdiri sendiri) — sinyal paling andal: tanda kurung TUTUP lebih
    banyak drpd BUKA (kurung bukanya ada di fragmen baris sebelumnya),
    mis. "Neck Diseksi)" (0 buka, 1 tutup)."""
    t = text.strip()
    if not t:
        return False
    return t.count(")") > t.count("(")


def _merge_split_golongan_rows(rows: list[list[Span]]) -> list[list[Span]]:
    out: list[list[Span]] = []
    n = len(rows)
    i = 0
    while i < n:
        merged = False
        for size in (3, 2):
            if i + size > n:
                continue
            cluster = rows[i:i + size]
            if any(any(s.bold for s in r) for r in cluster):
                continue
            # v18 FIX: jangan pernah menyapu baris footer (judul cabang
            # "RS MITRA KELUARGA ...", tanda tangan direktur "dr. ..."/
            # "Direktur") ikut ke klaster — baris begini bisa kebetulan
            # jatuh PERSIS setelah baris [GOLONGAN+KODE+fragmen nama]
            # terakhir di halaman (mis. hal. 221, item BOND000102 adalah
            # baris data TERAKHIR sebelum blok tanda tangan), sehingga
            # tanpa guard ini ikut ketangkap size=3 & teksnya nyasar jadi
            # bagian item_name (mis. "RS MITRA KELUARGA KELAPA GADING
            # Operasi Commanda ... Neck Diseksi)").
            def _row_is_footer_like(r: list[Span]) -> bool:
                _t = " ".join(
                    s.text.strip() for s in sorted(r, key=lambda s: s.x0)
                ).strip()
                return bool(
                    _t and (is_mitra_keluarga_title_line(_t)
                             or _is_footer_signature_line(_t, spans=r))
                )
            if any(_row_is_footer_like(r) for r in cluster):
                continue
            # Baris yg SENDIRI sudah py golongan+kode+teks nama yang
            # TIDAK terlihat spt potongan akhir (tail fragment) sudah
            # lengkap sendiri — bukan bagian klaster pecahan, jangan
            # disentuh (biarkan diproses jalur golongan_leading normal
            # langsung sbg satu item utuh).
            def _row_complete(r: list[Span]) -> bool:
                if not (_row_has_golongan(r)
                        and any(is_mika_item_code(s.text.strip()) for s in r)):
                    return False
                extra = _row_extra_text_after_gol_code(r)
                return bool(extra) and not _looks_like_tail_fragment(extra)
            if any(_row_complete(r) for r in cluster):
                continue
            gol_spans = [s for r in cluster for s in r if is_golongan_text(s.text)]
            code_spans = [
                s for r in cluster for s in r if is_mika_item_code(s.text.strip())
            ]
            if len(gol_spans) != 1 or len(code_spans) != 1:
                continue
            has_name_text = any(
                s.text.strip() and s is not gol_spans[0] and s is not code_spans[0]
                for r in cluster for s in r
            )
            if not has_name_text:
                continue
            merged_row = [s for r in cluster for s in r]
            out.append(merged_row)
            i += size
            merged = True
            break
        if not merged:
            out.append(rows[i])
            i += 1
    return out


# ─────────────────────────────────────────────────────────────
# v17 FIX BARU: DETEKSI KOLOM "KODE SAP" TERPISAH (dept-code rowspan)
# ─────────────────────────────────────────────────────────────
def _norm_header_text(t: str) -> str:
    return re.sub(r"\s+", " ", t.strip()).upper()


def _detect_kode_sap_layout(
    rows: list[list[Span]], y_header: float, y_header_last_row: float,
) -> tuple[float, float, bool]:
    """
    Cari span header "KODE SAP" di sekitar baris header kolom (y0 dlm
    jendela [y_header-45, y_header_last_row+5] — cukup lebar utk
    menangkap header combo yg wrap ke atas/bawah baris utama "NO"/"KODE
    SAP", tapi TIDAK melebar sampai ke judul halaman di atasnya).

    Kalau ketemu, cari kolom header BERIKUTNYA (span apapun di jendela yg
    sama dgn x0 > x0_KODE_SAP + 20) — x0 kolom itu jadi batas kanan zona
    KODE SAP (sap_split_x). Sekalian cek apakah teks "GOLONGAN" muncul di
    jendela yg sama (penanda Tipe 3 — golongan block tanpa kolom kode
    per-item terpisah, lihat catatan ColMap.sap_is_golongan_block).

    Return (sap_x0, sap_split_x, is_golongan_block). sap_split_x==0.0
    kalau tidak ada kolom "KODE SAP" terpisah sama sekali di halaman ini
    (Tipe 1 — jangan diapa-apakan, biarkan jalur lama).
    """
    window = [
        r for r in rows
        if y_header - 45 <= r[0].y0 <= y_header_last_row + 5
    ]
    sap_span: Optional[Span] = None
    for r in window:
        for s in r:
            if _norm_header_text(s.text) == "KODE SAP":
                sap_span = s
                break
        if sap_span:
            break
    if sap_span is None:
        return 0.0, 0.0, False

    # v17: kolom SETELAH "KODE SAP" harus SENDIRI berlabel kode (mis.
    # "Kode"/"Prosedur" — header 2-baris "Kode Prosedur") supaya dianggap
    # kolom kode item terpisah (Tipe 2). Kalau kolom berikutnya cuma
    # "NAMA LAYANAN ..." biasa (tanpa label kode apapun) — itu Tipe 1
    # (kode per-baris langsung di KODE SAP, JANGAN dipecah/dibuang) atau
    # Tipe 3 kalau py kata "GOLONGAN". Tanpa guard label ini, halaman Tipe
    # 1 (mis. "TARIF KAMAR" — kolom "KODE SAP" persis di kiri "NAMA
    # LAYANAN") salah kena split & kode aslinya (satu2nya kode per baris)
    # ikut terbuang.
    _CODE_COL_LABELS = {"KODE", "PROSEDUR"}
    code_col_x0: Optional[float] = None
    has_golongan = False
    for r in window:
        for s in r:
            if s is sap_span:
                continue
            su = _norm_header_text(s.text)
            # v18 FIX (audit Kelapa Gading, hal. 175-231 "Penggolongan
            # Operasi <spesialisasi>"): "GOLONGAN" HANYA jadi penanda Tipe 3
            # (rowspan dept-code, mis. "OPRD990001 (Jasa Dokter Operaror)")
            # kalau tokennya tercetak DI KANAN "KODE SAP" (header combo
            # "KODE SAP" + "NAMA LAYANAN / GOLONGAN OPERASI" — pola Pondok
            # Tjandra yang jadi motivasi awal fungsi ini). TANPA syarat
            # posisi ini, halaman dgn urutan kolom TERBALIK — "GOLONGAN"
            # sbg kolom PALING KIRI, diikuti "KODE SAP" lalu "NAMA TINDAKAN"
            # (pola golongan_leading asli, mis. "Penggolongan Operasi
            # Obsgyn": GOLONGAN|KODE SAP|NAMA TINDAKAN, x0 GOLONGAN < x0
            # KODE SAP) — SALAH ketangkap juga sbg Tipe 3, padahal ini Tipe
            # golongan_leading yang SUDAH py jalur ekstraksi sendiri
            # (col_map.golongan_leading) yang benar & lengkap. Akibatnya
            # sap_split_x jadi > 0 utk halaman golongan_leading ini juga →
            # span GOLONGAN & KODE SAP per-baris ikut DIBUANG SEBELUM
            # sempat diproses jalur golongan_leading (dianggap fragmen
            # rowspan dept-code yg harus disingkirkan), hanya nama tindakan
            # tersisa & tidak cocok pola apapun → SELURUH baris di halaman
            # hilang total (0 item, ditemukan di 54 halaman/±2.337 item
            # dokumen Kelapa Gading, section "Penggolongan Operasi Obsgyn"
            # dst.). FIX: "GOLONGAN" cuma dihitung kalau x0-nya > x0 KODE
            # SAP + 20 (di KANAN, sama syarat posisi yg sudah dipakai utk
            # code_col_x0 di bawah) — token "GOLONGAN" di KIRI KODE SAP
            # (mis. kolom GOLONGAN Tipe golongan_leading) tidak lagi
            # dianggap penanda Tipe 3.
            if "GOLONGAN" in su and s.x0 > sap_span.x0 + 20:
                has_golongan = True
            if s.x0 > sap_span.x0 + 20 and su in _CODE_COL_LABELS:
                if code_col_x0 is None or s.x0 < code_col_x0:
                    code_col_x0 = s.x0
    if code_col_x0 is not None:
        # v17: pakai TITIK TENGAH antara x0 "KODE SAP" dan x0 kolom kode
        # berikutnya sbg batas, BUKAN x0 header kolom berikutnya secara
        # langsung — label header kadang sedikit lebih ke kanan drpd nilai
        # data sesungguhnya di bawahnya (mis. header "Kode"/"Prosedur"
        # x0=240.2 padahal data "CATA070006" x0=232.4, selisih cuma
        # ~8pt) sehingga cutoff langsung di x0 header bisa ikut memotong
        # sebagian data asli. Titik tengah jauh lebih aman krn jarak
        # antar-kolom kode SAP vs kode item selalu >>50pt di dokumen ini.
        return sap_span.x0, (sap_span.x0 + code_col_x0) / 2, False

    if not has_golongan:
        return 0.0, 0.0, False

    next_x0: Optional[float] = None
    for r in window:
        for s in r:
            if s is sap_span:
                continue
            if s.x0 > sap_span.x0 + 20:
                if next_x0 is None or s.x0 < next_x0:
                    next_x0 = s.x0
    if next_x0 is None:
        return 0.0, 0.0, False
    return sap_span.x0, (sap_span.x0 + next_x0) / 2, True


# ─────────────────────────────────────────────────────────────
# COLUMN MAP DETECTION
# ─────────────────────────────────────────────────────────────


# ─────────────────────────────────────────────────────────────
# v20: PERBAIKAN LABEL / DUPLIKASI KOLOM HARGA
# ─────────────────────────────────────────────────────────────
# (1) Header sel "Kelas III / ODC Rajal" (Laboratorium hal. 136-149) dicetak
#     2 baris di kolom yang SAMA -> terdeteksi sbg 2 kolom kembar
#     ("ODC/RAJAL" & "KELAS III /", x-range ~identik). Kolom kembar itu
#     menghasilkan 1 kolom hantu yg selalu null. Digabung jadi satu:
#     "KELAS III/ODC/RAJAL".
# (2) Label header yg TERPOTONG di PDF sumber (sel sempit): hal. 102
#     "I / / INT/ IMC/ IMA/NINT/P ERINA / ISO".
_COL_LABEL_FIX_V20 = {
    "I/INT/IMC/ERINA/ISO": "KELAS I/INT/IMC/IMA/NINT/PERINA/ISO",
    "KELAS III /": "KELAS III/ODC/RAJAL",
    "KELAS III/": "KELAS III/ODC/RAJAL",
}


def _fix_price_cols_v20(cols):
    if not cols:
        return cols
    cols = [(_COL_LABEL_FIX_V20.get(l, l), a, b) for (l, a, b) in cols]
    out = []
    for lab, x0, x1 in cols:
        merged = False
        for k, (l2, a2, b2) in enumerate(out):
            ov = min(x1, b2) - max(x0, a2)
            narrow = max(1.0, min(x1 - x0, b2 - a2))
            if ov / narrow >= 0.6:
                first, second = (l2, lab)
                if "ODC" in first.upper() and "ODC" not in second.upper():
                    first, second = second, first
                if first in second:            # label sudah memuat yg lain
                    newlab = second
                elif second in first:
                    newlab = first
                elif first.rstrip().endswith("/"):
                    newlab = first.rstrip(" /") + "/" + second.lstrip(" /")
                else:
                    newlab = first + "/" + second
                newlab = _COL_LABEL_FIX_V20.get(newlab, newlab)
                out[k] = (newlab, min(x0, a2), max(x1, b2))
                merged = True
                break
        if not merged:
            out.append((lab, x0, x1))
    return out


@dataclass
class ColMap:
    """
    Peta kolom MIKA.

    MIKA memiliki dua kolom teks DI KIRI (SERVICE + TINDAKAN) sebelum kolom harga.
    - code_x_end  : batas kanan kolom SERVICE (kode item)
    - name_x_end  : batas kanan kolom TINDAKAN (nama item / kolom nama)
    - cols        : list (label, x0, x1) untuk kolom harga
    - y_header    : y0 baris header kolom
    - y_header_last_row : y0 baris header paling bawah (kalau multi-baris)
    """
    cols:               list[tuple[str, float, float]]
    code_x_end:         float   # batas kanan kolom SERVICE
    name_x_end:         float   # batas kanan kolom TINDAKAN (= x0 kolom harga pertama - gap)
    y_header:           float = 0.0
    y_header_last_row:  float = 0.0
    y_header_end:       float = 0.0
    is_golongan:        bool = False  # True jika satu-satunya kolom "harga" adalah GOLONGAN (teks klasifikasi, bukan Rp)
    golongan_leading:   bool = False  # True jika kolom GOLONGAN dicetak PALING KIRI (sebelum kode & nama),
                                       # bukan di kanan seperti kolom harga biasa — lihat detect_column_map()
    # v8: True utk tabel "Jasa Dokter Operasi" (hal. 86-89) — header punya
    # kolom "Department"/"Unit"/"Grade" alih2 "Service Code"/"Description
    # Service" standar, TANPA kode item sama sekali. Department name
    # dicetak sbg sel gabungan (rowspan) yg posisinya VERTICALLY CENTERED
    # relatif ke baris2 Grade yg dicakupnya (persis pola sel KODE SAP
    # ber-rowspan yg sudah ditangani is_orphan_code_row()/_resolve_orphan_
    # codes() utk kasus lain) — perlu jalur ekstraksi & resolusi terpisah.
    is_dept_grade:      bool = False
    # v15 FIX (audit PDF Gading Serpong, hal. 8 "TARIF TINDAKAN (IGD-
    # RAWAT,RAWAT JALAN,RAWAT INAP, RUANG KHUSUS)"): True kalau header
    # kolom "NAMA LAYANAN SAP"/"NAMA PROSEDUR"/"NAMA ITEM" dicetak di
    # SEBELAH KIRI kolom "KODE SAP"/"SERVICE" (kebalikan dari seluruh
    # varian PDF MIKA lain yang sudah ditangani — kode SELALU di kiri,
    # nama di kanannya). Model code_x_end/name_x_end 2-zona standar tidak
    # berlaku utk varian 3-zona [NAMA][KODE][HARGA] ini — lihat pemakaian
    # di detect_column_map() & extract_item_code_and_name().
    name_leading:        bool = False
    name_leading_x_end:  float = 0.0  # batas kanan zona NAMA (= x0 kolom KODE - gap)
    # v15 FIX (audit PDF Gading Serpong, hal. 7 "TARIF HOMECARE"): batas
    # kanan KHUSUS utk zona "NAMA LAYANAN SAP" saja, dipakai HANYA oleh
    # extract_item_code_and_name() saat membangun item_name — beda dari
    # name_x_end (dipakai is_data_row_mika/assign_prices_mika utk batas
    # zona harga, TETAP mencakup kolom TINDAKAN/KETERANGAN krn itu bukan
    # zona harga). Nilai > 0 HANYA kalau halaman py kolom "NAMA LAYANAN
    # SAP"/"NAMA PROSEDUR"/"NAMA ITEM" DAN kolom "TINDAKAN"/"KETERANGAN"
    # TERPISAH sekaligus (3 kolom teks: kode, nama, keterangan) — lihat
    # detect_column_map(). Kalau 0 (default), item_name tetap dibangun
    # dari seluruh zona [code_x_end, name_x_end) spt semula (varian PDF
    # lain yg cuma py 1 kolom teks non-kode, mis. "TINDAKAN" SENDIRI
    # sbg nama utama tanpa "NAMA LAYANAN SAP" terpisah, tidak berubah).
    name_only_x_end:     float = 0.0
    # v17 FIX BARU: kolom "KODE SAP" ber-rowspan (kode DEPARTEMEN/operator,
    # mis. "RUAB010003", "CATA990001", "OPRD990001") — lihat catatan
    # panjang di _detect_kode_sap_layout() & _dedupe_multi_code_spans_
    # per_row() di atas. sap_x0/sap_split_x menandai rentang horizontal
    # kolom KODE SAP (dari sap_x0 sampai sap_split_x, batas kolom
    # berikutnya); sap_split_x == 0.0 berarti TIDAK ADA kolom KODE SAP
    # terpisah di halaman ini (Tipe 1 — kode per-baris langsung, biarkan
    # apa adanya spt versi lama). sap_is_golongan_block True kalau kolom
    # SETELAH KODE SAP adalah "NAMA LAYANAN / GOLONGAN OPERASI" (Tipe 3,
    # mis. "OPRD990001 (Jasa Dokter Operaror)" — TIDAK ada kolom kode
    # per-item terpisah, kode+label dari sel KODE SAP dipakai utk SEMUA
    # baris golongan dlm satu blok section) — False kalau ada kolom "Kode
    # Prosedur" terpisah (Tipe 2, mis. Angiografi — isi KODE SAP dibuang
    # total sesuai keputusan user, tidak dipakai di field manapun).
    sap_x0:               float = 0.0
    sap_split_x:          float = 0.0
    sap_is_golongan_block: bool = False

    def __post_init__(self):
        self.cols = _fix_price_cols_v20(self.cols)

    @property
    def col_cx(self) -> list[float]:
        return [(x0 + x1) / 2 for _, x0, x1 in self.cols]


def _split_span_by_tokens(sp: Span, tokens: list[str]) -> list[Span]:
    """Pecah SATU objek Span jadi beberapa Span baru sesuai `tokens`
    (substring-substring dari sp.text, urut), dengan x0/x1 baru dihitung
    proporsional dari posisi karakter tiap token di teks asli."""
    txt = sp.text
    n = len(txt)
    w = sp.x1 - sp.x0
    if n == 0 or w <= 0:
        return [sp]
    result: list[Span] = []
    search = 0
    for tok in tokens:
        pos = txt.find(tok, search)
        if pos < 0:
            return [sp]
        r0 = pos / n
        r1 = (pos + len(tok)) / n
        result.append(Span(
            text=tok,
            x0=round(sp.x0 + r0 * w, 1),
            y0=sp.y0,
            x1=round(sp.x0 + r1 * w, 1),
            y1=sp.y1,
            bold=sp.bold,
            font=sp.font,
            size=sp.size,
        ))
        search = pos + len(tok)
    return result


def _is_recognized_class_label(text: str) -> bool:
    t = text.strip().strip(",")
    if not t:
        return False
    u = t.upper()
    return (u in MIKA_CLASS_TOKENS
            or normalize_col_name_mika(t) in MIKA_CLASS_TOKENS
            or _is_icu_related(t)
            or _is_class_combo(t))


def split_merged_header_span(sp: Span) -> list[Span]:
    """
    Pecah SATU span header kolom yang menyatukan 2 label kolom kelas harga
    tanpa jarak yang cukup untuk ke-split alami oleh PDF (mis. header
    'Kelas III, ODC Rawat Jalan' yang SEHARUSNYA jadi 2 kolom terpisah:
    'Kelas III, ODC' dan 'Rawat Jalan' — kejadian ini teramati di sebagian
    halaman PDF Sidoarjo, kemungkinan krn lebar kolom NAMA LAYANAN
    bervariasi antar halaman sehingga kerning PDF kadang menyatukan 2
    header yang berdekatan jadi satu span PDF).

    Tanpa split ini, salah satu kolom kelas harga hilang total dari
    col_map, yang lalu bikin SEMUA kolom di kanannya salah tertempel
    (nearest-cx matching di assign_prices_mika jadi kacau).

    Strategi SENGAJA SANGAT SEMPIT (bukan pencarian titik potong generik):
    hanya pecah kalau span diakhiri persis dengan "RAWAT JALAN" DAN sisa
    teks di depannya sendiri sudah dikenali sebagai label kelas kombinasi
    yang sah (mis. "Kelas III, ODC"). "RAWAT JALAN" dipilih sebagai satu-
    satunya pemicu split karena ia SELALU kolom paling kanan/terakhir di
    tabel MIKA (bukan bagian tengah dari kombinasi kolom ICU/ICCU/NICU/
    PICU/dst yang harus tetap menyatu jadi SATU kolom). Pendekatan titik-
    potong generik sempat dicoba dan JUSTRU merusak kombo ICU (mis. token
    "PICU" ikut kepisah sendiri dari "ICU, ICCU, NICU, PICU" krn "PICU"
    kebetulan juga token kelas yang sah) — makanya scope-nya dipersempit
    ke pola spesifik ini saja.
    """
    txt = sp.text.strip()
    m = re.match(r"^(.*\S)\s+(RAWAT\s+JALAN)$", txt, re.IGNORECASE)
    if not m:
        return [sp]
    left, right = m.group(1).strip().rstrip(","), m.group(2).strip()
    if left and _is_recognized_class_label(left):
        return _split_span_by_tokens(sp, [left, right])
    return [sp]


def _find_service_col(rows: list[list[Span]]) -> Optional[float]:
    """
    Cari x1 (batas kanan) kolom SERVICE dari baris header.
    Mencari span berteks "SERVICE" yang boleh bold atau tidak.
    """
    for row in rows:
        for sp in row:
            if sp.text.strip().upper() == "SERVICE":
                return sp.x1
    return None


def _is_golongan_leading(rows: list[list[Span]], golongan_col_x0: float) -> bool:
    """
    True jika kolom GOLONGAN dicetak PALING KIRI (sebelum kode & nama item),
    bukan di kanan seperti kolom kelas harga biasa.

    Pola ini ditemukan di halaman "PENGGOLONGAN OPERASI BEDAH ..." (Cibubur):
    tiap baris data berbentuk [nilai GOLONGAN] [kode item] [nama item],
    urutan kiri-ke-kanan — TERBALIK dari asumsi umum parser MIKA (kode+nama
    di kiri, kolom kelas/harga di kanan). Dideteksi dengan mencari baris di
    mana span PALING KIRI adalah nilai golongan (mis. "MINOR"/"KECIL") DAN
    ada span kode item MIKA yang valid di sebelah KANANNYA pada baris yang
    sama.

    v18 FIX (audit Kelapa Gading, hal. 217 "Penggolongan Operasi Ortopedi"):
    fungsi ini dipanggil dgn `rows` yang HANYA jendela SEMPIT (≤15 baris di
    sekitar baris header, lihat detect_column_map_zones()) — cukup utk
    varian cabang lain yg baris kode+nama-nya SELALU langsung muncul persis
    di bawah header. TAPI di dokumen ini, sejumlah section py PULUHAN baris
    [GOLONGAN][NAMA] BERTURUT-TURUT TANPA kode item sama sekali (prosedur
    langka yg belum py kode SAP individual di sistem RS, dikonfirmasi
    genuine dari PDF sumber, BUKAN kesalahan ekstraksi) SEBELUM baris
    pertama yang akhirnya py kode muncul — jauh melebihi jendela 15-baris.
    Akibatnya fungsi ini SELALU return False utk halaman begini (tidak
    pernah sempat "melihat" baris berkode dlm jendela sempitnya), padahal
    section utuhnya (termasuk baris berkode jauh di bawah) TETAP golongan_
    leading sejati — seluruh halaman lalu salah diproses lewat jalur
    ekstraksi STANDAR [KODE][NAMA][HARGA] yg TIDAK relevan sama sekali utk
    layout 3-kolom terbalik ini, mengacaukan total item_code/item_name/
    sales_item_type (kode & nama department "BOTD010000" dari baris judul
    halaman ikut tertelan jadi nilai field2 tsb utk PULUHAN item). FIX:
    selain sinyal KUAT asli (golongan+kode dlm SATU baris yg sama, exit
    cepat spt semula), tambahkan sinyal CADANGAN yg tetap presisi tinggi:
    kalau TIDAK ADA SATU PUN baris berkode ditemukan dlm jendela yg
    diberikan, tapi ADA baris yang span PALING KIRI-nya persis nilai
    golongan (exact match, posisi x0 sesuai kolom GOLONGAN) DIIKUTI span
    lain berisi teks (bakal jadi NAMA) — pola INI SENDIRI sudah cukup
    khas (tidak pernah muncul di layout lain manapun yg jadi acuan parser
    ini: kolom PALING KIRI berisi PERSIS SATU KATA/FRASA golongan formal
    spt "KHUSUS 3", bukan bagian dari kalimat nama item) utk disimpulkan
    sbg golongan_leading jg.
    """
    _weak_signal = False
    for row in rows:
        if len(row) < 2:
            continue
        row_sorted = sorted(row, key=lambda s: s.x0)
        first = row_sorted[0]
        if not is_golongan_text(first.text):
            continue
        if abs(first.x0 - golongan_col_x0) > 40:
            continue
        rest = row_sorted[1:]
        if any(is_mika_item_code(s.text.strip()) for s in rest):
            return True
        if any(s.text.strip() for s in rest):
            _weak_signal = True
    return _weak_signal


def detect_column_map_zones(rows: list[list[Span]]) -> list["ColMap"]:
    """
    Deteksi SEMUA tabel harga berbeda di SATU halaman, masing-masing dengan
    struktur kolom sendiri, diurutkan dari atas ke bawah.

    Sebagian halaman MIKA (mis. hal. 7 "TARIF KONSULTASI DOKTER RAWAT JALAN
    DAN RAWAT INAP") memuat DUA tabel independen bertumpuk vertikal: tabel
    "Konsultasi Rawat Jalan" (1 kolom "TARIF" saja) diikuti tabel
    "Konsultasi Rawat Inap" (9 kolom kelas kamar) di bawahnya. detect_
    column_map() versi lama hanya memilih SATU header terbaik untuk seluruh
    halaman (skor tertinggi = jumlah token kelas persis) — pada halaman
    begini header tabel KEDUA (9 kolom) selalu menang skor dibanding
    header tabel PERTAMA (1 kolom), sehingga struktur 9-kolomnya "menimpa"
    baris-baris tabel PERTAMA juga: harga TARIF tunggal salah tertempel ke
    kolom kelas kamar pertama (mis. "III/ODC"), sementara kolom kelas kamar
    lainnya kosong.

    Fungsi ini memindai SEMUA baris kandidat header (bukan cuma satu
    "terbaik"), memanggil detect_column_map() ulang mulai dari tiap
    kandidat (fungsi itu sendiri sudah relatif terhadap list yang
    diterima), lalu melompat ke baris setelah header tsb selesai sebelum
    melanjutkan pencarian kandidat berikutnya — supaya baris header
    multi-baris yang sama tidak terhitung dua kali sebagai 2 tabel
    terpisah.

    PENTING: baris yang punya kode item MIKA asli (is_mika_item_code) TIDAK
    PERNAH dianggap awal tabel baru — baris sub-header/data yang kebetulan
    memuat token kelas baru yang generik (mis. "OPRD990007 DOKTER
    OPERATOR", sah sebagai sales_item_type di DALAM satu tabel yang sama,
    bukan tabel baru) jangan sampai memicu pemisahan zona palsu.
    """
    zones: list[ColMap] = []
    n = len(rows)
    idx = 0
    while idx < n:
        row = rows[idx]
        texts = [s.text.strip().upper() for s in row]
        # v12 FIX: baris catatan/fasilitas ("• Fasilitas Standard untuk
        # ruang NICU", dll. — kolom FASILITAS di halaman kamar) sering
        # KEBETULAN memuat sepotong kata kelas ICU-family (mis. "NICU")
        # di tengah kalimat panjang, dan _is_icu_related() men-split
        # SELURUH kalimat itu per-kata lalu mencocokkan tiap kata —
        # match, walau jelas bukan header kolom. Efeknya: baris fasilitas
        # begini salah dikira AWAL TABEL BARU oleh detect_column_map(),
        # menghasilkan zona palsu berkolom SATU dengan nama kolom = teks
        # bullet fasilitas itu sendiri (mis. kolom
        # "•/FASILITAS/STANDARD/UNTUK/RUANG/NICU" alih-alih "HARGA") —
        # merusak prices/raw_price_text 3 item (NICU/ICCU/PICU, hal. 4).
        # FIX: baris yang cocok pola catatan/fasilitas (_looks_like_
        # facility_note — bullet "•" dkk.) TIDAK PERNAH dianggap kandidat
        # header tabel baru, sama seperti baris berkode item yang sudah
        # dikecualikan di atas.
        _combined_zone_text = " ".join(s.text.strip() for s in row).strip()
        is_candidate = (
            not any(is_price_text(s.text) for s in row)
            and not any(is_mika_item_code(s.text.strip()) for s in row)
            and not _looks_like_facility_note(_combined_zone_text)
            and (_tokens_match_mika(texts, 1) or any(_is_icu_related(t) for t in texts)
                 or any(_I_R_KHUSUS_FRAGMENT_RE.match(t) for t in texts))
        )
        if not is_candidate:
            idx += 1
            continue

        # FIX v8.1: Baris yang berisi SATU token kelas harga (dan tidak ada
        # token lain selain NON_CLASS / nomor urut) SELALU bisa berupa label
        # nama Department di dalam tabel is_dept_grade (pola "rowspan" —
        # dicetak di tengah-tengah blok baris Grade yang dicakupnya) — mis.
        # "OBSGYN" (y=323 hal. 88), "BEDAH SARAF" (y=375 hal. 86), dll.
        # Nama-nama ini ada di MIKA_CLASS_TOKENS karena dipakai juga sebagai
        # nama KOLOM di halaman lain (mis. "OBSGYN" di hal. VK Cikarang),
        # sehingga lolos filter is_candidate di atas dan salah terbentuk
        # sebagai zona baru berkolom tunggal (mis. zona "OBSGYN" y=323 di
        # hal. 88, lihat catatan di atas). Akibatnya item di bawah zona palsu
        # ini (mis. "Paket ESWL") hanya mendapat 1 kolom harga ("OBSGYN")
        # alih-alih 5 kolom harga sesungguhnya dari zona is_dept_grade di
        # atasnya.
        #
        # Guard: kalau sudah ada zona is_dept_grade aktif DAN baris ini
        # hanya berisi 1-2 token (setelah buang nomor urut) DAN baris ini
        # tidak punya harga SERTA tidak punya No+Grade combo (pola header
        # is_dept_grade asli) → LEWATI sebagai kandidat zona, bukan sebagai
        # tabel baru. Baris ini akan diproses sebagai dept_event oleh
        # parse_page() lewat jalur is_dept_grade yang sudah ada.
        if zones and zones[-1].is_dept_grade:
            # Buang token NON_CLASS dan nomor-murni, hitung token efektif
            _eff_texts = [
                t for t in texts
                if t and t not in NON_CLASS_TOKENS
                and not re.fullmatch(r"\d{1,4}", t)
            ]
            # Satu atau dua token kelas saja (bukan header multi-kolom
            # lengkap seperti "No Grade Suite Eksekutif ...") → dept label
            if len(_eff_texts) <= 2 and not any(
                _is_icu_related(t) for t in _eff_texts
            ):
                idx += 1
                continue

        # PENTING: batasi jendela pencarian ke beberapa baris SETELAH idx
        # saja (bukan seluruh sisa halaman) — detect_column_map() memilih
        # best_row berdasarkan SKOR TERTINGGI (jumlah token kelas persis) di
        # seluruh list yang diberikan. Kalau di-pass seluruh sisa halaman,
        # dan ada tabel LAIN yang skornya lebih tinggi jauh di bawah (mis.
        # tabel RAWAT INAP 9-kolom vs tabel RAWAT JALAN 1-kolom "TARIF" di
        # atasnya), pencarian akan "melompat" ke tabel yang skornya lebih
        # tinggi itu dan diam-diam MELEWATI kandidat idx yang sedang
        # diperiksa — tabel pertama tidak pernah ke-deteksi sebagai zona
        # sendiri. Header MIKA (termasuk yang multi-baris) tidak pernah
        # lebih dari beberapa baris, jadi jendela kecil ini cukup.
        # v15 FIX (audit PDF Gading Serpong, hal. 8): kirim beberapa baris
        # SEBELUM idx sbg `context_rows` KHUSUS utk deteksi "name_leading"
        # (lihat catatan panjang di ColMap.name_leading & parameter
        # `context_rows` pada detect_column_map()) — TIDAK dipakai utk
        # pemilihan best_row/kolom harga sama sekali, jadi baris judul
        # halaman ("TARIF TINDAKAN ...", kebetulan mengandung token kelas
        # "TARIF") yang mungkin ikut di rentang ini TIDAK bisa memicu
        # regresi best_row spt kalau baris ini ikut dimasukkan ke jendela
        # utama (sempat dicoba, salah pilih baris judul halaman sbg
        # header kolom — reverted).
        cmap = detect_column_map(
            rows[idx: idx + 15],
            context_rows=rows[max(0, idx - 3): idx],
        )
        if cmap is None:
            idx += 1
            continue
        # v15 FIX (audit PDF Gading Serpong, hal. 18 "TARIF VISIT DOKTER
        # RAWAT JALAN DAN RAWAT INAP"): jendela 15-baris di atas TETAP bisa
        # "melompati" baris kandidat SENDIRI (idx) kalau tabel BERIKUTNYA
        # (mis. header 7-kolom "SUITE/EKSEKUTIF VIP/.../KELAS III") sudah
        # ikut masuk jendela & skornya (jumlah token kelas PERSIS) lebih
        # tinggi drpd header idx sendiri yang cuma berkolom TUNGGAL
        # ("TARIF" saja) — detect_column_map() (dipanggil dgn SELURUH
        # jendela) memilih best_row berdasar skor GLOBAL, bukan berdasar
        # baris idx yang sedang diperiksa. Akibatnya kandidat idx (mis.
        # header "NO/KODE SAP/NAMA LAYANAN SAP/KETERANGAN/TARIF" hal. 18
        # y0=99.7, mengepalai tabel "Konsultasi Spesialis/Umum" 5 baris)
        # gagal jadi zona SENDIRI — cmap.y_header malah jatuh JAUH di bawah
        # (y0=216.7, milik tabel "Jasa Dokter Visit Rawat Inap" yg
        # sesungguhnya beda tabel). 2 akibat: (a) baris header idx sendiri
        # tidak pernah ter-skip sbg header (row_y-nya < cmap.y_header yg
        # salah) → bocor jadi sales_item_type palsu "NO KODE SAP NAMA
        # LAYANAN SAP KETERANGAN TARIF" utk 5 item di bawahnya, DAN (b)
        # harga ke-5 item itu salah tertempel ke kolom tabel LAIN yg tidak
        # relevan (mis. "SUITE" dari tabel 7-kolom, padahal aslinya kolom
        # "TARIF" tunggal). FIX: kalau best_row hasil jendela lebar
        # "melompat" jauh (>20pt) dari baris idx yang sedang diperiksa,
        # coba ulang dgn jendela SEMPIT (4 baris) yang dipaksa mulai persis
        # dari idx — kalau jendela sempit ini SENDIRI sudah cukup utk
        # membentuk col_map yang valid & y_header-nya persis idx (bukan
        # ikut melompat lagi), pakai hasil itu. Kalau tidak (mis. header
        # multi-baris asli yang MEMANG perlu menjangkau baris lebih jauh
        # ke bawah), tetap pakai hasil jendela lebar seperti biasa —
        # supaya varian PDF lain yang sudah tertangani via jendela 15-baris
        # tidak berubah perilakunya.
        if cmap.y_header - row[0].y0 > 20:
            _narrow_cmap = detect_column_map(rows[idx: idx + 4])
            if _narrow_cmap is not None and abs(_narrow_cmap.y_header - row[0].y0) <= 2:
                cmap = _narrow_cmap
        # v13 FIX: token kelas GENERIK yang aslinya label KOLOM di varian
        # PDF lain (mis. "KAMAR OPERASI", lihat catatan panjang di
        # detect_column_map()) muncul di Kenjeran sbg TEKS SALES_ITEM_TYPE
        # di DALAM tabel yang sudah py col_map sendiri (mis. hal. 17: sub-
        # header "KAMAR OPERASI" tepat di atas baris "GOL KECIL".."GOL
        # CANGGIH", x0=178 — jauh di zona nama/kode, BUKAN di zona kolom
        # harga). Baris begini salah lolos is_candidate (match token kelas)
        # dan match detect_column_map()-nya sendiri sbg zona BARU berkolom
        # SATU (cmap.cols cuma 1, x0 jauh di kiri) — MENIMPA zona tabel
        # sungguhan di atasnya utk semua baris data setelahnya, sehingga
        # hanya 1 dari 5 kolom harga (Suite/Eksekutif/dst) yang kepakai
        # (nilainya pun disimpan salah, dgn key "KAMAR OPERASI" bukan nama
        # kolom aslinya). Guard: zona baru berkolom SATU yang x0-nya jauh
        # di KIRI (di zona nama/kode) dari zona SEBELUMNYA yang sudah py
        # kolom kelas harga sungguhan → BUKAN tabel baru, lewati sbg
        # kandidat (biarkan diproses sbg sales_item_type biasa oleh
        # parse_page(), memakai col_map zona sebelumnya).
        if (zones and len(cmap.cols) == 1
                and cmap.cols[0][1] < min(c[1] for c in zones[-1].cols) - 100):
            idx += 1
            continue
        zones.append(cmap)
        # Lompat ke baris pertama SETELAH header tabel ini selesai, supaya

        # baris-baris header yang sudah ke-merge ke tabel ini tidak lagi
        # dianggap kandidat tabel baru.
        next_idx = n
        for j in range(idx + 1, n):
            if rows[j][0].y0 > cmap.y_header_last_row:
                next_idx = j
                break
        idx = max(next_idx, idx + 1)
    return zones


def detect_column_map(
    rows: list[list[Span]],
    context_rows: Optional[list[list[Span]]] = None,
) -> Optional["ColMap"]:
    """
    Deteksi peta kolom MIKA dari baris header.

    Strategi:
    1. Cari baris yang mengandung >= 1 token kelas harga MIKA (VIP, II, III, RJ, dst.)
       DAN tidak mengandung harga angka.
    2. Di antara kandidat tersebut, pilih yang paling banyak class token (best_row).
    3. Lakukan upward/downward merge untuk header multi-baris
       (mis. "I, ICU, INT,\nNICU, PICU,\nPERINA,\nISOLASI" tersebar 4 baris).
    4. Group span per kolom dengan toleransi cx.
    5. Deteksi kolom SERVICE (kode) dari header "SERVICE".
    6. Deteksi kolom TINDAKAN (nama) → name_x_end = x0 kolom harga pertama - gap.
    """
    # v15 FIX (audit PDF Gading Serpong, hal. 10 "TARIF TINDAKAN MEDIS"):
    # `rows` yg diterima di sini SELALU mulai PERSIS dari baris kandidat
    # pertama yg lolos match token kelas EXACT (idx di detect_column_map_
    # zones()) — kalau fragmen header MULTI-BARIS SEBENARNYA (mis. baris
    # "UTAMA/KELAS I/"+"KELAS III/RAWAT" tepat SATU baris fisik DI ATAS
    # baris "SUITE/EKSEKUTIF/VIP/.../KELAS II/JALAN" yg jadi kandidat
    # pertama) tidak lolos match EXACT sendiri (krn digabung tanda "/"
    # tanpa spasi jadi SATU span, bukan token tunggal), baris itu jadi
    # TIDAK PERNAH masuk `rows` sama sekali — best_idx=0, `range(best_idx
    # -1, ..., -1)` di loop upward-merge di bawah jadi KOSONG, walau
    # _class_spans_in_zone() sendiri (lihat catatan panjang di sana)
    # SUDAH bisa mengenali fragmen begini. `context_rows` (baris ekstra
    # SEBELUM window utama, dikirim detect_column_map_zones() — awalnya
    # dibuat khusus utk deteksi name_leading, lihat catatan di sana)
    # kebetulan PAS utk kasus ini juga: gabungkan ke depan `rows` di sini
    # supaya loop upward-merge (yg pakai indeks `rows` langsung, BUKAN
    # context_rows terpisah) bisa menjangkaunya. Baris konteks TIDAK
    # ikut proses pencarian kandidat/best_row (hanya `rows` ASLI +
    # kandidat header yg relevan), krn di sini digabung SEBELUM proses
    # kandidat berjalan — best_idx otomatis bergeser mengikuti, tanpa
    # perlu mengubah logika candidate/best_row selection sama sekali.
    if context_rows:
        rows = list(context_rows) + list(rows)

    candidates: list[tuple[int, list[Span]]] = []

    for idx, row in enumerate(rows):
        texts  = [s.text.strip().upper() for s in row]
        if any(is_price_text(s.text) for s in row):
            continue
        if _tokens_match_mika(texts, min_hits=1) or any(_is_icu_related(t) for t in texts):
            candidates.append((idx, row))

    if not candidates:
        return None

    # v18 FIX (audit Kelapa Gading, hal. 5 "TARIF BIAYA ADMINISTRASI"):
    # judul section yang kebetulan py ≥2 kata generik sinonim harga
    # (TARIF/HARGA/BIAYA — token ini WAJIB ada di MIKA_CLASS_TOKENS utk
    # mengenali kolom harga TUNGGAL bergaya "TARIF (RP)" yang dipakai di
    # ratusan halaman lain dokumen ini, jadi tidak bisa dibuang begitu
    # saja) bisa ikut lolos jadi KANDIDAT lewat _tokens_match_mika() di
    # atas, lalu MENANG tie-break skor drpd baris header kolom SUNGGUHAN
    # di bawahnya (yang skornya malah 0 krn label aslinya berupa frasa
    # gabungan "TARIF (RP)"/"KODE SERVICE", bukan token tunggal
    # exact-match) — y_header jadi salah anchor ke baris JUDUL section,
    # bukan baris header kolom asli (akibatnya: judul section itu sendiri
    # ikut masuk "zona header" & tidak pernah lolos row_y < y_header,
    # sehingga TIDAK PERNAH terdeteksi sbg section title oleh
    # detect_page_headers() — section jatuh ke warisan halaman
    # sebelumnya). Baris header kolom SUNGGUHAN di dokumen manapun yang
    # jadi acuan parser ini SELALU py minimal 1 label struktural (KODE/
    # NO/NAMA/SERVICE/KETERANGAN/dst, lihat NON_CLASS_TOKENS) menyertai
    # label harganya; baris yang SAMA SEKALI tidak py label struktural
    # apapun TAPI teksnya gabungan terbaca sbg kalimat "TARIF ..." (cocok
    # _PAGE_HEADER_RE) hampir pasti judul section, bukan header kolom.
    # FIX: singkirkan kandidat begini dari daftar SELAMA masih ada
    # kandidat lain yang tersisa (header asli yang menang dgn wajar);
    # fallback aman kalau ternyata TIDAK ADA kandidat lain sama sekali
    # (baris ini tetap dipakai, drpd best_row gagal total/None).
    _non_title_like_candidates = [
        (idx, row) for idx, row in candidates
        if not (
            _PAGE_HEADER_RE.match(" ".join(s.text.strip() for s in row).strip())
            and not any(s.text.strip().upper() in NON_CLASS_TOKENS for s in row)
        )
    ]
    if _non_title_like_candidates:
        candidates = _non_title_like_candidates

    # v13 FIX: tie-break saat >=2 baris kandidat py jumlah token kelas SAMA
    # (mis. baris nama departemen SATU SPAN yang kebetulan cocok token
    # kelas generik, mis. "OBSGYN", vs baris header kolom SUNGGUHAN
    # "No./Service/Short Text/Golongan" — keduanya sama2 cuma py 1 hit

    # token kelas). max() lama memilih kandidat PERTAMA saat skor seri,
    # yang karena "OBSGYN" (baris nama departemen) SELALU tercetak di
    # ATAS baris header kolom asli, salah terpilih sbg best_row → seluruh
    # halaman "PENGGOLONGAN PROSEDUR OPERASI" ber-departemen "OBSGYN"
    # gagal total (is_golongan jadi False krn header ke-anggap 2 kolom:
    # "OBSGYN" + "GOLONGAN", bukan cuma "GOLONGAN"). FIX: tie-break kedua
    # pakai JUMLAH SPAN dalam baris (header kolom sungguhan SELALU py
    # banyak label sekaligus di 1 baris fisik, mis. 4 span "No."+
    # "Service"+"Short Text..."+"Golongan"; baris nama departemen berdiri
    # sendiri cuma 1 span) — baris ber-lebih-span menang.
    best_idx, best_row = max(
        candidates,
        key=lambda x: (
            sum(1 for s in x[1] if s.text.strip().upper() in MIKA_CLASS_TOKENS),
            len(x[1]),
        ),
    )

    # ── Merge header multi-baris ──
    all_header_spans: list[Span] = list(best_row)
    header_y0        = best_row[0].y0
    header_y_end     = max(s.y1 for s in best_row)
    y_header_last    = header_y0
    best_row_y0      = header_y0

    # v13 FIX: token kelas GENERIK yang aslinya ditambahkan untuk varian PDF
    # lain sbg LABEL KOLOM (mis. "KAMAR OPERASI" sbg kolom di tabel "Dokter
    # Operator/Kamar Operasi/Dokter Anestesi" cabang Cibubur — lihat
    # komentar MIKA_CLASS_TOKENS) ternyata di varian Kenjeran adalah TEKS
    # BARIS BIASA: baik judul section (row y0 paling atas, x0 di zona
    # kolom "No.") MAUPUN sales_item_type di dalam tabel (mis. "KAMAR
    # OPERASI" tepat di atas baris "GOL KECIL".."GOL CANGGIH", hal. 17 PDF
    # Kenjeran) — x0-nya SELALU jauh di kiri (zona No./Service/Nama),
    # bukan di zona kolom kelas harga (Suite/Eksekutif/dst mulai x0≈385).
    # Tanpa guard posisi ini, kedua baris teks itu ikut ke-merge sbg
    # "kolom" palsu bernama "KAMAR OPERASI" (2 kolom kembar!) yang mencemari
    # code_x_end/name_x_end (terpotong sangat sempit) → SELURUH item di
    # halaman itu gagal terekstrak (0 item, padahal berisi tabel harga
    # Rupiah asli GOL KECIL..CANGGIH). FIX: token kelas hasil match HANYA
    # dihitung is_class kalau x0-nya masuk akal berdekatan dengan x0 token
    # kelas asli di best_row (baris header kolom sungguhan) — bukan di
    # zona No./Service/Nama yang jauh di kiri.
    _best_class_x0s = [
        s.x0 for s in best_row
        if s.text.strip().upper() in MIKA_CLASS_TOKENS or _is_icu_related(s.text)
    ]
    # v13 FIX: token kelas kombo yang dicetak sbg SATU span gabungan
    # (mis. "Suite, Eksekutif" — bukan match persis token tunggal apapun
    # di MIKA_CLASS_TOKENS) tidak pernah masuk _best_class_x0s di atas,
    # sehingga batas kiri zona kolom harga (_min_class_x0) bisa jatuh
    # terlalu jauh ke KANAN kalau kebetulan kolom kombo begini ada paling
    # KIRI di antara kolom kelas (mis. hal. 5 ADMINISTRASI: "Suite,
    # Eksekutif"@338 tidak terhitung, sehingga anchor jatuh ke "Kelas
    # II"@550 — celah 112px ke kolom ICU-combo di x0=438 KETUTUP oleh
    # guard posisi, kolom ICU-combo hilang total). FIX: turut sertakan SEMUA
    # span di best_row yang BUKAN label No./Service/Nama (NON_CLASS_TOKENS)
    # dan bukan nomor urut murni sbg kandidat anchor kiri — ini
    # memberi batas yang jauh lebih akurat (≈ x0 kolom kelas harga
    # PERTAMA sungguhan) tanpa perlu match token persis.
    _best_class_x0s += [
        s.x0 for s in best_row
        if s.text.strip().upper() not in NON_CLASS_TOKENS
        and not re.fullmatch(r"\d{1,4}\.?", s.text.strip())
    ]
    _min_class_x0 = min(_best_class_x0s) if _best_class_x0s else None

    def _class_spans_in_zone(look_row: list[Span]) -> bool:
        """is_class tapi HANYA menghitung span yang x0-nya masuk akal
        (berdekatan dgn zona kolom kelas harga best_row), lihat catatan di
        atas. Kalau best_row sendiri tidak punya token kelas ber-x0 jelas
        (mis. golongan_leading), tidak ada pembatasan (kembali ke perilaku
        lama) supaya varian PDF lain yang sudah tertangani tidak berubah."""
        look_texts_raw = [s.text.strip() for s in look_row]
        for s, t in zip(look_row, look_texts_raw):
            tu = t.upper()
            is_tok = (tu in MIKA_CLASS_TOKENS or _is_icu_related(t)
                      or tu in MIKA_CLASS_PREFIX_TOKENS
                      or bool(_I_R_KHUSUS_FRAGMENT_RE.match(tu)))
            if not is_tok:
                # v15 FIX (audit PDF Gading Serpong, hal. 10 "TARIF
                # TINDAKAN MEDIS"): fragmen header kelas GABUNGAN yang
                # dipisah "/" TANPA spasi dalam SATU span PDF (mis.
                # "UTAMA/KELAS I/" & "KELAS III/RAWAT" — beda dari pola
                # "Kelas III," dgn koma yang SUDAH ditangani via rstrip di
                # _is_class_token_span) tidak pernah cocok exact-match
                # apapun di atas (fragmen UTUHnya, dgn tanda "/" & kata
                # ganda, bukan token tunggal) — walau kata PENYUSUNnya
                # ("UTAMA","KELAS","RAWAT") jelas2 ada di MIKA_CLASS_
                # PREFIX_TOKENS. Akibatnya baris ini gagal is_class SAMA
                # SEKALI, lalu kena guard "baris bold panjang tanpa token
                # kelas → kemungkinan judul, skip" (>25 char) di upward-
                # merge loop → baris ini TIDAK PERNAH masuk all_header_
                # spans → kolom "KELAS III/RAWAT JALAN" (2 baris: fragmen
                # ini + "JALAN" di baris terpisah) hilang TOTAL dari
                # col_map (bukan cuma nama kolomnya kurang lengkap spt
                # kasus "UTAMA/KELAS I/" yg gagal nyambung ke grup ICU di
                # bawahnya krn guard _grp_is_class — itu limitasi kosmetik
                # terpisah, TIDAK diperbaiki di sini krn nilai harganya
                # tetap benar walau labelnya kurang lengkap). FIX: kalau
                # fragmen UTUH tidak match, pecah dulu jadi sub-kata
                # (dipisah spasi/"/"/",", buang tanda baca sisa) & cek
                # ADA tidaknya SATU SAJA sub-kata yang match — jauh lebih
                # longgar drpd exact-match fragmen utuh, tapi tetap ketat
                # krn kosakata MIKA_CLASS_PREFIX_TOKENS/SUFFIX_TOKENS
                # sendiri sudah spesifik istilah tarif RS (bukan kata umum
                # bahasa Indonesia), jadi risiko match palsu di baris
                # judul biasa kecil (baris judul section/"TARIF ..." pula
                # SUDAH disaring lebih dulu via _PAGE_HEADER_RE/"MITRA
                # KELUARGA" di atas, sebelum sampai ke fungsi ini).
                # PENTING: kalau fragmen UTUHnya sendiri sudah terdaftar
                # eksplisit di NON_CLASS_TOKENS (mis. "KODE GOLONGAN" —
                # v15.1, SENGAJA dikecualikan dari kolom harga krn cuma
                # angka urutan referensi, companion dari "JENIS GOLONGAN"
                # yg justru kolom sungguhan), JANGAN broadening sub-kata
                # di sini — "GOLONGAN" sbg sub-kata ADA di MIKA_CLASS_
                # PREFIX_TOKENS/SUFFIX_TOKENS (dipakai utk compound lain
                # spt "GOLONGAN OPERASI"), kalau tidak dikecualikan di
                # sini fragmen "KODE GOLONGAN" akan salah ke-anggap
                # is_class=True juga, membuatnya kompatibel utk MERGE
                # dgn grup "JENIS GOLONGAN" (cx berdekatan) → nilai
                # numerik angka urutan golongan ikut tercampur ke kolom
                # teks label golongan (regresi nyata yg sempat kejadian
                # — guard NON_CLASS_TOKENS di atas TERNYATA BELUM CUKUP,
                # krn spans lain yg TIDAK persis "KODE GOLONGAN" tapi
                # berdekatan posisinya jg bisa ikut ke-tarik; guard KEDUA
                # di bawah — wajib py "/" — jauh lebih aman & definitif:
                # SEMUA pola target fix ini ("UTAMA/KELAS I/", "KELAS
                # III/RAWAT") SELALU py tanda "/" tanpa spasi, sedangkan
                # "KODE GOLONGAN" & kompoun spasi biasa lainnya TIDAK
                # PERNAH py "/" — pembeda alami yg tidak butuh daftar
                # pengecualian per-kasus).
                if tu in NON_CLASS_TOKENS or "/" not in tu:
                    is_tok = False
                else:
                    _sub_words = [
                        w for w in re.split(r"[\s/,]+", tu.strip(" /,"))
                        if w
                    ]
                    is_tok = any(
                        w in MIKA_CLASS_PREFIX_TOKENS
                        or w in MIKA_CLASS_SUFFIX_TOKENS
                        for w in _sub_words
                    )
            if not is_tok:
                continue
            if _min_class_x0 is None or s.x0 >= _min_class_x0 - 100:
                return True
        return False

    # Upward
    for look_idx in range(best_idx - 1, max(best_idx - 8, -1), -1):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = header_y0 - look_y0
        if y_gap > 40:
            break
        if any(is_price_text(s.text) for s in look_row):
            break
        # Baris berisi kode item MIKA asli (mis. "RUAB010001") BUKAN PERNAH
        # bagian dari header kolom — selalu baris data/sub-header. Tanpa
        # guard ini, token kelas baru yang generik (mis. "KAMAR BERSALIN",
        # lihat MIKA_CLASS_TOKENS) bisa ikut ke-merge ke header hanya
        # karena posisinya kebetulan dekat (<40px), padahal ia teks
        # sub-header biasa (mis. "RUAB010001 KAMAR BERSALIN"), bukan label
        # kolom — menambah kolom harga palsu yang selalu kosong.
        if any(is_mika_item_code(s.text.strip()) for s in look_row):
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        combined_up = " ".join(s.text for s in look_row).strip()
        # v18 FIX (audit Kelapa Gading, hal. 20 "BARANG UMUM (NON MEDIS)"):
        # baris tanggal berlaku "PER 01 JANUARI 2026" (atau "TAHUN <tahun>"/
        # angka tahun polos) TIDAK PERNAH bagian dari header kolom kelas
        # harga — ia SELALU bagian dari blok judul halaman (judul/kode/
        # tanggal), tapi loop upward-merge ini (beda dari detect_page_
        # headers()/loop utama parse_page() yang SUDAH mengenali baris
        # tanggal di banyak tempat lain) tidak pernah memeriksanya sama
        # sekali — kalau baris tanggal ini kebetulan BOLD (SELALU demikian
        # di dokumen ini) & pendek (≤25 char, hampir selalu), ia lolos
        # begitu saja lewat cabang `all_bold` di bawah & ikut ter-merge
        # jadi bagian header (header_y0 bergeser naik ke y0 baris tanggal
        # ini). WORSE: begitu header_y0 sudah bergeser ke baris tanggal,
        # loop lanjut memeriksa baris SATU LAGI di atasnya — yaitu JUDUL
        # HALAMAN itu sendiri (mis. "BARANG UMUM (NON MEDIS)", tidak
        # diawali kata "TARIF" & kebetulan ≤25 char jg) — ikut ter-merge
        # jg dgn alasan sama (bold, pendek, bukan token kelas tapi lolos
        # SEMUA guard eksklusi lain yang cuma mengecek pola "TARIF .../
        # MITRA KELUARGA .../PENGGOLONGAN OPERASI ..."). Akibatnya
        # y_header akhir jatuh ke y0 JUDUL HALAMAN (bukan y0 baris header
        # kolom sungguhan), sehingga baris judul tidak pernah lolos syarat
        # row_y < y_header di detect_page_headers()/loop utama →
        # section gagal terdeteksi & mewarisi section halaman sebelumnya.
        # FIX: hentikan pencarian ke atas TOTAL (break, bukan cuma skip
        # baris ini) begitu ketemu baris tanggal — baris tanggal SELALU
        # jadi penanda batas atas blok judul halaman, tidak ada isi header
        # kolom kelas harga sungguhan yang sah di ATAS baris tanggal.
        if (_PER_DATE_LINE_RE.match(combined_up) or _TAHUN_LINE_RE.match(combined_up)
                or _BARE_YEAR_LINE_RE.match(combined_up)):
            break
        is_class   = _class_spans_in_zone(look_row)
        all_bold   = all(s.bold for s in look_row)
        # Skip noise: baris yang berisi HANYA token NON_CLASS
        all_non_class = all(t in NON_CLASS_TOKENS for t in look_texts if t)
        if all_non_class:
            continue
        # Skip baris judul section/page header (mis. "TARIF JASA KONSULTASI & ADMINISTRASI"
        # atau "MITRA KELUARGA SLAWI PER JANUARI 2026") — JANGAN pernah ikut di-merge
        # ke dalam header kolom kelas harga, walau ia bold.
        if _PAGE_HEADER_RE.match(combined_up) or re.search(r"MITRA\s+KELUARGA", combined_up, re.IGNORECASE):
            continue
        # v15 FIX (audit lanjutan, hal. 101/116-118 "PENGGOLONGAN OPERASI
        # MATA"/"...THT"): caption spesialisasi di atas tabel golongan
        # (dibaca terpisah oleh mekanisme _golongan_caption, BUKAN bagian
        # header kolom sama sekali — lihat catatan panjang di sana)
        # KEBETULAN pas 24-25 karakter utk nama spesialisasi PENDEK
        # ("MATA","THT"), tepat di BATAS guard "len > 25" di bawah (mis.
        # "PENGGOLONGAN OPERASI MATA" = PERSIS 25 karakter, TIDAK > 25)
        # — lolos guard panjang, lalu ke-merge via all_bold (caption
        # SELALU bold). Beda dari specialisasi PANJANG ("...BEDAH
        # ORTHOPAEDI", 38 char) yang otomatis kena guard panjang & aman.
        # Akibat: caption ikut jadi "kolom" GOLONGAN kembar bernama sama
        # (x0 caption jauh berbeda dari x0 kolom JENIS GOLONGAN asli) →
        # is_golongan mensyaratkan TEPAT 1 kolom jadi False → nilai
        # GOLONGAN salah balik jadi angka "KODE GOLONGAN" mentah (regresi
        # yg pernah kejadian saat audit hal. 10, walau sumbernya PDF beda
        # sama sekali — murni kebetulan panjang teks). FIX: kecualikan
        # eksplisit pola caption "PENGGOLONGAN OPERASI <spesialisasi>"
        # (bukan exact token kolom "PENGGOLONGAN OPERASI"/"KODE
        # PENGGOLONGAN OPERASI" itu sendiri, yg TETAP is_class=True & tdk
        # kena guard ini) dari upward-merge, TANPA bergantung pada
        # panjang teks sama sekali.
        if not is_class and re.match(
            r"^PENGGOLONGAN\s+OPERASI\s+\S", combined_up, re.IGNORECASE
        ):
            continue
        if not is_class and len(combined_up) > 25:
            # Baris bold panjang tanpa token kelas → kemungkinan besar judul, bukan header kolom
            continue
        if is_class or all_bold:
            all_header_spans.extend(look_row)
            header_y0  = min(header_y0, look_y0)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
        else:
            break

    # Downward
    for look_idx in range(best_idx + 1, min(best_idx + 8, len(rows))):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = look_y0 - best_row_y0
        if y_gap > 40:
            break
        if any(is_price_text(s.text) for s in look_row):
            break
        # Lihat catatan guard yang sama di loop upward di atas.
        if any(is_mika_item_code(s.text.strip()) for s in look_row):
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        is_class   = _class_spans_in_zone(look_row)
        all_bold   = all(s.bold for s in look_row)
        # Jangan masukkan baris section panjang
        combined = " ".join(s.text for s in look_row).strip()
        if len(combined) > 60 and not is_class:
            break
        # v8 FIX: skip noise baris yang HANYA berisi label kolom NON_CLASS
        # (mis. "Unit" di tabel Department/Unit/Grade) TANPA menghentikan
        # loop — sama seperti guard yang sudah ada di loop UPWARD di atas.
        # Tanpa ini, baris label 1-kata di ANTARA baris-baris header combo
        # multi-baris (mis. "Unit" di antara baris ke-2 & ke-3 header ICU-
        # combo) salah dikira akhir header (break), sehingga baris ke-3-nya
        # tertinggal & lolos jadi kandidat tabel baru yang keliru.
        all_non_class = all(t in NON_CLASS_TOKENS for t in look_texts if t)
        if all_non_class:
            continue
        # v16 FIX (audit PDF Pondok Tjandra, hal. 106 "TARIF POLI
        # SPESIALIS"): nama sub-departemen di DALAM tabel (mis. "POLI
        # OBSGYN", dicetak bold, TEPAT di bawah baris header kolom,
        # sebelum baris data pertama) salah ikut ter-merge ke header
        # kolom murni karena all_bold=True TANPA guard posisi apapun —
        # beda dari _class_spans_in_zone() (dipakai utk is_class) yang
        # SUDAH membatasi token kelas harus berada di zona x0 kolom
        # kelas (_min_class_x0-100), all_bold di sini tidak pernah
        # dibatasi posisi sama sekali. Baris begini SELALU berada di
        # zona kiri (x0 kolom No/Kode/Nama, JAUH di kiri kolom harga
        # pertama), bukan di zona kolom kelas — beda nyata dari baris
        # lanjutan header combo ASLI (mis. "ODC"/"INT, Kelas 1, ISO")
        # yang SELALU berada di/dekat zona kolom kelas. Tanpa guard ini,
        # "POLI OBSGYN" ikut jadi "kolom kelas" palsu bernama "POLI/
        # OBSGYN" yang menelan nilai kolom "No" (row number) sbg harga,
        # SEKALIGUS memangkas name_x_end jadi sangat sempit (mepet ke
        # kolom No) → seluruh baris data di bawahnya kehilangan
        # item_code & item_name asli (cuma tersisa angka nomor urut).
        # FIX: syarat TAMBAHAN utk cabang all_bold (is_class TETAP tanpa
        # guard baru, sudah aman lewat _class_spans_in_zone sendiri) —
        # minimal SATU span baris ini harus berada di/dekat zona kolom
        # kelas (>= _min_class_x0-100), sama seperti batas yang sudah
        # dipakai _class_spans_in_zone().
        _bold_in_class_zone = (
            _min_class_x0 is None
            or any(s.x0 >= _min_class_x0 - 100 for s in look_row)
        )
        if is_class or (all_bold and _bold_in_class_zone):
            all_header_spans.extend(look_row)
            header_y_end  = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last = look_y0
        else:
            break

    # Pecah span header yang kebetulan menyatukan 2 label kolom kelas harga
    # (lihat docstring split_merged_header_span) SEBELUM grouping, supaya
    # tidak ada kolom yang hilang gara-gara 1 span PDF membawa 2 label.
    all_header_spans = [
        ns for s in all_header_spans for ns in split_merged_header_span(s)
    ]

    all_header_spans.sort(key=lambda s: s.x0)

    # ── Grouping span header berdasarkan cx ──
    # Kolom ICU multi-baris bisa punya cx berbeda; pakai toleransi lebih longgar: 35px
    _GROUP_TOL = 35.0
    # Tapi jika ada banyak kelas di best_row dengan gap kecil, adaptif
    _best_class_cxs = sorted(
        s.cx for s in best_row
        if s.text.strip().upper() in MIKA_CLASS_TOKENS or _is_icu_related(s.text)
    )
    if len(_best_class_cxs) >= 2:
        _min_gap = min(
            _best_class_cxs[i+1] - _best_class_cxs[i]
            for i in range(len(_best_class_cxs) - 1)
        )
        if _min_gap < _GROUP_TOL:
            _GROUP_TOL = max(5.0, _min_gap * 0.45)

    def _is_class_token_span(sp: Span) -> bool:
        # PENTING: rstrip(",") dulu — di header multi-baris, kata pertama
        # suatu kombo sering dicetak dengan koma trailing (mis. "Kelas
        # III," di baris tersendiri sebelum "ODC" di baris berikutnya,
        # atau "ICU, ICCU, NICU, PICU," sebelum baris "UTAMA, ..."). Tanpa
        # rstrip ini, "KELAS III," (dengan koma) tidak match token
        # "KELAS III" (tanpa koma) di MIKA_CLASS_TOKENS → span itu
        # dianggap BUKAN token kelas → grouping menolak menggabungkannya
        # dengan grup kelas asli di sebelahnya (lihat guard
        # `_grp_is_class != _sp_is_class` di bawah) → kolom "Kelas III,
        # ODC" pecah jadi cuma "ODC" saja, "Kelas III" hilang dari label
        # (walau x0/x1 kolom tetap benar karena itu cuma soal PENAMAAN).
        u = sp.text.strip().upper().rstrip(",")
        # v18 FIX (audit Kelapa Gading, hal. 86-87/122-123 "TARIF JASA
        # PROSEDUR ANGIOGRAFI ..."): fragmen header 1-kata dengan akhiran
        # "(RP)" MENEMPEL LANGSUNG (mis. "Angio (RP)" — beda dari "Kelas
        # III,"/"ICU," yang cuma py trailing KOMA, sudah ditangani rstrip
        # di atas) gagal cocok "ANGIO" persis di MIKA_CLASS_SUFFIX_TOKENS
        # krn "(RP)"-nya tidak pernah dibuang sebelum dibandingkan. FIX:
        # coba jg versi ternormalisasi (normalize_col_name_mika() SUDAH
        # membuang suffix "(RP)"/"(Rp.)" — fungsi yg sama persis dipakai
        # baris di atasnya utk cek MIKA_CLASS_TOKENS, cukup diperluas jg
        # ke PREFIX/SUFFIX_TOKENS di sini) sebelum jatuh ke guard "/" di
        # bawah (yang tetap dipertahankan apa adanya utk kasus TANPA
        # "(RP)" spt semula).
        u_norm = normalize_col_name_mika(u)
        if (u in MIKA_CLASS_TOKENS or u_norm in MIKA_CLASS_TOKENS
                or _is_icu_related(u) or u in MIKA_CLASS_PREFIX_TOKENS
                or u in MIKA_CLASS_SUFFIX_TOKENS or _is_class_combo(u)
                or u_norm in MIKA_CLASS_PREFIX_TOKENS
                or u_norm in MIKA_CLASS_SUFFIX_TOKENS):
            return True
        # v15 FIX (audit PDF Gading Serpong, hal. 10 "TARIF TINDAKAN
        # MEDIS"): fragmen gabungan dgn "/" TANPA spasi dalam SATU span
        # PDF (mis. "KELAS III/RAWAT" — beda dari pola koma di atas) juga
        # tidak match exact manapun. Sama spt catatan panjang di
        # _class_spans_in_zone() (dipakai memutuskan APAKAH suatu baris
        # ikut di-merge ke header), guard `_grp_is_class != _sp_is_class`
        # di loop grouping bawah ini butuh definisi is_class YANG SAMA
        # LONGGARNYA utk fragmen begini — tanpa broadening di SINI juga,
        # "KELAS III/RAWAT" (grup awalnya sendirian, _grp_is_class=False
        # krn TIDAK match exact) gagal ketemu "JALAN" (_is_class_token_
        # span("JALAN")=True lewat MIKA_CLASS_SUFFIX_TOKENS, krn "JALAN"
        # adl kata akhir "RAWAT JALAN") walau cx keduanya SANGAT dekat
        # (<1pt) — mismatch True/False memblokir merge, kolom "KELAS
        # III/RAWAT JALAN" pecah jadi 2 grup terpisah tak terpakai.
        # PENTING: HANYA PREFIX_TOKENS/SUFFIX_TOKENS di sini, SENGAJA
        # TIDAK termasuk MIKA_CLASS_TOKENS penuh — lihat catatan panjang
        # senada di _class_spans_in_zone() di atas (regresi nyata yg
        # sempat kejadian: "GOLONGAN" bare token ikut match sbg sub-kata
        # di "KODE GOLONGAN"/"JENIS GOLONGAN" varian Gading Serpong v15.1,
        # membuat 2 kolom golongan itu salah ke-anggap kompatibel &
        # ter-merge jadi 1 grup, mencampur nilai numerik ke kolom teks).
        # Guard TAMBAHAN: kalau fragmen UTUHnya eksplisit terdaftar di
        # NON_CLASS_TOKENS (mis. "KODE GOLONGAN" itu sendiri) ATAU tidak
        # mengandung tanda "/" sama sekali, JANGAN broadening sub-kata —
        # SEMUA pola target fix ini ("UTAMA/KELAS I/", "KELAS III/RAWAT")
        # SELALU py "/", sedangkan "KODE GOLONGAN" & kompoun spasi biasa
        # lain TIDAK PERNAH py "/" — pembeda alami yg jauh lebih aman
        # drpd sekadar daftar pengecualian per-kasus (lihat guard identik
        # & catatan lebih lengkap di _class_spans_in_zone() di atas,
        # sengaja diduplikasi di sini krn dipakai utk keputusan GROUPING
        # yang beda tahapnya).
        if u in NON_CLASS_TOKENS or "/" not in u:
            return False
        _sub_words = [w for w in re.split(r"[\s/,]+", u.strip(" /,")) if w]
        return any(
            w in MIKA_CLASS_PREFIX_TOKENS or w in MIKA_CLASS_SUFFIX_TOKENS
            for w in _sub_words
        )

    groups: list[list[Span]] = []
    for sp in all_header_spans:
        placed = False
        for grp in groups:
            grp_cx = sum(s.cx for s in grp) / len(grp)
            # Dua span dari BARIS FISIK (y0) yang sama pasti kolom berbeda —
            # jangan pernah digabung, walau cx-nya kebetulan berdekatan.
            # Catatan: ini dicek lewat y0 aktual span, BUKAN lewat
            # "sama-sama berasal dari best_row", karena baris header 2-baris
            # (mis. "PRESIDENT" / "SUITE" di bawahnya) kadang ikut terkelompok
            # ke satu "row" yang sama oleh group_into_rows (y_tol), padahal
            # y0 keduanya tetap berbeda dan justru HARUS digabung menjadi satu
            # kolom ("PRESIDENT SUITE").
            _same_line = any(abs(sp.y0 - s.y0) <= 1.5 for s in grp)
            if _same_line:
                continue  # baris fisik sama → pasti kolom berbeda, jangan merge
            # Jangan gabungkan span non-kelas (mis. judul section) ke grup yang
            # sudah berisi token kelas murni (mis. VIP) — ini penyebab kolom
            # kelas "tertelan" oleh judul section yang kebetulan berdekatan.
            _grp_is_class = any(_is_class_token_span(s) for s in grp)
            _sp_is_class  = _is_class_token_span(sp)
            if _grp_is_class != _sp_is_class:
                continue
            if abs(sp.cx - grp_cx) <= _GROUP_TOL:
                grp.append(sp)
                placed = True
                break
        if not placed:
            groups.append([sp])

    # ── Konversi grup → kolom harga ──
    raw_cols: list[tuple[str, float, float]] = []
    code_x_end = 0.0   # batas kanan kolom SERVICE
    name_x_end_raw = 0.0  # batas kanan kolom TINDAKAN (heuristik dari span header)
    is_dept_grade = False   # v8: True kalau header py "DEPARTMENT"/"GRADE"
    # v15: x0 kolom "KODE GOLONGAN" (dokumen Gading Serpong) kalau ada —
    # dipakai sbg batas kanan kolom NAMA PROSEDUR (lihat pemakaian di
    # bawah loop ini). Lihat catatan panjang di NON_CLASS_TOKENS terkait
    # "KODE GOLONGAN".
    _kode_golongan_x0: Optional[float] = None

    for grp in groups:
        grp_sorted = sorted(grp, key=lambda s: (s.y0, s.x0))
        parts = []
        for sp in grp_sorted:
            u = sp.text.strip().upper()
            # Skip NON_CLASS: SERVICE, TINDAKAN, dll.
            if u in NON_CLASS_TOKENS:
                # v8: "SERVICE CODE" ditambahkan sbg trigger code_x_end,
                # "DESCRIPTION SERVICE" sbg trigger name_x_end_raw — lihat
                # catatan panjang di definisi NON_CLASS_TOKENS di atas.
                if u in ("SERVICE", "KODE", "KODE LAYAN", "SERVICE CODE", "KODE SAP"):
                    code_x_end = max(code_x_end, sp.x1)
                elif u in ("TINDAKAN", "DESCRIPTION SERVICE", "NAMA LAYANAN",
                           "NAMA LAYANAN SAP", "NAMA LAYANAN OPERASI"):
                    name_x_end_raw = max(name_x_end_raw, sp.x1)
                elif u in ("DEPARTMENT", "GRADE"):
                    is_dept_grade = True
                elif u == "KODE GOLONGAN":
                    # v15 FIX: TANPA guard ini, batas kanan kolom NAMA
                    # PROSEDUR (name_x_end) jatuh ke fallback generik
                    # `first_price_x - 5.0` — di mana first_price_x adalah
                    # x0 kolom "GOLONGAN" (label "JENIS GOLONGAN", x0≈463),
                    # BUKAN x0 kolom "KODE GOLONGAN" (x0≈370) yang justru
                    # lebih dekat ke nama. Karena batas name_x_end jadi
                    # terlalu lebar (mencakup seluruh zona "KODE GOLONGAN"
                    # juga), nilai numerik golongan di kolom itu (mis. "1",
                    # "4" — angka urutan golongan, BUKAN bagian nama) ikut
                    # tersapu masuk sbg akhiran item_name (mis. "Angkat
                    # Jahitan 1", "Removal of Spine Implants 4" — padahal
                    # seharusnya "Angkat Jahitan" saja). FIX: pakai x0
                    # kolom "KODE GOLONGAN" (dikurangi gap kecil) sbg
                    # name_x_end kalau tidak ada label "TINDAKAN"/
                    # "DESCRIPTION SERVICE" eksplisit yang lebih diutamakan.
                    _kode_golongan_x0 = (
                        sp.x0 if _kode_golongan_x0 is None
                        else min(_kode_golongan_x0, sp.x0)
                    )
                continue
            # Skip year
            if _YEAR_HEADER_RE.match(u):
                continue
            if u and u not in parts:
                parts.append(u)

        if not parts:
            continue

        col_name_raw = " ".join(parts).strip()
        # v9: kolom "I/RUANG KHUSUS" (lihat catatan _I_R_KHUSUS_RE) perlu
        # label canonical TETAP ("I/R.KHUSUS", konsisten dgn varian
        # singkatan cabang lain) — kalau dibiarkan lewat tokenizer generik
        # di bawah, kata "RUANG" & tanda "*" ikut jadi sub-token terpisah
        # (hasil label jadi rusak "I/RUANG/KHUSUS/*").
        if _I_R_KHUSUS_RE.match(col_name_raw.strip().upper()):
            col_name = "I/R.KHUSUS"
        # Normalkan — untuk ICU combo, gabungkan semua sub-token ICU
        elif _is_icu_related(col_name_raw) or _is_class_combo(col_name_raw):
            # Buat label canonical dari semua sub-token. Gabungkan "KELAS"
            # dengan angka romawi setelahnya (mis. "KELAS", "I" → "KELAS I")
            # supaya tidak terpecah jadi dua token terpisah, dan pakai "/"
            # sebagai pemisah (mengikuti gaya penulisan label MIKA di PDF).
            raw_tokens = [p.strip() for p in re.split(r"[\s,./&\-]+", col_name_raw) if p.strip()]
            sub_tokens: list[str] = []
            i = 0
            while i < len(raw_tokens):
                t = raw_tokens[i].upper()
                if t == "KELAS" and i + 1 < len(raw_tokens):
                    sub_tokens.append(f"KELAS {raw_tokens[i + 1].upper()}")
                    i += 2
                elif (t == "UTAMA" and i + 1 < len(raw_tokens)
                      and raw_tokens[i + 1].upper() in ("A", "B")):
                    sub_tokens.append(f"UTAMA {raw_tokens[i + 1].upper()}")
                    i += 2
                else:
                    sub_tokens.append(t)
                    i += 1
            # Dedup sambil mempertahankan urutan
            seen_tok = set()
            dedup_tokens = []
            for t in sub_tokens:
                if t not in seen_tok:
                    seen_tok.add(t)
                    dedup_tokens.append(t)
            col_name = "/".join(dedup_tokens)
        else:
            # v10: coba kombo kelas yang dipisah SPASI (bukan koma/slash),
            # mis. "KELAS I UTAMA B R. KHUSUS" / "EKSEKUTIF VIP UTAMA A"
            # — lihat docstring split_space_separated_class_combo(). Cek
            # SEBELUM normalize_col_name_mika() supaya labelnya tetap utuh
            # per sub-kelas ("KELAS I/UTAMA B/R. KHUSUS"), bukan malah
            # ke-uppercase mentah jadi satu string panjang yang gagal
            # lolos filter kolom sah di bawah.
            _space_parts = split_space_separated_class_combo(col_name_raw)
            if _space_parts is not None and len(_space_parts) >= 2:
                seen_sp: set[str] = set()
                dedup_sp: list[str] = []
                for t in _space_parts:
                    key = t.upper()
                    if key not in seen_sp:
                        seen_sp.add(key)
                        dedup_sp.append(t)
                col_name = "/".join(dedup_sp)
            else:
                col_name = normalize_col_name_mika(col_name_raw)
                # Header 2-baris "GOLONGAN\nOPERASI" (label lengkap "Golongan
                # Operasi") ke-merge jadi "GOLONGAN OPERASI" di sini — normalkan
                # balik ke "GOLONGAN" saja supaya nama kolom output tetap
                # konsisten dengan varian PDF lain yang cuma cetak "GOLONGAN"
                # satu baris (mis. Sidoarjo), dan supaya lolos filter token
                # kelas di bawah (yang mengenal "GOLONGAN", bukan "GOLONGAN
                # OPERASI").
                if col_name.startswith("GOLONGAN"):
                    col_name = "GOLONGAN"
                # v11 FIX: varian ejaan "PENGGOLONGAN OPERASI" (dgn awalan
                # "PENG-") & pasangannya "KODE PENGGOLONGAN OPERASI" (kolom
                # angka kode golongan, TERPISAH dari kolom label teksnya) —
                # lihat catatan panjang di token MIKA_CLASS_TOKENS terkait.
                # Kedua kolom ini sama2 representasi golongan (satu angka
                # kode, satu label teks) → dikolapskan jadi SATU nama
                # kolom "GOLONGAN" juga, supaya baris data di tabel ini
                # konsisten berstruktur {"GOLONGAN": ...} sepersis varian
                # PDF lain & ikut ter-exclude oleh filter golongan-only yg
                # sudah ada (bukan tabel harga Rupiah).
                elif "PENGGOLONGAN" in col_name:
                    col_name = "GOLONGAN"
                # v15 FIX: varian "JENIS GOLONGAN" (Gading Serpong, lihat
                # catatan panjang di MIKA_CLASS_TOKENS) — collapse ke label
                # canonical "GOLONGAN" yang sama dgn varian2 ejaan lain,
                # supaya baris data ikut konsisten {"GOLONGAN": <label>}
                # & col_map.is_golongan aktif (dedup 1-kolom).
                elif col_name == "JENIS GOLONGAN":
                    col_name = "GOLONGAN"

        x0_grp = min(s.x0 for s in grp)
        x1_grp = max(s.x1 for s in grp)

        # Hanya masukkan kolom yang dikenali sebagai kelas harga
        if (col_name in MIKA_CLASS_TOKENS
                or _is_icu_related(col_name)
                or _is_class_combo(col_name_raw)
                or split_space_separated_class_combo(col_name_raw) is not None
                or col_name in {"TARIF", "HARGA", "BIAYA"}):
            raw_cols.append((col_name, x0_grp, x1_grp))

    if not raw_cols:
        return None

    raw_cols.sort(key=lambda c: c[1])

    # Deduplikasi
    deduped: list[tuple[str, float, float]] = []
    seen: dict[str, float] = {}
    for name, x0, x1 in raw_cols:
        if name in seen and abs(x0 - seen[name]) < 35:
            continue
        seen[name] = x0
        deduped.append((name, x0, x1))

    if not deduped:
        return None

    # Perlu >= 1 kolom harga (boleh single-tarif)
    first_price_x = deduped[0][1]

    # Heuristik name_x_end:
    # Jika TINDAKAN ada di header → gunakan x1 TINDAKAN
    # v15: Kalau ada kolom "KODE GOLONGAN" (lihat catatan panjang di lokasi
    # deteksinya di atas) → pakai x0-nya (dikurangi gap kecil) — kolom ini
    # SELALU tepat di sebelah kanan kolom nama & di sebelah KIRI kolom
    # "GOLONGAN"/first_price_x, jadi batas yang lebih akurat drpd fallback
    # umum (yang akan menyeret nilai numerik golongan masuk ke item_name).
    # Else: gunakan x0 kolom harga pertama - gap kecil
    if name_x_end_raw > 0:
        name_x_end = name_x_end_raw
    elif _kode_golongan_x0 is not None:
        name_x_end = _kode_golongan_x0 - 5.0
    else:
        name_x_end = first_price_x - 5.0

    # Heuristik code_x_end:
    # Jika SERVICE header ditemukan, code_x_end sudah ter-set.
    # Jika tidak, coba deteksi dari data: kolom kode MIKA biasanya x0 < 80
    # dan kolom nama x0 ~ 80-200. Kita set default kecil.
    if code_x_end == 0.0:
        code_x_end = 80.0  # default fallback

    is_golongan = len(deduped) == 1 and deduped[0][0] == "GOLONGAN"
    golongan_leading = (
        is_golongan and _is_golongan_leading(rows, deduped[0][1])
    )

    # v15 FIX (audit PDF Gading Serpong, hal. 8 "TARIF TINDAKAN (IGD-
    # RAWAT,RAWAT JALAN,RAWAT INAP, RUANG KHUSUS)"): deteksi varian
    # layout TERBALIK — header "NAMA LAYANAN SAP"/"NAMA PROSEDUR"/"NAMA
    # ITEM" dicetak di KIRI, "KODE SAP"/"SERVICE" di KANANnya (bukan
    # sebaliknya spt semua varian PDF MIKA lain). Scan `all_header_spans`
    # (blok header yg sudah di-merge, boleh lintas beberapa baris fisik —
    # lihat catatan di ColMap.name_leading) utk kedua label ini; kalau
    # NAMA ditemukan JAUH di kiri KODE (>20pt), tandai name_leading &
    # catat batas kolom nama eksplisit + betulkan code_x_end supaya
    # merujuk ke kolom KODE sungguhan (bukan default fallback 80.0 yang
    # tanpa fix ini akan jatuh di TENGAH teks nama, lihat contoh lengkap
    # di docstring versi ini).
    _NAME_LEAD_LABELS = {"NAMA LAYANAN SAP", "NAMA PROSEDUR", "NAMA ITEM"}
    _CODE_LEAD_LABELS = {"KODE SAP", "KODE SERVICE", "SERVICE CODE", "SERVICE"}
    _name_hdr_x0 = None
    _code_hdr_x0 = None
    _code_hdr_x1 = None
    # v15: scan `rows` (blok header window utama) DAN `context_rows`
    # (beberapa baris tepat SEBELUM window utama, dikirim KHUSUS oleh
    # detect_column_map_zones() utk keperluan deteksi ini — lihat
    # parameter `context_rows` & catatan panjang di ColMap.name_leading)
    # dalam radius wajar (20pt) DI ATAS header_y0 — baris "NAMA LAYANAN
    # SAP" kadang tidak lolos upward-merge is_class/all_bold (satu span,
    # bukan bold, bukan token kelas), jadi tidak selalu ikut ter-gabung
    # ke all_header_spans walau posisinya jelas bagian blok header yg
    # sama (lihat hal. 8: baris ini TIDAK bold, terpisah 6pt dari baris
    # "KODE SAP"/"TARIF" yg jadi best_row, DAN kadang di LUAR window
    # utama `rows` itu sendiri — makanya perlu `context_rows` terpisah,
    # bukan cuma diperlebar dari window utama, supaya tidak ikut menarik
    # baris judul halaman/"TARIF ..." yg bisa merusak pemilihan best_row).
    for _r in rows:  # `rows` sudah menyertakan context_rows, lihat atas
        _ry = _r[0].y0
        if _ry > header_y0 + 2 or _ry < header_y0 - 20:
            continue
        for _s in _r:
            _tu = _s.text.strip().upper()
            if _tu in _NAME_LEAD_LABELS and _name_hdr_x0 is None:
                _name_hdr_x0 = _s.x0
            if _tu in _CODE_LEAD_LABELS and _code_hdr_x0 is None:
                _code_hdr_x0 = _s.x0
                _code_hdr_x1 = _s.x1
    name_leading = False
    name_leading_x_end = 0.0
    if (_name_hdr_x0 is not None and _code_hdr_x0 is not None
            and _name_hdr_x0 < _code_hdr_x0 - 20):
        name_leading = True
        # v15 FIX (audit PDF Gading Serpong, hal. 8): x0 LABEL header
        # "KODE SAP" (258.5) TIDAK sejajar dgn x0 DATA kode sungguhan
        # (238.2, agak ke kiri drpd label header-nya) — kalau batas zona
        # nama dihitung dari x0 label header spt semula (258.5-10=248.5),
        # kode data (238.2) masih < 248.5 → ikut kesedot ke zona NAMA
        # (item_name jadi "Hecting Luka Kecil IGDJ000015", item_code
        # kosong). FIX: cari x0 TERKECIL di antara span kode ITEM
        # SUNGGUHAN (is_mika_item_code) pada baris data di window ini —
        # jauh lebih akurat drpd x0 label header — pakai itu (dikurangi
        # gap kecil) sbg batas; fallback ke perhitungan berbasis header
        # kalau kebetulan tidak ada satupun baris data kode di window ini.
        _data_code_x0s = [
            s.x0 for r in rows for s in r
            if is_mika_item_code(s.text.strip())
        ]
        if _data_code_x0s:
            name_leading_x_end = min(_data_code_x0s) - 8.0
        else:
            name_leading_x_end = _code_hdr_x0 - 10.0
        code_x_end = _code_hdr_x1 + 10.0

    # v15 FIX (audit PDF Gading Serpong, hal. 7 "TARIF HOMECARE" & varian
    # serupa): beberapa halaman py TIGA kolom teks sebelum kolom harga —
    # KODE SAP, lalu NAMA LAYANAN SAP (nama layanan asli), lalu TINDAKAN/
    # KETERANGAN (uraian tindakan, kadang duplikat persis teks NAMA, mis.
    # "Homecare Exercise" + "EXERCISE", kadang py detail tambahan, mis.
    # "Transportasi Homecare" + "TRANSPORTASI HOMECARE 10 KM PERTAMA").
    # Token "TINDAKAN"/"KETERANGAN" SUDAH lama dikenali sbg trigger
    # name_x_end_raw (lihat NON_CLASS_TOKENS & loop pembangunan kolom di
    # atas) — tapi krn tujuannya awalnya utk varian PDF lain yang HANYA
    # py SATU kolom teks non-kode bernama "TINDAKAN" (tanpa "NAMA LAYANAN
    # SAP" terpisah), name_x_end jadi ikut melebar mencakup SELURUH
    # kolom TINDAKAN/KETERANGAN juga → teksnya ikut tersapu & digabung ke
    # item_name (mis. "Homecare Exercise EXERCISE" alih-alih "Homecare
    # Exercise" saja). FIX: kalau kedua header "NAMA LAYANAN SAP"/"NAMA
    # PROSEDUR"/"NAMA ITEM" DAN "TINDAKAN"/"KETERANGAN" SAMA-SAMA ada
    # sbg kolom terpisah (x1 NAMA < x0 TINDAKAN/KETERANGAN), catat batas
    # KHUSUS utk zona nama SAJA (name_only_x_end) — dipakai HANYA oleh
    # extract_item_code_and_name(), TIDAK mengubah name_x_end (tetap
    # dipakai apa adanya utk batas zona harga oleh fungsi lain).
    _NAMA_ONLY_LABELS = {"NAMA LAYANAN SAP", "NAMA PROSEDUR", "NAMA ITEM",
                         "NAMA LAYAN SAP"}
    # v20: header PDF Kelapa Gading mengetik "NAMA LAYAN" (tanpa "AN"):
    # "NAMA LAYAN SAP" | "NAMA LAYAN HIS" / "NAMA LAYAN". Kolom ke-2 = nama HIS.
    _KETERANGAN_LABELS = {"TINDAKAN", "KETERANGAN", "NAMA LAYAN HIS",
                          "NAMA LAYAN"}
    _nama_only_x1 = None
    _ket_x0 = None
    # v15 FIX (audit lanjutan, hal. 10 "TARIF TINDAKAN MEDIS"): sebagian
    # halaman TIDAK memakai label "TINDAKAN"/"KETERANGAN" utk kolom teks
    # kedua — header "NAMA LAYANAN SAP" malah dicetak DUA KALI (kolom
    # nama biasa + kolom versi SAP/huruf besar, isi teksnya beda kapital-
    # isasi, mis. "Aff CDL" & "AFF CDL", TANPA label kolom yang beda sama
    # sekali). Kumpulkan SEMUA x0 kemunculan label NAMA (bukan cuma yang
    # PERTAMA) — kemunculan KEDUA & seterusnya diperlakukan SAMA seperti
    # "TINDAKAN"/"KETERANGAN" (dibuang dari item_name lewat name_only_
    # x_end di bawah).
    _nama_x0s: list[float] = []
    for _s in all_header_spans:
        _tu = _s.text.strip().upper()
        if _tu in _NAMA_ONLY_LABELS:
            _nama_x0s.append(_s.x0)
            if _nama_only_x1 is None:
                _nama_only_x1 = _s.x1
        if _tu in _KETERANGAN_LABELS and _ket_x0 is None:
            _ket_x0 = _s.x0
    if _ket_x0 is None and len(_nama_x0s) >= 2:
        _second_nama_x0 = sorted(_nama_x0s)[1]
        if _nama_only_x1 is not None and _nama_only_x1 < _second_nama_x0:
            _ket_x0 = _second_nama_x0
    name_only_x_end = 0.0
    if (_nama_only_x1 is not None and _ket_x0 is not None
            and _nama_only_x1 < _ket_x0):
        # v15 FIX: x0 LABEL header "TINDAKAN"/"KETERANGAN" tidak sejajar
        # dgn x0 DATA kolom itu sungguhan (data mulai jauh lebih ke kiri
        # drpd label header-nya, sama persis pola yg sudah ditemukan di
        # name_leading — lihat catatan di sana). Cari x0 TERKECIL di
        # antara span "kedua" pada baris data yang py PERSIS 2 kandidat
        # teks (bukan kode, bukan harga) di zona [code_x_end, name_x_end)
        # — span PERTAMA (x0 lebih kecil) pasti NAMA, span KEDUA (x0
        # lebih besar) pasti TINDAKAN/KETERANGAN — jauh lebih akurat drpd
        # x0 label header.
        _second_col_x0s: list[float] = []
        for _r in rows:
            if _r[0].y0 <= header_y0 + 2:
                continue  # lewati baris header itu sendiri
            _cands = [
                s for s in _r
                if code_x_end - 5 <= s.x0 < name_x_end + 10
                and not is_price_text(s.text)
                and s.text.strip()
                and s.text.strip().upper() not in NON_CLASS_TOKENS
                and not is_mika_item_code(s.text.strip())
            ]
            if len(_cands) >= 2:
                _cands_sorted = sorted(_cands, key=lambda s: s.x0)
                # v20 FIX: kandidat ke-2 harus BENAR-BENAR kolom lain (>25pt
                # di kanan kandidat pertama). Baris hasil merge "kepala nama
                # + item" punya 2 fragmen nama di kolom yg SAMA -> dulu
                # name_only_x_end salah (mis. 84.2) & seluruh halaman rusak.
                _far = [s for s in _cands_sorted[1:]
                        if s.x0 - _cands_sorted[0].x0 > 25]
                if _far:
                    _second_col_x0s.append(_far[0].x0)
        if _second_col_x0s:
            name_only_x_end = min(_second_col_x0s) - 8.0
        else:
            name_only_x_end = _ket_x0 - 10.0

    return ColMap(
        cols=deduped,
        code_x_end=code_x_end,
        name_x_end=name_x_end,
        y_header=header_y0,
        y_header_last_row=y_header_last,
        y_header_end=header_y_end,
        is_golongan=is_golongan,
        golongan_leading=golongan_leading,
        is_dept_grade=is_dept_grade,
        name_leading=name_leading,
        name_leading_x_end=name_leading_x_end,
        name_only_x_end=name_only_x_end,
    )


# ─────────────────────────────────────────────────────────────
# PAGE HEADER DETECTION
# ─────────────────────────────────────────────────────────────

def detect_page_headers(
    rows: list[list[Span]],
    col_map_y_header: float = 9999.0,
) -> list[tuple[float, str]]:
    """
    Deteksi baris judul section (header halaman MIKA).
    Format: "TARIF TINDAKAN POLI PENYAKIT DALAM MITRA KELUARGA SLAWI PER JANUARI 2026"
    → section = "TARIF TINDAKAN POLI PENYAKIT DALAM"

    Banyak halaman MIKA memakai judul TANPA kata "TARIF" di depan (mis.
    "POLI SPESIALIS BEDAH UMUM", "SEWA ALAT MEDIS & GAS MEDIS"). Judul-judul
    ini tidak bisa dikenali lewat regex prefix "TARIF" saja, sehingga section
    lama (dari halaman sebelumnya) tidak pernah ter-update dan "menempel"
    keliru ke banyak halaman berikutnya. Sinyal yang jauh lebih andal: baris
    judul MIKA SELALU diikuti tepat oleh baris "PER <bulan> <tahun>" (boleh
    diselingi baris "MITRA KELUARGA <cabang>") tak lama di bawahnya. Dipakai
    di sini sebagai pengecekan posisi tambahan di luar pengecekan prefix.
    """
    n = len(rows)
    headers: list[tuple[float, str]] = []
    consumed_wrap_idxs: set[int] = set()
    for idx, row in enumerate(rows):
        if idx in consumed_wrap_idxs:
            # Baris ini sudah "dipakai" sebagai lanjutan judul 2-baris milik
            # baris judul SEBELUMNYA (mis. baris ke-2 "PENYAKIT KANDUNGAN"
            # dari judul "PENGGOLONGAN OPERASI KEBIDANAN DAN"). Tanpa skip
            # ini, baris lanjutan tsb ikut diproses lagi sebagai judul
            # section-nya SENDIRI (karena ia sendiri juga diikuti "MITRA
            # KELUARGA .../TAHUN ..." tak lama di bawahnya) → event section
            # baru yang lebih rendah row_y-nya (dan karena itu lebih
            # belakangan diproses di parse_page) MENIMPA judul gabungan yang
            # sudah benar dengan cuma potongan baris ke-2-nya saja.
            continue
        combined = " ".join(s.text.strip() for s in row).strip()
        if not combined:
            continue
        if any(is_price_text(s.text) for s in row):
            continue
        is_bold_row = any(s.bold for s in row)
        row_y = row[0].y0

        # Skip header kolom. v18 FIX (audit Kelapa Gading, hal. 5 "TARIF
        # BIAYA ADMINISTRASI"): guard token-kelas ini ASALNYA dimaksudkan
        # utk membuang baris header kolom harga combo (mis. "KELAS I
        # KELAS II KELAS III"), TAPI beberapa judul section SUNGGUHAN
        # kebetulan py ≥2 KATA yang JUGA terdaftar di MIKA_CLASS_TOKENS
        # utk konteks LAIN (mis. "TARIF" sendiri, krn dipakai jg sbg label
        # kolom "TARIF (RP)" cabang lain; "BIAYA", dari label kolom
        # "BIAYA ADMINISTRASI" cabang lain) — "TARIF BIAYA ADMINISTRASI"
        # py PERSIS 2 kata begini (TARIF+BIAYA) shg ikut ter-skip TOTAL,
        # section pertama dokumen ini (hal. 5) gagal terdeteksi &
        # mewarisi section PALSU dari sisa DAFTAR ISI/LAMPIRAN sebelumnya.
        # FIX: baris yang SUDAH cocok pola judul "TARIF <apapun>" (prefix
        # match, sinyal jauh lebih kuat & spesifik drpd sekadar hitung
        # token) tidak pernah dianggap header kolom oleh guard ini, apapun
        # kata-kata lain di dalamnya — header kolom kelas harga combo
        # TIDAK PERNAH diawali kata "TARIF" diikuti spasi+teks lain di
        # dokumen manapun yang jadi acuan (kalaupun ada kolom bernama
        # persis "TARIF", ia SELALU berdiri sendiri 1 kata, tidak pernah
        # diikuti kata lain dalam span/baris yg sama).
        texts_up = [s.text.strip().upper() for s in row]
        if (sum(1 for t in texts_up if t in MIKA_CLASS_TOKENS) >= 2
                and not _PAGE_HEADER_RE.match(combined)):
            continue

        # Baris ini sendiri adalah baris "MITRA KELUARGA ..." atau "PER ...
        # <tahun>" → bukan judul, jangan pernah diproses sebagai section.
        # v8: baris tahun polos berdiri sendiri ("2026") juga bukan judul.
        # v13: begitu juga baris pertama judul halaman varian Kenjeran
        # ("TARIF MITRA KELUARGA KENJERAN") — lihat catatan
        # _TARIF_BRANCH_ONLY_RE di atas.
        if (is_mitra_keluarga_title_line(combined) or _PER_DATE_LINE_RE.match(combined)
                or _TAHUN_LINE_RE.match(combined) or _BARE_YEAR_LINE_RE.match(combined)
                or _TARIF_BRANCH_ONLY_RE.match(combined)):
            continue

        is_title_by_prefix = bool(_PAGE_HEADER_RE.match(combined))
        # v8: judul dgn tahun nempel di baris yang SAMA (mis. "Administrasi

        # 2026", "Laboratorium 2026") — lihat catatan panjang di
        # _TITLE_TRAILING_YEAR_RE.
        is_title_by_trailing_year = (
            row_y < col_map_y_header and bool(_TITLE_TRAILING_YEAR_RE.match(combined))
        )

        is_title_by_position = False
        title_wrap_parts: list[str] = []

        # v13: sinyal posisi MUNDUR khusus varian Kenjeran (lihat catatan
        # panjang di _TARIF_BRANCH_ONLY_RE), dicek SEBELUM pencarian
        # wrap-continuation maju di bawah. HARUS dicek duluan (bukan
        # setelah forward loop) supaya forward loop bisa di-skip total
        # kalau sinyal mundur sudah ketemu — baris berikutnya di halaman
        # berpola Kenjeran SELALU baris pertama header kolom harga
        # multi-baris (mis. "I, ISOLASI"), yang tanpa guard ini ikut
        # ke-slurp forward loop jadi "lanjutan judul" palsu (mis.
        # "ADMINISTRASI I, ISOLASI") — sama persis dgn masalah yang
        # sudah dicegah guard trailing-year di bawah utk varian lain.
        is_title_by_preceding_date = False
        if row_y < col_map_y_header and not is_title_by_trailing_year:
            back = idx - 1
            while back >= 0 and back not in consumed_wrap_idxs:
                brow = rows[back]
                bcombined = " ".join(s.text.strip() for s in brow).strip()
                if not bcombined:
                    back -= 1
                    continue
                break
            if (back >= 0 and back not in consumed_wrap_idxs
                    and (_TAHUN_LINE_RE.match(bcombined) or _PER_DATE_LINE_RE.match(bcombined))):
                back2 = back - 1
                while back2 >= 0:
                    b2row = rows[back2]
                    b2combined = " ".join(s.text.strip() for s in b2row).strip()
                    if not b2combined:
                        back2 -= 1
                        continue
                    break
                if (back2 >= 0
                        and (_TARIF_BRANCH_ONLY_RE.match(b2combined)
                             or is_mitra_keluarga_title_line(b2combined))):
                    is_title_by_preceding_date = True

        # v8: kalau baris ini SENDIRI sudah judul lengkap (tahun nempel di
        # baris yang sama), jangan jalankan pencarian wrap-continuation ke
        # baris berikutnya sama sekali — baris berikutnya di halaman
        # berpola begini SELALU baris pertama header kolom harga (mis.
        # "ICU, ICCU, NICU, NINT,"), yang tanpa guard ini ikut ke-slurp
        # sbg "lanjutan judul 2-baris" (lolos heuristik isupper()+tanpa
        # kode/harga) → judul jadi rusak, mis. "Radiologi 2026 ICU, ICCU,
        # NICU, NINT,". v13: guard yang sama juga berlaku kalau sinyal
        # mundur Kenjeran sudah ketemu (is_title_by_preceding_date).
        if row_y < col_map_y_header and not is_title_by_trailing_year and not is_title_by_preceding_date:
            prev_y = row_y
            # v17 FIX: batas x0 utk kandidat lanjutan judul 2-baris. Judul
            # asli SELALU rata kiri (x0 kecil, dekat margin halaman) —
            # fragmen baris PERTAMA header kolom harga combo yang wrap
            # multi-baris (mis. "ICU, ICCU, NICU," atau "UTAMA, KELAS 1,")
            # posisinya jauh di KANAN (sejajar kolom harga, x0 tengah/
            # kanan halaman), TAPI teksnya kebetulan lolos semua guard
            # token-kelas di bawah (cek EXACT match token tunggal, bukan
            # cek "mengandung kata kelas" — "ICU, ICCU, NICU," sbg SATU
            # string gabungan tidak pernah persis sama dgn token "ICU"
            # saja) sehingga ikut ke-slurp jadi "lanjutan judul" palsu.
            # Ditemukan mencemari section di >2.700 dari 4.878 item (>55%)
            # di seluruh dokumen Pondok Tjandra. FIX: lanjutan judul yang
            # SAH x0-nya harus dekat dgn x0 judul baris pertama (rata kiri
            # sama); kalau jauh ke kanan, itu pasti fragmen kolom harga,
            # bukan judul — hentikan pencarian di titik itu.
            _title_x0 = min((s.x0 for s in row), default=0.0)
            for nxt in range(idx + 1, min(idx + 6, n)):
                nrow = rows[nxt]
                ncombined = " ".join(s.text.strip() for s in nrow).strip()
                ny = nrow[0].y0
                _n_x0 = min((s.x0 for s in nrow), default=0.0)
                if _n_x0 > _title_x0 + 100:
                    break
                # Gap dihitung dari BARIS SEBELUMNYA (rolling), bukan dari
                # baris judul asli — supaya judul 2-baris (mis. "PENGGOLONGAN
                # OPERASI KEBIDANAN DAN" / "PENYAKIT KANDUNGAN") atau variasi
                # jarak antar-baris antar-template halaman (ukuran font beda
                # per section) tidak memutus pencarian sebelum sempat sampai
                # ke baris tanggal/"TAHUN <tahun>"-nya.
                if ny - prev_y > 25:
                    break
                prev_y = ny
                if (_PER_DATE_LINE_RE.match(ncombined) or _TAHUN_LINE_RE.match(ncombined)
                        or _BARE_YEAR_LINE_RE.match(ncombined)):
                    is_title_by_position = True
                    break
                # v12 FIX: varian PDF (mis. Tegal) yang mencetak nama
                # cabang & tanggal berlaku sbg SATU baris fisik ("MITRA
                # KELUARGA TEGAL PER JANUARI 2026") — beda dari varian
                # lain yang baris tanggalnya berdiri sendiri terpisah di
                # baris ke-3. Kalau baris ini SUDAH memuat "PER ...
                # <tahun>"-nya sendiri, itu SUDAH CUKUP sbg sinyal posisi
                # (baris judul MIKA asli SELALU diikuti langsung oleh
                # baris cabang+tanggal ini) — tidak perlu menunggu baris
                # ke-3 terpisah yang TIDAK ADA di varian PDF ini. Tanpa
                # fix ini, halaman berjudul yang tidak diawali kata
                # "TARIF" (mis. "FASILITAS & TARIF KAMAR PERAWATAN", hal.
                # 3-4) tidak pernah terdeteksi sbg section baru sama
                # sekali → section-nya tetap kosong ("") utk SEMUA
                # item di halaman itu.
                if _MITRA_KELUARGA_WITH_DATE_RE.match(ncombined):
                    is_title_by_position = True
                    break
                if is_mitra_keluarga_title_line(ncombined):
                    # baris "MITRA KELUARGA <cabang>" di antara judul dan
                    # baris tanggal → lanjut cari baris tanggalnya
                    continue
                # v18 FIX BESAR: baris KODE DEPARTEMEN TUNGGAL (mis.
                # "PRWT000000", "OBGD010000", "RKM0000000") SELALU
                # tercetak PERSIS di antara judul halaman & baris tanggal
                # "PER ..." di dokumen ini (pola 3-baris: judul / kode /
                # tanggal) — TANPA exception ini, baris kode ini memutus
                # rantai pencarian maju (bukan baris tanggal, bukan "MITRA
                # KELUARGA ...", dan eksplisit DIKECUALIKAN dari kandidat
                # wrap-continuation krn py kode) SEBELUM sempat mencapai
                # baris tanggal sungguhan → is_title_by_position gagal utk
                # SEMUA judul halaman yang tidak diawali kata "TARIF"
                # (mayoritas section dokumen ini, mis. "TINDAKAN PERAWAT",
                # "Penggolongan Operasi Obsgyn", dst). WORSE: loop utama
                # detect_page_headers() lalu mengevaluasi baris kode itu
                # SENDIRI sbg kandidat baru pada iterasi berikutnya — dari
                # sudut pandangnya sendiri baris tanggal PERSIS di bawahnya
                # → is_title_by_position jadi TRUE untuk KODE itu sendiri,
                # sehingga KODE (bukan judul manusiawi) yang tersimpan sbg
                # section (mis. section="PRWT000000" alih2 "TINDAKAN
                # PERAWAT"). FIX: lewati baris kode tunggal ini (jangan
                # dianggap bagian teks judul, cukup lanjutkan pencarian ke
                # baris tanggal berikutnya) DAN tandai consumed supaya
                # loop utama tidak lagi mengevaluasinya sbg kandidat judul
                # terpisah.
                if len(nrow) == 1 and is_mika_item_code(nrow[0].text.strip()):
                    consumed_wrap_idxs.add(nxt)
                    continue
                # v18 FIX (audit Kelapa Gading, hal. 33 "TINDAKAN POLI
                # FISIOTERAPI & PAKET MODALITAS"): varian baris kode
                # GABUNGAN 2 kode sekaligus (mis. "RHBD010000" + "&
                # PKTE010000" — section ini dipakai bersama utk 2
                # departemen kode berbeda) — pola yang SAMA sifatnya dgn
                # baris kode tunggal di atas (harus dilewati, bukan
                # dianggap teks judul), tapi tidak lolos cek `len(nrow)
                # == 1` krn kodenya terpecah jadi 2+ span/token. Sinyal
                # yang sama presisinya: SETELAH tanda penghubung murni
                # ("&", ",", "/") dibuang, SEMUA token tersisa di baris
                # ini adalah kode item MIKA yang sah — tidak ada teks
                # lain apapun.
                _nrow_tokens = [
                    tok.strip("&,/")
                    for s in nrow for tok in s.text.strip().split()
                ]
                _nrow_tokens = [t for t in _nrow_tokens if t]
                if _nrow_tokens and all(is_mika_item_code(t) for t in _nrow_tokens):
                    consumed_wrap_idxs.add(nxt)
                    continue
                # Baris judul yang wrap ke baris ke-2 (mis. "PENGGOLONGAN
                # OPERASI KEBIDANAN DAN" → "PENYAKIT KANDUNGAN"): tetap
                # lanjutkan pencarian selama baris ini sendiri BUKAN header
                # kolom/harga (baris judul wrap selalu huruf kapital semua,
                # pendek, tanpa kode item/harga).
                ntexts_up = [s.text.strip().upper() for s in nrow]
                if (ncombined and ncombined.isupper()
                        and not any(is_price_text(s.text) for s in nrow)
                        and not any(t in MIKA_CLASS_TOKENS for t in ntexts_up)
                        and not any(is_mika_item_code(s.text.strip()) for s in nrow)):
                    title_wrap_parts.append(ncombined)
                    consumed_wrap_idxs.add(nxt)
                    continue
                # Baris lain yang tak terkait → hentikan pencarian
                break

        if (is_title_by_prefix or is_title_by_position or is_title_by_trailing_year
                or is_title_by_preceding_date):
            # PENTING: syarat posisi (row_y < col_map_y_header) WAJIB di
            # sini, tidak boleh "dilewati" hanya karena baris bold
            # (is_bold_row). Sebelumnya "is_bold_row OR row_y <
            # col_map_y_header" membuat sub-header DI DALAM tabel yang
            # kebetulan bold DAN kebetulan berawalan "TARIF" (mis. "TARIF
            # TINDAKAN MEDIS KHUSUS" tepat di bawah tabel "TARIF TINDAKAN
            # MEDIS", hal. 14 PDF Sidoarjo) ikut lolos jadi section baru
            # walau posisinya jelas di BAWAH baris header kolom — menimpa
            # section asli halaman dan bikin sales_item_type item-item di
            # bawahnya kosong. Judul section MIKA yang sah SELALU tercetak
            # di atas tabel (di atas col_map_y_header); kalau ada baris
            # bold berawalan "TARIF" tapi posisinya di bawah itu, ia adalah
            # sub-header di dalam tabel, bukan judul section baru.
            if row_y < col_map_y_header:
                full_title = " ".join([combined] + title_wrap_parts).strip()
                cleaned = clean_section_title(full_title)
                headers.append((row_y, cleaned))

    # v20 FIX: baris judul yg tepat DI ATAS judul terdeteksi (bold, tanpa
    # kode/harga, <=16pt) tapi tidak lolos deteksi karena baris ke-2 bukan
    # huruf kapital (hal. 24: "TINDAKAN POLI PENYAKIT DALAM" + nama dokter;
    # hal. 10: "TARIF KONSULTASI DOKTER SPESIALIS" + "TARIF KHUSUS").
    _hdr_fixed: list[tuple[float, str]] = []
    for _y, _t in headers:
        _idx = next((k for k, r in enumerate(rows) if abs(r[0].y0 - _y) < 0.05), None)
        if _idx is not None and _idx > 0:
            _pr = rows[_idx - 1]
            _pt = " ".join(s.text.strip() for s in _pr).strip()
            _pt = re.sub(r"\s+", " ", _pt)
            if (_pt and any(s.bold for s in _pr) and _pr[0].y0 > 40
                    and 0 < _y - _pr[0].y0 <= 16.0
                    and not any(is_price_text(s.text) for s in _pr)
                    and not any(is_mika_item_code(s.text.strip()) for s in _pr)
                    and not _PER_DATE_LINE_RE.match(_pt)
                    and not re.fullmatch(r"\d{1,4}", _pt)
                    and not any(_pr[0].y0 == hy for hy, _ in headers)
                    and not any(s.text.strip().upper() in MIKA_CLASS_TOKENS for s in _pr)
                    and len(_pt) >= 6):
                _hdr_fixed.append((_pr[0].y0, clean_section_title(_pt)))
        _hdr_fixed.append((_y, _t))
    headers = _hdr_fixed

    # v20 FIX: judul 2 baris yg baris ke-2 BUKAN huruf kapital semua (nama
    # dokter, mis. hal. 24 "Prof. Dr. Dante ...", hal. 93 "Dr. Andito ...",
    # hal. 101) atau diawali kata "TARIF" (hal. 10) sebelumnya jadi judul
    # TERPISAH & judul induk hilang. Gabungkan judul yang berurutan rapat.
    _merged: list[tuple[float, str]] = []
    for _y, _t in headers:
        if _merged and 0 < _y - _merged[-1][0] <= 16.0 and _t and _merged[-1][1]:
            _merged[-1] = (_y, _merged[-1][1] + " - " + _t)
        else:
            _merged.append((_y, _t))
    headers = _merged

    return headers


# ─────────────────────────────────────────────────────────────
# ROW CLASSIFICATION
# ─────────────────────────────────────────────────────────────

_BARE_SMALL_NUM_RE = re.compile(r"^\d{1,3}$")


def _is_price_span(s: Span, col_map: ColMap) -> bool:
    """
    v8 FIX: True jika span ini adalah NILAI KOLOM HARGA (Rupiah) — dipakai
    utk klasifikasi baris (header vs data) dan (lewat assign_prices_mika)
    utk pengisian nilainya.

    is_price_text() semata (format "1.234.000" atau angka mentah 4-10
    digit) TIDAK mengenali harga barang/alkes MURAH yang dicetak TANPA
    pemisah ribuan sama sekali karena nilainya < Rp 1.000 (mis. "300",
    "50" — ditemukan di banyak halaman alat/alkes/reagen). Formatnya
    sendiri IDENTIK dengan nomor urut baris ("No") atau bagian dari kode
    item, jadi satu-satunya pembeda yang aman adalah POSISI: hanya span
    yang sudah masuk zona kolom harga (x0 >= name_x_end - 60, sama persis
    dengan margin yang dipakai assign_prices_mika/is_data_row_mika utk
    angka besar) yang dianggap harga.

    Tanpa fix ini, baris data semacam ini (mis. kode "FRM0300339" nama
    "(*) Hypafix Transparent 10 cm x 10 m" harga 300 di 6 kolom) sama
    sekali tidak dikenali punya harga → salah tertangkap sebagai
    sales_item_type baru → MENIMPA current_type utk SEMUA item berikutnya
    di halaman itu sampai sub-header sungguhan ditemukan lagi (atau
    sampai akhir halaman kalau tidak ada).
    """
    txt = s.text.strip()
    if is_price_text(txt):
        return True
    if _BARE_SMALL_NUM_RE.fullmatch(txt) and s.x0 >= col_map.name_x_end - 60:
        return True
    return False


def is_section_header_mika(row: list[Span], col_map: ColMap) -> bool:
    """
    Baris section/sub-header (sales_item_type) MIKA.

    Catatan penting: flag bold PDF pada dokumen ini TIDAK konsisten dipakai
    (banyak baris sub-header, termasuk yang berkode seperti
    "CATA010001 Angiografi Koroner", ternyata tidak ber-flag bold sama
    sekali). Jadi ciri utamanya BUKAN bold, melainkan: berada di dalam
    kolom tabel, boleh punya atau tidak item code, TAPI PASTI TIDAK
    punya nilai kelas harga (harga) sama sekali.

    Supaya baris ini tidak "menelan" baris lanjutan nama item yang wrap
    ke baris berikutnya (mis. lanjutan nama yang diawali huruf kecil,
    "(", atau "-"), maupun baris footnote/catatan di bawah tabel, baris
    tanpa kode & tanpa bold HANYA dianggap sub-header jika terlihat
    seperti label kategori baru (diawali huruf kapital).
    """
    if any(_is_price_span(s, col_map) for s in row):
        return False
    # Halaman tabel GOLONGAN (lihat ColMap.is_golongan): nilai selnya berupa
    # label teks ("Kecil"/"Sedang 1"/dst), bukan Rp, jadi tidak lolos
    # is_price_text di atas — perlakukan baris begini sebagai baris data juga
    # (bukan sub-header), sama seperti baris berharga Rp biasa.
    if col_map.is_golongan and any(is_golongan_text(s.text) for s in row):
        return False
    # Baris yang harga-nya gagal ter-pecah jadi span terpisah (mis. nama
    # item panjang menyatu dengan semua angka harga dalam SATU span PDF,
    # sehingga tidak lolos is_price_text di atas) tetap mengandung 2+ pola
    # angka beruntun (mis. "1,267,000") — anggap sebagai baris berharga
    # juga supaya tidak salah tertangkap jadi sales_item_type.
    if any(len(re.findall(r"\d{1,3}(?:[.,]\d{3})+", s.text)) >= 2 for s in row):
        return False
    # Baris hanya berisi kelas kamar token (= baris header kolom) → skip
    texts_up = [s.text.strip().upper() for s in row]
    if sum(1 for t in texts_up if t in MIKA_CLASS_TOKENS) >= 2:
        return False

    combined = " ".join(s.text.strip() for s in sorted(row, key=lambda s: s.x0)).strip()
    if not combined:
        return False
    # Footnote / catatan kaki / bullet fasilitas → bukan sub-header
    if _looks_like_facility_note(combined):
        return False
    if _LETTERED_NOTE_RE.match(combined) or _FOOTNOTE_KEYWORD_RE.match(combined):
        return False
    # Watermark "CONTROLLED COPY" atau nomor halaman berdiri sendiri
    if "CONTROLLED COPY" in combined.upper():
        return False
    if re.fullmatch(r"\d{1,4}", combined):
        return False

    has_code = any(
        s.x0 < col_map.code_x_end + 10 and is_mika_item_code(s.text.strip())
        for s in row
    )
    is_bold_row = any(s.bold for s in row)
    if has_code or is_bold_row:
        return True

    # Tanpa kode & tanpa bold: hanya anggap sub-header jika diawali huruf
    # kapital (bukan lanjutan nama item yang wrap, yang biasanya diawali
    # huruf kecil / "(" / "-").
    first_c = combined[0]
    if first_c.islower() or first_c in "(-":
        return False
    return True


def is_mitra_keluarga_title_line(combined: str) -> bool:
    """True jika baris adalah baris ke-2 judul halaman: 'MITRA KELUARGA ... PER ... 2026'."""
    return bool(_MITRA_KELUARGA_LINE_RE.match(combined.strip()))


def is_orphan_code_row(row: list[Span], col_map: ColMap) -> Optional[str]:
    """
    True (mengembalikan kode-nya) jika baris ini HANYA berisi SATU kode
    item MIKA yang sah, tanpa teks lain apapun (tanpa nama, tanpa harga).

    Konteks: di sejumlah tabel MIKA (mis. hal. 9 "TARIF JASA VISIT/
    KONSULTASI DOKTER", hal. 68 "TARIF ESWL"), satu sel KODE SAP di-merge
    (rowspan) mencakup 2 baris NAMA LAYANAN sekaligus (mis. kode
    "KONA000001" berlaku untuk "Klinik Dokter Spesialis" MAUPUN "Klinik
    Dokter Sub Spesialis" di bawahnya). PDF mencetak teks kode itu
    VERTICALLY CENTERED di sel gabungan — persis di TENGAH antara y0 kedua
    baris nama, BUKAN sejajar dengan salah satunya. Karena jaraknya ke
    kedua baris tetangga (≈4.6px) sedikit melebihi toleransi
    pengelompokan baris group_into_rows() (y_tol=4.0px), kode ini SELALU
    membentuk baris sendiri ("orphan"), terpisah dari nama manapun.

    BUG BESAR v6.1: baris orphan begini lolos ke is_section_header_mika()
    (True, karena ada kode tanpa harga) lalu ke is_sales_item_type_with_
    code() — yang GAGAL mengenalinya sebagai "kode + nama type" (karena
    tidak ada teks nama sama sekali, cuma kode sendirian) sehingga
    fallback ke cabang "combined = teks kode itu sendiri" DIPERLAKUKAN
    SEBAGAI SALES_ITEM_TYPE BARU — merusak current_type (contoh nyata:
    "Jasa Konsul Rawat Jalan" tertimpa jadi "Jasa Konsul Rawat Jalan
    KONA000001", atau kode berikutnya "KONA000015" bahkan MENIMPA TOTAL
    jadi cuma "KONA000015" tanpa sisa teks aslinya) — SEKALIGUS kode
    aslinya tidak pernah terpakai sebagai item_code untuk item manapun.

    Fungsi ini mendeteksi pola tsb SEBELUM baris sempat diproses jalur
    section/sub-header, supaya bisa ditangani khusus: kode-nya di-assign
    ke item sebelum & sesudahnya (lihat pemakaian di parse_page()), TANPA
    menyentuh current_type/current_section sama sekali.
    """
    texts = [s.text.strip() for s in row if s.text.strip()]
    if len(texts) != 1:
        return None
    only_text = texts[0]
    if not is_mika_item_code(only_text):
        return None
    return only_text.upper()


def _resolve_orphan_codes(
    items: list["TariffItem"],
    item_row_y: list[float],
    orphan_events: list[tuple[float, str, str]],
    max_dist: float = 130.0,
) -> None:
    """
    Resolusi akhir kode dari baris "orphan" (lihat is_orphan_code_row()),
    dijalankan SEKALI setelah SELURUH baris halaman selesai diproses.

    Kenapa post-hoc (bukan langsung saat baris orphan ditemukan): jumlah
    baris nama yang dicakup satu sel KODE SAP ber-rowspan TIDAK BISA
    dipastikan dari teks semata saat itu juga — bisa 2 baris (mis. hal. 9
    "TARIF JASA VISIT/KONSULTASI DOKTER": "KONA000001" utk "Klinik Dokter
    Spesialis" + "...Sub Spesialis", lalu "KONA000002" utk pasangan
    berikutnya, TANPA jeda kode/sub-header lain di antaranya) ATAUPUN
    lebih (mis. hal. 68 "TARIF ESWL": "RUAB010004" utk SEMUA 4 baris
    "SEWA RUANG" sekaligus, diverifikasi visual lewat render halaman).
    Percobaan awal (assign langsung + propagasi maju/mundur saat itu
    juga) SELALU salah di salah satu dari 2 pola ini — assign maju/mundur
    yang cukup luas utk kasus 4-baris akan "bocor" melewati batas
    pasangan 2-baris yang berdekatan, sementara pembatasan ketat yang pas
    utk kasus 2-baris gagal mencakup kasus 4-baris.

    Aturan final (jauh lebih andal karena punya info LENGKAP satu
    halaman): setiap item TANPA kode sendiri "diadopsi" oleh kode orphan
    TERDEKAT (jarak y0 baris) YANG SALES_ITEM_TYPE-NYA SAMA — natural
    karena baris orphan selalu tercetak PERSIS di tengah-tengah sel
    rowspan-nya (equidistant dari baris nama pertama & terakhir yang
    dicakupnya), sehingga baris nama manapun akan selalu lebih dekat ke
    orphan code MILIKNYA SENDIRI ketimbang orphan code pasangan/blok lain
    di sekitarnya — brp pun jumlah baris yang dicakup rowspan-nya. Syarat
    sales_item_type sama adalah pengaman tambahan supaya tidak "menyeberang"
    ke blok lain yang kebetulan berdekatan secara y tapi beda kategori.
    max_dist adalah pengaman terakhir (tolak assignment kalau jaraknya
    tidak masuk akal) supaya tidak salah assign kalau ternyata TIDAK ADA
    orphan code yang benar-benar relevan untuk item tsb.

    v9 FIX: max_dist dinaikkan dari 60px → 130px. Sebabnya: hal. 44 PDF
    Bekasi ("TARIF JASA VISIT/KONSULTASI DOKTER") memakai pola rowspan
    JAUH LEBIH BESAR dari yang pernah ditemui sebelumnya — SATU kode
    ("KOND000001") berlaku utk seluruh BLOK 9 baris kelas kamar sekaligus
    (SUITE/EXECUTIVE/I,ISOLASI/II/III/ICU/INT/NICU/PERINA), dan kode itu
    dicetak DI ATAS blok (bukan di tengah), sehingga baris PALING BAWAH
    blok bisa berjarak ~100px dari kodenya — jauh melebihi cutoff lama
    60px → 8 dari 9 item per blok (16 dari 18 di 2 blok halaman ini) SAMA
    SEKALI TIDAK dapat item_code. Nilai 130px dipilih supaya tetap
    mencakup pola ini, tapi masih jauh di bawah jarak ke BLOK BERIKUTNYA
    (kode + 9 baris blok lain, ≈150px+) sehingga tidak berisiko "menyeberang"
    salah assign ke blok tetangga — algoritma nearest-distance akan tetap
    memilih kode blok yang benar-benar terdekat untuk tiap baris.
    """
    if not orphan_events:
        return
    for i, item in enumerate(items):
        if item.item_code:
            continue
        best_dist: Optional[float] = None
        best_code: Optional[str] = None
        for ev_y, ev_code, ev_type in orphan_events:
            if ev_type != item.sales_item_type:
                continue
            d = abs(item_row_y[i] - ev_y)
            if best_dist is None or d < best_dist:
                best_dist, best_code = d, ev_code
        if best_code is not None and best_dist is not None and best_dist <= max_dist:
            item.item_code = best_code


# v9: kata kelas ICU-family yang HARUS cocok EXACT per bagian (dipisah "/"),
# beda dari _is_icu_related() yang sengaja longgar (cukup salah satu KATA
# muncul di mana saja, dipakai utk deteksi header kolom kombo). Di sini kita
# perlu validasi SELURUH teks adalah label kelas murni (bukan cuma
# "mengandung" kata ICU/INT/dst — mis. "Dr. ICU Intensive" TIDAK BOLEH lolos
# sebagai bare kelas label walau mengandung kata "ICU").
_ICU_EXACT_WORDS_V9 = {"ICU", "ICCU", "HCU", "NICU", "PICU", "IMC", "INT",
                       "PERINA", "ISOLASI"}


def _is_bare_kelas_label(text: str) -> bool:
    """True jika `text` PERSIS SELURUHNYA adalah label kelas kamar murni
    (mis. "SUITE", "III", "I/ISOLASI") — bukan cuma nama item yang
    KEBETULAN mengandung kata kelas (mis. "Dr. ICU Intensive")."""
    t = text.strip().upper()
    if not t:
        return False
    if t in MIKA_CLASS_TOKENS:
        return True
    parts = [p.strip() for p in t.split("/") if p.strip()]
    if len(parts) >= 2:
        return all(p in MIKA_CLASS_TOKENS or p in _ICU_EXACT_WORDS_V9 for p in parts)
    return False


def _fix_rowspan_dept_kelas_blocks(items: list["TariffItem"]) -> None:
    """
    v9 FIX: hal. 44 PDF Bekasi ("TARIF JASA VISIT/KONSULTASI DOKTER") pakai
    layout kolom tunggal KODE SAP/NAMA LAYANAN SAP/KELAS/HARGA di mana SATU
    kode (mis. "KOND000001") + SATU label departemen (mis. "Spesialis")
    berlaku utk BLOK 9 baris kelas kamar sekaligus (SUITE/EXECUTIVE/
    I,ISOLASI/II/III/ICU/INT/NICU/PERINA). PDF mencetak kode+label itu
    VERTICALLY CENTERED persis di baris kelas kamar yang ada di TENGAH blok
    (bukan di baris pertama), sehingga group_into_rows() menyatukannya jadi
    SATU baris fisik dengan baris kelas-tengah tsb — item_code cuma
    menempel di 1 dari 9 baris blok (8 lainnya kosong), dan label
    departemen ikut nyasar jadi bagian item_name baris tengah itu saja
    (mis. "Spesialis III" alih-alih "III").

    Deteksi & perbaikan (post-process, dijalankan SETELAH seluruh dokumen
    diparse): cari item yang PUNYA item_code TAPI item_name-nya berupa
    "<label departemen> <label kelas murni>" (mis. "Spesialis III") DAN
    setidaknya satu tetangga langsung (item sebelum/sesudah, sama
    page+section) adalah baris kelas TANPA kode (mis. "II", "ICU") —
    syarat tetangga ini mencegah salah tangkap nama item asli yang
    KEBETULAN berpola serupa tapi BUKAN bagian rowspan blok (mis. "Dr. ICU
    Intensive" tidak part of block karena tetangganya bukan bare label
    kelas TANPA kode). Kode & label departemen lalu disebar ke SELURUH
    baris kelas kosong yang berdekatan (mundur & maju) sampai blok
    berakhir (item berkode lain / item yang bukan label kelas murni).
    Label departemen dipindah dari item_name ke sales_item_type (mis.
    "Jasa Visit Rawat Inap" → "Jasa Visit Rawat Inap - Spesialis") supaya
    item_name tetap murni label kelas kamar di SEMUA baris blok, konsisten
    dgn tetangganya.
    """
    for idx, it in enumerate(items):
        if not it.item_code:
            continue
        name = it.item_name.strip()
        if " " not in name:
            continue
        dept, kelas = name.split(" ", 1)
        dept = dept.strip()
        kelas = kelas.strip()
        if not dept or not _is_bare_kelas_label(kelas) or _is_bare_kelas_label(dept):
            continue

        def _is_block_neighbor(j: int) -> bool:
            if j < 0 or j >= len(items):
                return False
            nb = items[j]
            return (nb.page == it.page and nb.section == it.section
                    and not nb.item_code
                    and _is_bare_kelas_label(nb.item_name.strip()))

        if not (_is_block_neighbor(idx - 1) or _is_block_neighbor(idx + 1)):
            continue

        block_code = it.item_code
        it.item_name = kelas
        it.sales_item_type = (f"{it.sales_item_type} - {dept}".strip(" -")
                               if it.sales_item_type else dept)

        for step in (-1, 1):
            j = idx + step
            while _is_block_neighbor(j):
                nb = items[j]
                nb.item_code = block_code
                nb.sales_item_type = (f"{nb.sales_item_type} - {dept}".strip(" -")
                                       if nb.sales_item_type else dept)
                j += step


# v8: penanda sementara sales_item_type utk item dari tabel "Jasa Dokter
# Operasi" (ColMap.is_dept_grade) yang nama Department-nya belum
# ter-resolusi — diganti nama Department sesungguhnya oleh
# _resolve_dept_names() setelah seluruh baris halaman diproses.
_DEPT_GRADE_PENDING = "\x00DEPT_GRADE_PENDING\x00"
# v17: penanda sementara utk item dari tabel "golongan block" (ColMap.
# sap_is_golongan_block, mis. "OPRD990001 (Jasa Dokter Operaror)") —
# item_code sungguhan baru diketahui belakangan lewat resolusi fragmen
# KODE SAP yg dikumpulkan sepanjang blok section yg sama. Lihat
# _resolve_sap_golongan_blocks().
_SAP_GOLONGAN_PENDING = "\x00SAP_GOLONGAN_PENDING\x00"


def _record_dept_event(
    dept_events: list[tuple[float, str]], row_y: float, text: str,
    merge_gap: float = 15.0,
) -> None:
    """
    v8: tambahkan event nama Department baru, MENGGABUNG ke event
    TERAKHIR kalau jaraknya sangat dekat (<= merge_gap px) — nama
    Department yang dicetak 2 baris (mis. "BEDAH THORAX KARDIO " di baris
    pertama, "VASKULER" di baris ke-2, hal. 88) kalau tidak digabung akan
    tercatat sbg 2 EVENT DEPARTEMEN TERPISAH, membuat baris2 Grade di
    blok itu terpecah dapat nama Department yg salah/terpotong (sebagian
    "BEDAH THORAX KARDIO" sebagian "VASKULER") alih2 satu nama utuh
    "BEDAH THORAX KARDIO VASKULER".
    """
    if dept_events and (row_y - dept_events[-1][0]) <= merge_gap:
        prev_y, prev_text = dept_events[-1]
        dept_events[-1] = (prev_y, f"{prev_text} {text}".strip())
    else:
        dept_events.append((row_y, text))


def _resolve_dept_names(
    items: list["TariffItem"],
    item_row_y: list[float],
    dept_pending_idx: list[int],
    dept_events: list[tuple[float, str]],
    inherited_dept_name: str = "",
    y_tol: float = 3.0,
) -> tuple[str, list["TariffItem"]]:
    """
    Resolusi akhir nama Department utk tabel "Jasa Dokter Operasi" (hal.
    86-89), dijalankan SEKALI setelah SELURUH baris halaman selesai
    diproses.

    Mengembalikan (last_resolved_name, pending_trailing_items):
    - last_resolved_name: nama Department segmen TERAKHIR yg berhasil
      di-resolve di halaman ini (utk inherited_dept_name halaman
      berikutnya, kalau segmen PERTAMA halaman itu nanti juga gagal
      match).
    - pending_trailing_items: daftar TariffItem (objek, BUKAN salinan)
      dari segmen TERAKHIR yg TIDAK berhasil di-resolve sama sekali di
      halaman ini (blok Department-nya bersambung ke halaman berikutnya
      TANPA nama-nya sendiri tercetak di halaman ini) — dibiarkan
      TIDAK diubah (sales_item_type masih _DEPT_GRADE_PENDING, item_name
      masih teks Grade murni). Pemanggil (parse_pdf) WAJIB menambal
      objek2 ini begitu halaman berikutnya berhasil me-resolve segmen
      PERTAMA-nya sendiri — lihat pemakaian di parse_pdf().

    v8: metode UTAMA adalah SEGMENTASI berbasis nomor urut Grade ("1
    Kecil", "2 Sedang 1", ..., "10 Khusus 3", lalu balik ke "1 Kecil"
    utk blok berikutnya). Pola tabel ini SELALU begitu: satu Department
    = satu deret nomor Grade naik (boleh melompat, mis. 1,2,5,8), dan
    Department BERIKUTNYA selalu RESTART dari nomor yg lebih kecil dari
    nomor tertinggi blok sebelumnya ("NON GRADE" tanpa nomor dianggap
    kelanjutan blok yg sedang berjalan, bukan penanda blok baru).

    Tiap segmen diberi nama lewat CONTAINMENT: event nama Department
    (dept_events) dicocokkan ke segmen yg RENTANG-Y-nya (y baris pertama
    s/d y baris terakhir segmen itu) MEMUAT posisi-y event tsb — bukan
    lewat "jarak-ke-pusat-terdekat" (percobaan awal). Kenapa: posisi
    cetak nama Department memang di TENGAH blok baris Grade yg
    dicakupnya, TAPI kalau ukuran blok tetangga jauh berbeda (mis. blok
    10-baris bersebelahan dgn blok 5-baris), baris PALING UJUNG blok yg
    besar bisa jadi lebih dekat ke PUSAT blok tetangga yg kecil
    ketimbang ke pusat bloknya sendiri — nearest-distance-to-center bisa
    salah assign baris itu ke Department tetangga. Containment tidak
    punya masalah ini: event SELALU jatuh di DALAM rentang-y bloknya
    sendiri (baik dicetak sbg baris tersendiri, MAUPUN saat kebetulan
    menyatu satu baris fisik dgn salah satu baris Grade di dalam
    bloknya) — tidak pernah di luar rentang blok manapun.
    """
    if not dept_pending_idx:
        return inherited_dept_name, []

    # ── 1) Segmentasi berbasis nomor urut Grade ──
    _lead_num_re = re.compile(r"^(\d{1,2})\b")
    segments: list[list[int]] = []
    running_max: Optional[int] = None
    for i in dept_pending_idx:
        m = _lead_num_re.match(items[i].item_name.strip())
        num = int(m.group(1)) if m else None
        starts_new = (
            not segments
            or (num is not None and running_max is not None and num < running_max)
        )
        if starts_new:
            segments.append([i])
            running_max = num
        else:
            segments[-1].append(i)
            if num is not None:
                running_max = max(running_max, num) if running_max is not None else num

    # ── 2) Cocokkan tiap event ke segmen yg rentang-y-nya memuatnya ──
    seg_ranges = [
        (min(item_row_y[i] for i in seg) - y_tol, max(item_row_y[i] for i in seg) + y_tol)
        for seg in segments
    ]
    seg_names: list[Optional[str]] = [None] * len(segments)
    for ev_y, ev_dept in dept_events:
        for si, (lo, hi) in enumerate(seg_ranges):
            if lo <= ev_y <= hi:
                seg_names[si] = ev_dept
                break

    # ── 3) Selesaikan segmen tanpa event yg cocok ──
    pending_trailing: list["TariffItem"] = []
    last_resolved = ""
    for si, seg in enumerate(segments):
        name = seg_names[si]
        if name is None and si == 0 and inherited_dept_name:
            # Segmen PERTAMA halaman, tak ada event di halaman ini →
            # sambungan dari halaman sebelumnya (sudah tahu namanya).
            name = inherited_dept_name
        if name is None and si == len(segments) - 1:
            # Segmen TERAKHIR halaman, tak ada event → sambung ke
            # halaman berikutnya, TIDAK diselesaikan di sini. Item tetap
            # dibiarkan dgn sales_item_type=_DEPT_GRADE_PENDING & item_name
            # = teks Grade murni (belum digabung nama Department apapun).
            pending_trailing = [items[i] for i in seg]
            continue
        if name is None:
            # Segmen TENGAH tanpa event yg cocok (kasus langka/anomali) —
            # fallback jarak-ke-pusat-terdekat sbg pengaman terakhir,
            # drpd dibiarkan kosong total.
            seg_center_y = sum(item_row_y[i] for i in seg) / len(seg)
            best_dist: Optional[float] = None
            for ev_y, ev_dept in dept_events:
                d = abs(seg_center_y - ev_y)
                if best_dist is None or d < best_dist:
                    best_dist, name = d, ev_dept
        for i in seg:
            items[i].sales_item_type = name or ""
            if name:
                items[i].item_name = f"{name} {items[i].item_name}".strip()
        last_resolved = name or last_resolved

    return (last_resolved or inherited_dept_name), pending_trailing



_ROW_NUMBER_RE = re.compile(r"^\d{1,4}$")


def _strip_row_number_text(row: list[Span]) -> set[str]:
    """
    v8 FIX: kembalikan set berisi teks span kolom "No" (nomor urut baris,
    mis. "1", "26", "108", "451") yang HARUS dibuang saat membangun teks
    sales_item_type/nama sub-header dari suatu baris.

    Kolom "No" ini dicetak di SEMUA baris tabel MIKA — bukan cuma baris
    data, tapi JUGA baris sub-header/kategori (mis. baris "Fungsi Ginjal"
    tetap diberi nomor urut "108" di kolom No-nya, persis seperti baris
    data biasa). Karena is_section_header_mika()/is_sales_item_type_with_
    code() menggabungkan SEMUA span di kiri kolom harga jadi satu teks
    tanpa membedakan kolom "No" dari kolom "Kode"/"Nama", angka ini dulu
    selalu ikut nyasar jadi awalan sales_item_type (mis. "108 LABA210000
    Fungsi Ginjal" alih-alih "Fungsi Ginjal" saja; "1 Barang Umum" alih-
    alih "Barang Umum").

    Deteksi: span PALING KIRI dalam baris (>= 2 span), isinya angka murni
    1-4 digit, DAN ada span lain di kanannya yang jelas bukan angka biasa
    (supaya baris yang MEMANG cuma berisi 1 kode angka berdiri sendiri —
    ditangani terpisah oleh is_orphan_code_row() — tidak ikut kena).
    """
    if len(row) < 2:
        return set()
    row_sorted = sorted(row, key=lambda s: s.x0)
    first = row_sorted[0]
    if _ROW_NUMBER_RE.match(first.text.strip()):
        return {first.text.strip()}
    return set()


def is_sales_item_type_with_code(row: list[Span], col_map: ColMap) -> tuple[bool, str, str]:
    """
    Deteksi pola sales_item_type paling umum di MIKA:
    baris punya kode item (di kolom SERVICE), TIDAK ada harga di kolom
    kelas manapun. Ini BUKAN data row (data row berkode selalu disertai
    harga), melainkan sub-header/kategori seperti:
      "IGDJ000000  Tindakan Igd"
      "CATA010001  Angiografi Koroner"
    Mengembalikan (True, nama_type, kode_item) jika cocok. Kode item ini
    juga jadi item_code default untuk baris-baris data di bawahnya yang
    tidak punya kode sendiri (mis. "Jasa dr Operator", "Ruang Angiografi").
    """
    if any(_is_price_span(s, col_map) for s in row):
        return False, "", ""
    if col_map.is_golongan and any(is_golongan_text(s.text) for s in row):
        return False, "", ""
    # v16 FIX: batas x0 `< col_map.code_x_end + 10` DIBUANG di sini.
    # code_x_end SERING gagal terkalibrasi benar pada dokumen yang label
    # kolom kodenya dicetak sbg SATU span gabungan "KODE SAP" (bukan
    # "SERVICE"/"KODE" tunggal) — token "KODE SAP" tidak pernah cocok
    # trigger literal di detect_column_map() yang men-set code_x_end,
    # sehingga code_x_end jatuh ke fallback default 80.0 sementara kode
    # sungguhan (mis. "KONA000000") justru dicetak pada x0 lebih ke kanan
    # (≈116, setelah kolom "No") di halaman ber-kolom "No" eksplisit.
    # Akibatnya baris sub-header berkode kehilangan kode-nya sama sekali
    # (has_code=False) dan NAMA-nya ikut membawa kodenya mentah2 sbg
    # sales_item_type (mis. "KONA000000 Konsultasi Medis" alih-alih
    # "Konsultasi Medis" saja). is_mika_item_code() sendiri sudah berupa
    # regex ketat (match SELURUH teks span, 2-8 huruf + blok alfanumerik
    # berisi digit) — cukup aman dipakai tanpa guard posisi tambahan;
    # angka murni kolom "No" tidak akan pernah cocok pola ini.
    code_spans = [s for s in row if is_mika_item_code(s.text.strip())]
    if not code_spans:
        return False, "", ""
    code_str = code_spans[0].text.strip().upper()
    # Ambil semua teks selain si kode sebagai nama type. v8: buang juga
    # span kolom "No" (nomor urut baris) — lihat _strip_row_number_text().
    code_texts = {s.text.strip() for s in code_spans}
    row_number_texts = _strip_row_number_text(row)
    name_parts = [
        s.text.strip() for s in sorted(row, key=lambda s: s.x0)
        if s.text.strip() and s.text.strip() not in code_texts
        and s.text.strip() not in row_number_texts
    ]
    type_name = " ".join(name_parts).strip()
    return bool(type_name), type_name, code_str


def is_data_row_mika(row: list[Span], col_map: ColMap) -> bool:
    """
    Baris data MIKA: ada harga di kolom kanan DAN ada teks di kolom nama/kode.
    """
    has_price = any(
        (is_price_text(s.text)
         or s.text.strip() == "-"
         or (col_map.is_golongan and is_golongan_text(s.text))
         # v8 FIX: harga barang/alkes murah < Rp 1.000 dicetak TANPA
         # pemisah ribuan (mis. "300") — lihat catatan panjang di
         # _is_price_span(). Posisi kolom sudah dijamin oleh guard
         # `s.x0 >= col_map.name_x_end - 60` di bawah.
         or _BARE_SMALL_NUM_RE.fullmatch(s.text.strip()) is not None)
        # Margin diperbesar dari 25→60: nilai harga MIKA rata-kanan, jadi
        # angka BESAR (mis. "1.363.000", 9 karakter) dirender jauh lebih
        # LEBAR dari label header kolom pertama ("Suite", 5 karakter) —
        # sisi kiri (x0) angka besar itu bisa nongol lebih ke kiri dari
        # name_x_end-25, khususnya utk kolom harga PALING KIRI (Suite)
        # yang cuma berjarak tipis dari name_x_end. Margin 25 kadang
        # motong span-nya duluan sebelum sempat dicek is_price_text(),
        # bikin nilai Suite hilang/kosong padahal kolomnya sendiri sudah
        # benar terdeteksi. is_price_text() di atas tetap jadi penyaring
        # utama (bukan cuma posisi) jadi margin lebih longgar di sini aman.
        and s.x0 >= col_map.name_x_end - 60
        for s in row
    )
    has_name = any(
        s.x0 < col_map.name_x_end + 10
        and not is_price_text(s.text)
        and s.text.strip()
        and s.text.strip() != "-"
        for s in row
    )
    return has_price and has_name


# ─────────────────────────────────────────────────────────────
# PRICE & NAME EXTRACTION
# ─────────────────────────────────────────────────────────────

def assign_prices_mika(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 45.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    col_names = [c[0] for c in col_map.cols]
    col_cxs   = col_map.col_cx
    col_x0s   = [c[1] for c in col_map.cols]
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    n = len(col_names)

    for sp in row:
        # Margin 60 (lihat catatan panjang di is_data_row_mika di atas):
        # jangan buang span harga rata-kanan yang lebar (angka besar) hanya
        # krn x0-nya nongol sedikit ke kiri dari name_x_end.
        if sp.x0 < col_map.name_x_end - 60:
            continue
        txt = sp.text.strip()
        if not txt:
            continue
        is_golongan_val = col_map.is_golongan and is_golongan_text(txt)
        # v8 FIX: harga barang/alkes murah < Rp 1.000 tanpa pemisah ribuan
        # (mis. "300") — sudah dijamin ada di zona kolom harga oleh guard
        # x0 di atas. Lihat catatan panjang di _is_price_span().
        is_bare_small_price = _BARE_SMALL_NUM_RE.fullmatch(txt) is not None
        if not (is_price_text(txt) or txt == "-" or is_golongan_val or is_bare_small_price):
            continue

        sp_cx = sp.cx

        # Penentuan kolom: berbasis RENTANG batas kiri kolom (col.x0), BUKAN
        # jarak-terdekat-ke-titik-tengah (cx) header. Kenapa: nilai harga di
        # MIKA rata-KANAN dalam kolomnya, sedangkan label header (mis.
        # "Suite") sering jauh lebih pendek dari lebar kolom dan cenderung
        # rata-kiri/tengah — akibatnya cx ANGKA (yang mepet ke tepi kanan
        # kolom) bisa lebih dekat ke cx HEADER KOLOM SEBELAH KANANNYA
        # ketimbang ke cx header kolomnya sendiri, khususnya di tabel
        # berkolom sempit (mis. tabel 6-kolom Suite/Eksekutif/ICU-combo/
        # Kelas II/Kelas III,ODC/Rawat Jalan). Nearest-cx yang lama sempat
        # salah menempatkan nilai "Suite" ke kolom "Eksekutif" dsb secara
        # sistematis di halaman-halaman begini. Rentang [x0[i], x0[i+1])
        # jauh lebih stabil karena batas kiri kolom relatif konsisten
        # (selalu di kiri, mengikuti mulai teks header), tidak terpengaruh
        # rata kanan-vs-kiri dari isi selnya.
        best_col = None
        for i in range(n):
            lo = col_x0s[i] - 10.0
            hi = col_x0s[i + 1] if i + 1 < n else float("inf")
            if lo <= sp_cx < hi:
                best_col = i
                break

        if best_col is None:
            # Fallback nearest-cx (jaga-jaga: nilai di luar rentang kolom
            # manapun, mis. numerik nyasar jauh ke kiri/kanan tabel).
            best_dist = float("inf")
            for i, ccx in enumerate(col_cxs):
                d = abs(sp_cx - ccx)
                if d < best_dist:
                    best_dist = d
                    best_col  = i
            if best_col is None or best_dist > x_tol:
                continue

        name = col_names[best_col]
        if prices_raw[name]:
            # v20: baris dgn nilai LEBIH banyak dari kolom header (hal. 109:
            # header sel "Kelas III / Rajal ODC" 1 kolom, data 6 nilai) —
            # nilai ke-2 di kolom TERAKHIR disimpan di "<label> (2)" alih2
            # dibuang diam-diam.
            _alt = f"{name} (2)"
            if (best_col == n - 1 and _alt not in prices_raw
                    and (is_price_text(txt) or is_bare_small_price)):
                prices_raw[_alt] = txt
                prices_int[_alt] = parse_price(txt)
            continue
        if txt == "-":
            prices_raw[name] = txt
            prices_int[name] = None
        elif is_golongan_val:
            # Kolom GOLONGAN: nilainya label teks (mis. "Khusus 2"), bukan
            # Rupiah — simpan apa adanya di raw_price_text, prices_int
            # tetap None (bukan angka).
            prices_raw[name] = txt
            prices_int[name] = None
        elif is_price_text(txt) or is_bare_small_price:
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt)

    return prices_int, prices_raw


_BULLET_NOTE_RE = re.compile(r"^[•·▪●\-–−]\s*")
# Poin berlabel huruf kecil: "a. ...", "b. ..." — pola umum untuk catatan/syarat
# di bawah tabel MIKA (mis. "a. Biaya Administrasi RS..."). HANYA huruf KECIL,
# karena huruf besar + titik dipakai juga sebagai singkatan nama item yang sah
# (mis. "V. Cervical AP" = singkatan "Vertebrae Cervical AP").
_LETTERED_NOTE_RE = re.compile(r"^[a-z]\.\s+\S")
# Poin bernomor: "1. ...", "2. ..." — pola umum lain untuk catatan/footnote
# di bawah tabel MIKA (mis. "1. Biaya tersebut belum termasuk ...",
# "3. Untuk pasien dengan indikasi CITO ... + 30%"). Baris begini BUKAN
# sales_item_type maupun item, walau kebetulan memuat pola "X% ...".
_NUMBERED_NOTE_RE = re.compile(r"^\d+\.\s+\S")
_FOOTNOTE_KEYWORD_RE = re.compile(
    r"^(catatan\s*:?|keterangan\s*:?|note|tarif\s+diatas|tarif\s+tindakan\s+belum|"
    r"rev\.?\s*\d|berlaku\s+efektif|harga\s+dapat\s+berubah|"
    r"biaya\s+administrasi|jasa\s+konsultasi|biaya\s+alkes)",
    re.IGNORECASE,
)


def _looks_like_facility_note(text: str) -> bool:
    """
    True jika teks adalah baris catatan/fasilitas/footnote, bukan nama item.
    Mencakup pola-pola MIKA:
    1. Kolom FASILITAS di halaman kamar: daftar '• ...' di antara kolom nama
       dan kolom harga.
    2. Footnote di bawah tabel: '− Tarif diatas belum termasuk ...',
       '− Tarif diatas dapat berubah ...', 'Rev. 00', dll. (memakai bullet
       minus U+2212 atau dash biasa, dan/atau memuat kata kunci footnote).
    3. Poin berlabel huruf ("a. ...") atau angka ("1. ...").
    Baik satu maupun keduanya TIDAK boleh ikut masuk ke item_name.
    """
    t = text.strip()
    if _BULLET_NOTE_RE.match(t):
        return True
    if _LETTERED_NOTE_RE.match(t):
        return True
    if _NUMBERED_NOTE_RE.match(t):
        return True
    if _FOOTNOTE_KEYWORD_RE.match(t):
        return True
    return False


_LAST_HIS_NAME_V20 = ""   # v20: nama kolom kedua (NAMA LAYAN HIS) baris terakhir


def _is_junk_glyph_v20(t: str) -> bool:
    # huruf tunggal (mis. 'g','p','p' di hal. 19) = sisa watermark, bukan teks
    t = t.strip()
    return len(t) == 1 and t.isalpha()


def extract_item_code_and_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    global _LAST_HIS_NAME_V20
    _LAST_HIS_NAME_V20 = ""
    """
    Ekstrak kode item (dari kolom SERVICE, x0 kecil) dan
    nama item (dari kolom TINDAKAN, x0 setelah kolom SERVICE).

    MIKA: Kolom SERVICE adalah kolom paling kiri (x0 < code_x_end).
          Kolom TINDAKAN adalah kolom kedua dari kiri (x0 antara code_x_end dan name_x_end).
    """
    # v15 FIX (audit PDF Gading Serpong, hal. 8 "TARIF TINDAKAN (IGD-
    # RAWAT,RAWAT JALAN,RAWAT INAP, RUANG KHUSUS)"): varian layout
    # TERBALIK (ColMap.name_leading — lihat catatan panjang di sana &
    # di detect_column_map()) py 3 zona [NAMA][KODE][HARGA] alih2 2 zona
    # [KODE][NAMA][HARGA] standar. Model code_x_end/name_x_end di bawah
    # TIDAK bisa dipakai langsung (code_x_end default 80.0 akan jatuh DI
    # TENGAH teks nama sungguhan) — jalur ekstraksi terpisah di sini.
    if col_map.name_leading:
        name_spans_lead = [
            s for s in row
            if s.x0 < col_map.name_leading_x_end
            and not is_price_text(s.text)
            and s.text.strip()
            # Buang kolom "NO" (nomor urut murni) yang x0-nya jatuh di
            # zona nama juga (zona nama mulai dari margin kiri halaman,
            # mencakup kolom NO yg ada di sebelah kirinya).
            and not re.fullmatch(r"\d{1,4}\.?", s.text.strip())
            # v19 FIX: lihat catatan panjang di _is_bare_currency_label().
            and not _is_bare_currency_label(s.text)
        ]
        code_spans_lead = [
            s for s in row
            if col_map.name_leading_x_end <= s.x0 < col_map.code_x_end + 10
            and not is_price_text(s.text)
            and s.text.strip()
        ]
        item_code = ""
        for sp in code_spans_lead:
            if is_mika_item_code(sp.text.strip()):
                item_code = sp.text.strip().upper()
                break
        name_parts_lead = [
            s.text.strip() for s in sorted(name_spans_lead, key=lambda s: s.x0)
            if not _looks_like_facility_note(s.text)
        ]
        item_name = " ".join(name_parts_lead).strip()
        item_name = re.sub(r"^[•·▪●\-–−]\s*", "", item_name).strip()
        return item_code, item_name

    # v15 FIX (audit PDF Gading Serpong, hal. 7): kalau halaman py kolom
    # "TINDAKAN"/"KETERANGAN" terpisah dari "NAMA LAYANAN SAP" (lihat
    # ColMap.name_only_x_end & catatan panjang di detect_column_map()),
    # batasi zona nama HANYA sampai batas itu — jangan sampai ke
    # name_x_end penuh (yang MEMANG sengaja masih mencakup kolom
    # TINDAKAN/KETERANGAN utk keperluan lain, mis. batas zona harga).
    # PENTING: TANPA margin +10 di sini (beda dari name_x_end biasa) —
    # name_only_x_end SUDAH dihitung persis di titik tengah celah nyata
    # antar 2 kolom data (lihat detect_column_map()), jadi margin +10
    # tambahan justru bisa menembus balik ke x0 kolom KETERANGAN (mis.
    # celah cuma ~8pt antara x1 nama terpanjang & x0 keterangan).
    # v16 FIX: buang juga span kolom "No" (nomor urut baris, mis. "1",
    # "2", ..., "18") dari kandidat nama — lihat catatan panjang di
    # _strip_row_number_text(). Tanpa ini, di halaman ber-kolom "No"
    # eksplisit (x0 kolom "No" selalu < code_x_end-5 sehingga TIDAK
    # pernah tersaring oleh guard x0 di atas) angka urut ikut nyasar jadi
    # AWALAN item_name (mis. "1 Konsultasi Spesialis" alih-alih
    # "Konsultasi Spesialis" saja) — bug sistemik yg sebelumnya cuma
    # ditangani di jalur sales_item_type (is_sales_item_type_with_code)
    # tapi belum di jalur baris data biasa ini.
    _row_num_texts_data = _strip_row_number_text(row)
    name_spans_raw = [
        s for s in row
        if s.x0 >= col_map.code_x_end - 5
        and s.x0 < col_map.name_x_end + 10
        and not is_price_text(s.text)
        and not (col_map.is_golongan and is_golongan_text(s.text))
        and s.text.strip()
        and s.text.strip() not in _row_num_texts_data
        # v19 FIX: lihat catatan panjang di _is_bare_currency_label().
        and not _is_bare_currency_label(s.text)
    ]
    if col_map.name_only_x_end > 0:
        _name_spans_restricted = [
            s for s in name_spans_raw if s.x0 < col_map.name_only_x_end
        ]
        # v15 FIX (audit lanjutan, hal. 79 "TARIF POLIKLINIK SARAF" —
        # sub-tabel "Prolotheraphy USG Guided", rowspan kode + label
        # KELAS sbg satu2nya teks per baris, TANPA pasangan KETERANGAN
        # sama sekali, mis. baris cuma berisi "VIP" sendirian di x0=275.4,
        # KEBETULAN posisinya > name_only_x_end halaman ini yg dihitung
        # dari tabel utama di atasnya, x0≈267.4): kalau PEMBATASAN ke
        # name_only_x_end justru membuang SATU-SATUNYA kandidat teks baris
        # ini (name_spans_raw py isi, tapi _name_spans_restricted kosong)
        # — berarti baris ini BUKAN kasus [NAMA][KETERANGAN] dobel yang
        # jadi target fix #2, melainkan baris lain (mis. label kelas
        # kamar rowspan) yang KEBETULAN teksnya jatuh di zona kanan.
        # Fallback ke `name_spans_raw` penuh (perilaku SEBELUM fix #2)
        # utk baris begini, supaya tidak kehilangan data harga sah.
        if _name_spans_restricted:
            _his_spans = sorted(
                (s for s in name_spans_raw
                 if s.x0 >= col_map.name_only_x_end
                 and not is_mika_item_code(s.text.strip())
                 and not _is_junk_glyph_v20(s.text)),
                key=lambda s: (round(s.x0), s.y0))
            _LAST_HIS_NAME_V20 = re.sub(
                r"\s+", " ",
                " ".join(s.text.strip() for s in _his_spans)).strip()
            name_spans_raw = _name_spans_restricted

    code_spans = [
        s for s in row
        if s.x0 < col_map.code_x_end + 10
        and not is_price_text(s.text)
        and s.text.strip()
    ]
    name_spans = [s for s in name_spans_raw if not _looks_like_facility_note(s.text)]
    if not name_spans and name_spans_raw:
        # Semua kandidat nama kebetulan kena filter facility-note (mis.
        # tabel yang MEMANG mengawali SETIAP nama item dengan "- ", secara
        # leksikal identik dengan bullet footnote biasa, mis. hal. 7 "-
        # Konsultasi Spesialis") — pakai tetap daripada nama kosong.
        name_spans = name_spans_raw

    # Buang span kode yang ikut masuk ke name_spans
    code_texts = {s.text.strip() for s in code_spans}
    name_spans = [s for s in name_spans if s.text.strip() not in code_texts
                  or s.x0 >= col_map.code_x_end]

    # Kode: cari span yang match pola kode MIKA di kolom kiri
    item_code = ""
    for sp in code_spans:
        if is_mika_item_code(sp.text.strip()):
            item_code = sp.text.strip().upper()
            break

    # Jika tidak ada di code_spans, cek name_spans (beberapa PDF taruh kode di awal nama)
    if not item_code:
        for sp in sorted(name_spans, key=lambda s: s.x0):
            if is_mika_item_code(sp.text.strip()):
                item_code = sp.text.strip().upper()
                # Hapus dari name_spans agar tidak masuk ke nama
                name_spans = [s for s in name_spans if s is not sp]
                break

    # Nama: semua span di kolom nama, diurutkan kiri-kanan. v17 FIX: kunci
    # sekunder y0 (selain x0) — item hasil gabung _merge_split_wrapped_
    # item_rows() bisa py 2 fragmen nama (baris-1 & baris-2 dari nama yg
    # wrap) dgn x0 IDENTIK/nyaris identik (sama-sama di kolom nama), jadi
    # sort by x0 SENDIRIAN tidak menjamin urutan baca atas→bawah yg benar
    # (bisa tertukar kalau x0 fragmen ke-2 kebetulan sedikit < fragmen
    # ke-1 akibat jitter font). y0 lebih kecil = baris fisik lebih atas =
    # harus muncul lebih dulu di teks nama gabungan.
    name_spans_sorted = sorted(name_spans, key=lambda s: (round(s.x0), s.y0))
    name_parts = [s.text.strip() for s in name_spans_sorted
                  if s.text.strip() and not is_price_text(s.text)]

    # Buang kode dari nama jika terseret
    if item_code and name_parts and name_parts[0].upper() == item_code:
        name_parts = name_parts[1:]

    item_name = " ".join(name_parts).strip()
    # Buang bullet dash di awal nama (mis. "-  Konsultasi Spesialis" →
    # "Konsultasi Spesialis") — beberapa tabel MIKA mengawali SETIAP nama
    # item dengan "- " sebagai bullet dekoratif semata, bukan bagian nama.
    item_name = re.sub(r"^[•·▪●\-–−]\s*", "", item_name).strip()

    # Fallback: jika nama masih mengandung kode di awal (format "CODE - Nama")
    m = re.match(r"^([A-Za-z]{2,8}\d{3,9}[A-Za-z]?)\s*[-–]\s*(.+)$", item_name.strip())
    if m and not item_code:
        item_code = m.group(1).upper()
        item_name = m.group(2).strip()

    # v19 FIX BARU (audit lanjutan PDF Jatiasih Pratama, hal. 9-11 "TARIF
    # PEMAKAIAN KAMAR OPERASI DAN HONOR DOKTER"): tabel di halaman ini
    # TIDAK PUNYA kolom kode per-baris SAMA SEKALI (header cuma satu
    # kolom teks "KETERANGAN", tanpa "KODE"/"SERVICE" — kode aslinya ada
    # di caption grup, mis. "Kamar Operasi (RUAB010002)", lihat fix
    # terkait di _split_name_paren_code_combo_span() & current_item_code
    # fallback di parse_page()). Karena code_x_end tidak pernah ter-set
    # dari header (tidak ada label "SERVICE"/"KODE" ditemukan sama
    # sekali), ia jatuh ke default fallback genérik 80.0 (lihat catatan
    # di detect_column_map()) — SALAH untuk tabel ini, karena label kelas
    # baris ("KECIL", "SEDANG 1", "BESAR 1", "KHUSUS 1 (UROLOGI)", dst.)
    # x0-nya KEBETULAN < 80 (mis. "KECIL" x0=51.9), sehingga tersapu jadi
    # kandidat KODE (code_spans), BUKAN kandidat nama (name_spans_raw
    # mensyaratkan x0 >= code_x_end-5=75). is_mika_item_code() menolaknya
    # (bukan pola kode), jadi item_code TETAP kosong — tapi krn teksnya
    # SUDAH KEBURU tidak pernah masuk name_spans_raw sama sekali (bukan
    # soal filter tambahan, tapi soal zona x0 dari awal), name_spans jadi
    # KOSONG TOTAL juga → item_name="" → baris ini dianggap "tidak py
    # kode & tidak py nama" oleh parse_page() (`if not item_code and not
    # item_name: continue`) → SELURUH baris (11-13 baris x 3 halaman)
    # hilang dari output. FIX: kalau name_spans & item_name masih KOSONG
    # TOTAL di titik ini, TAPI code_spans punya teks yang BUKAN kode MIKA
    # sungguhan (persis situasi di atas — bedanya dari kasus kode
    # sungguhan yang memang harus tetap dianggap kode, bukan nama),
    # pakai teks itu sbg item_name alih-alih membuang barisnya. item_code
    # baris ini sendiri TETAP kosong di sini (bukan sekadar dipaksa jadi
    # nama tanpa alasan) — akan terisi belakangan lewat mekanisme
    # fallback current_item_code yang sudah ada di parse_page() (dari
    # caption grup "Kamar Operasi (RUAB010002)" yg jadi current_item_code
    # aktif saat baris ini diproses), PERSIS pola yang sama dgn tabel
    # golongan-block "Jasa Dokter Operasi" yang sudah ditangani sebelumnya.
    # v19 FIX TAMBAHAN (guard regresi, audit Buku Tarif Jatiasih hal.
    # 76-114 "GOLONGAN OPERASI <spesialisasi>"): TANPA guard `not col_map.
    # is_golongan` di bawah, fallback di atas JUGA ikut menyalakan baris
    # LABEL GOLONGAN BERDIRI SENDIRI ("SEDANG 1", "KHUSUS 1", dst., TANPA
    # kode+nama prosedur menyertai di baris fisik yg sama — ini group-
    # header di dalam tabel golongan, BUKAN item tersendiri) di halaman2
    # "GOLONGAN OPERASI ..." yang user MINTA TETAP DIKECUALIKAN dari
    # output (lihat catatan besar di awal file & keputusan user
    # sebelumnya). Baris begini SEBELUM fix di atas memang sengaja gagal
    # jadi item (item_name="") & ter-skip oleh guard `if not item_code
    # and not item_name: continue` di parse_page() — fallback baru di
    # atas TIDAK BOLEH mengubah itu utk tabel is_golongan (beda dgn
    # tabel "Kamar Operasi..." yg jadi target asli fix ini, yang col_map-
    # nya BUKAN is_golongan sama sekali).
    # v19 FIX TAMBAHAN LAGI (audit lanjutan, item "Dokter Anak
    # (Melahirkan) (OPRD990006)" hal. 9-11): syarat `not item_code`
    # DIBUANG dari guard di bawah — beda dari kasus "KECIL"/"SEDANG 1"
    # dst. di atas (item_code MEMANG tetap kosong di situ), di sini
    # item_code JUSTRU SUDAH ketemu benar ("OPRD990006", dari code_spans
    # jg tapi span yg BEDA & memang cocok is_mika_item_code()) — TAPI
    # nama grup-nya sendiri ("Dokter Anak (Melahirkan)") x0-nya SAMA
    # persis spt "KECIL" dkk (< code_x_end-5), jadi TETAP tersapu ke
    # code_spans juga & TIDAK PERNAH masuk name_spans_raw. Guard lama
    # (`not item_code`) salah menganggap baris ini "sudah lengkap krn
    # py kode" & tidak menyentuhnya sama sekali → item_name tetap "" di
    # output (item_code+harga benar, tapi nama kosong). Aman digeneralisasi
    # begini krn leftover_code_texts di bawah SUDAH otomatis mengecualikan
    # span yg jadi item_code sendiri (lewat filter `not is_mika_item_code`).
    if not item_name and not col_map.is_golongan:
        _leftover_code_texts = [
            s.text.strip() for s in code_spans
            if s.text.strip() and not is_mika_item_code(s.text.strip())
            and not _is_bare_currency_label(s.text)
        ]
        if _leftover_code_texts:
            item_name = " ".join(_leftover_code_texts).strip()
            item_name = re.sub(r"^[•·▪●\-–−]\s*", "", item_name).strip()

    return item_code, item_name


# ─────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────────────────────

# ─────────────────────────────────────────────────────────────
# NORMALISASI KOLOM KOMPONEN TINDAKAN/OPERASI (v10)
# ─────────────────────────────────────────────────────────────
# Token kolom yang me-representasikan KOMPONEN BIAYA suatu tindakan/operasi
# (kamar, jasa dokter operator, jasa dokter anestesi, sewa ruang, total),
# BUKAN kelas kamar (VIP/SUITE/KELAS I/II/III/dst). Baris berkolom SEMUA
# token ini (>=2 sekaligus) perlu diledakkan jadi 1 baris per komponen —
# lihat normalize_operator_component_rows().
_OPERATOR_COMPONENT_TOKENS = {
    "KAMAR OPERASI", "DOKTER OPERATOR", "DOKTER ANESTESI",
    "TOTAL TARIF UMUM", "SEWA VK", "DOKTER OBSGYN", "KAMAR BERSALIN",
}


def normalize_operator_component_rows(items: list[dict]) -> list[dict]:
    """
    Ledakkan baris yang prices-nya berisi >=2 kolom KOMPONEN TINDAKAN
    (lihat _OPERATOR_COMPONENT_TOKENS, mis. "KAMAR OPERASI"/"DOKTER
    OPERATOR"/"DOKTER ANESTESI"/"TOTAL TARIF UMUM" di hal. "TARIF TINDAKAN
    BEDAH PLASTIK ESTETIKA", atau "SEWA VK"/"DOKTER OBSGYN"/"DOKTER
    ANESTESI" di hal. "TARIF TINDAKAN KEBIDANAN DI KAMAR BERSALIN") jadi
    SATU BARIS PER KOMPONEN: section/item_code/item_name tetap sama,
    sales_item_type diganti jadi nama komponennya sendiri (huruf kecil),
    dan prices/raw_price_text disederhanakan jadi 1 key generik "TARIF"
    (konsisten dgn section single-harga lain, mis. "TARIF TINDAKAN
    INSEMINASI").

    Baris yang SEMUA komponennya null (mis. baris catatan "Dokter Anestesi
    35% DARI JASA DR.OBSGYN ..." yang kebetulan berkolom sama tapi tidak
    ada angka Rupiah sama sekali) TIDAK diledakkan — dibiarkan apa adanya
    supaya tidak menghasilkan baris-baris kosong berulang tanpa informasi.
    Komponen individual yang nilainya null (mis. baris "27" milik
    PHACOEMULSIFIKASI yang cuma py 1 dari 3 komponen terisi) dilewati,
    bukan ikut diledakkan jadi baris tarif=null.

    Baris dengan cuma 1 kolom harga TIDAK disentuh (skip) — itu section
    biasa (kelas kamar tunggal atau "TARIF"/"HARGA" generik), bukan tabel
    komponen tindakan.
    """
    out: list[dict] = []
    for it in items:
        prices = it.get("prices") or {}
        keys = list(prices.keys())
        is_component_row = (
            len(keys) > 1
            and all(k in _OPERATOR_COMPONENT_TOKENS for k in keys)
        )
        if not is_component_row:
            out.append(it)
            continue
        raw = it.get("raw_price_text") or {}
        if not any(v is not None for v in prices.values()):
            out.append(it)
            continue
        for comp in keys:
            val = prices.get(comp)
            if val is None:
                continue
            new_it = dict(it)
            new_it["sales_item_type"] = comp.lower()
            new_it["prices"] = {"TARIF": val}
            new_it["raw_price_text"] = {"TARIF": raw.get(comp, "")}
            out.append(new_it)
    return out


@dataclass
class TariffItem:
    hospital:        str
    file:            str
    page:            int
    section:         str
    sales_item_type: str
    item_code:       str
    item_name:       str
    prices:          dict = field(default_factory=dict)
    raw_price_text:  dict = field(default_factory=dict)
    item_name_his:   str = ""     # v20: nama kolom HIS (tabel 2 kolom nama)
    golongan:        str = ""     # v20: label golongan (lampiran Penggolongan Operasi)


# ─────────────────────────────────────────────────────────────
# PAGE PARSER
# ─────────────────────────────────────────────────────────────

_PROSEDUR_OPERASI_ROWLABEL_RE = re.compile(
    r"^(MINOR|KECIL|SEDANG|BESAR|KHUSUS)\b.*\(\w+\)$|^RECOVERY ROOM$",
    re.IGNORECASE,
)


def _extract_tarif_prosedur_operasi_page(
    page: "fitz.Page", page_num: int, filename: str, hospital: str,
) -> list["TariffItem"]:
    """
    v11: handler KHUSUS utk halaman "TARIF PROSEDUR OPERASI" (hal. 84) —
    satu2nya halaman di seluruh dokumen dgn layout TRANSPOSED (baris =
    golongan operasi MINOR/KECIL/SEDANG/BESAR/KHUSUS, kolom = kelas kamar
    EKSEKUTIF-VIP/I-ICU-combo/II/III-ODC) YANG BERISI TARIF RUPIAH ASLI
    (SEWA KAMAR OPERASI & HONOR DOKTER OPERATOR per golongan) — beda dari
    section "PROSEDUR ..." (hal. 85+) yg cuma klasifikasi golongan tanpa
    harga. Header 2 kolom kiri (EKSEKUTIF/VIP & kombo ICU) di halaman ini
    tersebar di 3-4 BARIS FISIK dgn jarak antar-baris TIDAK SERAGAM (~5pt
    s/d ~21pt), di luar jangkauan algoritma merge header 2-baris standar
    (dirancang utk gap ~10-11pt SATU kali saja) yg dipakai section lain —
    dicoba lewat pipeline ColMap umum, halaman ini gagal total (0 item).
    FIX: ekstraksi langsung dari page.get_text('words') (posisi kata asli
    PDF, presisi, tanpa perlu split/merge span sama sekali), memakai
    struktur baris yg SUDAH diverifikasi konsisten di halaman ini: tiap
    baris data = [label golongan] + [4 angka harga berurutan kiri→kanan]
    = [EKSEKUTIF/VIP, kombo-ICU, II, III/ODC].
    """
    words = page.get_text("words")
    if not words:
        return []
    # cluster words jadi baris berdasarkan y0 (toleransi kecil, karena
    # halaman ini padat & baris antar golongan cukup rapat ~12pt)
    srt = sorted(words, key=lambda w: (round(w[1] / 3.0), w[0]))
    rows: list[list[tuple]] = []
    cur: list[tuple] = [srt[0]]
    cy = srt[0][1]
    for w in srt[1:]:
        if abs(w[1] - cy) <= 3.0:
            cur.append(w)
        else:
            rows.append(sorted(cur, key=lambda w: w[0]))
            cur = [w]
            cy = w[1]
    rows.append(sorted(cur, key=lambda w: w[0]))

    price_cols = ["EKSEKUTIF/VIP", "I/ICU/ICCU/NICU/PERINA/ISOLASI", "II", "III/ODC"]
    items: list[TariffItem] = []
    current_section = "TARIF PROSEDUR OPERASI"
    current_type = ""
    for row in rows:
        texts = [w[4] for w in row]
        combined = " ".join(texts).strip()
        combined_up = combined.upper()
        if combined_up in ("TARIF PROSEDUR OPERASI", "TAHUN 2026"):
            continue
        # Judul sub-tabel baru ("TARIF PROSEDUR BEDAH SARAF & BEDAH
        # PLASTIK") — baris tunggal panjang tanpa angka, tanpa label
        # golongan dikenal, sebelum header "GOLONGAN OPERASI" berikutnya.
        if combined_up.startswith("TARIF PROSEDUR") and "OPERASI" not in combined_up.split()[-1:]:
            current_section = clean_section_title(combined)
            current_type = ""
            continue
        if combined_up in ("SEWA KAMAR OPERASI", "HONOR DOKTER OPERATOR"):
            current_type = combined.strip()
            continue
        # Baris header kolom ("GOLONGAN OPERASI", "II", "III / ODC") &
        # fragmen header 2-kolom kiri (EKSEKUTIF/, VIP, I,ICU..., dst.) —
        # tidak mengandung label golongan/harga apapun, skip total.
        if ("GOLONGAN" in combined_up and "OPERASI" in combined_up) \
                or combined_up in ("II",) \
                or re.fullmatch(r"III\s*/\s*ODC", combined_up) \
                or "EKSEKUTIF" in combined_up or combined_up == "VIP" \
                or "ICU" in combined_up or "ISOLASI" in combined_up \
                or "PERINA" in combined_up:
            continue
        # Baris data: label golongan (mis. "MINOR (M)", "KECIL (1)",
        # "SEDANG 1 (2)", "Recovery Room") diikuti angka harga.
        price_words = [w for w in row if is_price_text(w[4])]
        label_words = [w for w in row if w not in price_words]
        if not price_words or not label_words:
            continue
        label = " ".join(w[4] for w in label_words).strip()
        prices: dict[str, Optional[int]] = {}
        raw_price_text: dict[str, str] = {}
        for i, col in enumerate(price_cols):
            if i < len(price_words):
                raw = price_words[i][4]
                prices[col] = parse_price(raw)
                raw_price_text[col] = raw
            else:
                prices[col] = None
                raw_price_text[col] = ""
        items.append(TariffItem(
            hospital=hospital,
            file=filename,
            page=page_num,
            section=current_section,
            sales_item_type=current_type,
            item_code="",
            item_name=label,
            prices=prices,
            raw_price_text=raw_price_text,
        ))
    return items


# v14 FIX (BUKU TARIF WARU, hal. 8-9 "KONSULTASI RAWAT INAP" & "LAMPIRAN
# JASA DOKTER TARIF KHUSUS"): 2 halaman ini punya kolom "RANK" (label
# SPESIALIS/KONSULTAN/PROFESSOR, atau nama dokter individual utk halaman
# lampiran) di antara NAMA LAYANAN dan kolom2 kelas kamar — layout UNIK di
# seluruh dokumen (satu2nya halaman dgn kolom "RANK"). Kompleksitasnya:
# 1) Utk baris ber-RANK (varian "Rawat Inap"), 5 nilai harga kelas kamar
#    dicetak di SATU BARIS TERPISAH DI ATAS baris NO/KODE/NAMA/RANK-nya
#    (bukan di baris yg sama & bukan di bawahnya spt pola umum MIKA) —
#    pipeline ColMap/assign_prices_mika umum tidak pernah mengasosiasikan
#    baris harga "yatim" ini ke baris item manapun (row-based, per baris).
# 2) SETIAP baris ber-RANK "Rawat Inap" jg py SATU kolom harga EKSTRA yg
#    label-nya ("ICU ICCU NICU PICU NINT INT PERINA ISOLASI", varian kelas
#    ICU/ICCU/dst. tarif VISITE dokter yg beda dari 5 kolom kelas kamar
#    standar) tersebar di baris ITEM itu sendiri (fragmen awal) + 1-2
#    baris lanjutan DI BAWAHNYA, dgn nilai harganya nempel di ujung baris
#    lanjutan TERAKHIR (mis. "INT PERINA ISOLASI" lalu "467.000" per baris
#    sendiri, ATAU tergabung "ISOLASI 626.000" 1 span) — bukan kolom yg
#    dikenal col_map header manapun sama sekali.
# 3) v13: fragmen baris lanjutan ini (mis. "ICU/ICCU/NICU/PICU/NINT/INT/
#    PERINA/ISOLASI") SALAH tertangkap detect_column_map_zones() sbg
#    JUDUL TABEL BARU (1 kolom), memicu ColMap.zones[1+] palsu yg
#    menggantikan col_map benar (zones[0], yg SEBENARNYA SUDAH persis
#    benar posisi & label 5-6 kolomnya) utk SISA halaman → SEMUA item
#    setelah baris lanjutan pertama rusak/hilang total.
# FIX: bypass total pipeline ColMap umum utk 2 halaman ini (dideteksi dari
# baris header berisi token "RANK" persis, satu2nya di seluruh dokumen).
# Selalu pakai zones[0] (col_map SUNGGUHAN, terverifikasi benar) utk
# SELURUH halaman — abaikan zona 2+ yg salah terdeteksi. Untuk tiap baris
# item (dikenali dari kode MIKA di zona kolom KODE): gabungkan (a) harga
# inline di baris itu sendiri, (b) baris harga "yatim" TEPAT DI ATASNYA
# (kalau ada & murni berisi nilai harga, blm "dipakai" item sebelumnya),
# lalu (c) sisa teks non-harga di zona kolom harga pd baris item + semua
# baris lanjutan SETELAHNYA (sebelum item/baris-harga berikutnya) di-
# gabung jadi SATU label, dgn angka harga di ujung paling akhir gabungan
# teks itu (kalau ada) dilepas jadi kolom harga EKSTRA baru (key = label
# itu sendiri, mis. "ICU/ICCU/NICU/PICU/NINT/INT/PERINA/ISOLASI").
_TRAILING_PRICE_TOKEN_RE = re.compile(r"^[\d.,]+$")


def _is_rank_consultation_page(page: "fitz.Page") -> bool:
    lead = [ln.strip().upper() for ln in page.get_text().strip().splitlines()[:14]]
    return "RANK" in lead


def _extract_rank_consultation_page(
    page: "fitz.Page", page_num: int, filename: str, hospital: str,
    inherited_section: str = "",
) -> list["TariffItem"]:
    spans = extract_spans(page)
    if not spans:
        return []
    rows = group_into_rows(spans)
    if not rows:
        return []

    # Judul section MIKA persis di baris ke-3 (setelah baris pertama
    # "TARIF MITRA KELUARGA <cabang>" & baris kedua "TAHUN <tahun>") —
    # pola sama dgn seluruh dokumen ini. v14 FIX: skip baris pertama HARUS
    # pakai _TARIF_BRANCH_ONLY_RE (cocok persis pola "TARIF MITRA KELUARGA
    # <cabang>"), BUKAN is_mitra_keluarga_title_line() (itu utk pola baris
    # KEDUA varian lain, "MITRA KELUARGA <cabang> PER <tanggal>" — TIDAK
    # cocok ke "TARIF MITRA KELUARGA WARU"). Tanpa fix ini baris pertama
    # lolos jadi kandidat judul section, lalu clean_section_title() (yg
    # memotong semua teks mulai dari "MITRA KELUARGA" dst) memangkasnya
    # jadi cuma "TARIF" — section palsu tanpa isi (persis pola bug v13
    # "DAFTAR ISI" yg sudah diperbaiki, terulang di jalur ekstraksi baru
    # ini kalau skip baris pertama salah).
    section = inherited_section
    for r in rows[:4]:
        t = " ".join(s.text.strip() for s in r).strip()
        if (t and not _TARIF_BRANCH_ONLY_RE.match(t)
                and not is_mitra_keluarga_title_line(t.upper())
                and not _TAHUN_LINE_RE.match(t) and not _BARE_YEAR_LINE_RE.match(t)):
            section = clean_section_title(t)
            break

    zones = detect_column_map_zones(rows)
    if not zones:
        return []
    col_map = zones[0]  # SELALU pakai zona pertama (satu2nya yg benar)

    rank_x0: Optional[float] = None
    for r in rows:
        if r[0].y0 > col_map.y_header_end:
            break
        for s in r:
            if s.text.strip() == "RANK":
                rank_x0 = s.x0
                break
        if rank_x0 is not None:
            break
    if rank_x0 is None:
        rank_x0 = col_map.code_x_end + 5

    price_zone_x0 = col_map.name_x_end - 60

    data_rows = [r for r in rows if r[0].y0 > col_map.y_header_end]
    # Buang baris footer (tanda tangan, "Catatan :", "Hal N", dst.) — stop
    # di baris pertama yg cocok, sisa halaman dianggap bukan tabel lagi.
    cutoff = len(data_rows)
    for i, r in enumerate(data_rows):
        t = " ".join(s.text.strip() for s in sorted(r, key=lambda s: s.x0)).strip()
        if (_is_footer_signature_line(t, spans=r) or t.upper().startswith("CATATAN")
                or re.match(r"^HAL\s+\d+$", t.upper()) or re.match(r"^\d+\.\s", t)):
            cutoff = i
            break
    data_rows = data_rows[:cutoff]

    def _row_is_pure_price(r: list[Span]) -> bool:
        texts = [s.text.strip() for s in r if s.text.strip()]
        if len(texts) < 2:
            return False
        return all(is_price_text(t) or t == "-" for t in texts)

    def _row_has_item_code(r: list[Span]) -> bool:
        return any(
            is_mika_item_code(s.text.strip()) and s.x0 < col_map.code_x_end + 15
            for s in r
        )

    items: list[TariffItem] = []
    used_price_row: set[int] = set()
    i = 0
    while i < len(data_rows):
        row = data_rows[i]
        if not _row_has_item_code(row):
            i += 1
            continue

        srow = sorted(row, key=lambda s: s.x0)
        code = next(
            (s.text.strip() for s in srow
             if is_mika_item_code(s.text.strip()) and s.x0 < col_map.code_x_end + 15),
            "",
        )
        # Nama & RANK/nama-dokter SELALU tercetak sbg 2 span TERPISAH
        # (beda posisi x0, kadang jaraknya cuma ~8pt spt hal. 8, kadang
        # ~75pt spt hal. 9 — threshold x0 tetap TIDAK bisa diandalkan utk
        # kedua kasus sekaligus) — bukan berdasarkan posisi x0 rank_x0
        # tetap, melainkan: span TERAKHIR dlm zona [code_x_end,
        # price_zone_x0) SELALU field RANK/dokter, sisanya nama layanan.
        name_zone_spans = [
            s for s in srow
            if col_map.code_x_end <= s.x0 < price_zone_x0 and s.text.strip()
            and not is_mika_item_code(s.text.strip())
        ]
        if len(name_zone_spans) >= 2:
            item_name = " ".join(s.text.strip() for s in name_zone_spans[:-1]).strip()
            sales_type = name_zone_spans[-1].text.strip()
        else:
            item_name = " ".join(s.text.strip() for s in name_zone_spans).strip()
            sales_type = ""

        prices, raw_price_text = assign_prices_mika(row, col_map)

        # Baris harga "yatim" tepat di atas baris item ini.
        if (i > 0 and (i - 1) not in used_price_row
                and _row_is_pure_price(data_rows[i - 1])):
            p2, r2 = assign_prices_mika(data_rows[i - 1], col_map)
            for cname in prices:
                if prices[cname] is None and p2.get(cname) is not None:
                    prices[cname] = p2[cname]
                    raw_price_text[cname] = r2[cname]
            used_price_row.add(i - 1)

        # Sisa teks non-harga di zona kolom harga pd baris item itu sendiri
        # (awal label kolom ekstra, kalau ada).
        extra_leftover = [
            s.text.strip() for s in srow
            if s.x0 >= price_zone_x0 and s.text.strip()
            and not is_price_text(s.text.strip()) and s.text.strip() != "-"
            and not (col_map.is_golongan and is_golongan_text(s.text.strip()))
        ]

        # Baris lanjutan setelah item ini, sampai sebelum item/baris-harga
        # berikutnya.
        j = i + 1
        cont_texts: list[str] = []
        while j < len(data_rows) and not _row_has_item_code(data_rows[j]) \
                and not _row_is_pure_price(data_rows[j]):
            t = " ".join(s.text.strip() for s in sorted(data_rows[j], key=lambda s: s.x0)).strip()
            if t:
                cont_texts.append(t)
            j += 1

        extra_combined = " ".join(extra_leftover + cont_texts).strip()
        if extra_combined:
            tokens = extra_combined.split()
            if tokens and _TRAILING_PRICE_TOKEN_RE.match(tokens[-1]) and is_price_text(tokens[-1]):
                extra_val = parse_price(tokens[-1])
                extra_raw = tokens[-1]
                extra_label = " ".join(tokens[:-1]).strip()
                if extra_label:
                    key = "/".join(extra_label.upper().replace(",", "").split())
                    prices[key] = extra_val
                    raw_price_text[key] = extra_raw

        items.append(TariffItem(
            hospital=hospital,
            file=filename,
            page=page_num,
            section=section,
            sales_item_type=sales_type,
            item_code=code,
            item_name=item_name,
            prices=prices,
            raw_price_text=raw_price_text,
        ))
        i = j

    return items


# v14 FIX (BUKU TARIF WARU, hal. 150 "HOMECARE"): satu2nya halaman di
# seluruh dokumen dgn tabel 2-KOLOM BERSEBELAHAN dlm 1 halaman (kolom kiri
# item 1-22, kolom kanan item 23-38 — masing2 py header "NO/KODE/NAMA
# LAYANAN/TARIF" SENDIRI, terpisah ~70pt secara horizontal) — beda dari
# pola 1-tabel-per-halaman standar di semua halaman lain. Pipeline ColMap
# umum (1 col_map per zona vertikal) tidak pernah dirancang utk 2 tabel
# BERDAMPINGAN secara horizontal begini: seluruh baris kolom KANAN (item
# 23-38) ke-anggap "harga" milik kolom kiri (x0-nya jauh melebihi name_x_
# end col_map kiri), dan nomor urut "23"/"26" milik kolom kanan malah
# ke-tangkap salah sbg HARGA kolom kiri (prices={"TARIF": 23}) krn
# posisinya kebetulan jatuh di zona yg dikira kolom harga oleh algoritma
# umum. Sub-caption kategori ("Homecare Keperawatan", "Homecare Lab", dst,
# tanpa nomor urut, 1 per kolom independen) jg tidak pernah ter-assign jd
# sales_item_type krn dianggap bagian dr nama item kolom kiri yg salah.
# FIX: dideteksi dari header row yg py DUA span persis "NO" (1 di kolom
# kiri, 1 di kanan) — jalur ekstraksi terpisah yg memproses tiap baris
# sbg 2 SISI independen (kiri & kanan), masing2 dgn kolom
# NO/KODE/NAMA/TARIF & state sales_item_type (caption) sendiri.
def _is_two_column_page(rows: list[list[Span]]) -> bool:
    for r in rows[:6]:
        no_spans = [s for s in r if s.text.strip() == "NO"]
        if len(no_spans) >= 2:
            return True
    return False


def _extract_two_column_page(
    page: "fitz.Page", page_num: int, filename: str, hospital: str,
    inherited_section: str = "",
) -> list["TariffItem"]:
    spans = extract_spans(page)
    if not spans:
        return []
    rows = group_into_rows(spans)
    if not rows:
        return []

    # v14 FIX: sama spt _extract_rank_consultation_page() — skip baris
    # pertama pakai _TARIF_BRANCH_ONLY_RE, bukan is_mitra_keluarga_title_
    # line() (pola berbeda, lihat catatan panjang di fungsi itu).
    section = inherited_section
    for r in rows[:4]:
        t = " ".join(s.text.strip() for s in r).strip()
        if (t and not _TARIF_BRANCH_ONLY_RE.match(t)
                and not is_mitra_keluarga_title_line(t.upper())
                and not _TAHUN_LINE_RE.match(t) and not _BARE_YEAR_LINE_RE.match(t)):
            section = clean_section_title(t)
            break

    hdr_row = None
    hdr_y = None
    for r in rows:
        no_spans = [s for s in r if s.text.strip() == "NO"]
        if len(no_spans) >= 2:
            hdr_row = sorted(r, key=lambda s: s.x0)
            hdr_y = r[0].y0
            break
    if hdr_row is None:
        return []

    no_xs = sorted(s.x0 for s in hdr_row if s.text.strip() == "NO")
    left_no_x0, right_no_x0 = no_xs[0], no_xs[1]
    kode_xs = sorted(s.x0 for s in hdr_row if s.text.strip() == "KODE")
    nama_xs = sorted(s.x0 for s in hdr_row if s.text.strip() == "NAMA LAYANAN")
    tarif_xs = sorted(s.x0 for s in hdr_row if s.text.strip() == "TARIF")
    left_kode_x0 = kode_xs[0] if kode_xs else left_no_x0 + 20
    right_kode_x0 = kode_xs[1] if len(kode_xs) > 1 else right_no_x0 + 20
    left_nama_x0 = nama_xs[0] if nama_xs else left_kode_x0 + 60
    right_nama_x0 = nama_xs[1] if len(nama_xs) > 1 else right_kode_x0 + 60
    left_tarif_x0 = tarif_xs[0] if tarif_xs else right_no_x0 - 60
    right_tarif_x0 = tarif_xs[1] if len(tarif_xs) > 1 else left_tarif_x0 + (right_no_x0 - left_no_x0)

    left_zone = (left_no_x0 - 15, right_no_x0 - 20)
    right_zone = (right_no_x0 - 15, 1e9)

    # Cari header terbawah (kalau header 2-baris) supaya data_rows tepat
    # mulai di bawahnya.
    header_bottom = max(s.y1 for s in hdr_row)
    # v14: y1 span header terdeteksi jadi acuan; beri sedikit margin.
    data_rows = [r for r in rows if r[0].y0 > header_bottom - 2]

    cutoff = len(data_rows)
    for i, r in enumerate(data_rows):
        t = " ".join(s.text.strip() for s in sorted(r, key=lambda s: s.x0)).strip()
        if (_is_footer_signature_line(t, spans=r) or t.upper().startswith("CATATAN")
                or re.match(r"^HAL\s+\d+$", t.upper())):
            cutoff = i
            break
    data_rows = data_rows[:cutoff]

    def _process_side(row: list[Span], no_x0: float, kode_x0: float,
                       nama_x0: float, tarif_x0: float, zone: tuple[float, float]):
        side_spans = [s for s in row if zone[0] <= s.x0 < zone[1] and s.text.strip()]
        if not side_spans:
            return None
        side_spans.sort(key=lambda s: s.x0)
        has_no = any(
            abs(s.x0 - no_x0) <= 15 and s.text.strip().isdigit() for s in side_spans
        )
        if has_no:
            code = next(
                (s.text.strip() for s in side_spans if is_mika_item_code(s.text.strip())),
                "",
            )
            name_parts = [
                s.text.strip() for s in side_spans
                if not (abs(s.x0 - no_x0) <= 15 and s.text.strip().isdigit())
                and not is_mika_item_code(s.text.strip())
                and not is_price_text(s.text.strip())
                and s.text.strip() != "-"
            ]
            price_span = next(
                (s for s in side_spans if is_price_text(s.text.strip())), None
            )
            price_val = parse_price(price_span.text.strip()) if price_span else None
            price_raw = price_span.text.strip() if price_span else ""
            return ("item", code, " ".join(name_parts).strip(), price_val, price_raw)
        else:
            combined = " ".join(s.text.strip() for s in side_spans).strip()
            return ("caption", combined) if combined else None

    items: list[TariffItem] = []
    current_type_left = ""
    current_type_right = ""
    for row in data_rows:
        left_result = _process_side(row, left_no_x0, left_kode_x0, left_nama_x0,
                                     left_tarif_x0, left_zone)
        right_result = _process_side(row, right_no_x0, right_kode_x0, right_nama_x0,
                                      right_tarif_x0, right_zone)
        for result, side in ((left_result, "left"), (right_result, "right")):
            if result is None:
                continue
            if result[0] == "caption":
                if side == "left":
                    current_type_left = result[1]
                else:
                    current_type_right = result[1]
                continue
            _, code, name, price_val, price_raw = result
            cur_type = current_type_left if side == "left" else current_type_right
            items.append(TariffItem(
                hospital=hospital,
                file=filename,
                page=page_num,
                section=section,
                sales_item_type=cur_type,
                item_code=code,
                item_name=name,
                prices={"TARIF": price_val},
                raw_price_text={"TARIF": price_raw},
            ))
    return items


def _resolve_sap_golongan_blocks(
    items: list["TariffItem"],
    item_row_y: list[float],
    sap_events: list[tuple[float, str]],
) -> None:
    """
    v17 FIX BARU: resolusi akhir kode+label utk item dari tabel golongan-
    block (ColMap.sap_is_golongan_block, mis. "OPRD990001 (Jasa Dokter
    Operaror)" — lihat catatan panjang di ColMap/_detect_kode_sap_layout/
    loop utama di atas). Item2 begini ditandai sentinel _SAP_GOLONGAN_
    PENDING saat dibuat (kode sungguhannya belum diketahui saat itu).

    Satu blok = 1 RUN item BERURUTAN dgn sentinel yg SAMA sales_item_type
    -nya (blue banner, mis. "PROSEDUR BEDAH ORTHOPEDI") — setiap blok py
    sel KODE SAP ber-rowspan SENDIRI. Fragmen KODE SAP yg relevan utk 1
    blok dicari dari sap_events yg y0-nya jatuh DI ANTARA batas blok
    SEBELUM & SESUDAHNYA (titik tengah antar-blok yg berdekatan) — BUKAN
    jendela tetap dari baris pertama saja, krn sebagian blok cuma py
    SEDIKIT baris (mis. "PROSEDUR NYERI / PAIN INTERVENSI" cuma 3 dari 11
    label golongan biasa) sehingga posisi vertikal fragmennya relatif
    thd baris pertama blok itu TIDAK SELALU sama dgn blok 11-baris penuh.
    Titik tengah antar-blok menjamin setiap fragmen KODE SAP selalu jatuh
    tepat di blok pemiliknya sendiri, apapun jumlah barisnya.

    Kalau kode tidak ketemu (fragmen kosong/tidak match pola manapun),
    item_code dikosongkan (bukan dibiarkan sentinel — sentinel TIDAK
    BOLEH pernah bocor ke output akhir).
    """
    sap_events_sorted = sorted(sap_events, key=lambda e: e[0])
    n = len(items)

    # Pass 1: identifikasi semua blok (run kontigu sentinel dgn
    # sales_item_type sama) dulu, BARU resolusi — supaya batas antar-blok
    # (titik tengah dgn blok TETANGGA) bisa dihitung akurat.
    blocks: list[tuple[int, int]] = []  # (start_idx, end_idx_exclusive)
    i = 0
    while i < n:
        if items[i].item_code != _SAP_GOLONGAN_PENDING:
            i += 1
            continue
        j = i
        cur_type = items[i].sales_item_type
        while (j < n and items[j].item_code == _SAP_GOLONGAN_PENDING
               and items[j].sales_item_type == cur_type):
            j += 1
        blocks.append((i, j))
        i = j

    for bi, (start, end) in enumerate(blocks):
        prev_end_y = item_row_y[blocks[bi - 1][1] - 1] if bi > 0 else None
        next_start_y = item_row_y[blocks[bi + 1][0]] if bi + 1 < len(blocks) else None
        this_start_y = item_row_y[start]
        this_end_y = item_row_y[end - 1]
        y_lo = (prev_end_y + this_start_y) / 2 if prev_end_y is not None else this_start_y - 200
        y_hi = (this_end_y + next_start_y) / 2 if next_start_y is not None else this_end_y + 200
        parts = [txt for (y, txt) in sap_events_sorted if y_lo <= y <= y_hi]
        combined = " ".join(parts).strip()
        code = ""
        label_words: list[str] = []
        for tok in combined.split():
            tok_clean = tok.strip("()").strip()
            if not code and tok_clean and is_mika_item_code(tok_clean):
                code = tok_clean.upper()
                continue
            if tok_clean:
                label_words.append(tok_clean)
        label = " ".join(label_words).strip()
        for k in range(start, end):
            items[k].item_code = code
            if label:
                items[k].item_name = f"{label} - {items[k].item_name}".strip()
    # Jaring pengaman: sentinel TIDAK BOLEH pernah bocor ke output kalau
    # ada kasus tak terduga yang lolos dari loop di atas.
    for it in items:
        if it.item_code == _SAP_GOLONGAN_PENDING:
            it.item_code = ""


def parse_page(
    page:              fitz.Page,
    page_num:          int,
    hospital:          str,
    filename:          str,
    inherited_col_map: Optional[ColMap] = None,
    inherited_section: str = "",
    inherited_type:    str = "",
    inherited_item_code: str = "",
    inherited_dept_name: str = "",
) -> tuple[list[TariffItem], Optional[ColMap], str, str, str, str]:

    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_type, inherited_item_code, inherited_dept_name

    rows = group_into_rows(spans)
    rows = _merge_orphan_percent_rows(rows)
    rows = _merge_percent_wrap_rows(rows)
    # v19: lihat catatan panjang di _merge_caption_code_percent_rows() di
    # atas — dijalankan SEBELUM _dedupe_multi_code_spans_per_row() supaya
    # kode yang baru "ditemukan" di sini (dari span "(KODE)" berkurung
    # yang dibersihkan) ikut tercakup guard dedup-nya juga kalau kebetulan
    # baris ini jg py kode lain yg bocor.
    rows = _merge_caption_code_percent_rows(rows)
    # v19: lihat catatan panjang di _merge_wrapped_caption_price_rows()
    # di atas — klaster [nama bold][harga][kode-berkurung bold].
    rows = _merge_wrapped_caption_price_rows(rows)
    # v17: lihat catatan panjang di definisi masing2 fungsi di atas.
    rows = _dedupe_multi_code_spans_per_row(rows)
    rows = _merge_split_wrapped_item_rows(rows)
    rows = _merge_codeless_wrapped_price_rows_v20(rows)  # v20
    rows = _merge_wrapped_subheader_rows_v20(rows)  # v20
    rows = _merge_wrapped_head_rows_v20(rows)  # v20
    # v18: lihat catatan panjang di _merge_split_golongan_rows() di atas
    # (khusus tabel golongan_leading, pola pecahan beda dari
    # _merge_split_wrapped_item_rows karena tidak py kolom harga sama
    # sekali). Aman dijalankan di SEMUA halaman (bukan cuma golongan_
    # leading) karena syaratnya sendiri (persis 1 span golongan + persis
    # 1 span kode di seluruh klaster, tidak ada di halaman lain).
    rows = _merge_split_golongan_rows(rows)

    # v13: dipakai di bawah (lihat guard is_dept_grade) untuk membedakan
    # tabel "Jasa Dokter Operasi" ASLI (tidak pernah punya kode item sama
    # sekali) dari tabel is_dept_grade-LOOKALIKE varian Kenjeran (mis.
    # hal. 15 "LAMPIRAN PROSEDUR OPERASI TARIF KHUSUS" — punya kolom
    # "Grade" jg, TAPI juga py "No./Service" DAN kode item asli seperti
    # "OPRD990001" muncul sbg baris orphan di tengah blok GOL).
    _page_has_any_mika_code = any(
        is_mika_item_code(s.text.strip()) for r in rows for s in r
    )

    # Halaman "KETENTUAN ..." (mis. "KETENTUAN TINDAKAN MEDIS KAMAR
    # OPERASI", "KETENTUAN TINDAKAN MEDIS TINDAKAN DI RUANG LAIN...") dan
    # "GOLONGAN OPERASI ..." (tabel klasifikasi golongan operasi
    # kecil/sedang/besar/khusus, bukan tabel harga) bukan tabel tarif biasa.
    # "ATURAN TINDAKAN MEDIS" (khusus Sidoarjo, hal. 3: aturan bagi hasil
    # dokter operator/anestesi berupa tabel persentase Operasi I/II/III,
    # aturan CITO, dll.) sama sekali bukan tabel tarif juga — baris di
    # dalamnya ("Operasi I 100% 100%", "Anak ke-1 = 10% dari...") kalau
    # tidak dikecualikan akan tertangkap jadi item palsu berharga null.
    # Kolomnya tidak terstruktur seperti SERVICE/TINDAKAN/kelas-harga, jadi
    # kalau dideteksi lewat col_map yang ter-inherit dari halaman tarif
    # sebelumnya, isinya bisa salah tertangkap sebagai item palsu. Deteksi
    # dari teks di area judul (dekat atas halaman) dan lewati seluruh
    # ekstraksi item untuk halaman ini — section tetap dilacak.
    # PENTING: hanya cek baris JUDUL HALAMAN sesungguhnya, yaitu baris
    # PALING ATAS (rows[0]) — bukan sembarang baris di 250px pertama.
    # v5 memindai rows[:12] dengan syarat y0<250, yang secara tidak sengaja
    # ikut mencocokkan sel header kolom "GOLONGAN" (satu kata saja, bagian
    # dari header 2-baris "GOLONGAN\nOPERASI") pada tabel data absah
    # "PENGGOLONGAN OPERASI BEDAH ..." (beda dari "GOLONGAN OPERASI ..."
    # sebagai JUDUL halaman) → seluruh tabel golongan/kode/nama prosedur di
    # 37 halaman ikut terbuang. Judul halaman MIKA sesungguhnya SELALU baris
    # pertama pada halaman (diverifikasi di semua varian: "ATURAN TINDAKAN
    # OPERASI", "KETENTUAN ...", dst.), dan selalu berupa FRASA (>1 kata) —
    # beda dari label kolom satu-kata seperti "GOLONGAN" saja.
    if rows:
        row0 = rows[0]
        combined_top = " ".join(s.text.strip() for s in row0).strip()
        combined_top_up = combined_top.strip().upper()
        if (len(combined_top_up.split()) > 1
                and (combined_top_up.startswith("KETENTUAN")
                     or combined_top_up.startswith("GOLONGAN")
                     or combined_top_up.startswith("ATURAN")
                     # v15 FIX (audit PDF Gading Serpong, hal. 94): varian
                     # judul lain lagi utk halaman ATURAN bagi-hasil dokter
                     # operator/anestesi (persentase per Tindakan I/II/III,
                     # SAMA PERSIS sifatnya dgn "ATURAN TINDAKAN MEDIS"
                     # Sidoarjo di atas — bukan tabel tarif, kolomnya tidak
                     # terstruktur) — dokumen ini memakai "PERATURAN
                     # TINDAKAN MEDIS (OPERASI/ ENDOSCOPY /ANGIOGRAFI)".
                     # Tanpa token ini, baris2 aturan ("Tindakan I 100%
                     # dari tarif...", "Jasa dokter anestesi 33,33% dari
                     # total jasa dokter operator") ikut ke-ekstrak jadi 14
                     # item palsu berharga fiktif "HARGA": 0 (col_map warisan
                     # dari halaman TARIF SEWA SET TINDAKAN sebelumnya,
                     # struktur sama sekali tidak relevan). PENTING: guard
                     # ini HANYA memeriksa rows[0] (judul PALING ATAS
                     # halaman itu sendiri) — halaman2 BERIKUTNYA di section
                     # yang SAMA ("PENGGOLONGAN OPERASI BEDAH ...", tabel
                     # golongan asli, lihat fix JENIS GOLONGAN/KODE GOLONGAN
                     # di atas) py judulnya SENDIRI beda & TIDAK diawali
                     # "PERATURAN", jadi tetap diekstrak normal — TIDAK
                     # ikut terbuang oleh guard ini.
                     or combined_top_up.startswith("PERATURAN"))):
            return [], inherited_col_map, combined_top, "", "", inherited_dept_name

        # v17 FIX (permintaan user, Pondok Tjandra hal. 133-182): halaman
        # "PENGGOLONGAN PROSEDUR OPERASI (GRADE DAN NON GRADE)" bukan
        # tabel tarif kelas kamar (tidak ada nilai harga Rp sama sekali,
        # cuma kolom klasifikasi GOLONGAN teks) — user minta di-exclude
        # total dari output, bukan cuma dibenarkan section-nya. Dicek
        # dgn frasa SPESIFIK "PENGGOLONGAN PROSEDUR OPERASI" (bukan cuma
        # "PENGGOLONGAN" saja) supaya tidak menyenggol varian PDF cabang
        # lain yg judulnya kebetulan diawali "PENGGOLONGAN OPERASI ..."
        # (tanpa kata "PROSEDUR") yg di sana justru tabel data sungguhan.
        if combined_top_up.startswith("PENGGOLONGAN PROSEDUR OPERASI"):
            return [], inherited_col_map, combined_top, "", "", inherited_dept_name

        # v14 FIX (BUKU TARIF WARU): halaman "DAFTAR ISI" (daftar isi/table
        # of contents, hal. 2-3 PDF Waru) mencantumkan nama section + NOMOR
        # HALAMAN di kolom kanan (mis. "REKAM MEDIS ... 3", "KONSULTASI ...
        # 4") — SANGAT mirip pola [nama layanan][angka] tabel tarif biasa,
        # sehingga tanpa exclusion ini nomor halaman ikut ke-ekstrak sbg
        # kalau itu HARGA sungguhan (mis. item "REKAM MEDIS" prices={"IGD":
        # 3}, padahal "3" itu cuma nomor halaman di daftar isi, bukan Rp 3).
        # Terverifikasi 7 item palsu di v13 (section="DAFTAR ISI TARIF RS").
        # FIX: kenali dari judul halaman "DAFTAR ISI" (selalu baris PALING
        # ATAS di halaman ini) dan lewati total ekstraksi item, sama seperti
        # KETENTUAN/GOLONGAN/ATURAN di atas.
        if combined_top_up == "DAFTAR ISI" or combined_top_up.startswith("DAFTAR ISI "):
            return [], inherited_col_map, combined_top, "", "", inherited_dept_name

    # Deteksi col_map — bisa LEBIH DARI SATU tabel per halaman (lihat
    # detect_column_map_zones()). zones diurutkan dari atas ke bawah;
    # col_map yang aktif untuk suatu baris berganti begitu row_y melewati
    # y_header tabel berikutnya.
    zones = detect_column_map_zones(rows)
    if not zones:
        # v18 FIX BESAR (audit Kelapa Gading, hal. 3 lanjutan "DAFTAR
        # ISI"/hal. 4 "DAFTAR LAMPIRAN"): halaman depan buku (cover,
        # lanjutan daftar isi tanpa mengulang judul "DAFTAR ISI"-nya
        # sendiri di baris pertama, daftar lampiran) TIDAK PUNYA tabel
        # tarif sama sekali (tidak ada kolom "KODE SAP"/"TARIF (RP)"
        # apapun → zones kosong) DAN tidak py SATU PUN kode item MIKA di
        # seluruh halaman (baris²nya cuma "<judul section> ....
        # <nomor halaman>", bukan data tarif). TANPA guard ini, halaman
        # begini ikut MEWARISI col_map dari halaman TARIF SUNGGUHAN
        # terakhir sebelumnya (kadang dari cover page yang aneh, kadang
        # dari section tarif jauh sebelumnya) & baris judul TOC-nya (mis.
        # "Tarif Sewa Ruang Angio Bedah Thorak Kardiovaskuler       115")
        # ikut salah terklasifikasi jadi JUDUL SECTION/sales_item_type
        # BARU oleh loop utama di bawah — section palsu ini lalu BOCOR ke
        # halaman tarif SUNGGUHAN berikutnya (mis. hal. 5 "TARIF BIAYA
        # ADMINISTRASI") lewat inherited_section, mencemari SEMUA item di
        # situ. FIX: kalau halaman ini TIDAK py zona tabel apapun DAN
        # TIDAK py kode item MIKA sama sekali, anggap ini halaman depan
        # non-tarif — jangan proses SAMA SEKALI (jangan warisi col_map
        # lama, jangan ubah section/type), teruskan state persis apa
        # adanya spt sebelum halaman ini dimulai.
        if not _page_has_any_mika_code:
            return [], inherited_col_map, inherited_section, inherited_type, inherited_item_code, inherited_dept_name
        col_map = inherited_col_map
        if col_map is None:
            return [], None, inherited_section, inherited_type, inherited_item_code, inherited_dept_name
        zones = [col_map]
    # v17: deteksi kolom "KODE SAP" ber-rowspan (dept-code) per zona —
    # lihat catatan panjang di _detect_kode_sap_layout()/ColMap di atas.
    # v18 FIX (jaring pengaman kedua, lihat catatan panjang di
    # _detect_kode_sap_layout()): zona yang SUDAH terdeteksi
    # golongan_leading (kolom GOLONGAN sendiri di PALING KIRI, diikuti
    # KODE lalu NAMA — py jalur ekstraksi khusus sendiri yang benar,
    # lihat cabang `col_map.is_golongan and col_map.golongan_leading` di
    # bawah) TIDAK PERNAH boleh dianggap layout "KODE SAP rowspan
    # dept-code" (Tipe 2/3) — kedua pola ini scr struktural saling
    # eksklusif (Tipe 2/3 TIDAK PUNYA kolom GOLONGAN per-baris milik
    # sendiri; nilai "golongan"-nya baru nyasar dari fragmen KODE SAP
    # rowspan yg dikumpulkan belakangan). Guard ini berdiri sendiri dari
    # fix posisi kanan/kiri di _detect_kode_sap_layout() itu sendiri
    # (jaring pengaman, bukan pengganti) — andaikan pun deteksi header
    # masih salah kena di kasus lain yang belum ketemu, zona
    # golongan_leading tidak akan pernah ikut di-strip.
    for _z in zones:
        if _z.golongan_leading:
            continue
        _sap_x0, _sap_split, _sap_gol = _detect_kode_sap_layout(
            rows, _z.y_header, _z.y_header_last_row)
        _z.sap_x0 = _sap_x0
        _z.sap_split_x = _sap_split
        _z.sap_is_golongan_block = _sap_gol
    col_map = zones[0]
    next_zone_idx = 1

    # Deteksi section titles — batas atas judul section adalah y_header
    # tabel PERTAMA di halaman (judul halaman selalu di atas tabel manapun).
    page_headers = detect_page_headers(rows, col_map_y_header=zones[0].y_header)

    # v13 FIX: halaman "PENGGOLONGAN PROSEDUR OPERASI" (appendix golongan
    # Kenjeran, ColMap.is_golongan) SELALU mencantumkan SATU baris caption
    # nama spesialisasi (mis. "OBSGYN", "BEDAH UROLOGI", "BEDAH TULANG /
    # ORTHOPEDI") tepat DI ATAS baris header kolom "No./Service/Short
    # Text/Golongan" — posisinya di ZONA JUDUL HALAMAN (row_y <
    # col_map.y_header), BUKAN di dalam badan tabel, sehingga tidak
    # pernah lewat jalur is_section_header_mika() biasa (yang hanya
    # memproses baris DI BAWAH y_header) dan sales_item_type-nya selalu
    # kosong/ikut default section (mis. "PENGGOLONGAN PROSEDUR OPERASI"
    # generik) di SEMUA ~2000 item golongan — nama spesialisasinya hilang
    # sama sekali. FIX: cari baris caption ini secara eksplisit (baris
    # non-judul-halaman pertama sebelum y_header) dan pakai sbg
    # sales_item_type AWAL utk seluruh halaman ini (satu spesialisasi per
    # halaman, tidak pernah ganti-ganti dalam 1 halaman appendix ini).
    _golongan_caption = ""
    if zones and zones[0].is_golongan:
        _hdr_texts = {h[1] for h in page_headers}
        for _r in rows:
            _ry = _r[0].y0
            if _ry >= zones[0].y_header:
                break
            _rc = " ".join(s.text.strip() for s in _r).strip()
            if not _rc:
                continue
            if (is_mitra_keluarga_title_line(_rc) or _PER_DATE_LINE_RE.match(_rc)
                    or _TAHUN_LINE_RE.match(_rc) or _BARE_YEAR_LINE_RE.match(_rc)
                    or _TARIF_BRANCH_ONLY_RE.match(_rc) or _PAGE_HEADER_RE.match(_rc)
                    or _rc in _hdr_texts):
                continue
            # v18 FIX (audit Kelapa Gading — regresi dari fix detect_page_
            # headers() single-code-row di atas): baris KODE DEPARTEMEN
            # TUNGGAL (mis. "BOTD010000") di antara judul & tanggal kini
            # SUDAH benar dikenali detect_page_headers() sbg bagian event
            # judul (lihat _hdr_texts di atas) — TAPI hanya kalau row_y-nya
            # PERSIS SAMA dgn event judul tsb (yaitu row TITLE-nya sendiri,
            # bukan row KODE-nya — lihat catatan panjang "v18 FIX BESAR" di
            # detect_page_headers(): title row yg jadi event, row kode
            # cuma ditandai consumed_wrap_idxs, TIDAK muncul di page_
            # headers/_hdr_texts sama sekali). Akibatnya loop caption ini,
            # setelah baris judul (_rc == _hdr_texts, di-skip via `continue`
            # di atas), lanjut ke baris KODE tepat di bawahnya — baris ini
            # LOLOS semua guard di atas (bukan tanggal/mitra-keluarga/
            # "TARIF .../bukan pula ada di _hdr_texts) → salah kepakai sbg
            # _golongan_caption (mis. "BOTD010000" alih2 caption
            # spesialisasi sesungguhnya spt "Penggolongan Operasi
            # Ortopedi"/nama spesialisasi lain). FIX: lewati eksplisit
            # baris kode departemen tunggal ini juga, sama seperti sudah
            # dilakukan di detect_page_headers().
            if len(_r) == 1 and is_mika_item_code(_r[0].text.strip()):
                continue
            if len(_rc) <= 80:
                _golongan_caption = _rc
            break
        # v18 FIX (lanjutan fix di atas): di dokumen ini, judul halaman
        # ITU SENDIRI ("Penggolongan Operasi Obsgyn" dst.) SUDAH menjadi
        # caption spesialisasi yang dimaksud — TIDAK ADA baris caption
        # TERPISAH lagi selain judul (beda dari varian Kenjeran yang jadi
        # acuan awal mekanisme ini, py judul GENERIK "PENGGOLONGAN
        # PROSEDUR OPERASI" + caption spesialisasi SENDIRI "OBSGYN" di
        # baris terpisah). Loop di atas kini (sejak fix detect_page_
        # headers() single-code-row) SELALU kehabisan baris tanpa
        # menemukan apa pun utk kasus ini — judul di-skip via `_rc in
        # _hdr_texts`, kode di-skip via guard baru di atas, tanggal
        # di-skip via _PER_DATE_LINE_RE — `_golongan_caption` tersisa
        # kosong. FIX: kalau memang tidak ketemu caption terpisah,
        # pakai teks judul halaman (dari page_headers, hasil deteksi yg
        # SUDAH benar) sbg fallback caption — mengembalikan perilaku
        # lama (sales_item_type = judul halaman) utk section2 seperti
        # ini, TANPA kembali ke bug lama (kode department yg kepakai).
        if not _golongan_caption and page_headers:
            _golongan_caption = page_headers[0][1]

    items: list[TariffItem] = []
    current_section = inherited_section
    current_type    = _golongan_caption or inherited_type
    current_item_code = inherited_item_code
    next_hdr_idx    = 0
    last_item: Optional[TariffItem] = None
    last_header_y: float = -999.0
    last_item_row_y: float = -999.0
    # Index awal item pada "blok" sales_item_type AKTIF saat ini (di-reset
    # setiap kali current_type benar-benar GANTI jadi teks baru — bukan
    # cuma disambung/di-merge). Dipakai oleh is_orphan_code_row() untuk
    # backfill kode ke SEMUA item tanpa kode dalam blok yang sama (rowspan
    # sel KODE SAP bisa mencakup 2 baris ATAU LEBIH — lihat hal. 68 "SEWA
    # RUANG": 1 kode "RUAB010004" berlaku utk 4 baris nama sekaligus).
    type_block_start_idx: int = 0
    # Setiap kejadian baris "orphan" (lihat is_orphan_code_row()) dicatat
    # di sini sebagai (row_y, kode, sales_item_type_saat_itu) — TIDAK
    # langsung di-assign ke item manapun saat ditemukan. Resolusi akhirnya
    # dilakukan oleh _resolve_orphan_codes() setelah SELURUH baris halaman
    # selesai diproses (lihat penjelasan lengkap di lokasi deteksi orphan
    # row di bawah).
    orphan_events: list[tuple[float, str, str]] = []
    # Paralel dengan `items`: posisi y0 baris tiap item, dipakai
    # _resolve_orphan_codes() untuk mencari orphan code TERDEKAT.
    item_row_y: list[float] = []
    # v12 FIX: fallback item_code dari current_item_code (kode sales_item_
    # type/sub-header aktif) yang DITUNDA — lihat catatan panjang di lokasi
    # pemakaiannya (jalur "Data row?").
    type_code_fallback: list[str] = []
    # v8: state utk tabel "Jasa Dokter Operasi" (ColMap.is_dept_grade) —
    # lihat catatan panjang di lokasi pemakaiannya.
    in_notes_block: bool = False
    dept_events: list[tuple[float, str]] = []
    dept_pending_idx: list[int] = []
    # v17: fragmen teks kolom "KODE SAP" ber-rowspan yg dibuang dari baris
    # sebelum diproses (lihat strip di awal loop) — dicatat di sini KALAU
    # halaman ini golongan-block (col_map.sap_is_golongan_block) supaya
    # bisa direkonstruksi jadi kode+label utk seluruh blok section terkait
    # oleh _resolve_sap_golongan_blocks() di akhir. Untuk halaman Tipe 2
    # (bukan golongan-block, mis. Angiografi) fragmen ini TIDAK dicatat
    # sama sekali — dibuang total sesuai keputusan user.
    sap_events: list[tuple[float, str]] = []

    for _ri20, row in enumerate(rows):
        row_y = row[0].y0

        # v17: buang span kolom "KODE SAP" ber-rowspan dari baris SEBELUM
        # diproses jalur manapun di bawah — lihat catatan panjang di
        # ColMap.sap_split_x/_detect_kode_sap_layout() di atas. Ini WAJIB
        # dilakukan PALING AWAL (sebelum is_orphan_code_row/is_section_
        # header_mika/is_data_row_mika dst.) supaya fragmen kode
        # departemen (mis. "RUAB010003", sisa "(Ruang"/"Operaror)") tidak
        # pernah sempat mengacaukan klasifikasi baris atau nyasar jadi
        # sales_item_type/item_name palsu. col_map di sini SELALU sudah
        # jadi zona yg aktif utk row_y ini krn baris zone-switch di bawah
        # baru MENENTUKAN col_map berikutnya, TAPI col_map AWAL (sblm loop
        # pertama jalan) sudah zones[0] yg benar utk baris pertama — guard
        # tambahan `col_map.sap_split_x > 0` memastikan halaman Tipe 1
        # (tanpa kolom KODE SAP terpisah, mis. "TARIF KAMAR") sama sekali
        # tidak tersentuh oleh langkah ini.
        if col_map.sap_split_x > 0 and not any(s.bold for s in row):
            # v17 FIX (regresi hal. 13 "PROSEDUR ESWL"/"PROSEDUR
            # ENDOSKOPI"): satu ZONA/col_map yang SAMA bisa berisi CAMPURAN
            # baris golongan-block (tanpa kode sendiri, mis. blok
            # OPRD990001 "KECIL"/"SEDANG 1"/dst) DAN baris biasa yang
            # justru PUNYA kode sendiri persis di posisi kolom KODE SAP
            # (mis. "PKTI090001 Paket ESWL", "ENDD020003 EGD+BIOPSI" — tabel
            # yg sama tapi item non-golongan, kodenya kebetulan tercetak
            # PERSIS di x0 yg sama dgn kolom KODE SAP). Baris begini SUDAH
            # LENGKAP dgn sendirinya (kode+harga+nama dlm 1 baris) — JANGAN
            # ikut di-strip/dianggap fragmen KODE SAP, walau col_map
            # halaman ini sap_is_golongan_block=True.
            _row_self_sufficient = (
                _row_has_code(row) and _row_has_price(row)
                and _row_has_extra_name_text(row)
            )
            if _row_self_sufficient and col_map.sap_is_golongan_block:
                # v17 FIX: baris PERTAMA tiap blok golongan kebetulan
                # menyatu 1 baris fisik dgn kode dept-nya sendiri (mis.
                # "1 OPRD990001 KECIL ...harga..." — beda dari baris
                # golongan lain dlm blok yg sama, yg TIDAK py kode sama
                # sekali di barisnya). Tanpa guard tambahan ini, baris
                # begini ikut lolos sbg "self-sufficient" (py kode+harga+
                # teks) padahal teksnya cuma LABEL GOLONGAN ("KECIL"),
                # BUKAN nama item sungguhan — kodenya pun sebenarnya kode
                # DEPARTEMEN (rowspan), bukan kode ITEM milik baris ini
                # sendiri. Kalau SEMUA teks "ekstra" di baris ini cuma
                # label golongan (is_golongan_text), tetap anggap baris
                # ini BUKAN self-sufficient — strip & masuk jalur sentinel
                # spt baris golongan lain dlm blok yg sama, supaya prefix
                # label ("Jasa Dokter Operaror - ") tetap konsisten
                # diterapkan ke SEMUA baris golongan, termasuk baris
                # pertama.
                _extra_texts = [
                    s.text.strip() for s in row
                    if s.text.strip() and not is_price_text(s.text)
                    and not is_mika_item_code(s.text.strip())
                    and not _ROW_NUMBER_RE.fullmatch(s.text.strip())
                ]
                if _extra_texts and all(is_golongan_text(t) for t in _extra_texts):
                    _row_self_sufficient = False
            if not _row_self_sufficient:
                _sap_frag = [s for s in row if s.x0 < col_map.sap_split_x]
                if _sap_frag:
                    row = [s for s in row if s.x0 >= col_map.sap_split_x]
                    if col_map.sap_is_golongan_block:
                        _frag_txt = " ".join(
                            s.text.strip() for s in sorted(_sap_frag, key=lambda s: (s.y0, s.x0))
                            if s.text.strip() and not _ROW_NUMBER_RE.match(s.text.strip())
                        ).strip()
                        if _frag_txt:
                            sap_events.append((row_y, _frag_txt))
                if not row:
                    continue

        # Blok tanda tangan direktur RS (nama dokter "dr. ..., <gelar>" atau
        # baris jabatan "Direktur") — SELALU di-skip TOTAL, di sini (paling
        # awal loop) supaya tidak sempat "ketangkap" oleh jalur manapun di
        # bawah (section header, sales_item_type, ATAU orphan continuation
        # yang biasanya menelannya karena diawali huruf kecil "dr."). Lihat
        # catatan panjang di _is_footer_signature_line().
        _row_combined_raw = " ".join(
            s.text.strip() for s in sorted(row, key=lambda s: s.x0)
        ).strip()
        if _is_footer_signature_line(_row_combined_raw, spans=row):
            continue

        # Pindah ke col_map tabel berikutnya begitu baris ini sudah berada
        # di y_header tabel selanjutnya (multi-tabel per halaman, mis. hal.
        # 7: "Konsultasi Rawat Jalan" 1-kolom diikuti "Konsultasi Rawat
        # Inap" 9-kolom). current_type direset supaya sales_item_type dari
        # tabel sebelumnya tidak "menempel" keliru ke tabel baru.
        while next_zone_idx < len(zones) and zones[next_zone_idx].y_header <= row_y:
            col_map = zones[next_zone_idx]
            current_type = ""
            current_item_code = ""
            type_block_start_idx = len(items)
            next_zone_idx += 1

        # Proses section title events
        _row_is_section_title_event = False
        while (next_hdr_idx < len(page_headers)
               and page_headers[next_hdr_idx][0] <= row_y):
            new_section = page_headers[next_hdr_idx][1]
            if abs(page_headers[next_hdr_idx][0] - row_y) < 0.5:
                # v13 FIX: baris yang MEMICU event judul section ini sendiri
                # (row_y-nya PERSIS sama dgn y0 event) jangan diproses LAGI
                # di bawah sbg kandidat sales_item_type/sub-header biasa.
                # Tanpa guard ini, baris judul (mis. "PENGGOLONGAN PROSEDUR
                # OPERASI") yang tidak diawali kata "TARIF" (sehingga tidak
                # match _PAGE_HEADER_RE di cabang is_section_header_mika)
                # terus lanjut diproses & jatuh ke cabang "else: sub-header
                # biasa → current_type = teks section itu sendiri" —
                # MENIMPA current_type yang baru saja di-set (mis. caption
                # "OBSGYN" dari _golongan_caption) dengan teks section
                # (mis. "PENGGOLONGAN PROSEDUR OPERASI") beberapa baris
                # kemudian di iterasi yang SAMA. Biasanya tidak kelihatan
                # dampaknya (halaman lain SELALU py sub-header sungguhan
                # setelahnya yang menimpa lagi dgn benar), tapi di halaman
                # golongan (tidak ada sub-header lain sama sekali selain
                # caption yang sendiri ikut ter-skip oleh guard token kelas
                # generik, lihat _golongan_caption) nilai keliru ini
                # BERTAHAN sampai akhir halaman.
                _row_is_section_title_event = True
            if new_section != current_section:
                # v13: lihat catatan panjang di _golongan_caption di atas —
                # jangan buang caption spesialisasi yang sudah ditentukan
                # utk halaman golongan ini saat event judul section (dari
                # baris judul halaman itu sendiri) diproses.
                current_type = _golongan_caption
                current_item_code = ""
                type_block_start_idx = len(items)
                current_section = new_section
            next_hdr_idx += 1
        if _row_is_section_title_event:
            continue

        # Halaman "KETENTUAN ..." (mis. "KETENTUAN TINDAKAN MEDIS KAMAR
        # OPERASI") bukan tabel tarif, melainkan halaman penjelasan aturan
        # (mis. persentase bagi hasil dokter operator/anestesi per skenario).
        # Kolom di halaman ini kebetulan tumpang tindih posisi dengan
        # col_map tabel tarif sebelumnya (yang ter-inherit), jadi jangan
        # diekstrak sebagai item — cukup lacak section-nya saja.
        # v14 FIX (BUKU TARIF WARU): exclusion "GOLONGAN" di sini semula
        # dimaksudkan utk halaman PENJELASAN/ATURAN yang judulnya kebetulan
        # diawali "GOLONGAN OPERASI ..." (bukan tabel tarif, kolomnya tidak
        # terstruktur). TAPI di PDF Waru, 50 halaman "GOLONGAN PROSEDUR
        # BEDAH <spesialisasi>/MATA/OBSGYN/THT/dst." (hal. 154-203) adalah
        # tabel data SUNGGUHAN — kode+nama prosedur+kolom klasifikasi
        # "GOLONGAN" (Kecil/Sedang/Besar/Khusus), col_map.is_golongan=True
        # persis spt tabel PENGGOLONGAN OPERASI branch lain yang MEMANG
        # ingin disertakan di output (lihat catatan panjang v9.1 di
        # POST-PROCESS bawah: data begini "sah dan signifikan, bukan
        # noise"). Tanpa guard `not col_map.is_golongan`, filter lama ini
        # membuang SELURUH 50 halaman ini (current_section = "GOLONGAN
        # PROSEDUR BEDAH ANAK" dst → startswith("GOLONGAN") → semua baris
        # data di-skip, 0 item persis di 50 halaman itu). FIX: hanya skip
        # kalau section berjudul "GOLONGAN ..." TAPI col_map aktifnya
        # BUKAN tabel golongan sungguhan (mis. inherited col_map tarif
        # biasa yang salah tertangkap) — tabel golongan asli tetap
        # diekstrak normal.
        if current_section.strip().upper().startswith("KETENTUAN"):
            continue
        if (current_section.strip().upper().startswith("GOLONGAN")
                and not col_map.is_golongan):
            continue

        # v11 FIX: fragmen header kolom yang posisinya SEDIKIT DI ATAS
        # col_map.y_header (mis. baris tunggal "EKSEKUTIF/" yang jadi baris
        # pertama dari header 2-baris "EKSEKUTIF/"+"VIP", sementara "VIP"-
        # nya sendiri tercetak DI BAWAH baris header utama SERVICE/
        # TINDAKAN/I/II/III/RJ). Algoritma merge multi-baris header yg ada
        # cuma mendeteksi bentangan header ke BAWAH (y_header_last_row),
        # TIDAK ke ATAS col_map.y_header — akibatnya baris fragmen begini
        # jatuh di y_header (166.5) sedangkan row_y-nya (161.5) < y_header,
        # lolos dari blok "Skip zona header kolom" di bawah & salah
        # tertangkap jadi sales_item_type palsu utk SEMUA item berikutnya
        # (130 item ter-dampak sebelum fix ini, lihat catatan detail di
        # blok has_class di bawah). FIX: baris SATU-SPAN TUNGGAL dalam
        # radius wajar (≤20pt) tepat DI ATAS y_header yang teksnya sendiri
        # (setelah dibuang tanda baca trailing) adalah token kelas kamar
        # dikenal (VIP/EKSEKUTIF/dst.) → itu pasti fragmen header, bukan
        # section/sub-header baru — skip total, jangan sentuh current_type.
        if (len(row) == 1 and 0 <= (col_map.y_header - row_y) <= 20
                and row[0].text.strip().rstrip("/,").upper() in MIKA_CLASS_TOKENS):
            continue

        # Skip zona header kolom
        if col_map.y_header <= row_y <= col_map.y_header_last_row + 2:
            texts_up = [s.text.strip().upper() for s in row]
            combined_zone = " ".join(s.text for s in sorted(row, key=lambda s: s.x0)).strip()
            # Baris berkode item (mis. "IGDJ000000 Tindakan Igd") yang nyasar ke
            # zona header → tetap proses sebagai sales_item_type, jangan di-skip.
            has_item_code = any(
                s.x0 < col_map.code_x_end + 10 and is_mika_item_code(s.text.strip())
                for s in row
            )
            if has_item_code and not is_mitra_keluarga_title_line(combined_zone):
                pass  # lanjut diproses di bawah sebagai section/sub-header row
            else:
                # Jika baris ini adalah sub-header (bold, bukan class token) → proses
                # v11 FIX: fragmen header 2-baris "EKSEKUTIF/ " + "VIP"
                # (dipisah y0 cukup jauh, ~10pt, sehingga masing2 jadi ROW
                # SENDIRI di sini) — potongan PERTAMA masih membawa tanda
                # baca trailing "/" atau "," (mis. "EKSEKUTIF/") sehingga
                # exact-match ke MIKA_CLASS_TOKENS ("EKSEKUTIF" tanpa "/")
                # GAGAL → baris ini lolos sbg sub-header palsu (bocor jadi
                # sales_item_type "EKSEKUTIF/" utk semua item berikutnya
                # sampai sub-header ASLI berikutnya ditemukan — di halaman
                # tanpa sub-header apapun sebelum item pertama, mis. hal.
                # "TARIF ESWL", ini mencemari SEMUA item di section itu).
                # Terverifikasi 130 item ter-dampak di seluruh dokumen.
                # FIX: buang tanda baca trailing sebelum dicocokkan.
                has_class = sum(
                    1 for t in texts_up
                    if t.rstrip("/,") in MIKA_CLASS_TOKENS
                ) >= 1
                has_price = any(is_price_text(s.text) for s in row)
                has_icu   = any(_is_icu_related(t) for t in texts_up)
                has_non_class_label = any(
                    t.rstrip(":").strip() in NON_CLASS_TOKENS for t in texts_up
                ) or _is_non_class_label_row(combined_zone)
                if has_class or has_price or has_icu or has_non_class_label:
                    continue  # ini baris header kolom → skip
                # else: bold sub-header di zona header → proses sebagai type

        # v8 FIX: blok "CATATAN:" (mis. hal. 89) — catatan kaki bernomor di
        # bawah tabel "Jasa Dokter Operasi" (aturan CITO/dokter standby/
        # dst, sama sifatnya dgn halaman KETENTUAN/ATURAN, tapi muncul DI
        # TENGAH halaman alih2 sbg judul halaman sendiri, jadi tidak
        # tertangkap oleh exclusion KETENTUAN/GOLONGAN/ATURAN di atas).
        # Begitu ketemu, SISA baris di halaman ini pasti catatan juga
        # (bukan tabel tarif) — hentikan ekstraksi item sampai akhir
        # halaman, section tetap dilacak.
        _row_combined_up = " ".join(
            s.text.strip() for s in sorted(row, key=lambda s: s.x0)
        ).strip().upper().rstrip(":").strip()
        # v10 FIX: blok "Keterangan :" (mis. hal. 29 "TARIF TINDAKAN
        # PHACOEMULSIFIKASI (OPERASI KATARAK)") tidak dikenali di sini
        # (cuma "CATATAN" yg dicek) — baris footnote pertamanya ("- Harga
        # paket diatas ... apabila diperlukan tindakan dokter anastesi")
        # memang sudah dibuang oleh _looks_like_facility_note() (diawali
        # "-"), TAPI baris LANJUTAN wrap-nya ("maka jasa dokter anastesi
        # sebesar 35% dari honor operator", tanpa bullet/awalan khusus)
        # TIDAK match pola note apapun → lolos ke jalur "orphan
        # continuation" & nyasar ke-tempel ke item_name item TERAKHIR
        # sebelum "Keterangan" (mis. "Dokter Operator" jadi "Dokter
        # Operator maka jasa dokter anastesi sebesar 35% dari honor
        # operator"). FIX: perlakukan "KETERANGAN" sama seperti "CATATAN"
        # — begitu ketemu, SISA baris di halaman ini pasti catatan kaki
        # juga (bukan tabel tarif), hentikan ekstraksi item sampai akhir
        # halaman (section tetap dilacak).
        if _row_combined_up in ("CATATAN", "KETERANGAN"):
            in_notes_block = True
        if in_notes_block:
            continue

        # v8 FIX: tabel "Jasa Dokter Operasi" (hal. 86-89, lihat ColMap.
        # is_dept_grade) — TIDAK ADA kolom kode item sama sekali; kolom
        # kiri hanya "No"/"Department"/"Unit"/"Grade". Nama Department
        # dicetak sbg sel gabungan (rowspan) yg posisi vertikalnya ada DI
        # TENGAH blok baris Grade yg dicakupnya (pola sama seperti sel
        # KODE SAP ber-rowspan, cuma di sini isinya nama departemen, bukan
        # kode) — TIDAK BISA diproses lewat is_section_header_mika/
        # is_data_row_mika biasa (asumsi kode+nama 2 kolom tidak berlaku).
        # Sesuai arahan: section dipaksa "Jasa Dokter Operasi", sales_item_
        # type = nama Department, item_name = "<Department> <Grade>",
        # tanpa item_code. Resolusi Department↔Grade lewat pencocokan
        # jarak-y terdekat (mirip _resolve_orphan_codes), dijalankan
        # SEKALI di akhir (lihat _resolve_dept_names() & pemanggilannya).
        _row_has_mika_code = any(is_mika_item_code(s.text.strip()) for s in row)
        if (col_map.is_dept_grade and not _page_has_any_mika_code
                and row_y >= col_map.y_header and not _row_has_mika_code):
            # v8: guard `row_y >= col_map.y_header` WAJIB — tanpa ini,
            # baris judul halaman ("Jasa Dokter Operasi") DAN baris tahun
            # ("2026") yang posisinya di ATAS baris header kolom ikut
            # masuk cabang "baris teks murni → nama Department" (keduanya
            # tanpa "No", tanpa harga), jadi tercatat sbg dept_event
            # PALSU tambahan (mis. "Jasa Dokter Operasi" y0=44.8). Event
            # palsu ini menggeser SELURUH pemasangan segmen↔nama department
            # berikutnya di halaman itu (lihat _resolve_dept_names(), jalur
            # zip berurutan) kalau jumlah segmen kebetulan cocok dgn jumlah
            # event (termasuk yg palsu ini) — 4 baris pertama (Department
            # sungguhan pertama, mis. "BEDAH UMUM") salah dapat nama
            # "Jasa Dokter Operasi".
            #
            # v8.1 FIX: Baris yang punya kode item MIKA asli (is_mika_item_code)
            # BUKAN baris Grade tabel is_dept_grade — ini baris tarif biasa yang
            # kebetulan muncul di akhir halaman is_dept_grade (mis. hal. 88:
            # "PKTI090001 Paket ESWL 24.790.000 ..."). Guard `not _row_has_mika_code`
            # di atas memastikan baris ini TIDAK masuk jalur is_dept_grade dan
            # langsung jatuh ke jalur is_section_header_mika / is_data_row_mika.
            current_section = "Jasa Dokter Operasi"
            row_sorted_dg = sorted(row, key=lambda s: s.x0)
            has_price_dg = any(_is_price_span(s, col_map) for s in row_sorted_dg)
            no_span_dg = (row_sorted_dg[0] if row_sorted_dg
                          and _ROW_NUMBER_RE.match(row_sorted_dg[0].text.strip())
                          else None)
            # v8: batas kolom "Department"/"Unit" (header x0≈132/151) vs
            # kolom "Grade" (header x0≈253) — dipakai memisahkan teks
            # Department yang KEBETULAN menyatu satu baris fisik dengan
            # baris Grade+harga (lihat catatan di bawah), supaya tidak
            # ikut nyasar jadi awalan grade_text.
            _DEPT_ZONE_X_MAX = 220.0
            if has_price_dg:
                # Baris Grade + harga: teks kolom "Grade" = semua span
                # selain "No" & selain nilai harga, DI ZONA KOLOM GRADE
                # (x0 >= _DEPT_ZONE_X_MAX). Kolom "Department" kadang
                # KEBETULAN jatuh di baris fisik yang SAMA dgn baris Grade
                # (posisi rowspan-center-nya pas berdekatan, mis. hal. 86
                # "BEDAH SARAF" nempel di baris No=21 "9 Khusus 2") — kalau
                # tidak dipisah per-zona, teksnya ikut ke grade_text (mis.
                # "BEDAH SARAF 9 Khusus 2" alih2 "9 Khusus 2" bersih) DAN
                # nama Department itu sendiri gagal tercatat sbg dept_event
                # (bikin baris2 di blok Department itu salah "warisan" nama
                # Department SEBELUMNYA). Span di zona Department pada
                # baris begini tetap dicatat sbg dept_event terpisah.
                grade_parts = [
                    s.text.strip() for s in row_sorted_dg
                    if s is not no_span_dg and s.text.strip()
                    and not _is_price_span(s, col_map)
                    and s.x0 >= _DEPT_ZONE_X_MAX
                ]
                inline_dept_parts = [
                    s.text.strip() for s in row_sorted_dg
                    if s is not no_span_dg and s.text.strip()
                    and not _is_price_span(s, col_map)
                    and s.x0 < _DEPT_ZONE_X_MAX
                ]
                grade_text = " ".join(grade_parts).strip()
                if inline_dept_parts:
                    _record_dept_event(dept_events, row_y, " ".join(inline_dept_parts).strip())
                if not grade_text:
                    continue
                prices_int_dg, prices_raw_dg = assign_prices_mika(row, col_map)
                item = TariffItem(
                    hospital=hospital,
                    file=filename,
                    page=page_num,
                    section=current_section,
                    sales_item_type=_DEPT_GRADE_PENDING,
                    item_code="",
                    item_name=grade_text,
                    prices=prices_int_dg,
                    raw_price_text=prices_raw_dg,
                )
                items.append(item)
                item_row_y.append(row_y)
                type_code_fallback.append("")
                dept_pending_idx.append(len(items) - 1)
                last_item = item
                last_item_row_y = row_y
            elif no_span_dg is None:
                # Baris teks murni tanpa "No" & tanpa harga → nama
                # Department (atau noise lain yg diabaikan bila kosong/
                # terlihat seperti catatan/judul halaman berulang).
                dept_text = " ".join(
                    s.text.strip() for s in row_sorted_dg if s.text.strip()
                ).strip()
                if (dept_text and not _looks_like_facility_note(dept_text)
                        and not _FOOTNOTE_KEYWORD_RE.match(dept_text)
                        and not is_mitra_keluarga_title_line(dept_text)
                        and not _TITLE_TRAILING_YEAR_RE.match(dept_text)
                        and dept_text.upper() not in ("CATATAN", "CATATAN:")):
                    _record_dept_event(dept_events, row_y, dept_text)
            continue

        # Tabel "PENGGOLONGAN OPERASI ..." (GOLONGAN di kolom PALING KIRI,
        # diikuti KODE lalu NAMA — urutan terbalik dari asumsi umum parser
        # MIKA). Ditangani lewat jalur khusus di sini karena zona
        # kode/nama/harga standar (code_x_end/name_x_end) tidak berlaku:
        # GOLONGAN sendiri yang menentukan name_x_end (jadi sangat sempit),
        # sehingga kode & nama yang sebenarnya ada di KANAN GOLONGAN akan
        # salah terklasifikasi kalau lewat is_data_row_mika/assign_prices_mika
        # biasa. Setiap baris data cukup 3 span: [GOLONGAN][KODE][NAMA].
        if col_map.is_golongan and col_map.golongan_leading:
            # v18 FIX: kunci urut (x0-bucket, y0) drpd x0 murni — baris
            # hasil _merge_split_golongan_rows() (fragmen nama dari
            # BEBERAPA baris fisik asli berbeda y0, sama2 jatuh di kolom
            # NAMA/x0 mirip) HARUS tetap tersusun urut atas→bawah yang
            # benar; sort x0 murni berisiko tertukar krn jitter x0 antar
            # baris fisik (bukan penanda urutan baca yang valid di sini).
            # Bucket 40pt jauh lebih lebar drpd jitter x0 wajar (<5pt)
            # tapi tetap jauh lebih sempit drpd jarak antar kolom
            # GOLONGAN/KODE SAP/NAMA sungguhan (selalu >60pt di dokumen
            # ini) — baris SATU fisik biasa (semua span y0 sama) tidak
            # terpengaruh sama sekali oleh perubahan ini.
            row_sorted = sorted(row, key=lambda s: (round(s.x0 / 40) * 40, s.y0))
            gol_span = next((s for s in row_sorted if is_golongan_text(s.text)), None)
            if gol_span is not None:
                rest = [s for s in row_sorted if s is not gol_span]
                code_span = next(
                    (s for s in rest if is_mika_item_code(s.text.strip())), None
                )
                if code_span is not None:
                    name_spans = [s for s in rest if s is not code_span]
                    item_name = " ".join(
                        s.text.strip() for s in name_spans if s.text.strip()
                    ).strip()
                    if item_name:
                        item = TariffItem(
                            hospital=hospital,
                            file=filename,
                            page=page_num,
                            section=current_section,
                            sales_item_type=current_type,
                            item_code=code_span.text.strip().upper(),
                            item_name=item_name,
                            prices={"GOLONGAN": None},
                            raw_price_text={"GOLONGAN": gol_span.text.strip()},
                        )
                        items.append(item)
                        item_row_y.append(row_y)
                        type_code_fallback.append("")
                        last_item = item
                        last_item_row_y = row_y
                        continue
            # Baris tanpa pola [GOLONGAN][KODE][NAMA] lengkap: mungkin
            # lanjutan nama item yang wrap ke baris berikutnya, footnote,
            # atau baris judul/header — bukan item baru.
            combined_txt = " ".join(s.text.strip() for s in row_sorted).strip()
            if (row_y > col_map.y_header_last_row and last_item is not None
                    and combined_txt
                    and not _looks_like_facility_note(combined_txt)
                    and not _FOOTNOTE_KEYWORD_RE.match(combined_txt)
                    and not is_mitra_keluarga_title_line(combined_txt)
                    and not _PAGE_HEADER_RE.match(combined_txt)
                    and not re.fullmatch(r"\d{1,4}", combined_txt)):
                first_c = combined_txt[0]
                if (first_c.islower() or first_c in "(-"
                        or (len(combined_txt) <= 60 and not combined_txt.isupper())):
                    last_item.item_name = (last_item.item_name + " " + combined_txt).strip()
            continue

        # Baris "orphan": HANYA satu kode item berdiri sendiri, tanpa nama
        # & tanpa harga sama sekali (lihat penjelasan panjang di
        # is_orphan_code_row()). Ini BUKAN section/sub-header baru dan
        # BUKAN pula baris data — cuma pecahan kode dari sel KODE SAP yang
        # ber-rowspan 2 BARIS NAMA ATAU LEBIH. Tangani SEBELUM baris ini
        # sempat dicek is_section_header_mika() (yang akan salah
        # mengiranya sub-header baru & merusak current_type/current_section
        # — lihat CATATAN v7 di bagian atas file).
        #
        # TIDAK langsung di-assign ke item manapun di sini (baik mundur
        # maupun maju) — cukup DICATAT posisinya (row_y + kode + sales_item_
        # type aktif saat ini). Kenapa: dari teks semata, jumlah baris yang
        # dicakup satu sel KODE SAP ber-rowspan TIDAK BISA dipastikan di
        # awal (bisa 2 baris seperti hal. 9 "KONA000001"/"KONA000002",
        # bisa 4 baris seperti hal. 68 "RUAB010004") — assignment tegas
        # baru dilakukan BELAKANGAN lewat _resolve_orphan_codes() setelah
        # SELURUH baris halaman diproses, dengan aturan "setiap item tanpa
        # kode pasti ikut ke kode orphan TERDEKAT (by jarak y) yang
        # sales_item_type-nya sama" — jauh lebih akurat daripada menebak
        # arah (maju/mundur) saat itu juga tanpa tahu apa yang akan muncul
        # setelahnya. current_item_code JUGA TIDAK disentuh (supaya tidak
        # "bocor" ke item lain yang tidak terkait sama sekali).
        _orphan_code = is_orphan_code_row(row, col_map)
        if _orphan_code is not None:
            orphan_events.append((row_y, _orphan_code, current_type))
            continue

        # v17 FIX BARU: nama item TERAKHIR terlihat "menggantung" (kurung
        # blm ditutup / diakhiri kata sambung, lihat _looks_incomplete_
        # name()) — baris ini SANGAT mungkin lanjutan wrap-nya, BUKAN
        # sub-header baru, WALAUPUN kata pertamanya kebetulan huruf besar
        # (tanpa fix ini, is_section_header_mika() salah kira sub-header
        # baru krn heuristik lamanya cuma cek huruf besar/kecil kata
        # pertama). Baris bold (banner sungguhan) atau baris yg py kode/
        # harga sendiri (jelas data baru, bukan lanjutan) TIDAK PERNAH
        # ikut jalur ini.
        if (last_item is not None and _looks_incomplete_name(last_item.item_name)
                and not any(s.bold for s in row)
                and not any(is_mika_item_code(s.text.strip()) for s in row)
                and not any(_is_price_span(s, col_map) for s in row)):
            _cont_txt = " ".join(
                s.text.strip() for s in sorted(row, key=lambda s: (round(s.x0), s.y0))
                if s.text.strip() and not _looks_like_facility_note(s.text)
            ).strip()
            if (_cont_txt and len(_cont_txt) <= 100
                    and not re.fullmatch(r"\d{1,4}", _cont_txt)
                    and not _PAGE_HEADER_RE.match(_cont_txt)):
                last_item.item_name = (last_item.item_name + " " + _cont_txt).strip()
                continue

        # Section / sub-header?
        if is_section_header_mika(row, col_map):
            # v8: buang span kolom "No" (nomor urut baris) sebelum
            # digabung jadi teks section/sales_item_type — lihat catatan
            # panjang di _strip_row_number_text().
            _row_num_texts = _strip_row_number_text(row)
            _row_for_combine = [s for s in row if s.text.strip() not in _row_num_texts]
            combined_full = " ".join(s.text for s in sorted(_row_for_combine, key=lambda s: s.x0)).strip()
            combined = " ".join(s.text for s in _row_for_combine
                                if s.x0 < col_map.name_x_end + 40).strip()

            # Baris judul halaman ke-2/ke-3: "MITRA KELUARGA ... PER ...
            # 2026" atau baris tanggal "PER 1 JANUARI 2026" berdiri
            # sendiri → SKIP total, jangan pernah masuk ke section maupun
            # sales_item_type.
            if is_mitra_keluarga_title_line(combined_full) or _PER_DATE_LINE_RE.match(combined_full) or _TAHUN_LINE_RE.match(combined_full):
                continue

            if combined and not is_price_text(combined):
                texts_up = combined.strip().upper()
                if texts_up in NON_CLASS_TOKENS or _is_non_class_label_row(combined):
                    pass  # skip label kolom (termasuk "KODE SAP"/"NAMA
                    # LAYANAN SAP"/"SAP" gaya Cikarang — lihat
                    # _is_non_class_label_row())
                elif row_y < col_map.y_header and _PAGE_HEADER_RE.match(combined):
                    # PENTING: hanya terima sebagai JUDUL SECTION baru kalau
                    # baris ini secara posisi berada DI ATAS baris header
                    # kolom (row_y < col_map.y_header) — persis judul halaman
                    # MIKA yang selalu tercetak sebelum tabel kelas harga.
                    # Tanpa syarat posisi ini, sub-header DI DALAM tabel yang
                    # kebetulan juga berawalan "TARIF" (mis. "TARIF TINDAKAN
                    # MEDIS KHUSUS" di bawah tabel "TARIF TINDAKAN MEDIS",
                    # hal. 14 PDF Sidoarjo) salah dikira judul section baru
                    # dan MENIMPA section asli — padahal seharusnya jadi
                    # sales_item_type (lihat cabang else di bawah). Section
                    # judul halaman yang genuinely di atas tabel sudah
                    # ditangani lebih dulu oleh detect_page_headers() /
                    # page_headers event loop di atas; cabang ini cuma
                    # fallback untuk kasus yang lolos dari situ.
                    current_section = clean_section_title(combined)
                    current_type    = ""
                    current_item_code = ""
                    type_block_start_idx = len(items)
                elif _PERCENT_TEXT_RE.search(combined_full):
                    # Pola "X% ..." (mis. "34% dari Dokter Angiografi") →
                    # BUKAN sales_item_type, tapi item tersendiri dengan
                    # harga berupa formula persentase. Gabungkan nama +
                    # teks "X% ..." jadi satu item_name, jangan ubah
                    # current_type / current_item_code.
                    # v19 FIX: guard posisi `s.x0 < col_map.code_x_end +
                    # 10` DIBUANG — utk tabel TANPA kolom kode sama sekali
                    # (mis. hal. 9-11 "TARIF PEMAKAIAN KAMAR OPERASI DAN
                    # HONOR DOKTER", lihat catatan panjang di
                    # _merge_caption_code_percent_rows()), code_x_end
                    # jatuh ke default fallback generik 80.0 padahal kode
                    # sungguhan baris ini ("OPRD990003") x0-nya jauh lebih
                    # kanan (≈112.5, posisi caption aslinya di PDF) — guard
                    # posisi lama membuang kode yang SUDAH BENAR ditemukan
                    # is_mika_item_code(). Sama seperti alasan v16 di
                    # is_sales_item_type_with_code(): is_mika_item_code()
                    # sendiri sudah regex ketat (match SELURUH teks span),
                    # aman dipakai tanpa guard posisi tambahan.
                    code_spans_pct = [
                        s for s in row if is_mika_item_code(s.text.strip())
                    ]
                    code_texts_pct = {s.text.strip() for s in code_spans_pct}
                    # Buang span nomor urut baris (kolom "NO", mis. "1") yang
                    # posisinya di sebelah kiri kolom kode — kalau tidak,
                    # angkanya ikut nyasar jadi awalan item_name (mis. "1
                    # Administrasi Rawat Inap 8% dari Total Tagihan
                    # Maksimal" alih-alih "Administrasi Rawat Inap 8% dari
                    # Total Tagihan Maksimal").
                    row_num_x_cutoff = (min(s.x0 for s in code_spans_pct)
                                        if code_spans_pct else col_map.code_x_end)
                    name_parts_pct = [
                        s.text.strip() for s in sorted(row, key=lambda s: s.x0)
                        if s.text.strip() and s.text.strip() not in code_texts_pct
                        and not (re.fullmatch(r"\d{1,3}", s.text.strip())
                                 and s.x0 < row_num_x_cutoff)
                    ]
                    # v12 FIX: item_code dari current_item_code DITUNDA
                    # (bukan diisi langsung) — lihat catatan panjang di
                    # jalur "Data row?" ttg kenapa fallback ini harus
                    # menunggu _resolve_orphan_codes() lebih dulu.
                    pct_item_code = (code_spans_pct[0].text.strip().upper()
                                      if code_spans_pct else "")
                    pct_type_fallback = "" if code_spans_pct else current_item_code
                    pct_item_name = " ".join(name_parts_pct).strip()
                    item = TariffItem(
                        hospital=hospital,
                        file=filename,
                        page=page_num,
                        section=current_section,
                        sales_item_type=current_type,
                        item_code=pct_item_code,
                        item_name=pct_item_name,
                        # v11 PERUBAHAN PERMINTAAN USER: item dengan harga
                        # berupa formula persentase (mis. "34% dari Dokter
                        # Angiografi") TIDAK punya harga per-kelas kamar
                        # sungguhan (bukan VIP/I/II/III/RJ terpisah — cuma
                        # SATU formula persentase yang berlaku umum).
                        # Sempat diisi 0 di SEMUA kolom kelas kamar
                        # (redundan/menyesatkan), lalu direvisi user: cukup
                        # SATU field generik "HARGA" saja = 0, bukan
                        # diulang di tiap kelas kamar.
                        prices={"HARGA": 0},
                        raw_price_text={"HARGA": "0"},
                    )
                    items.append(item)
                    item_row_y.append(row_y)
                    type_code_fallback.append(pct_type_fallback)
                    last_item = item
                    last_item_row_y = row_y
                else:
                    # Sub-header dalam tabel → sales_item_type. Kalau baris
                    # ini punya kode sendiri (mis. "CATA010001 Angiografi
                    # Koroner"), kode itu jadi item_code default untuk
                    # baris-baris data di bawahnya yang tidak punya kode
                    # sendiri (mis. "Jasa dr Operator", "Ruang Angiografi").
                    has_code, type_from_code, code_from_type = is_sales_item_type_with_code(row, col_map)
                    # v12 FIX (contoh: hal. 4 "RUAA020004 Perina • Fasilitas
                    # Standard untuk ruang Perinatologi" — SATU baris fisik
                    # [kode][nama kamar][bullet fasilitas], TANPA harga sama
                    # sekali karena PDF sumbernya memang tidak mencetak
                    # harga utk baris ini, diapit baris kamar lain yg justru
                    # punya harga & lolos jalur "Data row?" normal spt
                    # biasa). Baris begini ikut cocok pola umum "sub-header
                    # berkode" (has_code=True) — SAH utk kasus generik (mis.
                    # "RHBA010000 Tindakan Dokter Rehabilitasi Medik", yang
                    # kodenya memang sengaja "diwariskan" ke banyak baris
                    # TANPA kode di bawahnya) — TAPI baris tabel kamar
                    # begini beda strukturnya: nama kamarnya SELALU diikuti
                    # bullet fasilitas (kolom "FASILITAS") di baris fisik
                    # yang SAMA, ciri yang TIDAK PERNAH muncul di sub-header
                    # kategori generik manapun. Sinyal itu dipakai utk
                    # membedakan: kalau baris berkode ini JUGA memuat span
                    # bullet fasilitas, ia bukan header kategori sungguhan —
                    # cukup SATU baris kamar yang kebetulan harganya kosong
                    # di PDF — jadi diperlakukan PERSIS spt baris data biasa
                    # (item sendiri, prices kosong), current_type/
                    # current_item_code TIDAK disentuh sama sekali (supaya
                    # tidak "bocor" jadi sales_item_type baris2 berikutnya,
                    # mis. NICU/ICCU/PICU yg harusnya independen).
                    _row_has_facility_note = any(
                        _looks_like_facility_note(s.text) for s in row
                    )
                    if has_code and _row_has_facility_note:
                        _name_no_note = " ".join(
                            s.text.strip() for s in sorted(row, key=lambda s: s.x0)
                            if s.text.strip() and s.text.strip().upper() != code_from_type
                            and not _looks_like_facility_note(s.text)
                        ).strip()
                        if _name_no_note:
                            items.append(TariffItem(
                                hospital=hospital, file=filename, page=page_num,
                                section=current_section, sales_item_type=current_type,
                                item_code=code_from_type, item_name=_name_no_note,
                                prices={}, raw_price_text={},
                            ))
                            item_row_y.append(row_y)
                            type_code_fallback.append("")
                        last_header_y = row_y
                        continue
                    # v20 FIX: baris BERKODE (bukan kode kategori "....0000") yg
                    # harganya KOSONG di PDF (hal. 81 "CSDA000465 Set CSSD Non
                    # Billable"; hal. 82 "FRM0000001 Obat Generic" ... 9 baris)
                    # adalah ITEM sungguhan tanpa tarif, bukan sub-header.
                    # Sebelumnya tertelan jadi sales_item_type & hilang dari
                    # output. Dicatat sbg item dgn semua kelas harga = null;
                    # current_type TIDAK disentuh.
                    _next_same_code = (
                        _ri20 + 1 < len(rows)
                        and any(s.text.strip().upper() == code_from_type
                                for s in rows[_ri20 + 1])
                    )
                    if (has_code and code_from_type
                            and not _next_same_code
                            and not code_from_type.endswith("0000")
                            and not col_map.is_golongan
                            and not col_map.is_dept_grade
                            and col_map.cols):
                        _nm20 = " ".join(
                            s.text.strip() for s in sorted(row, key=lambda s: s.x0)
                            if s.text.strip()
                            and s.text.strip().upper() != code_from_type
                            and not is_price_text(s.text)
                        ).strip()
                        if _nm20:
                            items.append(TariffItem(
                                hospital=hospital, file=filename, page=page_num,
                                section=current_section, sales_item_type=current_type,
                                item_code=code_from_type, item_name=_nm20,
                                prices={c[0]: None for c in col_map.cols},
                                raw_price_text={c[0]: "" for c in col_map.cols},
                            ))
                            item_row_y.append(row_y)
                            type_code_fallback.append("")
                            last_header_y = row_y
                            continue
                    type_text = type_from_code if has_code else combined
                    y_gap = row_y - last_header_y
                    # v8 FIX (final): setiap sub-header baru SELALU REPLACE
                    # current_type — TIDAK pernah di-append/merge.
                    #
                    # LATAR BELAKANG: versi lama (y_gap <= 20 → append) dibuat
                    # untuk menangani nama sub-header 2-baris, mis. nama
                    # Department tabel Jasa Dokter Operasi. Tapi nama-nama
                    # Department tersebut SUDAH ditangani oleh jalur khusus
                    # _record_dept_event() / _resolve_dept_names(), sehingga
                    # logika merge di sini TIDAK DIPERLUKAN dan justru
                    # menyebabkan BUG GANDA:
                    # (a) "RUANG TINDAKAN ANGIOGRAFI" (y=293) + "ANGIOGRAFI
                    #     MULTIPLE" (y=302, gap=9px, tanpa data di antara) →
                    #     salah merge jadi "RUANG TINDAKAN ANGIOGRAFI ANGIOGRAFI
                    #     MULTIPLE" (2 item terdampak, hal. 7).
                    # (b) "ANASTESI ANGIOGRAFI" (y=147) + 1 data-row (y=157) +
                    #     "OPERATOR MULTIPLE ANGIOGRAFI" (y=168, gap dari header
                    #     sebelumnya = 20.9px ≈ ≤ 20 karena float) → append ke
                    #     "ANASTESI ANGIOGRAFI OPERATOR MULTIPLE ANGIOGRAFI"
                    #     (2 item terdampak, hal. 90).
                    # (c) "ANGIOGRAFI PAIN MANAGEMENT" (y=331) + 1 data-row
                    #     (y=341) + "ANGIOGRAFI JANTUNG" (y=350, gap antar-header
                    #     = 19px) → append ke "ANGIOGRAFI PAIN MANAGEMENT
                    #     ANGIOGRAFI JANTUNG" (53 item terdampak, hal. 7-8).
                    # Solusi terbersih: ALWAYS REPLACE. Tidak ada sub-header
                    # 2-baris asli di PDF ini yang butuh merge di sini.
                    current_type = type_text
                    current_item_code = code_from_type if has_code else ""
                    type_block_start_idx = len(items)
                last_header_y = row_y
            continue

        # Data row?
        if is_data_row_mika(row, col_map):
            item_code, item_name = extract_item_code_and_name(row, col_map)
            prices_int, prices_raw = assign_prices_mika(row, col_map)

            # Baris tanpa kode DAN tanpa nama (mis. baris "TOTAL"/subtotal
            # paket tindakan yang kebetulan sejajar kolom harga) bukan item
            # tersendiri — lewati supaya tidak jadi baris kosong di output.
            if not item_code and not item_name:
                continue

            # Baris "Total" (subtotal penjumlahan baris-baris di atasnya
            # dalam satu paket tindakan) bukan item tersendiri — lewati.
            if item_name.strip().lower() == "total":
                continue

            # v12 FIX BESAR: fallback item_code dari current_item_code
            # (kode sales_item_type/sub-header aktif, mis. "CATA010001
            # Angiografi Koroner") DITUNDA sampai SETELAH
            # _resolve_orphan_codes() dijalankan — TIDAK diisi langsung
            # di sini lagi seperti versi lama.
            #
            # BUG lama: baris ini SELALU langsung mengisi item_code kalau
            # baris data tidak punya kode sendiri, TERLEPAS apakah ada
            # kode "orphan" (lihat is_orphan_code_row()) yang JAUH LEBIH
            # SPESIFIK & lebih dekat berlaku utk baris ini. Karena
            # _resolve_orphan_codes() (dipanggil belakangan) SKIP item
            # yang item_code-nya SUDAH TERISI (`if item.item_code:
            # continue`), fallback current_item_code yang eager ini
            # SELALU MENANG duluan — kode orphan yang benar tidak pernah
            # sempat dipakai. Contoh nyata (hal. 6-7, "TARIF JASA
            # KONSULTASI & ADMINISTRASI"): baris kode tunggal "KONA000002"
            # tercetak PERSIS di antara "Konsultasi Umum IGD" & "Konsultasi
            # Umum Poli Umum" (kode orphan ber-rowspan utk keduanya +
            # "Konsultasi Akupuntur"), tapi ketiganya malah salah dapat
            # item_code "KONA000000" (kode sub-header "Konsultasi Medis"
            # yang JAUH lebih generik) karena current_item_code sempat
            # terisi duluan sebelum orphan resolver jalan.
            #
            # FIX: item_code TETAP dibiarkan kosong di sini kalau baris
            # ini tidak punya kode sendiri (supaya _resolve_orphan_codes()
            # masih bisa mengisi item ini dengan kode orphan terdekat kalau
            # ada) — current_item_code cuma DICATAT sbg kandidat fallback
            # TERAKHIR (dipakai belakangan HANYA kalau _resolve_orphan_
            # codes() ternyata tidak menemukan kode orphan yang cocok utk
            # item ini).
            _type_fallback_for_item = "" if item_code else current_item_code

            # Kasus PDF tertentu (mis. halaman paket Sleep Clinic): judul
            # paket ("Paket Sleep Test OSA") tertangkap sebagai
            # sales_item_type, sementara baris kode+harganya sendiri tidak
            # punya teks nama sama sekali (nama & kode+harga tidak sejajar
            # baris karena diselingi bullet fasilitas). Kalau item_name
            # kosong, pakai sales_item_type sebagai nama item.
            if not item_name and current_type:
                item_name = current_type

            # v17: halaman golongan-block (mis. "OPRD990001 (Jasa Dokter
            # Operaror)") tidak py kolom kode per-item terpisah — kode
            # sungguhan baru diketahui belakangan dari fragmen KODE SAP
            # yg dikumpulkan di sap_events sepanjang blok section ini.
            # Tandai dgn sentinel, resolusi akhir di
            # _resolve_sap_golongan_blocks() (dipanggil setelah loop).
            if col_map.sap_is_golongan_block and not item_code:
                item_code = _SAP_GOLONGAN_PENDING

            item = TariffItem(
                hospital=hospital,
                file=filename,
                page=page_num,
                section=current_section,
                sales_item_type=current_type,
                item_code=item_code,
                item_name=item_name,
                prices=prices_int,
                raw_price_text=prices_raw,
                item_name_his=_LAST_HIS_NAME_V20,
            )
            items.append(item)
            item_row_y.append(row_y)
            type_code_fallback.append(_type_fallback_for_item)
            last_item = item
            last_item_row_y = row_y
            continue

        # Orphan continuation (lanjutan nama item yang wrap ke baris berikutnya)
        if last_item is not None:
            left_spans = [
                s for s in row
                if s.x0 < col_map.name_x_end + 10
                and not _looks_like_facility_note(s.text)
            ]
            has_price  = any(_is_price_span(s, col_map) for s in row)
            has_code   = any(is_mika_item_code(s.text.strip()) for s in left_spans)
            # Jangan gabung apapun jika baris ini mengandung catatan/fasilitas bullet
            has_note   = any(_looks_like_facility_note(s.text) for s in row if s.x0 < col_map.name_x_end + 10)
            if not has_price and not has_code and not has_note and left_spans:
                cont_txt = " ".join(s.text.strip() for s in left_spans
                                    if not is_price_text(s.text)).strip()
                # Jangan gabung jika ini baris section header panjang
                # Buang nomor halaman footer (baris pendek berisi hanya digit)
                is_page_number = bool(re.fullmatch(r"\d{1,4}", cont_txt))
                if (cont_txt and len(cont_txt) <= 100 and not is_page_number
                        and not _PAGE_HEADER_RE.match(cont_txt)):
                    # Hanya jika terlihat seperti lanjutan (huruf kecil, tanda kurung, dll.)
                    first_c = cont_txt[0] if cont_txt else ""
                    if (first_c.islower() or first_c in "(-"
                            or (len(cont_txt) <= 50 and not cont_txt.isupper())):
                        last_item.item_name = (last_item.item_name + " " + cont_txt).strip()

    _resolve_orphan_codes(items, item_row_y, orphan_events)
    # v17: resolusi blok golongan (KODE SAP rowspan tanpa kolom kode
    # per-item) — lihat catatan panjang di _resolve_sap_golongan_blocks().
    _resolve_sap_golongan_blocks(items, item_row_y, sap_events)
    # v12 FIX: fallback item_code dari current_item_code (dicatat per-item
    # di type_code_fallback, lihat catatan panjang di jalur "Data row?")
    # BARU diterapkan di SINI, SETELAH _resolve_orphan_codes() selesai —
    # cuma utk item yang MASIH tidak punya item_code sama sekali (baik
    # dari barisnya sendiri MAUPUN dari resolusi kode orphan). Urutan
    # prioritas akhir: (1) kode di baris itu sendiri, (2) kode orphan
    # ber-rowspan terdekat, (3) kode sub-header/type aktif — persis
    # urutan yang dimaksud desain aslinya, tapi sekarang benar2 dihormati.
    for _i, _item in enumerate(items):
        if not _item.item_code and _i < len(type_code_fallback) and type_code_fallback[_i]:
            _item.item_code = type_code_fallback[_i]
    last_dept_name = _resolve_dept_names(
        items, item_row_y, dept_pending_idx, dept_events, inherited_dept_name
    )
    return items, col_map, current_section, current_type, current_item_code, last_dept_name



# ─────────────────────────────────────────────────────────────
# PDF PARSER
# ─────────────────────────────────────────────────────────────

def parse_pdf(pdf_path: str | Path, password: Optional[str] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    doc = fitz.open(str(pdf_path))

    if doc.is_encrypted:
        if password:
            if not doc.authenticate(password):
                doc.close()
                raise ValueError(f"Password salah untuk '{pdf_path.name}'")
        else:
            doc.close()
            raise ValueError(
                f"PDF '{pdf_path.name}' terenkripsi. Gunakan parse_pdf(path, password='...')"
            )

    all_items: list[TariffItem] = []
    col_map: Optional[ColMap] = None
    section    = ""
    sales_type = ""
    item_code_state = ""
    dept_name_state = ""

    for page_num in range(len(doc)):
        page = doc[page_num]
        # v11: halaman "TARIF PROSEDUR OPERASI" (layout transposed unik,
        # lihat docstring _extract_tarif_prosedur_operasi_page) butuh
        # jalur ekstraksi terpisah total dari pipeline ColMap umum.
        # Dideteksi dari baris pertama teks halaman (judul MIKA selalu di
        # baris pertama, lihat catatan panjang soal ini di tempat lain).
        _lead_lines = [ln.strip().upper() for ln in page.get_text().strip().splitlines()[:3]]
        if "TARIF PROSEDUR OPERASI" in _lead_lines:
            items = _extract_tarif_prosedur_operasi_page(
                page=page, page_num=page_num + 1,
                filename=pdf_path.name, hospital=hospital,
            )
            all_items.extend(items)
            col_map = None
            section = "TARIF PROSEDUR OPERASI"
            sales_type = ""
            item_code_state = ""
            dept_name_state = ""
            continue
        # v14: halaman 2-kolom bersebelahan (hal. 150 Waru "HOMECARE",
        # lihat docstring _extract_two_column_page) — dicek SEBELUM RANK
        # krn keduanya sama2 butuh row-grouping; murah & saling eksklusif.
        _spans_check = extract_spans(page)
        _rows_check = group_into_rows(_spans_check) if _spans_check else []
        if _rows_check and _is_two_column_page(_rows_check):
            items = _extract_two_column_page(
                page=page, page_num=page_num + 1,
                filename=pdf_path.name, hospital=hospital,
                inherited_section=section,
            )
            all_items.extend(items)
            if items:
                section = items[-1].section
            col_map = None
            sales_type = ""
            item_code_state = ""
            continue
        # v14: halaman ber-kolom "RANK" (hal. 8-9 Waru, lihat docstring
        # _extract_rank_consultation_page) — jalur ekstraksi terpisah,
        # sama alasannya dgn TARIF PROSEDUR OPERASI di atas.
        if _is_rank_consultation_page(page):
            items = _extract_rank_consultation_page(
                page=page, page_num=page_num + 1,
                filename=pdf_path.name, hospital=hospital,
                inherited_section=section,
            )
            all_items.extend(items)
            if items:
                section = items[-1].section
            col_map = None
            sales_type = ""
            item_code_state = ""
            continue
        items, col_map, section, sales_type, item_code_state, dept_name_state = parse_page(
            page=page,
            page_num=page_num + 1,
            hospital=hospital,
            filename=pdf_path.name,
            inherited_col_map=col_map,
            inherited_section=section,
            inherited_type=sales_type,
            inherited_item_code=item_code_state,
            inherited_dept_name=dept_name_state,
        )
        all_items.extend(items)

    doc.close()

    # ── v9 POST-PROCESS: perbaiki blok rowspan kode+dept "nyasar" ────────
    # (lihat docstring _fix_rowspan_dept_kelas_blocks, mis. hal. 44 Bekasi
    # "TARIF JASA VISIT/KONSULTASI DOKTER").
    _fix_rowspan_dept_kelas_blocks(all_items)

    # ── v8 POST-PROCESS: bersihkan sisa _DEPT_GRADE_PENDING ──────────────
    # Item tabel "Jasa Dokter Operasi" yang nama Department-nya TIDAK
    # berhasil di-resolve oleh _resolve_dept_names() (biasanya segmen LAST
    # halaman terakhir section ini, karena nama dept-nya tidak pernah
    # tercetak di halaman manapun) masih punya
    # sales_item_type = _DEPT_GRADE_PENDING.
    # Strategi: cari nama dept dari item BERIKUTNYA yang sudah ter-resolve
    # dalam section "Jasa Dokter Operasi"; kalau tidak ada, gunakan item
    # SEBELUMNYA yang sudah ter-resolve. Kalau keduanya tidak ada (tidak
    # mungkin terjadi di PDF ini), fallback ke string kosong.
    _jdo = "Jasa Dokter Operasi"
    pending_indices = [
        i for i, it in enumerate(all_items)
        if it.sales_item_type == _DEPT_GRADE_PENDING and it.section == _jdo
    ]
    if pending_indices:
        # Bangun lookup (index → nama dept) dari item yang sudah resolved
        resolved_map: dict[int, str] = {
            i: it.sales_item_type
            for i, it in enumerate(all_items)
            if it.section == _jdo and it.sales_item_type != _DEPT_GRADE_PENDING
        }
        resolved_indices = sorted(resolved_map)
        import bisect
        for pi in pending_indices:
            # Cari item resolved BERIKUTNYA (forward)
            pos = bisect.bisect_right(resolved_indices, pi)
            dept_name = ""
            if pos < len(resolved_indices):
                dept_name = resolved_map[resolved_indices[pos]]
            elif pos > 0:
                dept_name = resolved_map[resolved_indices[pos - 1]]
            all_items[pi].sales_item_type = dept_name
            if dept_name:
                all_items[pi].item_name = (
                    f"{dept_name} {all_items[pi].item_name}".strip()
                )

    # ── v9.1 POST-PROCESS: buang tabel "PENGGOLONGAN OPERASI ..." yang
    # HANYA berupa klasifikasi golongan (label teks "GOL. I (KECIL)", dst,
    # bukan harga Rupiah) — sesuai permintaan user, item golongan begini
    # tidak perlu masuk output tarif. Dikenali lewat prices dict yang
    # PERSIS cuma berisi satu key "GOLONGAN" (lihat ColMap.is_golongan).
    # PENTING: beberapa halaman berjudul SAMA ("PENGGOLONGAN OPERASI BEDAH
    # SYARAF", hal. 49-50) TERNYATA berisi tabel harga Rupiah SUNGGUHAN
    # (SUITE/EXECUTIVE/I,R.KHUSUS/II/III,ODC), BUKAN klasifikasi golongan
    # — filter ini HANYA membuang berdasarkan STRUKTUR prices (key tunggal
    # "GOLONGAN"), bukan berdasarkan judul section, supaya halaman begini
    # TETAP masuk output.
    # ── v9.1 (RS lain) buang tabel "PENGGOLONGAN OPERASI ..." yang HANYA
    # berupa klasifikasi golongan (key tunggal "GOLONGAN", label teks
    # "Kecil"/"Sedang 1"/dst, bukan harga Rupiah) — permintaan user branch
    # lain saat itu. v13 (Kenjeran): filter ini DIMATIKAN atas permintaan
    # user saat ini — di file Kenjeran, section "PENGGOLONGAN PROSEDUR
    # OPERASI" mencakup ~93 dari 239 halaman PDF (kode+nama prosedur+
    # kelas golongan operasi, dipakai utk menentukan tarif KAMAR OPERASI &
    # JASA DOKTER OPERATOR per golongan) — data referensi yang sah dan
    # signifikan, bukan noise, jadi TETAP disertakan di output (prices
    # berisi {"GOLONGAN": "<label>"}, bukan Rupiah). Baris kode aktifkan
    # kembali (uncomment) kalau ingin kembali ke perilaku buang-golongan.
    # all_items = [
    #     it for it in all_items
    #     if set(it.prices.keys()) != {"GOLONGAN"}
    # ]

    result = [asdict(item) for item in all_items]

    # ── v10 POST-PROCESS: normalisasi kolom komponen tindakan/operasi ────
    # (KAMAR OPERASI/DOKTER OPERATOR/DOKTER ANESTESI/TOTAL TARIF UMUM di
    # hal. "TARIF TINDAKAN BEDAH PLASTIK ESTETIKA"; SEWA VK/DOKTER OBSGYN/
    # DOKTER ANESTESI di hal. "TARIF TINDAKAN KEBIDANAN DI KAMAR
    # BERSALIN") — atas permintaan user, kolom-kolom begini BUKAN
    # merepresentasikan variasi tarif per KELAS KAMAR (seperti
    # VIP/SUITE/KELAS I/II/III di section lain), melainkan KOMPONEN BIAYA
    # yang berbeda-beda utk satu tindakan/kode yang SAMA. Sebelumnya
    # tersimpan sebagai SATU baris dengan prices berisi 3-4 key sekaligus;
    # dinormalisasi di sini jadi SATU BARIS PER KOMPONEN, dengan komponen
    # itu sendiri dipindah jadi sales_item_type (mis. "kamar operasi",
    # "dokter operator") supaya konsisten dgn skema section lain (yang
    # sales_item_type-nya juga berupa 1 label per baris, bukan gabungan).
    result = normalize_operator_component_rows(result)

    # ── v20 POST-PROCESS ─────────────────────────────────────────────
    result = _postprocess_v20(result)

    return result



# ─────────────────────────────────────────────────────────────
# v20 POST-PROCESS
# ─────────────────────────────────────────────────────────────
_PERCENT_IN_NAME_RE = re.compile(r"(\d+(?:\s+\d/\d|[.,]\d+)?)\s*%")
_LEADING_ROWNUM_RE = re.compile(r"^\d{1,2}\s+(?=[A-Za-z])")


def _percent_value_v20(txt: str) -> Optional[float]:
    m = _PERCENT_IN_NAME_RE.search(txt)
    if not m:
        return None
    s = m.group(1).strip()
    try:
        if "/" in s:
            whole, frac = s.split()
            a, b = frac.split("/")
            return float(whole) + float(a) / float(b)
        return float(s.replace(",", "."))
    except Exception:
        return None


def _postprocess_v20(result: list[dict]) -> list[dict]:
    out: list[dict] = []
    for it in result:
        prices = it.get("prices") or {}
        raw = it.get("raw_price_text") or {}
        name = it.get("item_name", "")

        # (a) Lampiran Penggolongan Operasi: label golongan dipisah ke field
        #     `golongan`; prices/raw_price_text dikosongkan (bukan harga).
        if set(prices.keys()) == {"GOLONGAN"}:
            lab = re.sub(r"\s+", " ", str(raw.get("GOLONGAN", "") or "")).strip().upper()
            it["golongan"] = lab
            it["prices"] = {}
            it["raw_price_text"] = {}
        # (b) Baris PERSENTASE (mis. "Honor Dokter Anestesi 34 % dari jasa
        #     dokter operator", "Administrasi 7 % dari total tagihan"):
        #     sebelumnya tercatat sbg harga 0 ({"HARGA": 0}) -> salah.
        elif (list(prices.keys()) == ["HARGA"] and prices.get("HARGA") in (0, None)
                and _percent_value_v20(name) is not None):
            pv = _percent_value_v20(name)
            it["prices"] = {"PERSENTASE": pv}
            it["raw_price_text"] = {"PERSENTASE": _PERCENT_IN_NAME_RE.search(name).group(0)}
            it["item_name"] = _LEADING_ROWNUM_RE.sub("", name).strip()

        it.setdefault("item_name_his", "")
        it.setdefault("golongan", "")
        # urutan field: item_name_his tepat setelah item_name
        ordered = {}
        for k in ("hospital", "file", "page", "section", "sales_item_type",
                  "item_code", "item_name", "item_name_his", "golongan",
                  "prices", "raw_price_text"):
            ordered[k] = it.get(k, "" if k not in ("prices", "raw_price_text") else {})
        for k, v in it.items():
            if k not in ordered:
                ordered[k] = v
        out.append(ordered)
    return out


# ─────────────────────────────────────────────────────────────
# BATCH PARSER
# ─────────────────────────────────────────────────────────────

def parse_folder(
    folder: str | Path,
    output_json: Optional[str | Path] = None,
    verbose: bool = True,
    passwords: Optional[dict[str, str]] = None,
) -> list[dict]:
    folder = Path(folder)
    pdf_files = sorted(folder.rglob("*.pdf"))
    if verbose:
        print(f"Ditemukan {len(pdf_files)} PDF di {folder}")
    all_results: list[dict] = []
    stats: dict[str, int] = {}
    for pdf_path in pdf_files:
        if verbose:
            print(f"  Parsing: {pdf_path.name} ... ", end="", flush=True)
        try:
            pwd = (passwords or {}).get(pdf_path.name)
            items = parse_pdf(pdf_path, password=pwd)
            all_results.extend(items)
            stats[pdf_path.name] = len(items)
            if verbose:
                print(f"{len(items)} item")
        except Exception as e:
            stats[pdf_path.name] = -1
            if verbose:
                print(f"ERROR: {e}")

    if output_json:
        output_json = Path(output_json)
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        if verbose:
            size_kb = output_json.stat().st_size / 1024
            print(f"\nSaved {len(all_results)} item → {output_json} ({size_kb:.1f} KB)")

    if verbose:
        print("\n── Ringkasan ──")
        for fname, count in stats.items():
            status = f"{count} item" if count >= 0 else "GAGAL"
            print(f"  {fname}: {status}")
        print(f"\nTotal: {len(all_results)} item dari {len(pdf_files)} PDF")

    return all_results


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    import argparse

    ap = argparse.ArgumentParser(description="Parser tarif MIKA (RS Mitra Keluarga) PDF")
    ap.add_argument("input",  help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None,
                    help="Path output JSON (default: mika_tariff.json di folder input)")
    ap.add_argument("-p", "--password", default=None,
                    help="Password PDF jika terenkripsi")
    ap.add_argument("-q", "--quiet", action="store_true", help="Minimal output")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "mika_tariff.json"
        parse_folder(input_path, output_json=out, verbose=not args.quiet,
                     passwords={} if not args.password else None)
    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        items = parse_pdf(input_path, password=args.password)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            print(f"Saved {len(items)} item → {args.output}")
        else:
            print(f"Total {len(items)} item. Preview 5 pertama:\n")
            for item in items[:5]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
                print()
    else:
        print(f"ERROR: {input_path} bukan folder atau file PDF yang valid")
        sys.exit(1)
