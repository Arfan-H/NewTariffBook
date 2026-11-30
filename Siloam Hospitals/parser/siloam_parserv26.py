r"""
siloam_parserv26.py
====================
v26 (dari v25) — khusus PDF "Tarif 2026 - RS Siloam Dhirga Surya Medan"
(39 halaman, halaman 1 cover gambar tanpa teks, halaman 2-38 tabel tarif,
halaman 39 header tabel + kotak "Catatan:" tanpa item). Pola PDF ini:
  * TIDAK ada item_code dan TIDAK ada section berjenjang A-K (tidak ada TOC,
    tidak ada baris "A. ...") → field `section` memang kosong untuk semua item.
  * 11 kolom kelas harga, header "SALES ITEM | OPD | ED | KELAS 3 | BASIC |
    STANDARD | DELUXE | VIP | VIP DELUXE | VVIP | EXECUTIVE SUITE |
    PRESIDENTIAL SUITE" (bold, latar biru muda) diulang di SETIAP halaman.
  * 12 sales_item_type = baris kategori bold berlatar KUNING (Title Case):
    Administrative Charge, Anesthetist, Bed Rental, Consultation and Visit,
    Diagnostic, Laboratory, Medical Equipment Rental, Other Service and
    Charge, Procedure and Therapy, Procedure Room Rental, Radiology, Surgeon.
  * Tabel berkisi penuh: SETIAP baris data dibatasi garis horizontal
    (rect tipis selebar tabel) dan setiap kolom dibatasi garis vertikal.
    1 baris kisi = TEPAT 1 item. Nama panjang di-wrap 2-3 baris DI DALAM
    sel yang sama (tinggi baris 10.7 / 16 pt, bukan 5.3 pt).
  * Jarak antar baris hanya ~5.3 pt, font 4.3 pt.

  FIX 26a – ROOT CAUSE 7 item HILANG (ter-merge ke item lain), divalidasi
            terhadap PDF: 'ADMINISTRATION FEE IPD'+'EMERGENCY SWAB FEE',
            'GP CLINIC CONSULTATION OTHERS'+'IPD CONSULTATION/VISIT I_1',
            'IPD CONSULTATION/VISIT RMO OTHERS'+'MCU EXAMINATION SP',
            'BED EXTRA'+'CRITICAL CARE SURCHARGE', 'ADVANCE HOMECARE
            SERVICE FEE 10-30 KM'+'... >30 KM', 'EXERCISE'+'EXPRESS SERVICE
            FEE', 'PACKAGE NURSE HOMECARE 24 HOUR'+'PACKAGE SEWA ELECTRIC
            BED...'. Pola: dua baris berurutan yang harganya ada di KOLOM
            BERBEDA (mis. baris 1 cuma OPD/ED, baris 2 cuma KELAS 3..
            PRESIDENTIAL) → group_into_rows_multiline() tidak melihat
            overlap kolom harga, jarak-y 5.3pt << 18pt, dan nama item tanpa
            prefix Siloam ('SRG I_' dst.) → ke-merge jadi satu. Ditambah 1
            kasus nama 3-baris ('CORONARY ANGIOGRAM + ... MULTISITE BGA +
            PULMONARY HYPERTENSION REVERSIBILITY STUDY (± 100% O2/VENTAVIS/
            MILRINONE)') yang terbelah dua dan ekornya nempel ke item
            berikutnya ('CORONARY SINUS & CARDIAC VEINS ANGIOGRAPHY').
            Heuristik y-gap tidak bisa membedakan ini dengan andal pada
            jarak baris serapat 5.3pt. Solusi: extract_table_grid() membaca
            garis kisi tabel langsung dari vektor PDF (page.get_drawings()),
            lalu group_into_rows_grid() mengelompokkan span per PITA antar
            dua garis horizontal (berdasar titik tengah-y span) — 1 pita =
            1 baris = 1 item, persis seperti sel di PDF. Mode kisi hanya
            aktif jika halaman punya >=5 garis horizontal selebar tabel dan
            >=50% span jatuh di dalam kisi; jika tidak → fallback ke
            group_into_rows_multiline() lama (perilaku v25 utuh).
            Di mode kisi, jalur penyambung heuristik lama dimatikan karena
            tidak diperlukan & berisiko menyambung item berbeda:
            pre_merge_rows(), is_orphan_continuation(), lanjutan PendingItem,
            dan carry extract_next_item_name(). Baris tanpa harga sama
            sekali langsung jadi item (harga null), tidak lagi menunggu
            baris berikutnya.

  FIX 26b – Kolom harga ditentukan dari SEL kisi (garis vertikal), bukan
            jarak-x/ordinal: tiap label header (x0-nya) dicocokkan ke sel
            [garis_k, garis_k+1] yang memuatnya (ColMap.col_bounds), lalu
            tiap span harga masuk ke kolom yang selnya memuat titik
            tengah-x span. Tidak bergantung jumlah digit (angka rata
            kanan) maupun jumlah kandidat per baris (banyak baris di PDF
            ini cuma terisi 1-2 kolom, mis. OPD saja / ED saja).
            Sekaligus name_x_end di mode kisi = tepi kiri sel harga pertama:
            name_x_end lama (dari label 'OPD' rata kanan, x0=269.5) membuat
            harga OPD 7-digit (x0=258.2) dianggap di luar zona harga → 3
            item yang cuma punya harga OPD ('ADVANCE HOMECARE SERVICE FEE
            >30 KM' 1.150.000, 'EXPRESS SERVICE FEE' 1.000.000, 'PACKAGE
            SEWA ELECTRIC BED,MATTRESS,IVPOLE/MONTH' 3.200.000) kehilangan
            harganya.

  FIX 26c – Nama item: urutan span di mode kisi = per baris-teks (atas →
            bawah) lalu kiri → kanan, supaya nama 2-3 baris dalam satu sel
            tersusun benar. Spasi ganda dirapikan jadi 1 spasi untuk
            item_name & sales_item_type (PDF ini menyisipkan spasi ganda di
            ~280 nama, mis. 'EYE - FUNDUSCOPY  I', 'ACID PHOSPHATASE  (ACP)').

  FIX 26d – Catatan tarif 'ADMINISTRATION FEE IPD' → '6% maks 5.000.000'
            (sel gabungan selebar semua kolom kelas). Mengikuti konvensi
            FIX 25c: nama jadi 'ADMINISTRATION FEE IPD (6% maks 5.000.000)',
            11 kolom harga = 0, raw_price_text = teks asli.

  Catatan teknis: extract_spans() HARUS tetap memakai flags
  TEXT_PRESERVE_WHITESPACE saja. Jika flag TEXT_MEDIABOX_CLIP ikut aktif
  (default get_text('dict') di PyMuPDF), glyph '_' di PDF ini terbuang
  menjadi spasi ('ANESTHETIST FEE I TABLE 1A CARDIAC SURGERY').

Hasil validasi v26 (dicek langsung ke PDF: ground truth independen dari
pdfplumber + garis kisi, dicek silang dengan pdftotext -layout & render
halaman):
  - Item: 3394 (v25) → 3401 (v26) = jumlah baris data di PDF (3401).
  - sales_item_type: 12/12 kategori, jumlah item per kategori = PDF.
  - Kelas harga: 11/11 kolom di semua item; 37.400/37.400 sel harga cocok
    (+11 sel 'ADMINISTRATION FEE IPD' = 0 sesuai konvensi FIX 25c/26d).
  - item_name: 3400/3401 cocok persis dengan teks sel PDF; 1 sisanya =
    'ADMINISTRATION FEE IPD (6% maks 5.000.000)' (sengaja, FIX 26d).
  - Duplikat nama yang MEMANG ada di PDF (bukan bug parser): 'INJECTION
    INTRAARTIKULAR' (hal. 20 & 22, harga sama), 'SL-ADDITIONAL CLASP'
    (hal. 26, harga beda), 'UL-NIGHT GUARD' (hal. 28, harga sama) —
    perhatikan kalau ada unique constraint di database.
  - section: kosong di semua item (PDF ini memang tidak punya section).
  - Halaman 39 ('Catatan:' 1-5, catatan tambahan biaya operasi) bukan item
    tarif → tidak di-output (sama seperti v25).

====================================================================
Perbaikan v23 (dari v22) — khusus PDF "Tarif 2026 - RS Siloam ASRI" (PDF tanpa
item_code sama sekali, section A-K murni sesuai TABLE OF CONTENTS, 10 kolom
kelas kamar tetap: ED/OPD/OPD ODC DELUXE/BASIC/STANDARD/DELUXE/VIP/VIP DELUXE/
VVIP/EXECUTIVE SUITE). Divalidasi manual terhadap PDF asli (heuristik hitung
token harga per section, cross-check nama section/item/kelas harga).

  FIX 23a – Section "E. SURGEON FEES" & "C. PROCEDURES ROOM RENTAL" TERTIMPA:
            detect_column_map() punya fallback "bold row tanpa harga, len>5 →
            section_in_header" yang terlalu longgar — menangkap caption kolom
            nama (mis. "THEATRE" dari word-wrap "OPERATING THEATRE") atau
            kategori dalam-section (mis. "SURGEON FEE", "ANESTHETIST FEE")
            sebagai section BARU, menimpa section asli. Solusi: tambah
            _is_true_section_text() — section SEJATI harus diawali huruf+titik
            ("E. ...") atau kode item; selain itu → sales_item_type (field baru
            ColMap.type_in_header), TIDAK menimpa section. Diterapkan konsisten
            di detect_column_map, _extract_above_section_and_type, loop
            subtable_sections, is_standalone_section_header, dan cabang
            is_section_header di parse_page.

  FIX 23b – Section "A. ADMINISTRATION FEE" HILANG TOTAL (0 item):
            Halaman ini format "DESCRIPTION + RATES" (1 kolom harga, TANPA
            kolom kelas kamar) dengan kolom kategori di kiri (mis. "OPD/ RAWAT
            JALAN / ED"). detect_column_map() gagal total di halaman ini.
            Solusi: detector baru detect_description_rates_table() + parser
            _parse_description_rates_table_page() — kolom kategori/nama/harga
            ditentukan dari clustering x0 data (bukan posisi label header, yang
            tidak align persis dengan data di PDF ini).

  FIX 23c – Teks CATATAN KAKI (footnote bernomor "NOTED : 1. ... 2. ... 3. ...")
            di akhir beberapa halaman section E ikut ter-scan sebagai kandidat
            section/sales_item_type dan MENCEMARI ribuan item berikutnya (bug:
            2263 item mendapat sales_item_type = kalimat footnote penuh).
            Solusi: _looks_like_footnote_or_note() — tolak baris bernomor yang
            berisi kalimat campuran huruf besar/kecil panjang, atau mengandung
            kata penanda seperti NOTED/CATATAN/TERMASUK/dll.

  FIX 23d – sales_item_type BOCOR LINTAS SECTION: "ANESTHETIST FEE" (kategori
            section E) ikut ter-inherit ke section F-K karena current_sales_
            item_type tidak pernah di-reset saat section tingkat atas berganti.
            Solusi: helper _set_section() me-reset current_sales_item_type
            setiap kali section BENAR-BENAR berganti (dipakai di semua titik
            assignment current_section); juga reset eksplisit saat above_header_
            section terdeteksi ganti tanpa ada subtype baru di halaman itu.

  FIX 23e – FRAGMEN RESIDU CAPTION KOLOM (mis. "OPD", "ED", "DELUXE DELUXE
            SUITE" — sisa word-wrap header kelas kamar 2 baris) salah menjadi
            sales_item_type untuk item ICU/NICU (section B) & item generik
            section C. Solusi: _is_header_fragment_noise() menolak teks yang
            SELURUH kata-katanya adalah token kelas kamar (ROOM_CLASS_TOKENS),
            diterapkan di semua titik klasifikasi sales_item_type/section.

  FIX 23f – DEDUP all_col_maps: header kelas kamar yang wrap 2 baris (mis.
            "VIP"/"DELUXE") kadang memicu deteksi ColMap SPURIOUS berkali-kali
            (cm_y berbeda, tapi cm.y_header hasil akhir SAMA) → merusak logic
            reset sales_item_type antar sub-tabel dalam 1 halaman. Solusi:
            dedup all_col_maps by cm.y_header (pilih entry dengan gap cm_y
            paling kecil ke cm.y_header).

  FIX 23g – KEY MISMATCH subtable_sections/subtable_subtypes: di-key oleh
            curr_y (y0 baris trigger deteksi ColMap) tapi dicari via
            cm.y_header (y0 hasil akhir ColMap) — keduanya bisa beda beberapa
            px. Solusi: cek kedua key (cm.y_header ATAU cm_y) saat lookup.
            Juga: prev_y (batas bawah scan "antar sub-tabel") diperlebar +15px
            dari cm.y_header_last_row supaya baris wrap ke-2 dari header sub-
            tabel sebelumnya (mis. "OBSERVATION" dari "LDS\\nOBSERVATION")
            tidak ikut ke-scan sebagai konten ANTAR sub-tabel.

  FIX 23h – SECTION E: ~separuh item punya prefix nama duplikat/hilang
            berselang-seling (mis. "SURGEON FEE I_TABLE 1A_... SURGEON FEE
            I_TABLE" lalu item berikutnya kehilangan prefix "SURGEON FEE
            I_TABLE" sama sekali). Root cause: nama item 3-baris ("SURGEON
            FEE I_TABLE" / "{KODE}_{NAMA}" / "(SPESIALIS)") dengan baris
            harga menempel di baris TENGAH — jarak-y antara baris-3 item
            sekarang dan baris-1 item berikutnya (~15px) nyaris sama dengan
            jarak antar baris dalam 1 item (~14.7px), sehingga group_into_
            rows_multiline() tidak bisa membedakan "masih 1 item" vs "item
            baru" hanya dari y-gap. Solusi: tambah _TABLE_ITEM_PREFIX_RE
            (mengenali "<KATEGORI> <ROMAWI>_TABLE" sebagai penanda item baru)
            dan _LONE_TABLE_MARKER_RE (pengecualian: fragment "<ROMAWI>_TABLE"
            yang BERDIRI SENDIRI, mis. karena PDF me-wrap "ANESTHETIST FEE"
            dan "II_TABLE" ke 2 baris terpisah, BUKAN penanda item baru —
            supaya tidak salah match dengan _SILOAM_ITEM_PREFIX_RE generik
            yang kebetulan cocok dengan "II_" karena "II" 2 huruf).

  FIX 23i – HEADER RESIDU "MENELAN" ITEM PERTAMA tiap section/sub-tabel: baris
            wrap ke-2/3 dari header kolom kelas kamar (semua bold, mis.
            "DELUXE DELUXE SUITE") ikut ter-merge ke baris nama item PERTAMA
            di bawahnya (non-bold) via jalur "unconditional merge saat tidak
            ada overlap kolom-x" di group_into_rows_multiline(). Solusi: guard
            baru — row yang SEMUA span-nya bold TIDAK PERNAH merge ke next_row
            yang semua span-nya non-bold.

Known limitation (belum diperbaiki di v23): pada BEBERAPA item bernama 3-baris
dengan jarak antar-baris SANGAT rapat (~10px, terutama beberapa item di section
E halaman 45/48/52 kategori NEUROSURGERY/VASCULAR SURGERY, dan sejumlah kecil
item di section D/G/I/J/K dengan pola wrap serupa) nama item bisa kehilangan
1 kata di awal/akhir akibat keterbatasan heuristik y-gap tetap (18px) yang
tidak bisa membedakan "baris lanjutan" vs "baris item baru" secara sempurna
untuk SEMUA variasi jarak baris di 150 halaman PDF ini. Harga (prices) pada
kasus ini tetap 100% benar — hanya sebagian kecil teks nama item yang mungkin
terpotong. Jumlah item per section sudah divalidasi cocok dengan hitungan
manual dari PDF asli.

Perbaikan v22 (dari v21) — khusus PDF Palangkaraya (dan pola serupa):

  FIX 22a – BOLD CATEGORY HEADER (item_code + nama, tanpa harga) BOCOR ke item_name:
             PDF Palangkaraya punya pola: baris bold [code][name] tanpa harga adalah
             CATEGORY HEADER (parent section), bukan data item. Contoh:
               bold y=65: 1204000000 EMERGENCY DEPARTMENT
               bold y=102: 1201000000 OPERATING THEATRE
               bold y=213: 1300000000 CONSULTATION AND DOCTORS VISIT
               bold y=222: 1302010000 SPECIALIST CONSULTATION FEE  ← sub-header
             Parser v21 menggabungkan dua bold header berurutan ke dalam satu item
             (1300000000 + 1302010000 → item_name berisi kode 1302010000).
             Solusi: di is_section_header(), tambah deteksi baris bold yang dimulai
             item_code dan tidak punya harga → ini adalah category header → return True.
             Juga: jika item_name sudah terbentuk dan ada bold row berikutnya yang
             mengandung item_code → bold row itu adalah section baru, bukan continuation.

  FIX 22b – SUBSECTION A.1./A.2. TERCAMPUR item_name:
             Baris 'A. 1. OPERATING THEATRE - NON CITO' (bold, di kiri) masuk ke
             item_name dari item sebelumnya (1201000000 OPERATING THEATRE) karena
             group_into_rows_multiline menggabungkan kedua baris (y_gap ~9px < 18px,
             x0 sama x=53.6, tidak ada harga di A.1. row).
             Solusi: di _next_row_is_new_item(), tambah deteksi pola 'A. 1.' / 'A. 2.'
             (subsection dari is_standalone_section_header) sebagai item baru.
             Atau lebih tepat: di group_into_rows_multiline, jika next_row adalah
             standalone section header (is_standalone_section_header), break.

  FIX 22c – sales_item_type NOISE dari tabel kedua di page 1:
             Item 1110000001 RECOVERY ROOM punya sales_item_type='SHPR SHPR 31.000 Max 2 mn'
             karena ada tabel kedua (Tier 3 / Administrative Charge) di bagian bawah
             page 1 yang span-nya masuk ke multi-line merge.
             Solusi: di extract_item_name, filter span yang mengandung angka harga
             (is_price_text) dari sales_type_parts. Juga filter 'SHPR' duplikat.

  FIX 22d – Harga ICU/HCU/NICU salah kolom (mapped ke DELUXE/STANDARD bukan kolom tepat):
             Di page 1, ICU harga x=616.4 → nearest ke DELUXE(x607.5). Ini BENAR
             secara PDF — memang ICU hanya punya harga di satu kolom. Tidak ada bug.
             (Noted: tidak perlu fix, data sudah benar.)

Perbaikan v21 (dari v20):

  FIX 21e – item_name tercampur antar baris (MASALAH UTAMA PDF MANADO):
             group_into_rows_multiline menggabungkan row-yang-sudah-punya-harga
             (misal y=164.8: Scrotum + harga) dengan next_row yang berisi nama
             item baru (y=177.8: "SRG I_Shoulder Fracture...") karena y_gap 13px
             < threshold 18px, dan overlap bucket x ada (keduanya x0≈41.6).
             Akibatnya dua item berbeda masuk ke satu merged row → nama terpotong
             dan menyatu. Solusi: tambah helper _row_has_price_spans() dan
             _next_row_is_new_item(). Di dalam merge loop, jika row saat ini sudah
             punya harga DAN overlap_spans di next_row berisi nama item baru (bukan
             continuation "(" / huruf kecil), break → tidak digabung.

  FIX 21a – section: tambah prefix huruf+titik (mis. "A.", "B.") ke nama section.
             Root cause: _extract_above_section mengambil "ADMINISTRATIVE CHARGE"
             tapi bukan "A." karena keduanya dua span terpisah di baris yang sama.
             Solusi: group spans per baris (y0 sama dalam toleransi 3px), gabungkan
             teks per baris, lalu ambil baris terakhir (last-write-wins tetap berlaku
             per baris, bukan per span).

  FIX 21b – sales_item_type: baris "A.1. ADMINISTRATION" (di kiri halaman, x0 kecil)
             sebelumnya di-skip oleh _extract_above_section karena x0 < page_w/4.
             Pola ini adalah sub-section (sales_item_type) — punya format ^[A-Z]\.\\d+\\.
             Solusi: tambahkan _SUBSECTION_RE; dalam _extract_above_section, pisahkan
             antara section-level (A.) dan subsection-level (A.1.) — subsection di-
             return sebagai sales_item_type terpisah. parse_page meneruskan nilai ini
             sebagai inherited_sales_item_type dan menggunakannya per item.

  FIX 21c – standalone_section_header bocor sebagai section: baris kolom header
             (mis. "SALES ITEM ED OPD BASIC ...") lolos is_standalone_section_header
             karena isupper() dan len>5. Sekarang filter: jika baris mengandung >= 2
             ROOM_CLASS_TOKENS, bukan section header.

  FIX 21d – standalone_section_header: "A.1. CATHLAB ROOM PRESIDENTIAL" — token
             "PRESIDENTIAL" dari baris berikutnya ikut tergabung dalam grouped row.
             Tambahkan strip ROOM_CLASS_TOKENS dari ujung teks section yang
             dideteksi via is_standalone_section_header.

Perbaikan v20 (dari v19):

  FIX 18b – item_name terpotong (dipertahankan dari v18b).

  FIX 19a – ALL CLASS dan EMERGENCY tidak terdeteksi sebagai kolom harga.
             Tambahkan ke ROOM_CLASS_TOKENS.

  FIX 19b (LENGKAP) – Section salah "SILOAM HOSPITALS BOGOR":
             Root cause: baris y=70 berisi gabungan "SILOAM HOSPITALS BOGOR"
             (kiri) + "ADMINISTRATIVE" (kanan) dalam satu grouped row. Baris ini
             lolos is_section_header() di main loop → txt = "SILOAM HOSPITALS
             BOGOR" (hanya kiri yang < name_x_end+20) → current_section salah.
             Solusi v20: di main loop parse_page, SKIP semua baris dengan
             row_y < col_map_primary.y_header - 3. Baris-baris ini sudah
             diproses oleh above_header_section sebelum loop. Juga tambah
             filter di is_section_header() untuk menolak baris "Effective Date"
             dan "SILOAM ...".

  FIX 19c – Section garbage: halaman "Penamaan Sales Item Lama/Baru" di-skip.

  FIX 19d – Kolom ALL CLASS terdeteksi dengan benar.

  FIX 19e – EMERGENCY alias ED di ROOM_CLASS_TOKENS.

  FIX 20a – _ITEM_CODE_RE: allow hingga 2 huruf trailing (contoh: 9900000006ED).
             Regex lama hanya allow 1 huruf sehingga kode seperti "9900000006ED"
             tidak terdeteksi sebagai item code, ikut masuk ke item_name.

  FIX 20b – Section untuk sub-tabel tengah halaman: untuk halaman yang memiliki
             lebih dari satu col_map (ada header kolom kedua di tengah halaman),
             scan juga spans di antara sub-tabel untuk mendeteksi section name
             sub-tabel tersebut.

====================================================================
v24 (dari v23_1) — khusus PDF "Tarif 2026 - RS Siloam Makassar" (13 kolom
kelas kamar: OPD EXECUTIVE/OPD/ED/BASIC/STANDARD/DELUXE/DELUXE A/VIP NEW/
VIP/VVIP/EXECUTIVE SUITE/SILOAM SUITE/PRESIDENTIAL SUITE; 12 sales_item_type:
BED FEE - BED RENTAL, Consultation and Visit, Radiology, Laboratory, Medical
Equipment Rental, Diagnostic, Procedure Room Rental, Other Service and
Charge, Procedure and Therapy, Administrative Charge, Surgeon, Anesthetist;
TIDAK ada section A-K berjenjang di PDF ini).

  FIX 24a – Kode item alfanumerik ('K0005261', 'MKK01516', 'KJ-2802000127')
            dan kode dengan suffix >2 huruf ('1109000001-IPD') gagal match
            _ITEM_CODE_RE (lama: hanya digit + maks 2 huruf trailing) →
            seluruh baris kode+nama jatuh ke item_name tanpa item_code.
            Solusi: regex diperluas menerima juga prefix 1-4 huruf + digit,
            dan hingga 4 huruf trailing.

  FIX 24b – 1 baris ('1109000001-IPD' / 'ONE DAY CARE', halaman 2) di PDF
            sumber tidak punya spasi sama sekali antara kode dan nama →
            PyMuPDF menghasilkan 1 span gabungan 'ONE DAY CAREconsult...'-
            style text ('1109000001-IPDONE DAY CARE'). Solusi:
            _split_glued_code_name_span() memecah span ini di extract_spans()
            jika bagian depan valid sebagai item_code.

  FIX 24c – ROOT CAUSE bug sales_item_type "macet": current_sales_item_type
            hampir tidak pernah berganti dari nilai pertama halaman (3322/
            3326 item = 'BED FEE - BED RENTAL', 12 kategori sungguhan lain
            di dokumen nyaris tidak pernah terpakai). Sebab: baris sub-header
            bold ('Consultation and Visit', 'Radiology', dst.) yang muncul
            <=18px di bawah baris harga item TERAKHIR kategori sebelumnya
            ikut ter-merge MUNDUR ke row item tersebut oleh
            group_into_rows_multiline() (guard lama FIX 23i hanya menjaga
            arah sebaliknya: row bold tidak boleh 'menelan' next_row non-
            bold). Efek sampingnya: nama item juga tercampur sub-header
            (mis. 'Consultation and Visit ROOMING IN'). Solusi: guard baru —
            jika `row` yang sedang diakumulasi SUDAH punya data harga dan
            `next_row` SELURUHNYA bold TANPA harga sama sekali, JANGAN
            merge (next_row pasti sub-header baru, bukan lanjutan item).

  FIX 24d – ROOT CAUSE bug harga bergeser/hilang di HAMPIR SELURUH dokumen:
            header 'EXECUTIVE SUITE' dan 'SILOAM SUITE' (2 kolom terpisah)
            di-render PDF sebagai SATU span 'EXECUTIVE SUITE  SILOAM SUITE'
            (dipisah >=2 spasi). detect_column_map() tidak mengenali ini
            sebagai kolom kelas kamar → hanya 11/13 kolom terdeteksi, harga
            kolom EXECUTIVE SUITE hilang dan SILOAM SUITE tertimpa ke
            PRESIDENTIAL SUITE (menghapus harga Presidential Suite asli).
            Karena col_map halaman 2 di-inherit oleh 67 halaman berikutnya,
            bug ini merusak harga di hampir SEMUA item. Solusi:
            _split_header_class_span() memecah span header gabungan ini
            (hanya jika SEMUA token hasil split adalah ROOM_CLASS_TOKEN yang
            dikenal — konservatif).

  FIX 24f – Bahkan setelah FIX 24d (13 kolom benar terdeteksi), assign_prices()
            masih salah kolom untuk BASIC/STANDARD/dll: header rata KIRI,
            data harga rata KANAN dalam sel (x0 angka bergeser sesuai jumlah
            digit) → nearest-x-distance matching antara keduanya sistematis
            offset satu kolom untuk beberapa kolom. Divalidasi: 3638/3640
            baris data di seluruh dokumen punya PERSIS 13 kandidat harga/dash
            untuk 13 kolom. Solusi: jika jumlah kandidat == jumlah kolom,
            pakai pemetaan ORDINAL (urutan kiri→kanan, bukan jarak-x).
            Fallback ke logika jarak-x lama hanya jika jumlah tidak cocok.

  FIX 24g – Paragraf catatan kaki/disclaimer di halaman terakhir ('Notes :
            1. Tarif jasa medis belum termasuk ...') ter-parse sebagai 1
            item palsu tanpa item_code/harga (is_name_only_row menerima teks
            apa pun panjang >=3 char yang tidak all-bold). Solusi: tolak
            teks yang cocok _looks_like_footnote_or_note() di
            is_name_only_row() dan is_orphan_continuation().

  FIX 24h – ROOT CAUSE bug ~300+ item hilang total di HAMPIR SETIAP halaman:
            guard "skip baris di atas y_header (area judul/logo halaman)"
            memakai col_map_primary.y_header TANPA memeriksa apakah col_map
            ini terdeteksi FRESH di halaman ini atau WARISAN dari halaman
            sebelumnya. Di PDF ini hanya halaman 2 yang punya header tabel
            sendiri — 67 halaman lain mewarisi col_map halaman 2, sehingga
            y_header yang dipakai adalah koordinat-y di HALAMAN LAIN. Baris
            pertama di hampir setiap halaman (y kecil, lanjutan tabel dari
            halaman sebelumnya) selalu lebih kecil dari y_header warisan itu
            → ikut ke-skip sebagai "area judul", padahal itu item sungguhan.
            Solusi: skip HANYA berlaku jika col_map_primary terdeteksi fresh
            di halaman berjalan (col_map_primary_is_fresh).

  FIX 24e – (robustness) is_standalone_section_header() diperluas menerima
            label Title Case bold (bukan cuma ALL CAPS) untuk konsistensi
            dengan FIX 24c — tidak strictly diperlukan untuk PDF ini (jalur
            utama sudah lewat FIX 24c + is_section_header() yang memang
            tidak mensyaratkan ALL CAPS), tapi memperkuat jalur
            standalone_subtypes untuk kasus PDF lain di masa depan.

Hasil validasi (lihat juga catatan validasi terpisah):
  - Total item: 3326 → 3642 (v23_1 kehilangan ~316 item akibat FIX 24h).
  - sales_item_type: 12/12 kategori asli terdeteksi dengan jumlah wajar
    (sebelumnya 3322/3326 item = 1 kategori yang sama, salah).
  - Semua 3642 item punya PERSIS 13 kolom harga yang sama (OPD EXECUTIVE ..
    PRESIDENTIAL SUITE) — sebelumnya hanya 11 kolom, EXECUTIVE SUITE/SILOAM
    SUITE selalu kosong dan PRESIDENTIAL SUITE sering salah.
  - item_code kosong: 1 → 0. Leaked item_code ke item_name: 1 (asli) → 0.
  - Known limitation (belum diperbaiki, sangat sempit — 1-3 item dari 3642):
    (a) halaman 27, item '3103010006' (nama 2-baris dengan harga di baris
        ke-2, diikuti item lain yang JUGA 2-baris) — nama tercampur ekor
        item sebelumnya dan harga terpisah jadi 1 item "orphan" tanpa
        kode/nama; (b) halaman 43, 3 varian 'ADMINISTRATION FEE' (umum/ED/
        IPD) berbagi item_code dasar '9900000006' yang sama karena suffix
        huruf pembeda ('ED', 'D IP') dirender terpisah dari kode utama dan
        belum digabungkan — item tetap bisa dibedakan lewat item_name.

====================================================================
v25 (dari v24) — khusus PDF "Tarif 2026 - Siloam Heart Hospital" (PDF
"Jantung"; 7 kolom kelas kamar: ED/OPD/BASIC/STANDARD/DELUXE/VIP DELUXE/
VVIP; section A-K berjenjang seperti biasa TAPI dengan kolom tambahan
sungguhan "SALES ITEM TYPE" per-baris di tabel utama — bukan cuma header
kategori bold seperti PDF sebelumnya; plus lampiran "SURGEON FEE (OT TABLE)"
di halaman 33-42 yang pakai template header kelas-kamar lintas-RS Siloam
dengan 4 baris label bertumpuk berisi BANYAK sinonim per kolom).

  FIX 25a – ROOT CAUSE item_name tercemar teks kolom "SALES ITEM TYPE"
            (mis. item_name jadi "SILOAM CARD Administrative Charge",
            bukan "SILOAM CARD"): PDF ini punya kolom SUNGGUHAN berlabel
            "SALES ITEM TYPE" per-baris (beda dari PDF sebelumnya yang
            cuma punya kategori header BOLD, bukan kolom data), dengan
            urutan [NAMA ITEM] lalu [SALES ITEM TYPE] lalu [HARGA] —
            kebalikan dari asumsi lama _detect_inline_columns()/has_type
            (yang expect tipe SEBELUM nama). Perlu 3 lapis perbaikan:
            (a) Posisi x HEADER "SALES ITEM TYPE" (ColMap.inline_type_x,
                sudah ada sejak v23 tapi tidak pernah dipakai) TERNYATA
                offset ~18pt dari x0 DATA kolom sungguhan ("Administrative
                Charge" data mulai x=247.2, header "SALES ITEM TYPE" mulai
                x=265.6) — header lebih panjang/tidak align persis dengan
                data. Solusi: helper baru _find_left_zone_gap_boundary()
                mencari celah-x nyata ANTAR SPAN pada baris itu sendiri
                (tanpa syarat jumlah kata, beda dari _detect_inline_columns),
                jauh lebih akurat daripada posisi header.
            (b) Untuk item_name yang SANGAT panjang, celah ke kolom tipe
                menyempit (<12pt, gagal terdeteksi per-baris). Solusi:
                ColMap.inline_type_data_x — detect_column_map() men-scan
                SEMUA baris data tabel (bukan cuma header) dan mengambil
                modus hasil _find_left_zone_gap_boundary() sebagai
                referensi fallback untuk baris yang celahnya tidak jelas.
            (c) _detect_inline_columns() (heuristik LAMA, dibangun untuk
                pola SEBALIKNYA/tipe-dulu-baru-nama) kadang MENANG salah
                arah untuk nama item PENDEK (1-2 kata) diikuti teks tipe
                yang lebih panjang — mis. baris "CVP" | "Procedure and
                Therapy": heuristik lama menyangka "CVP" adalah tipe dan
                "Procedure and Therapy" adalah nama (tertukar total).
                Solusi: bandingkan posisi HEADER "DESCRIPTION" vs "SALES
                ITEM TYPE" (inline_section_x < inline_type_x) sebagai
                bukti urutan kolom yang jauh lebih dapat diandalkan
                daripada heuristik gap per-baris — kalau urutan [nama]
                sebelum [tipe] terkonfirmasi dari header, PRIORITASKAN
                jalur baru ini di atas hasil _detect_inline_columns().
            Divalidasi: nilai kolom "SALES ITEM TYPE" di PDF ini SELALU
            identik dengan section-nya (cuma beda Title Case vs kategori
            bold), mis. semua baris section D bernilai "Laboratory", semua
            baris section H bernilai "Procedure and Therapy" — sama sekali
            TIDAK memberi info tambahan dibanding sales_item_type yang
            sudah didapat lebih tepat dari header bold di atas tabel (mis.
            "ADMINISTRATION", "BLOOD CHEMISTRY - DRUG MONITORING",
            "CATH LAB CARDIAC"). Karena itu teks kolom ini DIBUANG
            sepenuhnya (bukan dipindah ke sales_item_type), supaya
            sales_item_type yang sudah benar dari header bold TIDAK
            tertimpa oleh teks yang lebih generik/redundan ini.


  FIX 25b – Baris dengan tarif berformat bebas/persentase (mis.
            "ADMINISTRATION FEE IPD" → "6%, Maksimal Rp. 8.000.000,-",
            bukan angka biasa) ke-merge sebagai lanjutan item SEBELUMNYA
            oleh group_into_rows_multiline() (root cause:
            _has_multiple_anchor_bands() cuma menghitung span harga
            numerik/item_code sebagai "anchor" baris baru — teks "6%,
            Maksimal ..." tidak cocok is_price_text() sama sekali sehingga
            tidak dianggap anchor, dan gap-y 7.6px antar baris < threshold
            merge 18px). Akibatnya 1 baris item HILANG TOTAL (nama +
            catatan tarifnya ikut lenyap, tertimpa ke item sebelumnya).
            Solusi: helper baru _looks_like_fee_note() (regex "%", "Rp",
            "Maksimal"/"Minimal"/"Max"/"Min") + guard baru di
            group_into_rows_multiline(): next_row yang mengandung span
            fee-note SELALU jadi item baru, tidak pernah di-merge ke row
            yang sedang diakumulasi — berlaku independen dari cek overlap
            kolom-x yang sudah ada, supaya tidak bergantung pada posisi x
            spesifik teks catatan tarif.

  FIX 25c – Baris fee-note (lihat FIX 25b) yang sekarang berhasil berdiri
            sendiri sebagai baris terpisah tetap tidak baru dianggap
            is_data_row() (karena teksnya bukan angka) sehingga sebelumnya
            akan jatuh ke jalur pending/is_name_only_row dan tarifnya
            tetap hilang saat pending di-flush dengan harga null kosong.
            Sesuai instruksi user: alih-alih memakai field `remarks`,
            catatan tarif digabung LANGSUNG ke item_name (mis. nama akhir
            "ADMINISTRATION FEE IPD (6%, Maksimal Rp. 8.000.000,-)"), dan
            SEMUA kolom harga pada baris itu diisi 0 (bukan null) — nilai
            mentah "6%, Maksimal Rp. 8.000.000,-" tetap disimpan apa adanya
            di raw_price_text tiap kolom untuk audit/telusur-balik. Solusi:
            cabang baru _extract_fee_note() dipanggil di parse_page()
            SEBELUM is_name_only_row, mem-bypass jalur PendingItem sama
            sekali untuk baris jenis ini.
            Catatan/asumsi: baris fee-note tervalidasi di PDF ini SELALU
            tidak punya harga numerik sama sekali (bukan campuran sebagian
            angka sebagian catatan) — jika suatu saat ada baris campuran,
            bagian catatan pada baris tsb akan diam-diam terbuang (belum
            ditangani, di luar cakupan kasus yang ditemukan di PDF ini).

  FIX 25d – Section "SURGEON FEE (OT TABLE)" (halaman 33-42, TANPA huruf
            section A-K — appendix lintas-RS Siloam, dikonfirmasi lewat
            TOC: cuma A-K yang genuinely berhuruf di PDF ini) punya header
            kelas kamar 4-baris bertumpuk, tiap kolom logis diberi label
            BEBERAPA sinonim berbeda (mis. kolom yang sama diberi label
            "BASIC" DAN "KELAS 3"; kolom lain "STANDARD"/"KELAS 2"/"OPD"/
            "OPD EXECUTIVE"; dst — divalidasi dengan extract koordinat x/y
            span header langsung dari PDF, 6 kolom harga sungguhan × 2-7
            sinonim/kolom = 14-20 label). detect_column_map() versi lama
            menyimpan SEMUA sinonim sebagai kolom terpisah, lalu
            assign_prices() memilih label mana yang "kebetulan" x0-nya
            paling dekat dengan x0 digit harga — pilihan ini TIDAK STABIL
            antar baris karena x0 digit bergeser sesuai jumlah digit angka
            (harga di section ini mulai dari ratusan ribu s/d puluhan
            juta). Divalidasi: dari 1010 item SURGEON, kombinasi nama
            kolom-terisi yang muncul ada 4 VARIASI BERBEDA untuk 6 kolom
            logis yang SAMA (mis. kadang tersimpan sebagai 'STANDARD',
            kadang 'KELAS 2'/'OPD EXECUTIVE' untuk baris lain, padahal
            secara logis kolom yang sama) — data harga sendiri sudah benar
            di kolom yang tepat, cuma NAMA kolomnya yang tidak konsisten.
            Solusi: detect_column_map() sekarang menerima parameter
            `known_class_names` (dikumpulkan lintas halaman oleh
            parse_pdf()/parse_page() dari kolom yang SUDAH established di
            halaman tabel utama RS ini, mis. {ED, OPD, BASIC, STANDARD,
            DELUXE, VIP DELUXE, VVIP} — terkumpul dari halaman 2-32
            sebelum sampai ke halaman 33). Label kandidat di-cluster
            berdasar jarak-x (<=20pt), lalu untuk tiap cluster dengan >1
            nama kandidat: PILIH SATU secara verbatim (TIDAK di-rename/
            dinormalisasi ke teks baru apa pun) — utamakan kandidat yang
            SUDAH dikenal sebagai kolom asli RS ini, dengan ED/OPD
            didahulukan-belakangkan sebagai tie-break (karena ED/OPD adalah
            kategori rawat jalan/gawat darurat, secara semantik tidak
            relevan untuk tangga kelas kamar SURGEON FEE ini — kalau ada
            kandidat "known" lain selain ED/OPD di cluster yang sama,
            itu yang dipilih); jika tidak ada kandidat yang dikenal sama
            sekali (mis. tingkatan "Suite" paling atas, tidak ada
            padanannya di 7 kolom utama RS ini), fallback ke kandidat
            dengan teks TERPENDEK di cluster itu (heuristik: label paling
            generik/pendek biasanya paling representatif sebagai fallback).
            Hasil divalidasi: ke-6 kolom SURGEON FEE sekarang KONSISTEN
            100% di semua 1010 item sebagai {BASIC, STANDARD, DELUXE,
            VIP DELUXE, VVIP, SUITE} — semuanya teks VERBATIM yang memang
            tercetak di PDF (bukan hasil rename), match persis dengan
            penamaan kolom RS ini di halaman 2-32.

  FIX 25e – ROOT CAUSE tersembunyi yang membuat FIX 25d salah pilih "ED"
            untuk kolom yang seharusnya "DELUXE": header SURGEON FEE
            sebenarnya 4 BARIS bertumpuk (bukan 2-3 seperti PDF Siloam
            lain yang jadi acuan v18-v24), tiap baris berjarak ~5.8-5.9pt.
            detect_column_map() cuma men-scan ke atas dari baris jangkar
            (anchor, baris PALING BAWAH dari tumpukan header) sampai
            threshold 16pt — cukup untuk 2 baris di atasnya (~11.7pt),
            TAPI baris ke-3 (berjarak 17.6pt, SATU-SATUNYA baris yang
            memuat label "DELUXE", juga "KELAS 2"/"VIP"/"PRESIDENTIAL
            SUITE NEW") terpotong SEBELUM sempat ke-scan sama sekali —
            akibatnya "DELUXE" tidak pernah jadi kandidat kolom sama
            sekali (bukan cuma soal cluster-resolution FIX 25d, tapi
            "DELUXE" memang tidak pernah masuk raw_class_candidates).
            Solusi: naikkan threshold jalur ke-atas (up-scan) dari 16pt
            ke 20pt — cukup untuk header 4-baris ini, tetap dijaga ketat
            oleh filter is_class_row/is_sub_label yang sudah ada (hanya
            baris berisi token kelas kamar yang benar-benar ke-merge,
            jadi risiko ikut men-scan teks tak-terkait tetap rendah).
            Bug ini SUDAH ADA sejak v18-v24 (bukan diperkenalkan FIX 25d)
            — sebelumnya tidak kentara karena parser lama tidak pernah
            mencoba menyamakan nama kolom, jadi kehilangan "DELUXE" dari
            kandidat cuma bikin assign_prices() nyasar ke label TERDEKAT
            lain ("KELAS 1"/"ED") tanpa terlihat jelas sebagai kesalahan,
            padahal NILAI harganya sendiri tetap benar di kolom yang tepat
            — cuma NAMA kolomnya yang salah.

Hasil validasi v25 (terhadap "Tarif 2026 - Siloam Heart Hospital", 42
halaman, halaman 1 cover tanpa tabel, halaman 2-42 berisi tabel):
  - Total item: 3546 (v24) → 3547 (v25). Naik 1 karena baris fee-note
    "ADMINISTRATION FEE IPD" yang sebelumnya HILANG TOTAL (ke-merge tanpa
    sisa ke item sebelumnya) sekarang muncul sebagai item tersendiri.
  - item_name yang tercemar teks "SALES ITEM TYPE" (mis. "... Administrative
    Charge", "... Bed Rental" nempel di akhir/berdiri sendiri): 3546→0
    dari 3547 item dicek (sebelumnya mencemari ratusan item section A-K,
    halaman 2-32 — termasuk kasus tersembunyi seperti "CVP"/"Procedure
    and Therapy" yang sempat TERTUKAR total sebelum perbaikan FIX 25a
    lapis (c) diterapkan).
  - Baris fee-note (%, Rp, Maksimal/Minimal) yang hilang total: 0
    (sebelumnya minimal 1 kasus diverifikasi, 'ADMINISTRATION FEE IPD' →
    sekarang 'ADMINISTRATION FEE IPD (6%, Maksimal Rp. 8.000.000,-)',
    7 kolom harga = 0, raw_price_text = teks asli, sesuai instruksi user).
  - Section SURGEON FEE (1010 item): kombinasi nama kolom-terisi yang
    berbeda untuk 6 kolom logis yang sama: 4 varian (v24) → 1 varian
    KONSISTEN (v25) — {BASIC, STANDARD, DELUXE, VIP DELUXE, VVIP, SUITE}
    di 1008/1010 item, semua nama VERBATIM tercetak di PDF dan match
    persis penamaan kolom RS ini di halaman 2-32 (5 kolom pertama) plus
    1 kolom "SUITE" yang memang tidak punya padanan di 7 kolom utama.
    ED/OPD (tidak relevan untuk surgeon fee) sudah benar TIDAK muncul
    sebagai key di prices sama sekali (bukan cuma null).
  - Known limitation (belum diperbaiki, sangat sempit — 2 item dari 3547):
    2 item dengan nama SANGAT panjang (3+ baris wrap, section SURGEON FEE
    halaman 37 & 42, kategori NEUROSURGERY dengan catatan kaki "TABLE 7C +
    30%" di atasnya) kehilangan harga total karena continuation-nya gagal
    menyambung ke baris berharga — sama seperti limitasi serupa yang sudah
    terdokumentasi di v23/v24 untuk PDF lain, root cause sama (heuristik
    y-gap tetap tidak bisa membedakan SEMUA variasi wrap 3+ baris).
  - Fee-note row (FIX 25b/25c) baru DIVALIDASI untuk pola "N%, Maksimal
    Rp. X,-" satu-span, TIDAK bercampur dengan harga numerik pada baris
    yang sama. Jika ada pola fee-note LAIN di PDF Siloam lain (mis. campur
    sebagian angka sebagian catatan dalam 1 baris), belum tentu tertangani
    sempurna — lihat catatan di FIX 25c.
  - FIX 25a/25d/25e memakai mekanisme BARU (_find_left_zone_gap_boundary,
    ColMap.inline_type_data_x, known_class_names lintas-halaman, threshold
    up-scan 20pt) yang TIDAK ADA di v18-v24. Belum divalidasi ulang
    terhadap PDF Siloam lain (ASRI/Palangkaraya/Manado/Makassar/Bogor)
    yang jadi acuan v18-v24 — risiko regresi diperkirakan RENDAH karena:
    (a) FIX 25a hanya aktif kalau inline_section_x < inline_type_x
        terkonfirmasi DAN halaman itu punya kolom "SALES ITEM TYPE" nyata
        (inline_type_x terdeteksi) — PDF tanpa kolom ini tidak tersentuh
        sama sekali;
    (b) FIX 25d hanya mengubah HASIL ketika satu cluster kolom punya >1
        nama berbeda (kasus yang di v18-24 memang belum tertangani benar
        sama sekali — sebelumnya selalu menghasilkan banyak kolom-hantu
        kosong plus 1 kolom terisi yang namanya tidak stabil, jadi tidak
        ada "perilaku benar lama" yang bisa diregresi di kasus ini);
    (c) FIX 25e menaikkan threshold up-scan header dari 16pt→20pt, cuma
        4pt, dan tetap dijaga ketat oleh filter konten (is_class_row/
        is_sub_label) yang sudah ada — risiko menangkap teks tak-terkait
        di rentang 16-20pt di atas anchor header rendah, tapi mitigasi
        oleh filter konten tsb.
"""
import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
from collections import Counter
import fitz  # PyMuPDF

ROOM_CLASS_TOKENS = {
    "OPD", "ED", "IGD", "UGD", "ODC",
    "BASIC", "STANDARD", "STANDAR",
    "DELUXE", "DELUXE A",
    "SUPERIOR", "VIP", "VIP DELUXE", "VIP NEW",
    "VVIP", "VVIP NEW", "VVIP DELUXE",
    "EXECUTIVE", "EXECUTIVE SUITE",
    "SUITE", "SILOAM SUITE",
    "PRESIDENTIAL", "PRESIDENTIAL SUITE", "PRESIDEN SUITE",
    "PRESIDENT", "PRESIDENTIAL SUITE NEW",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "KELAS I", "KELAS II", "KELAS III",
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC",
    "OPD EXECUTIVE", "OPD ODC",
    "OPD ODC DELUXE",
    "SVIP", "JUNIOR", "ROYAL",
    # FIX 19a: tambahan kolom yang ada di PDF Bogor dan hospital lain
    "ALL CLASS",          # kolom harga untuk semua kelas (sebelum OPD)
    "EMERGENCY",          # alias untuk ED di beberapa PDF
    "C - CLASS HOMECARE", # kolom khusus home care (PDF Bogor)
    "C-CLASS HOMECARE",
    "C CLASS HOMECARE",
    "C - CLASS HOME CARE",
    "HOMECARE",
    "HOME CARE",
}
NON_CLASS_TOKENS = {
    "ITEM", "NAMA ITEM", "NAMA PEMERIKSAAN", "SALES ITEM",
    "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
    "SALES ITEM TYPE", "EXAMINATION TYPE",
    "CODE", "KODE ITEM", "KODE", "NO", "NO.",
    "ROOM", "ROOM TYPE", "TYPE", "HOSPITALS", "REMARKS",
    "OPERATING",
}

# FIX 19c: kata kunci penanda halaman referensi penamaan (bukan tabel tarif)
_RENAME_PAGE_MARKERS = {"PENAMAAN SALES ITEM LAMA", "PENAMAAN SALES ITEM BARU", "SALES ITEM LAMA", "SALES ITEM BARU"}
REMARKS_LABELS = {"REMARKS", "CATATAN", "KETERANGAN", "NOTE", "NOTES"}

_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$"
    r"|^\d{4,10}$"
    r"|^\d{1,3}[.,]\d{3}$"
)
_YEAR_RE    = re.compile(r"^20[012]\d$")
_SHORT_RE   = re.compile(r"^\d{1,3}$")
_PERCENT_RE = re.compile(r"^\d+%")
_ZERO_RE    = re.compile(r"^0[.,]?$")
_SECTION_LETTER_RE = re.compile(r"^[A-Z]\.\s+\S", re.IGNORECASE)
_SECTION_NUMBER_RE = re.compile(r"^[A-Z]\.\s*[A-Z]", re.IGNORECASE)
# FIX 21b: pola sub-section (sales_item_type): A.1. B.2. C.10. dll.
_SUBSECTION_RE     = re.compile(r"^[A-Z]\.\d+\.\s+\S", re.IGNORECASE)
_SEQ_NUM_RE   = re.compile(r"^\d{1,3}\.?$")
_ITEM_CODE_RE = re.compile(
    r"^(?:\d{7,13}[A-Z]{0,4}|[A-Z]{1,4}\d{4,13})$"
)  # FIX 20a: allow hingga 2 huruf trailing (e.g. 9900000006ED)
   # FIX 24a: perluas untuk PDF Makassar 2026 — kode alfanumerik dengan prefix
   # huruf (mis. 'K0005261', 'MKK01516', 'KJ2802000127' setelah strip dash) dan
   # hingga 4 huruf trailing (mis. '1109000001IPD' setelah strip dash, code
   # '1109000001-IPD' di PDF asli). Tanpa ini, kode format ini gagal terdeteksi
   # is_item_code() dan seluruh baris (kode+nama) jatuh ke item_name.
_SALES_ID_RE  = re.compile(r"^\d{5,6}$")
# FIX 23: prefix kode item di awal teks section (mis. "1204000000 EMERGENCY DEPARTMENT")
_ITEM_CODE_PREFIX_RE = re.compile(r"^\d{7,13}[A-Z]{0,2}\s+\S")

# FIX 25b/25c: tarif berformat bebas/persentase (mis. "6%, Maksimal Rp.
# 8.000.000,-") — bukan angka biasa, tidak match is_price_text(), tapi TETAP
# baris item sungguhan (bukan lanjutan nama item sebelumnya).
_FEE_NOTE_RE = re.compile(
    r"\d+\s?%|Rp\.?\s?\d|maksimal|minimal|\bmax\b|\bmin\b",
    re.IGNORECASE,
)

def _looks_like_fee_note(text: str) -> bool:
    t = text.strip()
    if not t or is_price_text(t) or t == "-":
        return False
    return bool(_FEE_NOTE_RE.search(t))
# NB: _extract_fee_note(row, col_map) didefinisikan lebih bawah (setelah
# class ColMap/Span dideklarasikan) — lihat dekat has_only_prices().

def _is_true_section_text(text: str) -> bool:
    """FIX 23: True section (level A-K, sesuai TABLE OF CONTENTS) HARUS diawali
    huruf+titik ('E. SURGEON FEES'), format section-number ('A. B.'), atau
    diawali kode item ('1204000000 EMERGENCY DEPARTMENT').
    Teks bold huruf besar TANPA prefix ini (mis. 'SURGEON FEE', 'ANESTHETIST FEE',
    'KAMAR PERAWATAN INTENSIF', fragment column-caption seperti 'THEATRE' dari
    wrap 'OPERATING THEATRE') BUKAN section — melainkan kandidat sales_item_type
    (sub-kategori), supaya tidak menimpa section asli (root cause bug PDF Siloam
    ASRI: section 'C. PROCEDURES ROOM RENTAL' tertimpa 'THEATRE'/'LDS OBSERVATION',
    dan 'E. SURGEON FEES' tertimpa 'SURGEON FEE'/'ANESTHETIST FEE').
    """
    t = text.strip()
    if not t:
        return False
    return bool(
        _SECTION_LETTER_RE.match(t)
        or _SECTION_NUMBER_RE.match(t)
        or _ITEM_CODE_PREFIX_RE.match(t)
    )

def is_price_text(text: str) -> bool:
    raw = text.strip()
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
    t = text.strip().rstrip(".,").replace(" ", "")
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

def normalize_class_name(raw: str) -> str:
    return raw.strip().upper()

def get_hospital_name(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"(?i)tarif\s+\d{4}\s*-\s*", "", name).strip()
    return name

def is_item_code(text: str) -> bool:
    return bool(_ITEM_CODE_RE.match(text.strip().replace("-", "")))

def is_sales_item_id(text: str) -> bool:
    return bool(_SALES_ID_RE.match(text.strip()))

def _split_multi_price_span(sp_dict: dict) -> list[dict]:
    txt = sp_dict.get("text", "")
    tokens_raw = re.split(r"\s{2,}", txt.strip())
    if len(tokens_raw) < 2:
        return [sp_dict]
    price_tokens = [t.strip() for t in tokens_raw if t.strip()]
    if len(price_tokens) < 2:
        return [sp_dict]

    def is_price_or_dash(t: str) -> bool:
        return is_price_text(t) or t == "-"

    price_count = sum(1 for t in price_tokens if is_price_or_dash(t))
    if price_count < 2:
        return [sp_dict]

    x0_total = sp_dict["bbox"][0]
    x1_total = sp_dict["bbox"][2]
    total_width = x1_total - x0_total
    total_len = len(txt.strip())
    txt_stripped = txt.strip()
    if total_len == 0 or total_width <= 0:
        return [sp_dict]
    result = []
    search_start = 0
    for token in price_tokens:
        pos = txt_stripped.find(token, search_start)
        if pos < 0:
            return [sp_dict]
        char_ratio_start = pos / total_len
        char_ratio_end   = (pos + len(token)) / total_len
        sub_x0 = x0_total + char_ratio_start * total_width
        sub_x1 = x0_total + char_ratio_end   * total_width
        new_sp = dict(sp_dict)
        new_sp["text"]  = token
        new_sp["bbox"]  = (sub_x0, sp_dict["bbox"][1], sub_x1, sp_dict["bbox"][3])
        result.append(new_sp)
        search_start = pos + len(token)
    return result


def _proportional_split(sp_dict: dict, tokens: list[str]) -> list[dict]:
    """Helper bersama: pecah 1 span jadi len(tokens) span baru, bbox x0/x1
    diinterpolasi proporsional terhadap posisi karakter token di teks asli
    (dipakai oleh _split_multi_price_span, _split_header_class_span, dan
    _split_glued_code_name_span)."""
    x0_total = sp_dict["bbox"][0]
    x1_total = sp_dict["bbox"][2]
    total_width = x1_total - x0_total
    txt_stripped = sp_dict.get("text", "").strip()
    total_len = len(txt_stripped)
    if total_len == 0 or total_width <= 0:
        return [sp_dict]
    result = []
    search_start = 0
    for token in tokens:
        pos = txt_stripped.find(token, search_start)
        if pos < 0:
            return [sp_dict]
        char_ratio_start = pos / total_len
        char_ratio_end   = (pos + len(token)) / total_len
        sub_x0 = x0_total + char_ratio_start * total_width
        sub_x1 = x0_total + char_ratio_end   * total_width
        new_sp = dict(sp_dict)
        new_sp["text"] = token
        new_sp["bbox"] = (sub_x0, sp_dict["bbox"][1], sub_x1, sp_dict["bbox"][3])
        result.append(new_sp)
        search_start = pos + len(token)
    return result


def _split_header_class_span(sp_dict: dict) -> list[dict]:
    """FIX 24d: PDF Makassar 2026 kadang menggabungkan 2 header kolom kelas
    kamar yang berdekatan jadi SATU span dengan pemisah >=2 spasi, mis.
    'EXECUTIVE SUITE  SILOAM SUITE' (harusnya kolom 'EXECUTIVE SUITE' dan
    'SILOAM SUITE' terpisah). detect_column_map() tidak mengenali gabungan
    ini sebagai ROOM_CLASS_TOKEN sehingga 2 kolom harga hilang/tertimpa dan
    HAMPIR SEMUA harga di seluruh dokumen bergeser (col_map halaman ini
    di-inherit oleh 68 halaman berikutnya). Pecah HANYA jika seluruh token
    hasil split (dipisah >=2 spasi) adalah ROOM_CLASS_TOKEN yang dikenal —
    konservatif, supaya tidak salah memecah teks lain.
    """
    txt = sp_dict.get("text", "")
    tokens_raw = re.split(r"\s{2,}", txt.strip())
    if len(tokens_raw) < 2:
        return [sp_dict]
    tokens = [t.strip() for t in tokens_raw if t.strip()]
    if len(tokens) < 2:
        return [sp_dict]
    if not all(t.upper() in ROOM_CLASS_TOKENS for t in tokens):
        return [sp_dict]
    return _proportional_split(sp_dict, tokens)


_GLUED_CODE_NAME_RE = re.compile(
    r"^(\d{7,13}(?:-[A-Z]{1,4})?)([A-Z][A-Za-z0-9 /,().\-]*)$"
)

def _split_glued_code_name_span(sp_dict: dict) -> list[dict]:
    """FIX 24b: Pada beberapa baris (mis. item '1109000001-IPD' / 'ONE DAY
    CARE' di halaman 2), PDF sumber tidak menyisipkan spasi sama sekali
    antara kode item dan nama item, sehingga PyMuPDF menghasilkan SATU span
    '1109000001-IPDONE DAY CARE'. is_item_code() gagal mengenali seluruh
    string ini sebagai kode → seluruh teks (kode+nama) jatuh ke item_name
    tanpa item_code. Pecah HANYA jika bagian depan (sampai batas huruf
    kapital berikutnya) valid sebagai item_code menurut is_item_code() —
    konservatif, supaya tidak salah memecah nama item biasa yang kebetulan
    diawali digit.
    """
    txt = sp_dict.get("text", "").strip()
    m = _GLUED_CODE_NAME_RE.match(txt)
    if not m:
        return [sp_dict]
    code, name = m.group(1), m.group(2)
    if not code or not name:
        return [sp_dict]
    if not is_item_code(code):
        return [sp_dict]
    return _proportional_split(sp_dict, [code, name])


@dataclass
class Span:
    text:  str
    x0:    float
    y0:    float
    x1:    float
    y1:    float
    bold:  bool
    font:  str
    size:  float

def extract_spans(page: fitz.Page) -> list[Span]:
    spans = []
    try:
        blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]  # FIX 18b: jaga teks panjang tidak terpotong
    except Exception:
        return spans
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue
                # FIX 24: pipeline split — harga-ganda, lalu header kelas-kamar
                # gabungan, lalu kode+nama yang glued tanpa spasi. Masing-masing
                # fungsi no-op (return [sp] apa adanya) jika polanya tidak cocok.
                sub_sps = _split_multi_price_span(sp)
                expanded: list[dict] = []
                for s in sub_sps:
                    expanded.extend(_split_header_class_span(s))
                sub_sps = []
                for s in expanded:
                    sub_sps.extend(_split_glued_code_name_span(s))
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


def _has_multiple_anchor_bands(combined_spans: list[Span], band_gap: float = 20.0) -> bool:
    anchor_ys: list[float] = []
    for s in combined_spans:
        txt = s.text.strip()
        if is_price_text(txt) or txt == "-" or is_item_code(txt):
            anchor_ys.append(s.y0)
    if len(anchor_ys) < 2:
        return False
    anchor_ys_sorted = sorted(anchor_ys)
    for a, b in zip(anchor_ys_sorted, anchor_ys_sorted[1:]):
        if b - a > band_gap:
            return True
    return False


def _row_has_bold_class_tokens(row: list[Span], min_hits: int = 2) -> bool:
    """Return True if row contains >= min_hits bold ROOM_CLASS_TOKEN spans.
    Used to detect column header rows (OPD, ED, KELAS 1, etc. all bold).
    FIX 17f: prevent merging data rows with following column/section header rows.
    """
    hits = sum(1 for s in row if s.bold and s.text.strip().upper() in ROOM_CLASS_TOKENS)
    return hits >= min_hits


def _row_has_price_spans(row: list[Span]) -> bool:
    """Return True jika row mengandung setidaknya satu span harga (atau dash)."""
    return any(is_price_text(s.text) or s.text.strip() == "-" for s in row)

_SILOAM_ITEM_PREFIX_RE = re.compile(
    r"^[A-Z]{2,6}\s+[IVX]+_|^[A-Z]{2,6}_",
    # Contoh: "SRG I_", "ANE II_", "LAB_", "RAD_", "OPD_", dll.
)
# FIX 23: pola "SURGEON FEE I_TABLE ...", "ANESTHETIST FEE II_TABLE ..." (PDF Siloam
# ASRI, section E) — nama item 3-baris (baris1: '<KATEGORI> <ROMAWI>_TABLE', baris2:
# '<KODE>_<NAMA OPERASI>', baris3: '(SPESIALIS)') dengan baris harga menempel di
# TENGAH (baris2), sehingga baris3 milik item SEBELUMNYA selalu berjarak-y hampir
# sama dengan baris1 item BERIKUTNYA — tanpa marker ini keduanya ikut ter-merge
# jadi satu row campur-aduk (root cause: 'SURGEON FEE I_TABLE' duplikat/hilang
# berselang-seling di ~separuh item section E).
_TABLE_ITEM_PREFIX_RE = re.compile(r"^[A-Z][A-Z /]*\s[IVX]+_TABLE\b")
# FIX 23: pengecualian — fragment '(I|II|III..)_TABLE' YANG BERDIRI SENDIRI (tanpa
# kata kategori di depannya dalam span yang sama, mis. karena PDF me-wrap
# 'ANESTHETIST FEE' dan 'II_TABLE' jadi 2 baris terpisah) BUKAN penanda item baru
# — ini justru lanjutan dari baris kategori sebelumnya ('ANESTHETIST FEE'). Tanpa
# pengecualian ini, 'II_TABLE' salah cocok dengan _SILOAM_ITEM_PREFIX_RE
# (pola umum '^[A-Z]{2,6}_', karena 'II' kebetulan 2 huruf) dan memicu item
# hantu tanpa harga ('ANESTHETIST FEE' berdiri sendiri, root cause di halaman
# yang me-wrap 'ANESTHETIST FEE'/'II_TABLE' pada baris terpisah).
_LONE_TABLE_MARKER_RE = re.compile(r"^[IVX]+_TABLE\b")

def _next_row_is_new_item(overlap_spans: list[Span]) -> bool:
    """FIX 21e: Return True jika overlap spans di next_row adalah nama item baru
    (bukan continuation nama item yang sedang diproses).
    Item baru Siloam selalu dimulai dengan pola seperti "SRG I_", "ANE II_", "LAB_".
    Continuation bisa dimulai '(', huruf kecil, atau kata-kata seperti 'Fixation',
    'Repair', 'Superior Labrum', dll. yang tidak punya prefix Siloam.
    """
    for s in overlap_spans:
        txt = s.text.strip()
        if not txt or is_price_text(txt) or txt == "-":
            continue
        if _LONE_TABLE_MARKER_RE.match(txt):
            continue
        # Jika ada span yang cocok pola item Siloam → ini item baru
        if _SILOAM_ITEM_PREFIX_RE.match(txt) or _TABLE_ITEM_PREFIX_RE.match(txt):
            return True
    return False

def _next_row_is_section_or_category(row: list[Span]) -> bool:
    """FIX 22b: Return True jika row adalah section/category header yang tidak boleh di-merge.
    Mencakup:
    1. Baris bold yang dimulai dengan item_code + nama (category header PDF Palangkaraya),
       contoh: '1201000000 OPERATING THEATRE', '1300000000 CONSULTATION AND DOCTORS VISIT'
    2. Baris bold dengan pola subsection 'A. 1. ...', 'A. 2. ...' (standalone section header)
    3. Baris bold UPPERCASE panjang tanpa harga (section header biasa)
    """
    if not row:
        return False
    bold_spans = [s for s in row if s.bold]
    if not bold_spans:
        return False
    texts = [s.text.strip() for s in row]
    # Cek pola category header: dimulai item_code (bold) lalu nama (bold), tanpa harga
    has_price = any(is_price_text(t) or t == '-' for t in texts)
    if has_price:
        return False
    # Pola 1: bold row dimulai item_code
    first_bold_text = bold_spans[0].text.strip()
    if _ITEM_CODE_RE.match(first_bold_text):
        return True
    # Pola 2: subsection A.1. A.2. dll
    combined = ' '.join(texts).strip()
    if _SUBSECTION_RE.match(combined):
        return True
    # Pola 3: standalone section header (A. XXXX, bold, UPPERCASE)
    if is_standalone_section_header(row):
        return True
    return False

def group_into_rows_multiline(spans: list[Span], y_tol: float = 4.0) -> list[list[Span]]:
    basic_rows = group_into_rows(spans, y_tol)
    if not basic_rows:
        return basic_rows
    merged: list[list[Span]] = []
    i = 0
    while i < len(basic_rows):
        row = basic_rows[i]
        while i + 1 < len(basic_rows):
            next_row = basic_rows[i + 1]
            row_y    = row[0].y0
            next_y   = next_row[0].y0
            y_gap    = next_y - row_y
            if y_gap > 18:
                break
            # FIX 17f: if next_row is a price-column header (bold OPD/ED/etc.), never merge.
            # This prevents the last data row of a section from swallowing the next header.
            if _row_has_bold_class_tokens(next_row, min_hits=2):
                break
            # FIX 22b: jika next_row adalah standalone section header (A.1., A.2., bold UPPER),
            # atau bold row yang dimulai item_code tanpa harga → jangan merge.
            if _next_row_is_section_or_category(next_row):
                break
            # FIX 25b: next_row berisi catatan tarif berbasis %/Rp/kata kunci
            # (mis. "6%, Maksimal Rp. 8.000.000,-") — ini SELALU baris item
            # baru yang berdiri sendiri (bukan lanjutan nama item), bahkan
            # walau tidak ada harga numerik yang dikenali is_price_text().
            # Tanpa guard ini, _has_multiple_anchor_bands() di bawah tidak
            # mendeteksi baris ini sebagai anchor terpisah (karena teksnya
            # bukan angka murni) sehingga ikut ter-merge ke item sebelumnya
            # dan catatan tarifnya hilang total.
            if any(_looks_like_fee_note(s.text) for s in next_row):
                break
            # FIX 23: jika `row` yang sedang diakumulasi SEMUANYA bold (mis. residu
            # baris wrap ke-2/3 dari header kolom kelas kamar, seperti 'DELUXE DELUXE
            # SUITE') sementara next_row TIDAK bold sama sekali (data item biasa) —
            # JANGAN merge. Tanpa guard ini, baris residu header bisa "menelan" baris
            # nama item PERTAMA di bawahnya lewat jalur unconditional-merge (saat
            # tidak ada overlap kolom-x), mengacaukan nama item pertama tiap section
            # (bug: 'CONSULTATION IPD' section D tercampur 'DELUXE DELUXE SUITE').
            if row and all(s.bold for s in row) and next_row and not any(s.bold for s in next_row):
                break
            # FIX 24c: kebalikan dari guard FIX 23i di atas. Jika `row` yang sedang
            # diakumulasi SUDAH punya data harga (item selesai) sementara next_row
            # SELURUHNYA bold dan TIDAK punya harga sama sekali — next_row itu
            # sales_item_type sub-header baru (mis. 'Consultation and Visit',
            # 'Radiology', 'Surgeon'), BUKAN lanjutan item saat ini. Tanpa guard
            # ini, sub-header seperti itu (yang muncul persis <=18px di bawah
            # baris harga item terakhir dalam kategori sebelumnya) ikut ter-merge
            # ke row item tersebut — root cause bug: current_sales_item_type tidak
            # pernah berganti dari kategori pertama halaman ('BED FEE - BED
            # RENTAL') ke kategori berikutnya di seluruh dokumen, dan nama item
            # berikutnya kecampuran teks sub-header (mis. 'Consultation and Visit
            # ROOMING IN').
            if (_row_has_price_spans(row) and next_row
                    and all(s.bold for s in next_row)
                    and not _row_has_price_spans(next_row)):
                break
            row_xs   = set(round(s.x0 / 30) for s in row)
            next_xs  = set(round(s.x0 / 30) for s in next_row)
            overlap  = row_xs & next_xs
            if overlap:
                overlap_spans_in_next = [
                    s for s in next_row
                    if round(s.x0 / 30) in overlap
                ]
                all_non_price = all(
                    not is_price_text(s.text) and s.text.strip() != "-"
                    for s in overlap_spans_in_next
                )
                if not all_non_price:
                    break
                # FIX 21e: jangan merge jika overlap spans di next_row berisi
                # nama item baru Siloam (pola "SRG I_", "ANE II_", "LAB_", dll.)
                # Berlaku tanpa memandang apakah row/next_row sudah punya harga,
                # karena nama item baru bisa muncul di baris tersendiri (belum punya
                # harga) tapi tetap bukan continuation dari item sebelumnya.
                # Contoh kasus:
                # (a) row y=164.8 (Scrotum+harga) → y=177.8 (SRG I_Shoulder...)
                # (b) row y=321.7 ("Repair") → y=333.7 (SRG I_Shoulder,Various+harga)
                # (c) row y=224.7 ("Exploration...") → y=239.3 ("SRG I_Gallbladder,Various")
                if _next_row_is_new_item(overlap_spans_in_next):
                    break
                candidate = sorted(row + next_row, key=lambda s: s.x0)
                if _has_multiple_anchor_bands(candidate, band_gap=20.0):
                    break
            row = sorted(row + next_row, key=lambda s: s.x0)
            i += 1
        merged.append(row)
        i += 1
    return merged


# ── FIX 26a/26b: kisi tabel dari vektor PDF ──────────────────────────────
@dataclass
class TableGrid:
    h_ys:   list[float]                       # garis horizontal (y tengah), urut naik
    v_segs: list[tuple[float, float, float]]  # garis vertikal (x tengah, y0, y1)
    x0:     float                             # tepi kiri tabel
    x1:     float                             # tepi kanan tabel


def _cluster_values(vals: list[float], tol: float = 1.0) -> list[float]:
    out: list[list[float]] = []
    for v in sorted(vals):
        if out and v - out[-1][-1] <= tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [sum(c) / len(c) for c in out]


def extract_table_grid(page: "fitz.Page") -> Optional[TableGrid]:
    """FIX 26a: baca garis kisi tabel (rect tipis terisi / garis 'l') dari
    page.get_drawings(). Return None kalau halaman tidak punya kisi yang
    jelas (>=5 garis horizontal selebar >=60% lebar halaman)."""
    try:
        drawings = page.get_drawings()
    except Exception:
        return None
    page_w = page.rect.width
    hs: list[tuple[float, float, float]] = []   # (y, x0, x1)
    vs: list[tuple[float, float, float]] = []   # (x, y0, y1)
    for d in drawings:
        for it in d.get("items", []):
            kind = it[0]
            if kind == "re":
                r = it[1]
                w, h = r.x1 - r.x0, r.y1 - r.y0
                if h <= 1.5 and w >= 20:
                    hs.append(((r.y0 + r.y1) / 2, r.x0, r.x1))
                elif w <= 1.5 and h >= 3:
                    vs.append(((r.x0 + r.x1) / 2, r.y0, r.y1))
            elif kind == "l":
                p1, p2 = it[1], it[2]
                if abs(p1.y - p2.y) <= 0.5 and abs(p1.x - p2.x) >= 20:
                    hs.append((p1.y, min(p1.x, p2.x), max(p1.x, p2.x)))
                elif abs(p1.x - p2.x) <= 0.5 and abs(p1.y - p2.y) >= 3:
                    vs.append((p1.x, min(p1.y, p2.y), max(p1.y, p2.y)))
    wide = [h for h in hs if (h[2] - h[1]) >= 0.6 * page_w]
    if len(wide) < 5:
        return None
    h_ys = _cluster_values([h[0] for h in wide], tol=1.0)
    if len(h_ys) < 5:
        return None
    x0 = min(h[1] for h in wide)
    x1 = max(h[2] for h in wide)
    return TableGrid(h_ys=h_ys, v_segs=vs, x0=x0, x1=x1)


def _order_by_text_lines(spans: list[Span], tol: float = 2.0) -> list[Span]:
    """FIX 26c: urutkan span per baris-teks (atas→bawah, toleransi y0 `tol`)
    lalu kiri→kanan."""
    lines: list[list[Span]] = []
    for s in sorted(spans, key=lambda s: s.y0):
        if lines and abs(s.y0 - lines[-1][0].y0) <= tol:
            lines[-1].append(s)
        else:
            lines.append([s])
    return [s for ln in lines for s in sorted(ln, key=lambda s: s.x0)]


def group_into_rows_grid(spans: list[Span], grid: TableGrid) -> Optional[list[list[Span]]]:
    """FIX 26a: 1 pita di antara dua garis horizontal = 1 baris tabel.
    Span di luar kisi (mis. footer 'Page 1 of 38') dikelompokkan biasa.
    Return None jika <50% span ada di dalam kisi (bukan halaman tabel kisi)."""
    import bisect
    ys = grid.h_ys
    bands: dict[int, list[Span]] = {}
    outside: list[Span] = []
    for s in spans:
        cy = (s.y0 + s.y1) / 2
        cx = (s.x0 + s.x1) / 2
        if ys[0] <= cy < ys[-1] and grid.x0 - 2 <= cx <= grid.x1 + 2:
            k = bisect.bisect_right(ys, cy) - 1
            bands.setdefault(k, []).append(s)
        else:
            outside.append(s)
    n_in = sum(len(v) for v in bands.values())
    if not spans or n_in < 0.5 * len(spans):
        return None
    rows: list[tuple[float, list[Span]]] = []
    for k in sorted(bands):
        # urut per baris-teks (atas→bawah) lalu kiri→kanan (FIX 26c); lalu
        # sort-stabil per x0 supaya kontrak lama 'row terurut x0' tetap
        # terpenuhi tanpa mengacak urutan baris-teks untuk x0 yang sama.
        band = _order_by_text_lines(bands[k])
        band = sorted(band, key=lambda s: round(s.x0, 0))
        rows.append((ys[k], band))
    for r in group_into_rows(outside):
        rows.append((r[0].y0, r))
    rows.sort(key=lambda z: z[0])
    return [r for _, r in rows]


def grid_col_bounds(
    grid: TableGrid, cols: list[tuple[str, float]], y_header: float,
) -> Optional[list[tuple[float, float]]]:
    """FIX 26b: batas sel [x_kiri, x_kanan] untuk tiap kolom kelas di header,
    dari garis vertikal yang memotong baris header."""
    xs = _cluster_values(
        [x for x, y0, y1 in grid.v_segs if y0 - 1 <= y_header + 2 <= y1 + 1], tol=1.0
    )
    if len(xs) < 2:
        return None
    bounds: list[tuple[float, float]] = []
    for _, cx in cols:
        cell = None
        for a, b in zip(xs, xs[1:]):
            if a <= cx + 1.0 < b:
                cell = (a, b)
                break
        if cell is None:
            return None
        bounds.append(cell)
    if len(set(bounds)) != len(bounds):   # dua label di sel yang sama → tidak yakin
        return None
    return bounds


_SHKD_GROUP_LABELS = {"SALES ITEM GROUP", "ITEM GROUP", "GROUP"}
_SHKD_NAME_LABELS  = {"NAME", "NAMA", "ITEM NAME", "SERVICE NAME",
                       "NAMA ITEM", "NAMA PEMERIKSAAN", "DESCRIPTION",
                       "EXAMINATION TYPE"}


@dataclass
class ColMap:
    cols:               list[tuple[str, float]]
    name_x_end:         float
    has_code:           bool = False
    has_type:           bool = False
    has_seq:            bool = False
    seq_x_end:          float = 0.0
    section_in_header:  str = ""
    type_in_header:     str = ""  # FIX 23: sales_item_type dari caption kolom nama (bukan section)
    remarks_x:          Optional[float] = None
    y_header:           float = 0.0
    y_header_end:       float = 0.0
    y_header_last_row:  float = 0.0
    inline_section_x:   Optional[float] = None
    inline_type_x:      Optional[float] = None
    # FIX 25a: x0 kolom "SALES ITEM TYPE" hasil scan DATA baris tabel
    # (bukan posisi header) — lebih akurat karena header sering offset
    # dari x0 data sungguhan. None kalau tidak cukup baris data yang punya
    # celah jelas untuk dijadikan sampel (lihat detect_column_map()).
    inline_type_data_x: Optional[float] = None
    sales_id_x_start:   float = 0.0
    sales_id_x_end:     float = 0.0
    is_shkd_format:     bool  = False
    shkd_name_x:        float = 0.0
    shkd_group_x:       float = 0.0
    shkd_group_x1:      float = 0.0   # x1 (right edge) dari header "Sales Item Group"
    shkd_type_x1:       float = 0.0   # x1 (right edge) dari header "Sales Item Type"
    # FIX 26a/26b: mode kisi tabel (1 pita kisi = 1 item) & batas sel kolom harga
    grid_mode:          bool = False
    col_bounds:         Optional[list[tuple[float, float]]] = None

def _tokens_match(texts: list[str], min_hits: int = 2) -> bool:
    hits = sum(1 for t in texts if t.upper() in ROOM_CLASS_TOKENS)
    return hits >= min_hits

def _spans_match(spans: list[Span], min_hits: int = 2) -> bool:
    hits = 0
    for sp in spans:
        u = sp.text.strip().upper()
        if u in ROOM_CLASS_TOKENS and sp.bold:
            hits += 1
    return hits >= min_hits

def _merge_multiword_cols(spans_with_text: list[tuple[str, float]]) -> list[tuple[str, float]]:
    changed = True
    result = list(spans_with_text)
    while changed:
        changed = False
        new_result: list[tuple[str, float]] = []
        i = 0
        while i < len(result):
            if i + 1 < len(result):
                name_a, x_a = result[i]
                name_b, x_b = result[i + 1]
                combined = (name_a + " " + name_b).upper()
                if combined in ROOM_CLASS_TOKENS and abs(x_b - x_a) < 45:
                    new_result.append((combined, x_a))
                    i += 2
                    changed = True
                    continue
                combined_rev = (name_b + " " + name_a).upper()
                if combined_rev in ROOM_CLASS_TOKENS and abs(x_b - x_a) < 45:
                    new_result.append((combined_rev, x_a))
                    i += 2
                    changed = True
                    continue
            new_result.append(result[i])
            i += 1
        result = new_result
    return result

def detect_column_map(
    rows: list[list[Span]],
    page_height: float = 841.0,
    known_class_names: Optional[set[str]] = None,
) -> Optional["ColMap"]:
    candidates: list[tuple[int, list[Span]]] = []
    for idx, row in enumerate(rows):
        if _spans_match(row, min_hits=2):
            candidates.append((idx, row))
        elif _spans_match(row, min_hits=1) and len(row) >= 4:
            candidates.append((idx, row))
    if not candidates:
        return None

    best_idx, best_row = max(candidates, key=lambda x: sum(
        1 for s in x[1]
        if s.text.strip().upper() in ROOM_CLASS_TOKENS and s.bold
    ))

    merged_row_bold = [s for s in best_row if s.bold]
    merged_row = merged_row_bold if len(merged_row_bold) >= 3 else list(best_row)

    header_y0    = best_row[0].y0
    header_y_end = max(s.y1 for s in best_row)
    y_header_last_row = header_y0

    for look_idx in range(best_idx - 1, max(-1, best_idx - 5), -1):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = header_y0 - look_y0
        # FIX 25e: threshold 16pt (lama) cuma cukup untuk header 2-3 baris
        # bertumpuk. Lampiran SURGEON FEE (OT TABLE) punya header 4 BARIS
        # bertumpuk (tiap baris ~5.8-5.9pt, baris ke-3 dari anchor sudah
        # berjarak 17.6pt) — dengan threshold lama, baris ke-3 (berisi
        # label "DELUXE", "KELAS 2", "VIP", dll — SATU-SATUNYA baris yang
        # punya "DELUXE" sama sekali) tidak pernah ke-scan sehingga
        # "DELUXE" hilang total dari kandidat kolom, dan FIX 25d
        # (kanonikalisasi via known_class_names) salah pilih "ED" untuk
        # kolom yang seharusnya "DELUXE" (karena "DELUXE" tidak pernah
        # jadi kandidat sama sekali). Dinaikkan ke 20pt — cukup untuk
        # header 4-baris ini, masih ketat (filter is_class_row/is_sub_label
        # di bawah tetap jadi pagar utama, jadi risiko salah-scan teks
        # tak-terkait tetap rendah).
        if y_gap > 20:
            break
        look_row_bold = [s for s in look_row if s.bold]
        if not look_row_bold:
            # FIX 17e: empty bold list → all() is vacuously True → DO NOT treat as header
            break
        look_texts = [s.text.strip().upper() for s in look_row_bold]
        is_class_row = _tokens_match(look_texts, min_hits=1)
        is_sub_label = bool(look_texts) and all(
            t in ROOM_CLASS_TOKENS or t in {"SUITE", "EXECUTIVE", "DELUXE A", "NEW", "DELUXE", "ODC"}
            for t in look_texts if t
        )
        if is_class_row or is_sub_label:
            merged_row.extend(look_row_bold)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))

    for look_idx in range(best_idx + 1, min(best_idx + 4, len(rows))):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = look_y0 - header_y0
        if y_gap > 16:
            break
        look_row_bold = [s for s in look_row if s.bold]
        if not look_row_bold:
            # FIX 17e: empty bold list → all() is vacuously True → DO NOT treat as header
            break
        look_texts = [s.text.strip().upper() for s in look_row_bold]
        is_class_row = _tokens_match(look_texts, min_hits=1)
        is_sub_label = bool(look_texts) and all(
            t in ROOM_CLASS_TOKENS or t in {"SUITE", "EXECUTIVE", "DELUXE A", "NEW", "DELUXE", "ODC"}
            for t in look_texts if t
        )
        if is_class_row or is_sub_label:
            merged_row.extend(look_row_bold)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last_row = look_y0
        else:
            break

    merged_row.sort(key=lambda s: s.x0)

    raw_class_candidates: list[tuple[str, float]] = []
    has_code   = False
    has_type   = False
    has_seq    = False
    seq_x_end  = 0.0
    remarks_x  = None
    section_in_header = ""
    type_in_header    = ""  # FIX 23: sales_item_type dari caption kolom nama (bukan section)
    non_class_spans: list[Span] = []
    sales_id_x_start = 0.0
    sales_id_x_end   = 0.0

    opd_spans_x: list[float] = []
    executive_spans_x: list[float] = []

    for sp in merged_row:
        u = sp.text.strip().upper()
        if u in REMARKS_LABELS:
            remarks_x = sp.x0
            continue
        if u in {"SALES ITEM ID", "SALES ITEM", "ITEM ID"}:
            sales_id_x_start = sp.x0
            sales_id_x_end   = sp.x1
            non_class_spans.append(sp)
            continue
        if "DELUXE DELUXE A" in u or u == "DELUXE DELUXE A":
            mid = (sp.x0 + sp.x1) / 2
            raw_class_candidates.append(("DELUXE", sp.x0))
            raw_class_candidates.append(("DELUXE A", mid))
            continue
        if u in ROOM_CLASS_TOKENS:
            norm = normalize_class_name(u)
            raw_class_candidates.append((norm, sp.x0))
            if norm == "OPD":
                opd_spans_x.append(sp.x0)
            elif norm == "EXECUTIVE":
                executive_spans_x.append(sp.x0)
            continue
        norm = normalize_class_name(u)
        if norm in ROOM_CLASS_TOKENS:
            raw_class_candidates.append((norm, sp.x0))
            continue
        if u in {"NO", "NO.", "NO,"}:
            has_seq = True
            seq_x_end = max(seq_x_end, sp.x1)
            non_class_spans.append(sp)
            continue
        if u in {"CODE", "KODE", "KODE ITEM", "SERVICE CODE", "HOPE SERVICE CODE"}:
            has_code = True
            non_class_spans.append(sp)
            continue
        elif "TYPE" in u or "SALES ITEM TYPE" in u:
            has_type = True
            non_class_spans.append(sp)
            continue
        elif u in NON_CLASS_TOKENS or any(kw in u for kw in (
            "NAMA", "DESCRIPTION", "SERVICE NAME", "EXAMINATION", "SALES ITEM", "ITEM"
        )):
            non_class_spans.append(sp)
            continue
        else:
            non_class_spans.append(sp)

    if not raw_class_candidates:
        return None

    raw_class_candidates.sort(key=lambda c: c[1])

    if len(opd_spans_x) >= 2 and len(executive_spans_x) >= 1:
        for exec_x in executive_spans_x:
            closest_opd_x = min(opd_spans_x, key=lambda ox: abs(ox - exec_x))
            if abs(closest_opd_x - exec_x) < 40:
                new_candidates = []
                replaced = False
                for name, x in raw_class_candidates:
                    if name == "OPD" and abs(x - closest_opd_x) < 5 and not replaced:
                        new_candidates.append(("OPD EXECUTIVE", x))
                        replaced = True
                    elif name == "EXECUTIVE" and abs(x - exec_x) < 5:
                        pass
                    else:
                        new_candidates.append((name, x))
                if replaced:
                    raw_class_candidates = new_candidates

    class_cols = _merge_multiword_cols(raw_class_candidates)

    merged_cols: list[tuple[str, float]] = []
    skip_next = False
    for i, (name, x) in enumerate(class_cols):
        if skip_next:
            skip_next = False
            continue
        if (name == "EXECUTIVE"
                and i + 1 < len(class_cols)
                and class_cols[i + 1][0] == "OPD"
                and abs(class_cols[i + 1][1] - x) < 30):
            merged_cols.append(("OPD EXECUTIVE", x))
            skip_next = True
        else:
            merged_cols.append((name, x))
    class_cols = merged_cols

    merged2: list[tuple[str, float]] = []
    skip_next2 = False
    for i, (name, x) in enumerate(class_cols):
        if skip_next2:
            skip_next2 = False
            continue
        if (name == "PRESIDENTIAL"
                and i + 1 < len(class_cols)
                and class_cols[i + 1][0] == "SUITE"
                and abs(class_cols[i + 1][1] - x) < 30):
            merged2.append(("PRESIDENTIAL SUITE", x))
            skip_next2 = True
        else:
            merged2.append((name, x))
    class_cols = merged2

    deduped: list[tuple[str, float]] = []
    seen_names: dict[str, float] = {}
    for name, x in class_cols:
        if name in seen_names and abs(x - seen_names[name]) < 35:
            continue
        seen_names[name] = x
        deduped.append((name, x))
    class_cols = deduped

    # FIX 25d: sebagian PDF (mis. lampiran SURGEON FEE / OT TABLE lintas-
    # hospital) punya header kolom kelas kamar yang di-stack 3-4 baris,
    # masing-masing baris berisi SINONIM nama kelas BERBEDA untuk kolom
    # LOGIS yang SAMA (mis. kolom yang sama diberi label "BASIC" DAN
    # "KELAS 3" di baris berbeda) — bukan kolom terpisah. Sebelum fix ini,
    # dedup di atas cuma membuang duplikat NAMA YANG SAMA, sehingga semua
    # sinonim berbeda tetap tersimpan sebagai kolom terpisah, dan
    # assign_prices() memilih kolom mana yang "kebetulan" x0-nya paling
    # dekat dengan x0 digit harga — pilihan ini TIDAK STABIL antar baris
    # karena x0 digit bergeser sesuai jumlah digit harga.
    # Solusi: cluster label berdasar jarak-x (<=CLUSTER_GAP), lalu untuk
    # tiap cluster dengan >1 nama berbeda, pilih SATU nama kanonik SECARA
    # VERBATIM (tidak pernah di-rename ke teks baru): utamakan kandidat
    # yang SUDAH dikenal sebagai kolom asli hospital ini (known_class_names,
    # dikumpulkan lintas-halaman oleh caller dari halaman tabel utama),
    # dengan ED/OPD didahulukan-belakangkan sebagai tie-break (kategori
    # rawat jalan/gawat darurat, secara semantik biasanya tidak relevan
    # untuk tangga kelas kamar seperti SURGEON FEE). Jika tidak ada
    # kandidat yang dikenal sama sekali, fallback ke kandidat dengan teks
    # TERPENDEK di cluster itu (label paling generik/pendek).
    CLUSTER_GAP = 20.0
    class_cols_by_x = sorted(class_cols, key=lambda c: c[1])
    clusters: list[list[tuple[str, float]]] = []
    for name, x in class_cols_by_x:
        if clusters and x - clusters[-1][-1][1] <= CLUSTER_GAP:
            clusters[-1].append((name, x))
        else:
            clusters.append([(name, x)])

    resolved_cols: list[tuple[str, float]] = []
    for cluster in clusters:
        if len(set(n for n, _ in cluster)) == 1:
            resolved_cols.append(cluster[0])
            continue
        known_in_cluster = [c for c in cluster if known_class_names and c[0] in known_class_names]
        if known_in_cluster:
            non_ed_opd = [c for c in known_in_cluster if c[0] not in ("ED", "OPD")]
            resolved_cols.append(non_ed_opd[0] if non_ed_opd else known_in_cluster[0])
        else:
            resolved_cols.append(min(cluster, key=lambda c: len(c[0])))
    class_cols = resolved_cols

    first_price_x = class_cols[0][1]
    name_x_end    = first_price_x - 5.0

    inline_section_x: Optional[float] = None
    inline_type_x:    Optional[float] = None

    for sp in merged_row:
        u = sp.text.strip().upper()
        if "SALES ITEM TYPE" in u or u == "TYPE" or "EXAMINATION TYPE" in u:
            has_type = True
            if sp.x0 < first_price_x:
                inline_type_x = sp.x0
        if any(kw in u for kw in ("DESCRIPTION", "SERVICE NAME", "NAMA PEMERIKSAAN",
                                   "EXAMINATION", "NAMA ITEM", "SALES ITEM")):
            if sp.x0 < first_price_x and sp.x0 > 100:
                if inline_section_x is None or sp.x0 < inline_section_x:
                    inline_section_x = sp.x0

    for sp in non_class_spans:
        u = sp.text.strip().upper()
        if "SALES ITEM ID" in u or u == "SALES ITEM ID":
            sales_id_x_start = sp.x0
            sales_id_x_end   = sp.x1 + 40

    for sp in non_class_spans:
        u = sp.text.strip().upper()
        if u in {"NO", "NO.", "CODE", "KODE", "KODE ITEM", "SERVICE CODE",
                 "HOPE SERVICE CODE"} or "TYPE" in u:
            continue
        if u in NON_CLASS_TOKENS or any(kw in u for kw in (
            "NAMA", "DESCRIPTION", "SERVICE NAME", "EXAMINATION", "SALES ITEM", "ITEM"
        )):
            continue
        combined = sp.text.strip()
        # FIX 19b: jangan set ROOM_CLASS_TOKENS sebagai section_in_header
        if u in ROOM_CLASS_TOKENS:
            continue
        if sp.x0 < first_price_x and _is_true_section_text(combined):
            section_in_header = combined
        elif (sp.x0 < first_price_x and sp.bold and len(combined) > 5
              and not _is_header_fragment_noise(combined)):
            # FIX 23: bold caption tanpa prefix huruf/kode (mis. 'THEATRE', 'OBSERVATION'
            # fragment dari word-wrap 'OPERATING THEATRE', atau 'SURGEON FEE') —
            # JANGAN jadikan section (akan menimpa section asli 'E. SURGEON FEES'
            # dengan teks yang salah). Simpan sebagai kandidat type_in_header
            # (sales_item_type) saja.
            type_in_header = combined

    # ── FIX 17/18: Detect SHKD 4-column-left format
    is_shkd_format = False
    shkd_name_x    = 0.0
    shkd_group_x   = 0.0
    shkd_group_x1  = 0.0  # x1 (right edge) dari header "Sales Item Group"
    shkd_type_x1   = 0.0  # x1 (right edge) dari header "Sales Item Type"

    _SHKD_TYPE_LABELS = {"SALES ITEM TYPE", "ITEM TYPE", "TYPE"}

    left_label_spans = [sp for sp in merged_row if sp.x0 < first_price_x]
    group_x_candidates = []  # list of (x0, x1)
    type_x1_candidates: list[float] = []
    name_x_candidates: list[float] = []
    for sp in left_label_spans:
        u = sp.text.strip().upper()
        if u in _SHKD_GROUP_LABELS:
            group_x_candidates.append((sp.x0, sp.x1))
        if u in _SHKD_TYPE_LABELS:
            type_x1_candidates.append(sp.x1)
        if u in _SHKD_NAME_LABELS:
            name_x_candidates.append(sp.x0)

    if group_x_candidates and name_x_candidates:
        best_group_tup = min(group_x_candidates, key=lambda t: t[0])
        best_group_x  = best_group_tup[0]
        best_group_x1 = best_group_tup[1]
        valid_name_xs = [x for x in name_x_candidates if x > best_group_x + 20]
        if valid_name_xs:
            best_name_x = max(valid_name_xs)
            if best_name_x > best_group_x + 20 and best_name_x < first_price_x - 10:
                is_shkd_format = True
                shkd_group_x   = best_group_x
                shkd_group_x1  = best_group_x1
                shkd_name_x    = best_name_x
                shkd_type_x1   = max(type_x1_candidates) if type_x1_candidates else 0.0

    # FIX 25a: kalau ada kolom "SALES ITEM TYPE" sungguhan (inline_type_x
    # terdeteksi dari header) dan tabel ini BUKAN format SHKD (yang sudah
    # punya jalur x-boundary sendiri via shkd_*), scan SEMUA baris data di
    # tabel ini untuk cari x0 kolom tipe yang SESUNGGUHNYA (posisi data,
    # bukan posisi header — header "SALES ITEM TYPE" pada PDF ini offset
    # ~18pt dari x0 data aslinya). Pakai modus (nilai paling sering muncul)
    # dari _find_left_zone_gap_boundary() di baris-baris yang celahnya
    # cukup tegas (nama pendek/sedang) — dipakai sebagai referensi untuk
    # baris dengan nama PANJANG (celah menyempit <12pt, gagal per-baris).
    inline_type_data_x: Optional[float] = None
    if not is_shkd_format and inline_type_x is not None:
        boundary_votes: Counter = Counter()
        for r in rows:
            if r[0].y0 <= header_y_end:
                continue
            b = _find_left_zone_gap_boundary(r, name_x_end)
            if b is not None:
                boundary_votes[round(b)] += 1
        if boundary_votes:
            inline_type_data_x = float(boundary_votes.most_common(1)[0][0])

    return ColMap(
        cols=class_cols,
        name_x_end=name_x_end,
        has_code=has_code,
        has_type=has_type,
        has_seq=has_seq,
        seq_x_end=seq_x_end,
        section_in_header=section_in_header,
        type_in_header=type_in_header,
        remarks_x=remarks_x,
        y_header=header_y0,
        y_header_end=header_y_end,
        y_header_last_row=y_header_last_row,
        inline_section_x=inline_section_x,
        inline_type_x=inline_type_x,
        inline_type_data_x=inline_type_data_x,
        sales_id_x_start=sales_id_x_start,
        sales_id_x_end=sales_id_x_end,
        is_shkd_format=is_shkd_format,
        shkd_name_x=shkd_name_x,
        shkd_group_x=shkd_group_x,
        shkd_group_x1=shkd_group_x1,
        shkd_type_x1=shkd_type_x1,
    )

def detect_simple_table(rows: list[list[Span]]) -> Optional[dict]:
    for row in rows[:10]:
        texts_upper = [s.text.strip().upper() for s in row]
        combined = " ".join(texts_upper)
        if ("TARIF" in texts_upper or "TARIF" in combined) and (
            "KOTA" in texts_upper or "TUJUAN" in combined or "WILAYAH" in combined
        ):
            tarif_x = None
            for sp in row:
                u = sp.text.strip().upper()
                if "TARIF" in u:
                    tarif_x = sp.x0
            if tarif_x and tarif_x < 700:
                return {
                    "tarif_x": tarif_x,
                    "header_y": row[0].y0,
                    "name_x_end": tarif_x - 5,
                }
    return None

def _row_has_name_content(row: list[Span], name_x_end: float) -> bool:
    for s in row:
        if s.x0 >= name_x_end - 5:
            continue
        txt = s.text.strip()
        if _SEQ_NUM_RE.match(txt):
            continue
        if is_item_code(txt):
            continue
        if txt and not is_price_text(txt) and txt != "-":
            return True
    return False

def _row_has_price_content(row: list[Span], name_x_end: float) -> bool:
    return any(
        (is_price_text(s.text) or s.text.strip() == "-")
        and s.x0 >= name_x_end - 5
        for s in row
    )

def _row_has_code(row: list[Span], name_x_end: float) -> bool:
    return any(
        is_item_code(s.text) and s.x0 < name_x_end
        for s in row
    )

def _row_is_header_candidate(row: list[Span]) -> bool:
    return _spans_match(row, min_hits=1) and any(s.bold for s in row)

def _is_name_continuation_text(txt: str) -> bool:
    if not txt:
        return False
    return txt.startswith("(") or txt[0].islower()

def pre_merge_rows(
    rows: list[list[Span]],
    col_map: ColMap,
    y_merge_limit: float = 80.0,
) -> list[list[Span]]:
    if not rows:
        return rows

    name_x_end = col_map.name_x_end
    merged: list[list[Span]] = []
    i = 0

    while i < len(rows):
        row = rows[i]

        if _row_is_header_candidate(row):
            merged.append(row)
            i += 1
            continue

        has_name  = _row_has_name_content(row, name_x_end)
        has_price = _row_has_price_content(row, name_x_end)
        has_code  = _row_has_code(row, name_x_end)
        row_y     = row[0].y0

        if has_name and not has_price and not has_code and i + 1 < len(rows):
            next_row  = rows[i + 1]
            next_y    = next_row[0].y0
            y_dist    = next_y - row_y
            if y_dist <= y_merge_limit and not _row_is_header_candidate(next_row):
                next_has_name  = _row_has_name_content(next_row, name_x_end)
                next_has_price = _row_has_price_content(next_row, name_x_end)
                next_has_code  = _row_has_code(next_row, name_x_end)
                if next_has_code and next_has_price and not next_has_name:
                    combined_spans = list(next_row)
                    name_spans_from_i = [s for s in row if s.x0 < name_x_end]
                    combined_spans.extend(name_spans_from_i)
                    j = i + 2
                    while j < len(rows):
                        look   = rows[j]
                        look_y = look[0].y0
                        if look_y - row_y > y_merge_limit:
                            break
                        if _row_is_header_candidate(look):
                            break
                        look_has_name  = _row_has_name_content(look, name_x_end)
                        look_has_price = _row_has_price_content(look, name_x_end)
                        look_has_code  = _row_has_code(look, name_x_end)
                        if look_has_name and not look_has_price and not look_has_code:
                            extra_name_spans = [s for s in look if s.x0 < name_x_end]
                            combined_spans.extend(extra_name_spans)
                            j += 1
                        else:
                            break
                    combined_spans.sort(key=lambda s: s.x0)
                    merged.append(combined_spans)
                    i = j
                    continue

        if has_name and not has_price and not has_code and i + 1 < len(rows):
            next_row  = rows[i + 1]
            next_y    = next_row[0].y0
            y_dist    = next_y - row_y
            if y_dist <= y_merge_limit and not _row_is_header_candidate(next_row):
                next_has_price = _row_has_price_content(next_row, name_x_end)
                next_has_code  = _row_has_code(next_row, name_x_end)
                if not next_has_price and not next_has_code:
                    next_left_spans = [s for s in next_row if s.x0 < name_x_end + 5]
                    next_txt = " ".join(s.text for s in next_left_spans).strip()
                    if _is_name_continuation_text(next_txt):
                        combined_spans = list(row)
                        combined_spans.extend(s for s in next_row if s.x0 < name_x_end + 5)
                        j = i + 2
                        while j < len(rows):
                            look   = rows[j]
                            look_y = look[0].y0
                            if look_y - row_y > y_merge_limit:
                                break
                            if _row_is_header_candidate(look):
                                break
                            look_has_price = _row_has_price_content(look, name_x_end)
                            look_has_code  = _row_has_code(look, name_x_end)
                            if look_has_price or look_has_code:
                                break
                            look_left = [s for s in look if s.x0 < name_x_end + 5]
                            look_txt  = " ".join(s.text for s in look_left).strip()
                            if _is_name_continuation_text(look_txt):
                                combined_spans.extend(s for s in look if s.x0 < name_x_end + 5)
                                j += 1
                            else:
                                break
                        combined_spans.sort(key=lambda s: s.x0)
                        merged.append(combined_spans)
                        i = j
                        continue

        if (has_name or has_code) and not has_price and i + 1 < len(rows):
            next_row  = rows[i + 1]
            next_y    = next_row[0].y0
            y_dist    = next_y - row_y
            if y_dist <= y_merge_limit and not _row_is_header_candidate(next_row):
                next_has_name  = _row_has_name_content(next_row, name_x_end)
                next_has_price = _row_has_price_content(next_row, name_x_end)
                if next_has_price and not next_has_name:
                    combined_spans = list(row) + list(next_row)
                    j = i + 2
                    while j < len(rows):
                        look   = rows[j]
                        look_y = look[0].y0
                        if look_y - row_y > y_merge_limit:
                            break
                        if _row_is_header_candidate(look):
                            break
                        look_has_name  = _row_has_name_content(look, name_x_end)
                        look_has_price = _row_has_price_content(look, name_x_end)
                        look_has_code  = _row_has_code(look, name_x_end)
                        if look_has_name and not look_has_price and not look_has_code:
                            combined_spans.extend(look)
                            j += 1
                        else:
                            break
                    combined_spans.sort(key=lambda s: s.x0)
                    merged.append(combined_spans)
                    i = j
                    continue

        merged.append(row)
        i += 1

    return merged

def is_section_header(row: list[Span], col_map: ColMap) -> bool:
    texts = [s.text for s in row]
    # FIX 22a: 'has_price' hanya dari span yang BUKAN item_code.
    # Item code (digit murni panjang tanpa separator) bisa di-match _PRICE_RE
    # tapi bukan harga. Harga sesungguhnya selalu punya titik/koma separator ribuan
    # ATAU ada di kolom kanan (x >= name_x_end).
    has_price = any(
        is_price_text(t) and not _ITEM_CODE_RE.match(t.strip())
        for t in texts
    )
    if has_price:
        return False
    texts_upper = [t.strip().upper() for t in texts]
    table_header_tokens = {
        "CODE", "KODE", "KODE ITEM", "NAME", "NAMA", "NAMA ITEM",
        "SALES ITEM TYPE", "SALES ITEM GROUP", "ITEM GROUP",
        "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
        "OPD", "ED", "VIP", "VVIP", "KELAS 1", "KELAS 2", "KELAS 3",
        "NICU", "ICU", "ICCU", "PICU", "HCU", "IMC",
    }
    if sum(1 for t in texts_upper if t in table_header_tokens) >= 2:
        return False
    # FIX 19b: jangan jadikan baris hospital-name atau tanggal sebagai section header
    combined_upper = " ".join(texts_upper)
    if re.match(r"^(SILOAM|EFFECTIVE\s+DATE|EFFECTIVE\s*:)", combined_upper):
        return False
    if any(s.bold for s in row):
        for sp in row:
            if sp.x0 >= col_map.name_x_end - 5:
                if is_price_text(sp.text):
                    return False
        # FIX 22a: bold row yang semua span-nya di kolom kiri (x < name_x_end)
        # dan dimulai item_code → category header (PDF Palangkaraya pattern)
        # Juga cek: jika ada "harga" yang sebenarnya adalah item_code (digit panjang
        # tanpa titik/koma), anggap tetap section header.
        bold_spans = sorted([s for s in row if s.bold], key=lambda s: s.x0)
        if bold_spans and _ITEM_CODE_RE.match(bold_spans[0].text.strip()):
            # Pastikan tidak ada harga NYATA (harga dengan separator ribuan)
            real_price = any(
                is_price_text(s.text) and ('.' in s.text or ',' in s.text)
                for s in row
                if s.x0 >= col_map.name_x_end - 5
            )
            if not real_price:
                return True
        return True
    return False

_ROOM_CLASS_WORDS = {w for tok in ROOM_CLASS_TOKENS for w in tok.split()}

def _is_header_fragment_noise(text: str) -> bool:
    """FIX 23: Tolak residu caption kolom header kelas kamar (mis. 'OPD', 'ED',
    'DELUXE DELUXE SUITE') yang lolos deteksi bold-tanpa-harga tapi sebenarnya
    hanya potongan word-wrap dari header ED/OPD/VIP/DELUXE/... — BUKAN section
    ataupun sales_item_type yang sesungguhnya (mis. 'SURGEON FEE').
    """
    t = text.strip()
    if not t:
        return True
    if len(t) < 5:
        return True
    words = t.upper().split()
    if words and all(w in _ROOM_CLASS_WORDS for w in words):
        return True
    return False


_FOOTNOTE_MARKER_RE = re.compile(
    r"\b(NOTED|CATATAN|KETERANGAN|TERMASUK|BELUM|TARIF JASA|RUMAH SAKIT|"
    r"DAPAT MENAMBAHKAN|SUDAH TERMASUK|TIDAK TERMASUK)\b", re.IGNORECASE)

def _looks_like_footnote_or_note(text: str) -> bool:
    """FIX 23: Tolak baris catatan kaki bernomor (mis. halaman 'NOTED :' di akhir
    section E) yang polanya '^\\d+\\.\\s+\\S' (sama dengan pola numbered-subsection)
    tapi sebenarnya kalimat panjang campuran huruf besar/kecil, BUKAN nama section
    atau sales_item_type. Tanpa filter ini, teks footnote akan ter-inherit sebagai
    sales_item_type untuk ribuan item berikutnya (bug: 2263 item mendapat
    sales_item_type = kalimat footnote 'Operasi dengan teknik advance...').
    """
    t = text.strip()
    if not t:
        return False
    if _FOOTNOTE_MARKER_RE.search(t):
        return True
    # Nomor-urut ("1.", "2.", "3.") diikuti kalimat campuran huruf besar/kecil
    # dan cukup panjang → catatan kaki, bukan section/sales_item_type.
    if re.match(r"^\d+\.\s+\S", t) and not t.isupper() and len(t) > 25:
        return True
    return False


def is_standalone_section_header(row: list[Span], page_width: float = 842.0) -> bool:
    if not row:
        return False
    texts = [s.text.strip() for s in row]
    combined = " ".join(texts).strip()
    if not combined or is_price_text(combined):
        return False
    if any(is_price_text(t) for t in texts):
        return False
    # FIX 21c: baris kolom header (SALES ITEM, ED, OPD, BASIC...) bukan section header.
    # Deteksi: jika >= 2 token adalah ROOM_CLASS_TOKENS → ini header tabel, bukan section.
    room_class_hit = sum(1 for t in texts if t.upper() in ROOM_CLASS_TOKENS)
    if room_class_hit >= 2:
        return False
    # FIX 23: tolak catatan kaki/footnote bernomor (lihat _looks_like_footnote_or_note)
    if _looks_like_footnote_or_note(combined):
        return False
    is_bold_row = any(s.bold for s in row)
    # FIX 24e: PDF Makassar 2026 punya sales_item_type header dalam Title Case
    # (mis. 'Consultation and Visit', 'Radiology', 'Procedure and Therapy'),
    # bukan cuma ALL CAPS ('BED FEE - BED RENTAL'). Syarat lama combined.isupper()
    # membuat header Title Case ini tidak pernah masuk standalone_subtypes.
    # Terima juga bold row berisi HANYA huruf/spasi/tanda baca umum (bukan
    # ALL CAPS) sebagai kandidat — guard lain (room_class_hit, footnote,
    # hospital-name, ROOM_CLASS_TOKENS) di fungsi ini tetap berlaku sehingga
    # tidak overreach.
    is_titlecase_label = bool(
        is_bold_row and len(combined) > 5
        and re.match(r"^[A-Za-z][A-Za-z0-9 /&,.\-()]*$", combined)
    )
    matches_pattern = (
        _SECTION_LETTER_RE.match(combined)
        or _SECTION_NUMBER_RE.match(combined)
        or _SUBSECTION_RE.match(combined)       # FIX 21b: A.1. B.2. dll.
        or (is_bold_row and combined.isupper() and len(combined) > 5)
        or is_titlecase_label
        or re.match(r"^\d+\.\s+\S", combined)
    )
    if not matches_pattern:
        return False
    # FIX 19b: jangan jadikan ROOM_CLASS_TOKENS sebagai section header
    if combined.upper() in ROOM_CLASS_TOKENS:
        return False
    # Juga jangan ambil teks yang merupakan hospital name atau tanggal
    if re.match(r"^(SILOAM|EFFECTIVE|PAGE\s*\d)", combined.upper()):
        return False
    return True



_TRAILING_NOISE_TOKENS = ROOM_CLASS_TOKENS | {
    # FIX 21d: token yang sering muncul dari baris header kolom berikutnya
    # dan tergabung dalam grouped row, tapi bukan ROOM_CLASS_TOKEN
    "SILOAM", "PRESIDENTIAL",
}

def _strip_leading_item_code(text: str) -> str:
    """FIX 22a: Hapus item_code di awal teks section name.
    Contoh: '1302010000 SPECIALIST CONSULTATION FEE' → 'SPECIALIST CONSULTATION FEE'
            '9700000000 OTHERS (FACILITY)' → 'OTHERS (FACILITY)'
    """
    m = re.match(r'^(\d{7,13}[A-Z]{0,2})\s+(.+)$', text.strip())
    if m:
        return m.group(2).strip()
    return text

def _strip_trailing_room_class_tokens(text: str) -> str:
    """FIX 21d: hapus ROOM_CLASS_TOKENS (dan token noise header) yang tergabung
    di akhir teks section/subsection.
    Contoh: 'B.1. BED FEE - BED RENTAL SILOAM PRESIDENTIAL' →
            'B.1. BED FEE - BED RENTAL'
    Dilakukan dengan strip token satu per satu dari kanan (longest match first).
    """
    changed = True
    result = text.strip()
    while changed:
        changed = False
        # Coba token multi-kata dulu (lebih panjang) supaya tidak partial-match
        sorted_tokens = sorted(_TRAILING_NOISE_TOKENS, key=len, reverse=True)
        for token in sorted_tokens:
            if result.upper().endswith(" " + token.upper()):
                result = result[:-(len(token) + 1)].strip()
                changed = True
                break
    return result

def is_data_row(row: list[Span], col_map: ColMap) -> bool:
    for sp in row:
        if sp.x0 >= col_map.name_x_end - 5:
            if is_price_text(sp.text) or sp.text.strip() == "-":
                return True
    return False

def _left_spans_non_code_text(row: list[Span], col_map: ColMap) -> str:
    left_spans = [s for s in row if s.x0 < col_map.name_x_end - 5]
    parts = []
    for s in left_spans:
        txt = s.text.strip()
        if _SEQ_NUM_RE.match(txt):
            continue
        if is_item_code(txt):
            continue
        parts.append(txt)
    return " ".join(parts).strip()

def _extract_fee_note(row: list[Span], col_map: ColMap) -> str:
    """FIX 25c: kumpulkan teks catatan tarif (fee-note, mis. "6%, Maksimal
    Rp. 8.000.000,-") dari zona harga (x0 >= name_x_end) pada satu baris,
    gabung jadi satu string. Dedup span identik berurutan (mis. akibat
    pre_merge_rows menduplikasi span)."""
    parts: list[str] = []
    for s in row:
        if s.x0 < col_map.name_x_end - 5:
            continue
        txt = s.text.strip()
        if _looks_like_fee_note(txt) and (not parts or parts[-1] != txt):
            parts.append(txt)
    return " ".join(parts).strip()

def has_only_prices(row: list[Span], col_map: ColMap) -> bool:
    right_spans = [s for s in row if s.x0 >= col_map.name_x_end - 5]
    if not right_spans:
        return False
    left_text = _left_spans_non_code_text(row, col_map)
    if left_text:
        return False
    return any(is_price_text(s.text) or s.text.strip() == "-" for s in right_spans)

def assign_prices(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 55.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    col_names  = [c[0] for c in col_map.cols]
    col_xs     = [c[1] for c in col_map.cols]
    n_cols     = len(col_names)
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    price_zone_start = col_map.name_x_end - 25.0

    # FIX 26b: kalau batas sel kisi diketahui, kolom = sel yang memuat titik
    # tengah-x span (tidak bergantung jumlah digit/jumlah kandidat per baris).
    if col_map.col_bounds and len(col_map.col_bounds) == n_cols:
        for sp in row:
            txt = sp.text.strip()
            if not txt:
                continue
            if not (is_price_text(txt) or txt == "-" or txt in ("0.", "0,")):
                continue
            cx = (sp.x0 + sp.x1) / 2
            for i, (a, b) in enumerate(col_map.col_bounds):
                if a <= cx < b:
                    name = col_names[i]
                    if not prices_raw[name]:
                        prices_raw[name] = txt
                        if txt == "-":
                            prices_int[name] = None
                        elif txt in ("0.", "0,"):
                            prices_int[name] = 0
                        else:
                            prices_int[name] = parse_price(txt)
                    break
        return prices_int, prices_raw

    # FIX 24f: Header kolom kelas kamar RATA KIRI (x0 = awal teks label),
    # sedangkan nilai harga di baris data RATA KANAN dalam sel masing-masing
    # (x0 = tepi kiri ANGKA, bergeser tergantung jumlah digit). Akibatnya
    # jarak-x (nearest-distance) antara x0 data dan x0 header TIDAK konsisten
    # antar kolom — beberapa kolom (mis. 'BASIC'/'STANDARD') sistematis salah
    # match ke kolom tetangga, sementara kolom lain kebetulan tetap benar.
    # Divalidasi: di 3640 baris data PDF ini, 3638 baris (99.9%) punya PERSIS
    # n_cols kandidat harga/dash — untuk baris seperti ini, pemetaan ORDINAL
    # (kandidat ke-i dari kiri = kolom ke-i header, keduanya sudah terurut
    # x ascending) jauh lebih andal daripada jarak-x. Fallback ke jarak-x
    # (logika lama) hanya dipakai jika jumlah kandidat TIDAK sama dengan
    # jumlah kolom (mis. sel tergabung / format PDF lain).
    price_candidates = []
    for sp in row:
        if sp.x0 < price_zone_start:
            continue
        if col_map.remarks_x and sp.x0 >= col_map.remarks_x - 10:
            continue
        txt = sp.text.strip()
        if not txt:
            continue
        if is_price_text(txt) or txt == "-" or txt in ("0.", "0,"):
            price_candidates.append(sp)
    price_candidates.sort(key=lambda s: s.x0)

    if n_cols > 0 and len(price_candidates) == n_cols:
        for i, sp in enumerate(price_candidates):
            name = col_names[i]
            txt  = sp.text.strip()
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt) if txt != "-" else None
        return prices_int, prices_raw

    for sp in row:
        if sp.x0 < price_zone_start:
            continue
        if col_map.remarks_x and sp.x0 >= col_map.remarks_x - 10:
            continue
        txt = sp.text.strip()
        if not txt:
            continue

        best_col  = None
        best_dist = float("inf")
        for i, cx in enumerate(col_xs):
            dist = abs(sp.x0 - cx)
            if dist < best_dist:
                best_dist = dist
                best_col  = i

        if best_col is None or best_dist > x_tol:
            for i, cx in enumerate(col_xs):
                next_cx = col_xs[i + 1] if i + 1 < n_cols else col_xs[i] + 80
                cell_w  = next_cx - cx
                if cx - 5 <= sp.x0 <= cx + cell_w + 5:
                    best_col  = i
                    best_dist = abs(sp.x0 - cx)
                    break

        if best_col is None:
            continue

        name = col_names[best_col]
        if prices_raw[name]:
            continue

        if is_price_text(txt) or txt == "-":
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt) if txt != "-" else None
        elif txt in ("0.", "0,"):
            prices_raw[name] = txt
            prices_int[name] = 0

    return prices_int, prices_raw

def _detect_inline_columns(
    row: list[Span],
    col_map: ColMap,
) -> tuple[Optional[float], Optional[float], Optional[float], bool]:
    left_spans = [
        s for s in row
        if s.x0 < col_map.name_x_end + 5
        and not is_item_code(s.text)
        and not _SEQ_NUM_RE.match(s.text)
        and not is_price_text(s.text)
        and s.text.strip() not in ("", "-")
        and not (col_map.sales_id_x_start > 0
                 and col_map.sales_id_x_start - 10 <= s.x0 <= col_map.sales_id_x_end + 50
                 and (is_sales_item_id(s.text) or s.text.strip() == "-"))
    ]
    left_spans.sort(key=lambda s: s.x0)

    if len(left_spans) < 2:
        return None, None, None, False

    all_gaps: list[tuple[float, int]] = []
    for i in range(len(left_spans) - 1):
        gap = left_spans[i + 1].x0 - left_spans[i].x1
        all_gaps.append((gap, i))

    if not all_gaps:
        return None, None, None, False

    THRESHOLD = 12.0
    sig_gaps = [(g, idx) for g, idx in all_gaps if g >= THRESHOLD]

    if not sig_gaps:
        return None, None, None, False

    sig_gaps_sorted = sorted(sig_gaps, key=lambda x: x[1])
    all_boundaries = sorted([left_spans[idx + 1].x0 for _, idx in sig_gaps_sorted])

    if len(all_boundaries) == 1:
        boundary   = all_boundaries[0]
        left_part  = [s for s in left_spans if s.x0 < boundary - 5]
        right_part = [s for s in left_spans if s.x0 >= boundary - 5]
        left_txt   = " ".join(s.text for s in left_part)
        right_txt  = " ".join(s.text for s in right_part)
        left_words  = len(left_txt.split())
        right_words = len(right_txt.split())
        if left_words <= 2 and right_words > left_words:
            return boundary, None, boundary, False
        else:
            return None, None, None, False
    else:
        name_x = all_boundaries[-1]
        mid_x  = all_boundaries[-2]

        leftmost_texts = [s.text for s in left_spans if s.x0 < mid_x - 5]
        mid_texts = [s.text for s in left_spans if mid_x - 5 <= s.x0 < name_x - 5]
        left_combined = " ".join(leftmost_texts).strip().upper()
        mid_combined  = " ".join(mid_texts).strip().upper()

        left_is_section = bool(
            left_combined
            and mid_combined
            and (
                mid_combined.startswith(left_combined)
                or left_combined in mid_combined
            )
        )

        return mid_x, mid_x, name_x, left_is_section


def _find_left_zone_gap_boundary(row: list[Span], name_x_end: float) -> Optional[float]:
    """FIX 25a: cari SATU celah-x signifikan (>=12pt) di antara span-span
    pada zona kiri (sebelum name_x_end), dipakai untuk memisahkan
    [NAMA ITEM] dari [SALES ITEM TYPE] pada tabel yang urutan kolomnya
    nama-DULU-baru-tipe — kebalikan dari asumsi _detect_inline_columns()
    (tipe-dulu-baru-nama). Beda dari _detect_inline_columns(): TIDAK ada
    syarat jumlah kata di kiri/kanan celah (syarat itulah yang membuat
    _detect_inline_columns gagal untuk item_name pendek 2 kata seperti
    "SILOAM CARD") — cukup ada TEPAT SATU celah signifikan di baris ini.
    Dipakai per-baris; untuk nama item yang PANJANG (celah <12pt karena
    nyaris menyentuh kolom tipe), caller fallback ke nilai yang sudah
    established dari baris LAIN di tabel yang sama (lihat ColMap.
    inline_type_data_x di detect_column_map()).
    """
    left_spans = [
        s for s in row
        if s.x0 < name_x_end + 5
        and not is_item_code(s.text)
        and not _SEQ_NUM_RE.match(s.text)
        and not is_price_text(s.text)
        and s.text.strip() not in ("", "-")
    ]
    left_spans.sort(key=lambda s: s.x0)
    if len(left_spans) < 2:
        return None
    gaps = [
        (left_spans[i + 1].x0 - left_spans[i].x1, left_spans[i + 1].x0)
        for i in range(len(left_spans) - 1)
    ]
    sig_gaps = [g for g in gaps if g[0] >= 12.0]
    if len(sig_gaps) != 1:
        return None
    return sig_gaps[0][1]


def _row_anchor_y(row: list[Span], col_map: ColMap) -> float:
    for s in row:
        txt = s.text.strip()
        if is_item_code(txt):
            return s.y0
        if (is_price_text(txt) or txt == "-") and s.x0 >= col_map.name_x_end - 25:
            return s.y0
    ys = sorted(s.y0 for s in row)
    return ys[len(ys) // 2] if ys else 0.0


def extract_item_name(
    row: list[Span],
    col_map: ColMap,
) -> tuple[str, str, str]:
    anchor_y = _row_anchor_y(row, col_map)
    Y_BAND = 22.0

    left_spans_raw = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans_raw.sort(key=lambda s: s.x0)

    left_spans = [
        s for s in left_spans_raw
        if abs(s.y0 - anchor_y) <= Y_BAND
    ]
    left_spans.sort(key=lambda s: s.x0)
    if col_map.grid_mode:
        # FIX 26c: 1 pita kisi = 1 sel nama; susun per baris-teks lalu x.
        left_spans = _order_by_text_lines(left_spans_raw)

    item_code        = ""
    item_name_parts  = []
    sales_type_parts = []

    # FIX 17b FINAL: SHKD format — gunakan positional order bukan absolute x-value.
    # Data aktual: Code(x~49) | SalesItemType(x~81) | SalesItemGroup(x~154) | Name(x~291)
    # Header label "Name" ada di x=375 tapi data Name ada di x=291 → pakai urutan kolom.
    if col_map.is_shkd_format:
        # Kumpulkan span kiri, filter item code
        non_code_spans = []
        for sp in left_spans:
            txt = sp.text.strip()
            if not txt:
                continue
            if col_map.has_seq and sp.x0 <= col_map.seq_x_end + 5:
                if _SEQ_NUM_RE.match(txt):
                    continue
            if not item_code and is_item_code(txt):
                item_code = txt
                continue
            if is_price_text(txt) or txt == "-":
                continue
            non_code_spans.append(sp)

        # FIX 18: Gunakan batas kolom dari header ColMap (shkd_group_x1 / shkd_group_x)
        # daripada col_groups heuristic (threshold < 20px) yang mudah meleset
        # ketika item_name panjang dan multi-span.
        #
        # PENTING: header label "Name" ada di x=374, tapi DATA Name ada di x=291.
        # Jadi TIDAK bisa pakai shkd_name_x (x0 header "Name") sebagai batas.
        # Sebaliknya pakai shkd_group_x1 (x1/right-edge dari header "Sales Item Group")
        # sebagai titik pisah antara group-spans dan name-spans — karena x1 header group
        # selalu lebih kecil dari x0 data Name (247 < 291 pada PDF ini).
        #
        # Batas kolom:
        #   x0 < shkd_group_x + 10                → Sales Item Type  (SKIP)
        #   shkd_group_x + 10 <= x0 < cutoff      → Sales Item Group → sales_item_type
        #   x0 >= cutoff                           → Name             → item_name
        # di mana cutoff = shkd_group_x1 + 20 (sedikit kanan dari x1 label "Sales Item Group")
        if col_map.shkd_group_x > 0:
            # Batas kolom berdasarkan x1 dari header spans (bukan x0):
            #   type_spans  : x0 <= shkd_type_x1 + margin   → Sales Item Type (SKIP)
            #   group_spans : type_cutoff < x0 < name_cutoff → Sales Item Group → sales_item_type
            #   name_spans  : x0 >= name_cutoff              → Name → item_name
            #
            # Kenapa pakai x1 header bukan x0:
            # Data selalu lebih kiri dari label header-nya.
            # Contoh PDF ini: header "Sales Item Type" x1=140.5, data di x=81.6
            #                 header "Sales Item Group" x1=247.3, data di x=154.6
            #                 data Name di x=291.3 (jauh lebih kiri dari header Name x0=374.1)
            if col_map.shkd_type_x1 > 0:
                type_cutoff = col_map.shkd_type_x1 + 10.0
            else:
                type_cutoff = col_map.shkd_group_x - 10.0  # fallback

            if col_map.shkd_group_x1 > col_map.shkd_group_x:
                name_cutoff = col_map.shkd_group_x1 + 20.0
            else:
                name_cutoff = col_map.shkd_group_x + 70.0  # fallback

            type_spans  = [s for s in non_code_spans if s.x0 < type_cutoff]
            group_spans = [s for s in non_code_spans if type_cutoff <= s.x0 < name_cutoff]
            name_spans  = [s for s in non_code_spans if s.x0 >= name_cutoff]

            sales_type_txt = " ".join(s.text for s in sorted(group_spans, key=lambda s: s.x0)).strip()
            item_name_txt  = " ".join(s.text for s in sorted(name_spans,  key=lambda s: s.x0)).strip()

            if sales_type_txt:
                sales_type_parts.append(sales_type_txt)
            if item_name_txt:
                item_name_parts.append(item_name_txt)
        else:
            # Fallback: col_groups heuristic (format SHKD tanpa info header lengkap)
            col_groups: list[list[Span]] = []
            for sp in non_code_spans:
                placed = False
                for grp in col_groups:
                    if abs(sp.x0 - grp[0].x0) < 20:
                        grp.append(sp)
                        placed = True
                        break
                if not placed:
                    col_groups.append([sp])
            col_groups.sort(key=lambda g: g[0].x0)

            n_cols = len(col_groups)
            if n_cols == 0:
                pass
            elif n_cols == 1:
                txt = " ".join(s.text for s in col_groups[0]).strip()
                item_name_parts.append(txt)
            elif n_cols == 2:
                sales_type_parts.append(" ".join(s.text for s in col_groups[0]).strip())
                item_name_parts.append(" ".join(s.text for s in col_groups[1]).strip())
            else:
                sales_type_parts.append(" ".join(s.text for s in col_groups[1]).strip())
                for grp in col_groups[2:]:
                    item_name_parts.append(" ".join(s.text for s in grp).strip())

        item_name  = " ".join(item_name_parts).strip()
        sales_type = " ".join(sales_type_parts).strip()
        return item_code, item_name, sales_type

    type_x, section_x, name_x, left_is_section = _detect_inline_columns(row, col_map)
    has_inline = (name_x is not None)

    # FIX 25a: kalau header tabel ini KONFIRMASI urutan kolom [DESCRIPTION/
    # NAMA] SEBELUM [SALES ITEM TYPE] (dibuktikan dari posisi-x HEADER
    # kedua label itu sendiri, inline_section_x < inline_type_x — sinyal
    # jauh lebih dapat diandalkan daripada heuristik gap per-baris
    # _detect_inline_columns di atas, yang bisa salah arah untuk nama
    # PENDEK 1-2 kata diikuti teks tipe yang lebih panjang, mis. baris
    # "CVP" | "Procedure and Therapy" — _detect_inline_columns() malah
    # menganggap "CVP" sebagai type dan "Procedure and Therapy" sebagai
    # name, TERTUKAR total karena heuristiknya dibangun untuk pola
    # SEBALIKNYA/tipe-dulu-baru-nama), PRIORITASKAN jalur
    # name_type_boundary DI BAWAH ini di atas hasil has_inline.
    name_first_confirmed = (
        col_map.inline_section_x is not None
        and col_map.inline_type_x is not None
        and col_map.inline_section_x < col_map.inline_type_x
    )
    if name_first_confirmed:
        has_inline = False

    # FIX 25a: untuk tabel dengan kolom "SALES ITEM TYPE" sungguhan yang
    # urutannya [NAMA] lalu [TIPE] (col_map.inline_type_x terdeteksi dari
    # header — has_inline pasti False untuk pola ini karena
    # _detect_inline_columns() mengasumsikan urutan sebaliknya), hitung
    # SEKALI batas-x pemisah dari celah antar-span baris ini sendiri —
    # jauh lebih akurat daripada posisi x HEADER "SALES ITEM TYPE", yang
    # bisa offset cukup jauh (~18pt pada PDF ini) dari x0 data sungguhan
    # karena teks header lebih panjang/pendek dari nilai datanya dan tidak
    # selalu align persis. Fallback ke posisi header kalau baris ini tidak
    # punya celah yang jelas (mis. nama sangat pendek nempel rapat).
    name_type_boundary: Optional[float] = None
    if not has_inline and col_map.inline_type_x is not None:
        name_type_boundary = _find_left_zone_gap_boundary(row, col_map.name_x_end)
        if name_type_boundary is None:
            # FIX 25a: nama item terlalu panjang sehingga celah ke kolom
            # tipe menyempit (<12pt) — pakai posisi kolom yang sudah
            # established dari baris LAIN di tabel yang sama (jauh lebih
            # akurat daripada posisi x header "SALES ITEM TYPE" itu
            # sendiri, yang biasanya offset dari x0 data sungguhan).
            name_type_boundary = col_map.inline_type_data_x
        if name_type_boundary is None:
            name_type_boundary = col_map.inline_type_x

    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue
        if col_map.has_seq and sp.x0 <= col_map.seq_x_end + 5:
            if _SEQ_NUM_RE.match(txt):
                continue
        if not item_code and is_item_code(txt):
            item_code = txt
            continue
        if (col_map.sales_id_x_start > 0
                and col_map.sales_id_x_start - 10 <= sp.x0 <= col_map.sales_id_x_end + 50
                and (is_sales_item_id(txt) or txt == "-")):
            continue

        if has_inline:
            if sp.x0 >= name_x - 5:
                if not is_price_text(txt) and txt != "-":
                    item_name_parts.append(txt)
                continue

            if section_x is not None and sp.x0 >= section_x - 5:
                if left_is_section:
                    if not is_price_text(txt) and txt != "-":
                        sales_type_parts.append(txt)
                continue

            if not left_is_section:
                if not is_price_text(txt) and txt != "-":
                    sales_type_parts.append(txt)
            continue

        # FIX 25a: kolom "SALES ITEM TYPE" SUNGGUHAN (batas-x dihitung di
        # name_type_boundary di atas — lihat penjelasannya). Nilai kolom
        # ini di PDF ini SELALU identik dengan section (mis. section D →
        # selalu "Laboratory", section H → selalu "Procedure and Therapy")
        # — tidak memberi info tambahan dibanding sales_item_type yang
        # sudah didapat lebih spesifik dari header bold di atas tabel
        # (mis. "BLOOD CHEMISTRY - DRUG MONITORING"). Karena itu teks ini
        # DIBUANG (bukan dipindah ke sales_type_parts) supaya
        # sales_item_type yang sudah benar tidak tertimpa.
        if name_type_boundary is not None:
            if sp.x0 >= name_type_boundary - 2:
                pass  # buang — lihat penjelasan FIX 25a di atas
            elif not is_price_text(txt) and txt != "-":
                item_name_parts.append(txt)
            continue

        if (col_map.has_type
                and not item_name_parts
                and len(txt) > 3
                and not is_price_text(txt)
                and not txt.isupper()):
            sales_type_parts.append(txt)
            continue
        if not is_price_text(txt) and txt != "-":
            item_name_parts.append(txt)

    item_name  = " ".join(item_name_parts).strip()
    # FIX 22c: bersihkan sales_type_parts dari noise (harga, token duplikat, trailing angka)
    clean_type_parts: list[str] = []
    seen_type_tokens: set[str] = set()
    for part in sales_type_parts:
        if is_price_text(part) or part == "-":
            continue
        tokens = part.split()
        deduped: list[str] = []
        for tok in tokens:
            if tok not in seen_type_tokens:
                seen_type_tokens.add(tok)
                deduped.append(tok)
        if deduped:
            clean_type_parts.append(" ".join(deduped))
    sales_type = " ".join(clean_type_parts).strip()
    # Hapus trailing angka/harga dari sales_type (mis. 'SHPR 31.000 Max 2 mn')
    sales_type = re.sub(r'\s+\d[\d.,]+(\s+\S+)*$', '', sales_type).strip()
    return item_code, item_name, sales_type


def extract_next_item_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    anchor_y = _row_anchor_y(row, col_map)
    Y_BAND = 22.0
    NEXT_THRESH = anchor_y + Y_BAND

    left_spans_raw = [s for s in row if s.x0 < col_map.name_x_end + 5]
    type_x, section_x, name_x, left_is_section = _detect_inline_columns(row, col_map)

    next_name_parts: list[Span] = []
    next_type_parts: list[Span] = []

    buckets: dict[int, list[Span]] = {}
    for s in left_spans_raw:
        bk = round(s.x0 / 30)
        buckets.setdefault(bk, []).append(s)

    for bk, bk_spans in sorted(buckets.items()):
        if len(bk_spans) < 2:
            continue
        for sp in bk_spans:
            if sp.y0 > NEXT_THRESH:
                txt = sp.text.strip()
                if not txt or is_price_text(txt) or txt == "-":
                    continue
                if name_x is not None and sp.x0 >= name_x - 5:
                    next_name_parts.append(sp)
                elif name_x is not None and sp.x0 < name_x - 5:
                    next_type_parts.append(sp)
                else:
                    next_name_parts.append(sp)

    next_name_parts.sort(key=lambda s: (s.y0, s.x0))
    next_type_parts.sort(key=lambda s: (s.y0, s.x0))
    next_name = " ".join(s.text.strip() for s in next_name_parts).strip()
    next_type = " ".join(s.text.strip() for s in next_type_parts).strip()
    return next_name, next_type


def extract_inline_section(row: list[Span], col_map: ColMap) -> str:
    type_x, section_x, name_x, left_is_section = _detect_inline_columns(row, col_map)

    if name_x is None:
        return ""
    if section_x is None and not left_is_section:
        return ""

    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    section_parts = []
    for sp in left_spans:
        if is_item_code(sp.text):
            continue
        if _SEQ_NUM_RE.match(sp.text):
            continue
        if (col_map.sales_id_x_start > 0
                and col_map.sales_id_x_start - 10 <= sp.x0 <= col_map.sales_id_x_end + 50
                and (is_sales_item_id(sp.text) or sp.text.strip() == "-")):
            continue
        txt = sp.text.strip()
        if not txt or txt == "-":
            continue

        if left_is_section:
            if sp.x0 < section_x - 5:
                if not is_price_text(txt):
                    section_parts.append(txt)
        else:
            if section_x - 5 <= sp.x0 < name_x - 5:
                if not is_price_text(txt):
                    section_parts.append(txt)

    return " ".join(section_parts).strip()


def is_orphan_continuation(row: list[Span], col_map: ColMap) -> bool:
    if is_data_row(row, col_map):
        return False
    left_spans  = [s for s in row if s.x0 < col_map.name_x_end + 10]
    right_spans = [s for s in row if s.x0 >= col_map.name_x_end + 10]
    if right_spans:
        return False
    txt = " ".join(s.text for s in left_spans).strip()
    if not txt:
        return False
    if _looks_like_footnote_or_note(txt):
        return False
    if all(s.bold for s in left_spans) and txt.isupper() and len(txt) > 20:
        return False
    if txt.startswith("(") or (txt and txt[0].islower()):
        return 3 <= len(txt) <= 120
    return 3 <= len(txt) <= 80

def is_name_only_row(row: list[Span], col_map: ColMap) -> bool:
    if is_data_row(row, col_map):
        return False
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    if not left_spans:
        return False
    txt = " ".join(s.text for s in left_spans).strip()
    if not txt or is_price_text(txt):
        return False
    # FIX 24g: paragraf catatan kaki/disclaimer (mis. halaman terakhir 'Notes :
    # 1. Tarif jasa medis belum termasuk ...') bukan nama item — tanpa guard
    # ini, seluruh paragraf jatuh ke is_name_only_row (panjang >=3 char, tidak
    # all-bold) dan ter-flush sebagai 1 item palsu tanpa item_code/harga.
    if _looks_like_footnote_or_note(txt):
        return False
    if all(s.bold for s in left_spans) and len(txt) < 60:
        if len(txt) > 40:
            return True
        return False
    return len(txt) >= 3


@dataclass
class TariffItem:
    hospital:        str
    file:            str
    page:            int
    section:         str
    item_code:       str
    item_name:       str
    sales_item_type: str
    prices:          dict = field(default_factory=dict)
    raw_price_text:  dict = field(default_factory=dict)
    remarks:         str = ""

@dataclass
class PendingItem:
    item_code:       str
    item_name:       str
    sales_item_type: str
    section:         str
    row_y:           float
    row_x0:          float

def parse_page(
    page:                     fitz.Page,
    page_num:                 int,
    hospital:                 str,
    filename:                 str,
    inherited_col_map:        Optional[ColMap] = None,
    inherited_section:        str = "",
    inherited_sales_item_type: str = "",
    known_class_names:        Optional[set[str]] = None,
) -> tuple[list[TariffItem], Optional[ColMap], str, str]:
    # FIX 25d: kumpulan nama kolom kelas kamar yang SUDAH established dari
    # halaman-halaman sebelumnya di PDF yang sama (mutable, dibagi lintas
    # panggilan parse_page oleh parse_pdf()) — dipakai detect_column_map()
    # untuk resolusi cluster sinonim kolom (lihat FIX 25d di docstring atas).
    if known_class_names is None:
        known_class_names = set()
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_sales_item_type

    # FIX 26a: halaman dengan kisi tabel penuh → 1 pita kisi = 1 baris/item.
    grid = extract_table_grid(page)
    grid_rows = group_into_rows_grid(spans, grid) if grid else None
    grid_mode = grid_rows is not None
    rows = grid_rows if grid_mode else group_into_rows_multiline(spans)
    page_width = page.rect.width

    simple_table = detect_simple_table(rows)
    if simple_table:
        items, cm, sec = _parse_simple_table_page(
            rows, simple_table, page_num, hospital, filename, inherited_section
        )
        return items, cm, sec, inherited_sales_item_type

    # FIX 23: halaman format 'DESCRIPTION + RATES' (1 kolom harga saja, tanpa
    # kolom kelas kamar ED/OPD/VIP/...), dengan kolom kategori di kiri (mis.
    # 'OPD/ RAWAT JALAN / ED', 'IPD / ODC / RAWAT INAP'). Pola ini dipakai di
    # halaman 'A. ADMINISTRATION FEE' PDF Siloam ASRI — detect_column_map()
    # (yang mengharapkan kolom kelas kamar) GAGAL total di halaman ini sehingga
    # 0 item terdeteksi tanpa handler khusus ini.
    desc_rates_table = detect_description_rates_table(rows)
    if desc_rates_table:
        items, cm, sec = _parse_description_rates_table_page(
            rows, desc_rates_table, page_num, hospital, filename, inherited_section
        )
        return items, cm, sec, inherited_sales_item_type

    # FIX 19c: skip halaman referensi penamaan (Penamaan Sales Item Lama/Baru)
    # Halaman ini berisi 2 kolom teks tanpa kolom harga — bukan tabel tarif.
    all_texts_upper = {s.text.strip().upper() for row in rows for s in row}
    if _RENAME_PAGE_MARKERS & all_texts_upper:
        # Halaman ini adalah referensi penamaan, bukan tabel tarif — skip seluruhnya
        return [], inherited_col_map, inherited_section, inherited_sales_item_type

    # FIX 21b+21d: pisahkan standalone section vs subsection (sales_item_type).
    # Sebelumnya keduanya masuk ke standalone_sections; sekarang subsection (A.1.)
    # masuk ke standalone_subtypes untuk di-assign ke current_sales_item_type.
    standalone_sections: list[tuple[float, str]] = []   # section (A. B. C. …)
    standalone_subtypes: list[tuple[float, str]] = []   # subsection (A.1. B.2. …)
    for row in rows:
        if is_standalone_section_header(row, page_width):
            txt = _strip_trailing_room_class_tokens(" ".join(s.text for s in row).strip())
            if _SUBSECTION_RE.match(txt):
                standalone_subtypes.append((row[0].y0, txt))
            elif _is_true_section_text(txt):
                standalone_sections.append((row[0].y0, txt))
            else:
                # FIX 23: bold uppercase TANPA prefix huruf/kode (mis. 'SURGEON FEE') →
                # sales_item_type, bukan section (jangan menimpa section asli).
                # Tolak residu caption kolom header (mis. 'OPD', 'ED').
                if not _is_header_fragment_noise(txt):
                    standalone_subtypes.append((row[0].y0, txt))

    col_map_primary = detect_column_map(
        rows, page_height=page.rect.height, known_class_names=known_class_names
    )
    # FIX 24h: catat apakah col_map_primary BENAR-BENAR terdeteksi di halaman
    # ini (header tabel ada di halaman ini) atau hanya WARISAN dari halaman
    # sebelumnya (halaman ini tidak punya header sendiri, lanjutan tabel).
    # y_header col_map warisan adalah koordinat-y di HALAMAN LAIN — tidak
    # boleh dipakai untuk membandingkan posisi baris di halaman INI (lihat
    # FIX 24h di bawah).
    col_map_primary_is_fresh = col_map_primary is not None
    if col_map_primary is None:
        col_map_primary = inherited_col_map
    if col_map_primary is None:
        return [], None, inherited_section, inherited_sales_item_type

    # FIX 25d: daftarkan nama kolom halaman ini (kalau fresh) ke
    # known_class_names supaya halaman-halaman BERIKUTNYA (mis. lampiran
    # SURGEON FEE yang header-nya ambigu) bisa cross-reference ke penamaan
    # kolom asli hospital ini. Set ini mutable & dibagi oleh parse_pdf() ke
    # semua panggilan parse_page(), jadi cukup di-update sekali di sini.
    if col_map_primary_is_fresh:
        known_class_names.update(name for name, _ in col_map_primary.cols)

    # FIX 21a+21b: ambil section dan sales_item_type dari bold rows di atas tabel header.
    # Pola Manado (dan hospital lain):
    #   - Baris tengah (x0 > page_w/4): "A. ADMINISTRATIVE CHARGE"  → section
    #   - Baris kiri   (x0 kecil):      "A.1. ADMINISTRATION"        → sales_item_type (subsection)
    # Kedua baris bisa ada atau hanya salah satu (mis. halaman lanjutan hanya ada subsection).
    # Kita group spans per baris (y0 dalam toleransi 3px), lalu proses per baris.
    def _extract_above_section_and_type(y_limit: float, page_w: float) -> tuple[str, str]:
        """Kembalikan (section, sales_item_type) dari bold rows di atas y_limit."""
        threshold = page_w / 4.0

        # Group spans by y-band (3px tolerance)
        row_map: dict[int, list] = {}
        for s in spans:
            if s.y0 >= y_limit - 3:
                continue
            if not s.bold:
                continue
            txt = s.text.strip()
            if not txt or is_price_text(txt):
                continue
            band = round(s.y0 / 3)
            row_map.setdefault(band, []).append(s)

        result_section = ""
        result_subtype = ""

        for band in sorted(row_map):
            row_spans = sorted(row_map[band], key=lambda s: s.x0)
            row_texts_by_x: list[tuple[float, str]] = [(s.x0, s.text.strip()) for s in row_spans]

            # Filter: skip ROOM_CLASS_TOKENS, SILOAM/EFFECTIVE, digit-only, NON_CLASS_TOKENS
            filtered: list[tuple[float, str]] = []
            for x0, txt in row_texts_by_x:
                upper = txt.upper()
                if re.match(r"^(EFFECTIVE|PAGE\s*\d|SILOAM)", upper):
                    continue
                if re.match(r"^\d{4}$", txt):  # year like 2026
                    continue
                if upper in ROOM_CLASS_TOKENS:
                    continue
                if upper in NON_CLASS_TOKENS:
                    continue
                if len(txt) < 2:
                    continue
                filtered.append((x0, txt))

            if not filtered:
                continue

            # Gabungkan semua token dalam baris ini menjadi satu teks
            combined_txt = " ".join(txt for _, txt in filtered).strip()
            if not combined_txt:
                continue
            # FIX 23: tolak catatan kaki/footnote
            if _looks_like_footnote_or_note(combined_txt):
                continue

            # Tentukan: apakah ini subsection (A.1. …) atau section (A. …)?
            if _SUBSECTION_RE.match(combined_txt):
                # FIX 21d: strip trailing ROOM_CLASS_TOKENS
                result_subtype = _strip_trailing_room_class_tokens(combined_txt)
            elif _is_true_section_text(combined_txt):
                result_section = _strip_trailing_room_class_tokens(combined_txt)
            elif (combined_txt.isupper() and len(combined_txt) > 5
                  and combined_txt.upper() not in ROOM_CLASS_TOKENS
                  and not _is_header_fragment_noise(combined_txt)):
                # FIX 23: bold uppercase TANPA prefix huruf/kode (mis. 'SURGEON FEE',
                # 'KAMAR PERAWATAN INTENSIF') → sales_item_type, bukan section.
                result_subtype = _strip_trailing_room_class_tokens(combined_txt)

        return result_section, result_subtype

    page_w = page.rect.width
    above_header_section, above_header_subtype = _extract_above_section_and_type(
        col_map_primary.y_header, page_w
    )
    _section_before_page = inherited_section
    if above_header_section:
        inherited_section = _strip_leading_item_code(above_header_section)
    # FIX 21b: current_sales_item_type dari above-header subsection, atau inherit dari halaman sebelumnya
    # FIX 23: jika halaman ini mendeklarasikan section TINGKAT ATAS baru (mis. pindah
    # dari 'E. SURGEON FEES' ke 'F. FACILITIES FEE') dan TIDAK ada subsection baru
    # di halaman ini, current_sales_item_type harus di-reset ke "" (bukan inherit
    # sales_item_type dari section sebelumnya, mis. 'ANESTHETIST FEE').
    if above_header_subtype:
        current_sales_item_type: str = above_header_subtype
    elif above_header_section and inherited_section != _section_before_page:
        current_sales_item_type = ""
    else:
        current_sales_item_type = inherited_sales_item_type

    processed_ys: set[float] = set()
    # FIX 23j: SELALU sertakan col_map_primary (deteksi kolom paling andal, dari
    # scan seluruh `rows` sejak awal halaman) sebagai kandidat pertama. Tanpa ini,
    # jika loop scan di bawah menemukan SATU anchor row yang KEBETULAN mulai dari
    # tengah header 3-baris (mis. baris 'ODC'+'DELUXE' saja, tanpa 'OPD' di atasnya
    # karena kolom 'OPD ODC DELUXE' wrap 3 baris bukan 2), detect_column_map() pada
    # sub_rows yang terpotong itu GAGAL menggabungkan 'OPD'+'ODC'+'DELUXE' menjadi
    # satu kolom 'OPD ODC DELUXE' — menghasilkan 11 kolom ('DELUXE' & 'ODC' terpisah)
    # dan HARGA SALAH TOTAL (kolom 'OPD ODC DELUXE' hilang, harga geser/duplikat).
    # Dedup di bawah (by cm.y_header, prioritas cols paling sedikit = merge paling
    # baik) akan memilih col_map_primary yang benar dibanding hasil scan yang rusak.
    all_col_maps: list[tuple[float, ColMap]] = [(col_map_primary.y_header, col_map_primary)]
    for idx, row in enumerate(rows):
        bold_class_hits = sum(
            1 for s in row
            if s.text.strip().upper() in ROOM_CLASS_TOKENS and s.bold
        )
        if bold_class_hits < 2:
            continue
        y = row[0].y0
        if any(abs(y - py) < 20 for py in processed_ys):
            continue
        sub_rows = rows[idx:]
        cm = detect_column_map(
            sub_rows, page_height=page.rect.height, known_class_names=known_class_names
        )
        if cm is not None:
            processed_ys.add(y)
            all_col_maps.append((row[0].y0, cm))

    # FIX 23: DEDUP all_col_maps berdasarkan cm.y_header. Header kelas kamar yang
    # wrap 2 baris (mis. 'VIP'/'DELUXE', 'EXECUTIVE'/'SUITE') kadang memicu deteksi
    # col_map SPURIOUS berkali-kali dari baris residu berbeda (cm_y berbeda) tapi
    # semuanya resolve ke cm.y_header yang SAMA (header sungguhan yang sama).
    # Tanpa dedup ini, all_col_maps punya entry duplikat yang mengacaukan reset
    # sales_item_type antar sub-tabel (root cause: 'OBSERVATION' bocor ke item
    # generik section C yang seharusnya sales_item_type kosong).
    # FIX 23j: kriteria pemilihan saat y_header sama — UTAMAKAN jumlah kolom paling
    # SEDIKIT (merge paling baik/benar), baru gap cm_y↔y_header sebagai tie-break.
    # (mis. 'OPD ODC DELUXE' seharusnya 1 kolom, bukan pecah jadi 'DELUXE'+'ODC').
    _seen_y_header: dict[float, tuple[int, float, float]] = {}  # key -> (n_cols, gap, cm_y)
    for cm_y, cm in all_col_maps:
        key = round(cm.y_header)
        n_cols = len(cm.cols)
        gap = abs(cm.y_header - cm_y)
        cand = (n_cols, gap, cm_y)
        if key not in _seen_y_header or cand[:2] < _seen_y_header[key][:2]:
            _seen_y_header[key] = cand
    _keep_cm_ys = {v[2] for v in _seen_y_header.values()}
    all_col_maps = [(cm_y, cm) for cm_y, cm in all_col_maps if cm_y in _keep_cm_ys]
    all_col_maps.sort(key=lambda z: z[0])

    # FIX 26a/26b: tandai col_map (salinan, supaya objek warisan tidak
    # termutasi) dengan grid_mode + batas sel kolom harga dari garis vertikal
    # kisi halaman INI. Tanpa kisi → col_map apa adanya (perilaku v25).
    if grid_mode:
        from dataclasses import replace as _dc_replace
        _remapped: dict[int, ColMap] = {}
        for _cm_y, _cm in all_col_maps:
            if id(_cm) in _remapped:
                continue
            # header col_map warisan (tanpa header di halaman ini) → pakai
            # y header halaman ini kalau ada; kalau tidak, pita kisi pertama.
            _yh = _cm.y_header if col_map_primary_is_fresh or _cm is not col_map_primary else grid.h_ys[0]
            _bounds = grid_col_bounds(grid, _cm.cols, _yh)
            _kw = dict(grid_mode=True, col_bounds=_bounds)
            if _bounds:
                # Zona nama = sel paling kiri (sebelum sel kolom harga pertama).
                # name_x_end lama (dari posisi label header rata-kanan, mis.
                # 'OPD' x0=269.5) membuat harga OPD 7-digit yang rata-kanan
                # (x0=258.2, mis. '1.150.000') dianggap BUKAN zona harga →
                # baris yang hanya punya harga OPD jatuh jadi item tanpa harga.
                _kw["name_x_end"] = _bounds[0][0] + 1.0
            _remapped[id(_cm)] = _dc_replace(_cm, **_kw)
        all_col_maps = [(_cm_y, _remapped[id(_cm)]) for _cm_y, _cm in all_col_maps]
        col_map_primary = _remapped.get(id(col_map_primary), col_map_primary)

    zone_boundaries = [(cm_y, cm) for cm_y, cm in all_col_maps]
    zone_boundaries.sort(key=lambda z: z[0])

    # FIX 20b: untuk setiap sub-tabel (col_map ke-2 dst di halaman yang sama),
    # scan span di antara dua header tabel untuk menemukan section name sub-tabel.
    # Contoh: page 93 punya col_map di y=105 dan y=183. Di antara y=105 dan y=183
    # ada baris "Effective Date: 01 MARCH 2026 | LABORATORY" — "LABORATORY" adalah
    # section untuk sub-tabel kedua.
    # Hasilnya disimpan sebagai dict: {col_map_y_header: section_name}
    # FIX 20b + FIX 21b: scan section name antara dua sub-tabel.
    # Kumpulkan per baris (group by y) supaya "B." + "BED RENTAL" digabung,
    # dan pisahkan section (A./B.) dari subsection (A.1./B.1.) — subsection
    # adalah sales_item_type, bukan section untuk sub-tabel.
    subtable_sections: dict[float, str] = {}
    subtable_subtypes: dict[float, str] = {}  # FIX 21b: subsection per zone
    for i in range(1, len(zone_boundaries)):
        # FIX 23: pakai y_header_last_row (akhir zona header, termasuk semua baris
        # wrap-nya) sebagai batas bawah, BUKAN cm_y (y0 baris trigger deteksi saja).
        # Header kelas kamar sering wrap 2 baris (mis. 'LDS'/'OBSERVATION'); memakai
        # cm_y saja membuat baris wrap kedua ('OBSERVATION') bocor terhitung sebagai
        # konten ANTAR sub-tabel, padahal itu masih bagian dari header sub-tabel
        # sebelumnya (bug: sales_item_type 'OBSERVATION' salah nempel ke item generik).
        prev_cm = zone_boundaries[i - 1][1]
        prev_y = max(zone_boundaries[i - 1][0], prev_cm.y_header_last_row) + 15.0
        curr_y = zone_boundaries[i][0]

        # Group bold spans dalam rentang prev_y..curr_y by y-band
        band_map: dict[int, list] = {}
        for s in spans:
            if s.y0 <= prev_y or s.y0 >= curr_y - 3:
                continue
            if not s.bold:
                continue
            txt = s.text.strip()
            if not txt or is_price_text(txt):
                continue
            upper = txt.upper()
            if re.match(r"^(EFFECTIVE|PAGE\s*\d|SILOAM)", upper):
                continue
            if re.match(r"^\d{4}$", txt):
                continue
            if upper in ROOM_CLASS_TOKENS:
                continue
            if upper in NON_CLASS_TOKENS:
                continue
            if len(txt) >= 2:
                band = round(s.y0 / 3)
                band_map.setdefault(band, []).append(s)

        section_candidate = ""
        subtype_candidate = ""
        for band in sorted(band_map):
            row_spans = sorted(band_map[band], key=lambda s: s.x0)
            combined = " ".join(s.text.strip() for s in row_spans).strip()
            combined = _strip_trailing_room_class_tokens(combined)
            if not combined:
                continue
            # FIX 23: tolak catatan kaki/footnote
            if _looks_like_footnote_or_note(combined):
                continue
            if _SUBSECTION_RE.match(combined):
                subtype_candidate = combined   # B.1. → sales_item_type
            elif _is_true_section_text(combined):
                section_candidate = combined   # 'B. ...' atau '<kode> LABORATORY' → section
            elif (combined.isupper() and len(combined) > 5
                  and combined.upper() not in ROOM_CLASS_TOKENS
                  and not _is_header_fragment_noise(combined)):
                # FIX 23: bold uppercase TANPA prefix huruf/kode (mis. 'KAMAR
                # PERAWATAN INTENSIF') → sales_item_type, bukan section (jangan
                # menimpa section asli, mis. 'B. ROOM RATES').
                subtype_candidate = combined
            # Jika baris ini adalah subsection tapi section belum di-set, SKIP
            # (jangan gunakan subsection name sebagai section)

        if section_candidate:
            subtable_sections[curr_y] = _strip_leading_item_code(section_candidate)
        if subtype_candidate:
            subtable_subtypes[curr_y] = subtype_candidate

    def get_col_map_for_y(y: float) -> ColMap:
        best_cm = all_col_maps[0][1]
        for cm_y, cm in all_col_maps:
            if y >= cm_y - 5:
                best_cm = cm
        return best_cm

    def build_merged_rows(rows: list[list[Span]]) -> list[list[Span]]:
        if grid_mode:
            return rows   # FIX 26a: baris kisi sudah final, jangan di-merge lagi
        if not zone_boundaries:
            return pre_merge_rows(rows, col_map_primary)
        result: list[list[Span]] = []
        zone_idx = 0
        current_zone_rows: list[list[Span]] = []
        current_cm = zone_boundaries[0][1]
        for row in rows:
            row_y = row[0].y0
            while (zone_idx + 1 < len(zone_boundaries)
                   and row_y >= zone_boundaries[zone_idx + 1][0] - 5):
                if current_zone_rows:
                    result.extend(pre_merge_rows(current_zone_rows, current_cm))
                    current_zone_rows = []
                zone_idx += 1
                current_cm = zone_boundaries[zone_idx][1]
            current_zone_rows.append(row)
        if current_zone_rows:
            result.extend(pre_merge_rows(current_zone_rows, current_cm))
        return result

    rows = build_merged_rows(rows)

    items: list[TariffItem] = []
    current_section  = inherited_section
    # FIX 21b: track current_sales_item_type terpisah dari current_section
    # Diinisialisasi dari above_header_subtype yang sudah di-set sebelum loop.
    last_item: Optional[TariffItem] = None
    pending:   Optional[PendingItem] = None
    active_col_map = col_map_primary
    last_col_map   = col_map_primary
    next_standalone_idx = 0
    next_subtype_idx = 0    # FIX 21b: index untuk standalone_subtypes
    last_inline_name_x: Optional[float] = None
    last_inline_type_x: Optional[float] = None
    carried_item_name: str = ""
    carried_sales_type: str = ""

    def _set_section(new_section: str) -> None:
        """FIX 23: Saat section TINGKAT ATAS (A-K) benar-benar berganti, reset
        current_sales_item_type — sub-kategori (mis. 'SURGEON FEE'/'ANESTHETIST
        FEE' milik section E) tidak boleh ter-inherit ke section berikutnya
        (mis. 'F. FACILITIES FEE'), atau seluruh item F-K akan salah
        ter-label sales_item_type='ANESTHETIST FEE'.
        """
        nonlocal current_section, current_sales_item_type
        if new_section and new_section != current_section:
            current_sales_item_type = ""
        current_section = new_section

    for row_idx, row in enumerate(rows):
        row_y = row[0].y0

        # FIX 19b (lengkap): baris di atas y_header utama adalah area judul/logo
        # halaman (hospital name, effective date, section name di atas tabel).
        # Sudah diproses oleh above_header_section sebelum loop ini — skip.
        # FIX 24h: HANYA berlaku jika col_map_primary.y_header adalah koordinat
        # di HALAMAN INI (header terdeteksi fresh di halaman ini). Jika
        # col_map_primary WARISAN dari halaman sebelumnya (halaman ini tidak
        # punya header tabel sendiri — kasus paling umum di dokumen ini, hanya
        # halaman 2 yang punya header), y_header adalah koordinat di HALAMAN
        # LAIN dan sama sekali tidak relevan untuk halaman ini. Tanpa guard
        # ini, baris-baris PERTAMA di HAMPIR SETIAP halaman (lanjutan tabel
        # dari halaman sebelumnya, y kecil seperti y=26.7) ikut ke-skip karena
        # dianggap "di atas header" — root cause: ratusan item lanjutan di
        # awal halaman hilang total dari seluruh dokumen (mis. item
        # 'OPD CONSULTATION SP DENTIST I' dkk. di awal halaman 3).
        if col_map_primary_is_fresh and row_y < col_map_primary.y_header - 3:
            continue

        active_col_map = get_col_map_for_y(row_y)
        last_col_map   = active_col_map

        while (next_standalone_idx < len(standalone_sections)
               and standalone_sections[next_standalone_idx][0] <= row_y):
            _set_section(_strip_leading_item_code(standalone_sections[next_standalone_idx][1]))
            next_standalone_idx += 1

        # FIX 21b: update current_sales_item_type dari standalone_subtypes
        while (next_subtype_idx < len(standalone_subtypes)
               and standalone_subtypes[next_subtype_idx][0] <= row_y):
            current_sales_item_type = standalone_subtypes[next_subtype_idx][1]
            next_subtype_idx += 1

        is_header_row = False
        for cm_y, cm in all_col_maps:
            if cm.y_header <= row_y <= cm.y_header_last_row + 1:
                is_header_row = True
                if cm.section_in_header:
                    _set_section(_strip_leading_item_code(cm.section_in_header))
                # FIX 20b: terapkan section sub-tabel jika ada
                # FIX 23: subtable_sections/subtable_subtypes di-key oleh 'curr_y' (=cm_y,
                # y0 baris trigger header), BUKAN cm.y_header (y0 baris header teratas
                # hasil deteksi ColMap) — keduanya bisa beda beberapa px karena header
                # kelas kamar sering wrap 2 baris. Cek kedua key supaya tidak miss.
                elif cm.y_header in subtable_sections:
                    _set_section(_strip_leading_item_code(subtable_sections[cm.y_header]))
                elif cm_y in subtable_sections:
                    _set_section(_strip_leading_item_code(subtable_sections[cm_y]))
                # FIX 21b: terapkan subsection (sales_item_type) sub-tabel jika ada
                if cm.y_header in subtable_subtypes:
                    current_sales_item_type = subtable_subtypes[cm.y_header]
                elif cm_y in subtable_subtypes:
                    current_sales_item_type = subtable_subtypes[cm_y]
                # FIX 23: caption kolom nama tanpa prefix section (mis. 'OPERATING THEATRE',
                # 'LDS OBSERVATION', 'SURGEON FEE') → sales_item_type, TIDAK menimpa section.
                elif cm.type_in_header:
                    current_sales_item_type = cm.type_in_header
                elif cm_y != all_col_maps[0][0] and (cm_y - all_col_maps[0][0]) >= 60:
                    # FIX 23: sub-tabel ke-2/3/dst DI HALAMAN YANG SAMA (jarak y >= 60px
                    # dari header pertama, supaya tidak salah trigger oleh duplikasi
                    # deteksi header 2-baris yang sama, mis. wrap 'VIP'/'DELUXE') tanpa
                    # caption/subtype apa pun (mis. header generik 'DESCRIPTION' pada
                    # sub-tabel ke-3 di section C, setelah sub-tabel 'LDS OBSERVATION')
                    # → sales_item_type di-RESET ke "" (jangan ikut ter-inherit dari
                    # sub-tabel sebelumnya di halaman yang sama). Sub-tabel PERTAMA di
                    # halaman TIDAK di-reset karena boleh mewarisi current_sales_item_type
                    # dari halaman sebelumnya (mis. 'SURGEON FEE' berlanjut lintas halaman).
                    current_sales_item_type = ""
                break

        if is_header_row:
            continue

        if is_section_header(row, active_col_map):
            # Kumpulkan semua teks dari row (left + center, bukan kolom harga)
            txt_all = " ".join(s.text for s in row if s.x0 < active_col_map.name_x_end + 20).strip()
            # Exclude known non-section tokens
            _exclude = {
                "CODE", "KODE", "NAME", "NAMA", "SALES ITEM TYPE",
                "SALES ITEM GROUP", "ITEM GROUP", "DESCRIPTION",
                "SERVICE NAME", "SERVICE CODE", "REMARKS",
            }
            txt = " ".join(
                s.text for s in row
                if s.x0 < active_col_map.name_x_end + 20
                and s.text.strip().upper() not in _exclude
            ).strip()
            # Jika x-filter menghasilkan kosong, ambil semua span bold tanpa filter x
            if not txt:
                txt = " ".join(
                    s.text for s in row
                    if s.bold
                    and s.text.strip().upper() not in _exclude
                    and not is_price_text(s.text)
                ).strip()
            txt = _strip_trailing_room_class_tokens(txt)
            # FIX 23: tolak catatan kaki/footnote — jangan ubah section/sales_item_type
            if _looks_like_footnote_or_note(txt):
                continue
            if txt and not is_price_text(txt):
                # FIX 21b: jika ini subsection (A.1. B.2.), update sales_item_type bukan section
                if _SUBSECTION_RE.match(txt):
                    current_sales_item_type = txt
                elif _is_true_section_text(txt):
                    if pending:
                        item = TariffItem(
                            hospital=hospital, file=filename, page=page_num,
                            section=pending.section,
                            item_code=pending.item_code, item_name=pending.item_name,
                            sales_item_type=pending.sales_item_type,
                            prices={c: None for c in [col[0] for col in active_col_map.cols]},
                            raw_price_text={c: "" for c in [col[0] for col in active_col_map.cols]},
                        )
                        items.append(item)
                        last_item = item
                        pending = None
                    _set_section(_strip_leading_item_code(txt))
                else:
                    # FIX 23: bold uppercase TANPA prefix huruf/kode (mis. 'SURGEON FEE',
                    # 'ANESTHETIST FEE') → sales_item_type, JANGAN menimpa section asli.
                    # Tolak jika hanya residu caption kolom header (mis. 'OPD', 'ED',
                    # 'DELUXE DELUXE SUITE') — bukan kategori sungguhan.
                    if not _is_header_fragment_noise(txt):
                        current_sales_item_type = txt
            continue

        inline_sec = extract_inline_section(row, active_col_map)
        if inline_sec:
            _set_section(_strip_leading_item_code(inline_sec))

        if (not grid_mode) and last_item and not pending and is_orphan_continuation(row, active_col_map):
            cont_spans = [s for s in row if s.x0 < active_col_map.name_x_end + 10]
            if cont_spans:
                if last_inline_name_x is not None:
                    type_parts = [s.text for s in cont_spans if s.x0 < last_inline_name_x - 5]
                    name_parts = [s.text for s in cont_spans if s.x0 >= last_inline_name_x - 5]
                    if type_parts:
                        last_item.sales_item_type = (
                            last_item.sales_item_type + " " + " ".join(type_parts)
                        ).strip()
                    if name_parts:
                        last_item.item_name = (
                            last_item.item_name + " " + " ".join(name_parts)
                        ).strip()
                else:
                    cont_txt = " ".join(s.text for s in cont_spans).strip()
                    last_item.item_name = (last_item.item_name + " " + cont_txt).strip()
            continue

        if (not grid_mode) and pending and not has_only_prices(row, active_col_map) and not is_data_row(row, active_col_map):
            left_spans  = [s for s in row if s.x0 < active_col_map.name_x_end + 5]
            right_spans = [s for s in row if s.x0 >= active_col_map.name_x_end + 5]
            cont_txt = " ".join(s.text for s in left_spans).strip()
            y_dist   = row_y - pending.row_y
            is_cont = (
                not right_spans
                and cont_txt
                and y_dist <= 25
                and not is_price_text(cont_txt)
                and not _row_is_header_candidate(row)
                and (
                    cont_txt.startswith("(")
                    or (bool(cont_txt) and cont_txt[0].islower())
                    or abs(row[0].x0 - pending.row_x0) < 15
                )
            )
            if is_cont:
                pending.item_name = (pending.item_name + " " + cont_txt).strip()
                continue

        if pending and has_only_prices(row, active_col_map):
            y_dist = row_y - pending.row_y
            if y_dist <= 60:
                extra_code = ""
                if not pending.item_code:
                    for s in row:
                        if s.x0 < active_col_map.name_x_end - 5 and is_item_code(s.text):
                            extra_code = s.text.strip()
                            break
                prices_int, prices_raw = assign_prices(row, active_col_map)
                remarks = ""
                if active_col_map.remarks_x:
                    rem_spans = [s for s in row if s.x0 >= active_col_map.remarks_x - 10]
                    remarks = " ".join(s.text for s in rem_spans).strip()
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=pending.section,
                    item_code=extra_code or pending.item_code,
                    item_name=pending.item_name,
                    sales_item_type=pending.sales_item_type,
                    prices=prices_int,
                    raw_price_text=prices_raw,
                    remarks=remarks,
                )
                items.append(item)
                last_item = item
                pending = None
                continue
            else:
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=pending.section,
                    item_code=pending.item_code, item_name=pending.item_name,
                    sales_item_type=pending.sales_item_type,
                    prices={c: None for c in [col[0] for col in active_col_map.cols]},
                    raw_price_text={c: "" for c in [col[0] for col in active_col_map.cols]},
                )
                items.append(item)
                last_item = item
                pending = None

        if is_data_row(row, active_col_map):
            if pending:
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=pending.section,
                    item_code=pending.item_code, item_name=pending.item_name,
                    sales_item_type=pending.sales_item_type,
                    prices={c: None for c in [col[0] for col in active_col_map.cols]},
                    raw_price_text={c: "" for c in [col[0] for col in active_col_map.cols]},
                )
                items.append(item)
                last_item = item
                pending = None
                carried_item_name = ""
                carried_sales_type = ""
            code, name, stype = extract_item_name(row, active_col_map)
            if carried_item_name:
                full_name = (carried_item_name + " " + name).strip() if name else carried_item_name
                full_stype = carried_sales_type if carried_sales_type else stype
            else:
                full_name = name
                full_stype = stype
            # FIX 21b: jika sales_item_type tidak terdeteksi inline, gunakan current_sales_item_type
            if not full_stype:
                full_stype = current_sales_item_type
            if grid_mode:
                next_name, next_type = "", ""   # FIX 26a: tidak ada carry antar pita kisi
            else:
                next_name, next_type = extract_next_item_name(row, active_col_map)
            carried_item_name = next_name
            carried_sales_type = next_type
            prices_int, prices_raw = assign_prices(row, active_col_map)
            remarks = ""
            if active_col_map.remarks_x:
                rem_spans = [s for s in row if s.x0 >= active_col_map.remarks_x - 10]
                remarks = " ".join(s.text for s in rem_spans).strip()
            item = TariffItem(
                hospital=hospital, file=filename, page=page_num,
                section=current_section,
                item_code=code, item_name=full_name,
                sales_item_type=full_stype,
                prices=prices_int,
                raw_price_text=prices_raw,
                remarks=remarks,
            )
            items.append(item)
            last_item = item
            _, _, _name_x_inline, _ = _detect_inline_columns(row, active_col_map)
            last_inline_name_x = _name_x_inline
            last_inline_type_x = active_col_map.inline_type_x

        elif _extract_fee_note(row, active_col_map):
            # FIX 25c: baris dengan catatan tarif berbasis %/Rp/kata kunci
            # (mis. "ADMINISTRATION FEE IPD" → "6%, Maksimal Rp.
            # 8.000.000,-") — is_data_row() False (tidak ada harga numerik
            # yang dikenali), jadi HARUS ditangani di sini, SEBELUM
            # is_name_only_row, supaya tidak jatuh ke jalur PendingItem dan
            # kehilangan catatan tarifnya saat pending di-flush dengan harga
            # null kosong. (FIX 25b di group_into_rows_multiline sudah
            # memastikan baris seperti ini tidak ke-merge sebagai lanjutan
            # nama item sebelumnya, jadi di titik ini baris ini pasti
            # berdiri sendiri.)
            if pending:
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=pending.section,
                    item_code=pending.item_code, item_name=pending.item_name,
                    sales_item_type=pending.sales_item_type,
                    prices={c: None for c in [col[0] for col in active_col_map.cols]},
                    raw_price_text={c: "" for c in [col[0] for col in active_col_map.cols]},
                )
                items.append(item)
                last_item = item
                pending = None
                carried_item_name = ""
                carried_sales_type = ""
            code, name, stype = extract_item_name(row, active_col_map)
            note = _extract_fee_note(row, active_col_map)
            # FIX 25c (sesuai instruksi user): catatan tarif digabung ke
            # item_name (bukan field remarks), dan SEMUA kolom harga pada
            # baris ini diisi 0 (bukan null) — teks mentah catatan tetap
            # disimpan apa adanya di raw_price_text tiap kolom untuk audit.
            full_name = f"{name} ({note})".strip() if name else note
            if not stype:
                stype = current_sales_item_type
            col_names = [c[0] for c in active_col_map.cols]
            item = TariffItem(
                hospital=hospital, file=filename, page=page_num,
                section=current_section,
                item_code=code, item_name=full_name,
                sales_item_type=stype,
                prices={c: 0 for c in col_names},
                raw_price_text={c: note for c in col_names},
                remarks="",
            )
            items.append(item)
            last_item = item
            carried_item_name = ""
            carried_sales_type = ""

        elif is_name_only_row(row, active_col_map):
            if pending:
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=pending.section,
                    item_code=pending.item_code, item_name=pending.item_name,
                    sales_item_type=pending.sales_item_type,
                    prices={c: None for c in [col[0] for col in active_col_map.cols]},
                    raw_price_text={c: "" for c in [col[0] for col in active_col_map.cols]},
                )
                items.append(item)
                last_item = item
            code, name, stype = extract_item_name(row, active_col_map)
            # FIX 21b: fallback sales_item_type untuk pending item
            if not stype:
                stype = current_sales_item_type
            if name and grid_mode:
                # FIX 26a: pita kisi tanpa harga = item lengkap (harga null),
                # bukan nama yang menunggu baris harga berikutnya.
                _cols = [c[0] for c in active_col_map.cols]
                item = TariffItem(
                    hospital=hospital, file=filename, page=page_num,
                    section=current_section, item_code=code, item_name=name,
                    sales_item_type=stype,
                    prices={c: None for c in _cols},
                    raw_price_text={c: "" for c in _cols},
                )
                items.append(item)
                last_item = item
                pending = None
            elif name:
                pending = PendingItem(
                    item_code=code,
                    item_name=name,
                    sales_item_type=stype,
                    section=current_section,
                    row_y=row_y,
                    row_x0=row[0].x0,
                )
                last_item = None
                last_inline_name_x = None
                last_inline_type_x = None
        else:
            row_text = " ".join(s.text for s in row).strip()
            if len(row_text) > 5 and not all(s.bold for s in row):
                last_item = None

    if pending:
        item = TariffItem(
            hospital=hospital, file=filename, page=page_num,
            section=pending.section,
            item_code=pending.item_code, item_name=pending.item_name,
            sales_item_type=pending.sales_item_type,
            prices={c: None for c in [col[0] for col in last_col_map.cols]},
            raw_price_text={c: "" for c in [col[0] for col in last_col_map.cols]},
        )
        items.append(item)

    return items, last_col_map, current_section, current_sales_item_type


def detect_description_rates_table(rows: list[list[Span]]) -> Optional[dict]:
    """FIX 23: Deteksi format tabel 'DESCRIPTION + RATES' (halaman A. ADMINISTRATION
    FEE PDF Siloam ASRI, dan kemungkinan halaman serupa di hospital lain) —
    HANYA 1 kolom harga (RATES/TARIF), TANPA kolom kelas kamar ED/OPD/VIP/....
    Biasanya juga punya kolom kategori di kiri (mis. 'OPD/ RAWAT JALAN / ED').
    Beda dengan detect_simple_table() yang khusus pola 'TARIF ... KOTA/TUJUAN'
    (tabel tarif ambulance antar kota).
    """
    for row in rows[:12]:
        texts_upper = [s.text.strip().upper() for s in row]
        has_description = any(t == "DESCRIPTION" for t in texts_upper)
        rate_sp = None
        for s in row:
            u = s.text.strip().upper()
            if u in ("RATES", "RATE", "TARIF"):
                rate_sp = s
                break
        if not (has_description and rate_sp is not None):
            continue
        # Pastikan BUKAN format kelas-kamar (yang punya >=2 ROOM_CLASS_TOKENS di
        # baris header yang sama) — itu ditangani oleh detect_column_map biasa.
        room_class_hits = sum(1 for t in texts_upper if t in ROOM_CLASS_TOKENS)
        if room_class_hits >= 2:
            continue
        desc_sp = next((s for s in row if s.text.strip().upper() == "DESCRIPTION"), None)
        if desc_sp is None:
            continue
        return {
            "header_y":  row[0].y0,
            "desc_x":    desc_sp.x0,
            "rates_x":   rate_sp.x0,
        }
    return None


def _parse_description_rates_table_page(
    rows: list[list[Span]],
    table_info: dict,
    page_num: int,
    hospital: str,
    filename: str,
    inherited_section: str,
) -> tuple[list[TariffItem], None, str]:
    """FIX 23: Parser untuk format 'DESCRIPTION + RATES' (lihat
    detect_description_rates_table). Kolom ditentukan dari klaster x0 data
    (bukan posisi label header, karena label header sering tidak align persis
    dengan data di bawahnya pada PDF ini):
      - kolom paling kiri  → kategori (mis. 'OPD/ RAWAT JALAN / ED') → sales_item_type
      - kolom tengah       → item_name (DESCRIPTION)
      - kolom kanan (>=1)  → digabung jadi 1 nilai RATES (bisa multi-span,
                              mis. '6% ATAU MAKSIMAL' + 'Rp.8.000.000,-')
    """
    header_y = table_info["header_y"]

    # Kumpulkan semua x0 dari span data (di bawah header) untuk clustering kolom.
    data_rows = [r for r in rows if r[0].y0 > header_y + 3]
    xs: list[float] = sorted({round(s.x0, 1) for r in data_rows for s in r
                               if s.text.strip() and not re.match(r"^\d+\s*$", s.text.strip())})
    clusters: list[float] = []
    for x in xs:
        if not clusters or x - clusters[-1] > 40:
            clusters.append(x)
    # clusters = titik awal tiap kolom kiri->kanan. Minimal 2 (name, rates).
    if len(clusters) >= 3:
        cat_x_end  = (clusters[0] + clusters[1]) / 2.0
        name_x_end = (clusters[1] + clusters[2]) / 2.0
    elif len(clusters) == 2:
        cat_x_end  = clusters[0] - 1.0  # tidak ada kolom kategori
        name_x_end = (clusters[0] + clusters[1]) / 2.0
    else:
        cat_x_end  = 0.0
        name_x_end = table_info["rates_x"] - 5.0

    items: list[TariffItem] = []
    current_section = inherited_section
    current_category = ""

    # FIX 23: baris section (mis. 'A. ADMINISTRATION FEE') biasanya muncul di ATAS
    # header 'DESCRIPTION RATES' pada halaman yang sama — ambil dari situ juga,
    # supaya section tidak kosong/salah warisan dari halaman sebelumnya.
    for row in rows:
        if row[0].y0 >= header_y:
            break
        txt = " ".join(s.text.strip() for s in row if s.bold and s.text.strip()).strip()
        if txt and _is_true_section_text(txt):
            current_section = _strip_leading_item_code(txt)

    for row in rows:
        row_y = row[0].y0
        if row_y <= header_y:
            continue
        texts = [s.text.strip() for s in row]
        combined = " ".join(t for t in texts if t).strip()
        if not combined:
            continue
        # Baris nomor halaman saja (mis. "2") → skip
        if re.match(r"^\d{1,3}$", combined):
            continue
        if re.match(r"^Page \d+", combined, re.IGNORECASE):
            continue

        cat_spans   = [s for s in row if s.x0 < cat_x_end]
        name_spans  = [s for s in row if cat_x_end <= s.x0 < name_x_end]
        price_spans = [s for s in row if s.x0 >= name_x_end]

        cat_text   = " ".join(s.text.strip() for s in cat_spans if s.text.strip()).strip()
        name_text  = " ".join(s.text.strip() for s in name_spans if s.text.strip()).strip()
        price_text = " ".join(s.text.strip() for s in price_spans if s.text.strip()).strip()

        if cat_text:
            current_category = cat_text

        if not name_text:
            # Baris tanpa item_name (mis. hanya kategori, atau residu) → skip,
            # tapi kategori sudah di-carry via current_category di atas.
            continue

        price_val = parse_price(price_text) if is_price_text(price_text) else None

        item = TariffItem(
            hospital=hospital, file=filename, page=page_num,
            section=current_section, item_code="", item_name=name_text,
            sales_item_type=current_category,
            prices={"RATES": price_val},
            raw_price_text={"RATES": price_text},
            remarks="",
        )
        items.append(item)

    return items, None, current_section


def _parse_simple_table_page(
    rows: list[list[Span]],
    table_info: dict,
    page_num: int,
    hospital: str,
    filename: str,
    inherited_section: str,
) -> tuple[list[TariffItem], None, str]:
    items: list[TariffItem] = []
    tarif_x = table_info["tarif_x"]
    header_y = table_info["header_y"]
    current_section = inherited_section

    for row in rows:
        row_y = row[0].y0
        if row_y <= header_y:
            continue

        texts = [s.text.strip() for s in row]
        combined = " ".join(texts).strip()
        if not combined:
            continue

        if re.match(r"^Page \d+", combined):
            continue

        price_spans = [s for s in row if s.x0 >= tarif_x - 10]
        name_spans  = [s for s in row if s.x0 < tarif_x - 10]

        price_str = None
        price_val = None
        for sp in price_spans:
            if is_price_text(sp.text):
                price_str = sp.text.strip()
                price_val = parse_price(sp.text)
                break

        if price_str is None:
            if combined and not is_price_text(combined):
                current_section = combined
            continue

        name_parts = [s.text.strip() for s in name_spans if s.text.strip() and not is_price_text(s.text)]
        item_name = " ".join(name_parts).strip()

        if not item_name:
            continue

        item = TariffItem(
            hospital=hospital, file=filename, page=page_num,
            section=current_section, item_code="", item_name=item_name,
            sales_item_type="",
            prices={"TARIF": price_val},
            raw_price_text={"TARIF": price_str or ""},
            remarks="",
        )
        items.append(item)

    return items, None, current_section


def parse_pdf(pdf_path: str | Path) -> list[dict]:
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    doc = fitz.open(str(pdf_path))
    all_items: list[TariffItem] = []
    col_map: Optional[ColMap] = None
    section = ""
    sales_item_type = ""
    # FIX 25d: known_class_names dikumpulkan SEKALI di sini dan dibagi (objek
    # set yang sama, di-mutasi in-place oleh parse_page) ke semua halaman —
    # supaya halaman belakangan (mis. lampiran SURGEON FEE) bisa
    # cross-reference ke nama kolom yang established dari halaman awal.
    known_class_names: set[str] = set()
    for page_num in range(len(doc)):
        page = doc[page_num]
        items, col_map, section, sales_item_type = parse_page(
            page=page, page_num=page_num + 1,
            hospital=hospital, filename=pdf_path.name,
            inherited_col_map=col_map, inherited_section=section,
            inherited_sales_item_type=sales_item_type,
            known_class_names=known_class_names,
        )
        all_items.extend(items)
    doc.close()
    # FIX 26c: rapikan spasi ganda/berlebih pada teks hasil.
    for it in all_items:
        it.item_name = re.sub(r"\s+", " ", it.item_name).strip()
        it.sales_item_type = re.sub(r"\s+", " ", it.sales_item_type).strip()
        it.section = re.sub(r"\s+", " ", it.section).strip()
    return [asdict(item) for item in all_items]


def parse_folder(
    folder: str | Path,
    output_json: Optional[str | Path] = None,
    verbose: bool = True,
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
            items = parse_pdf(pdf_path)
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


if __name__ == "__main__":
    import sys
    import argparse

    ap = argparse.ArgumentParser(description="Parser tarif Siloam PDF v26")
    ap.add_argument("input",  help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None,
                    help="Path output JSON")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "siloam_tariff.json"
        parse_folder(input_path, output_json=out, verbose=not args.quiet)
    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        items = parse_pdf(input_path)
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
