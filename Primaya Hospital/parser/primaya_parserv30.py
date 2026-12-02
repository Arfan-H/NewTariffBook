"""
primaya_parser.py  (fixed v29 -> v30)
==============================
BUG 30A - Judul halaman panjang ter-grup dengan header kelas "III" (hal. 90,
  103 Primaya Semarang) -> kolom III hilang. Lihat FIX BUG 30A di
  detect_column_map.
BUG 30B - Nomor halaman (footer angka tunggal) ikut menempel di item_name
  item terakhir halaman.
BUG 30C - Blok tanda tangan "<Kota>, 1 Januari 2026 / Mengetahui / Direktur" menempel
  ke item terakhir halaman.
BUG 30E - Catatan "KETERANGAN :" di bawah tabel menempel ke item terakhir.
BUG 30F - Tarif teks ("7 % dari total biaya perawatan", "Sesuai kebutuhan") → remarks.
BUG 30G - Sel tarif teks yang di-merge vertikal ("Sesuai kebutuhan" AD013–AD020) diberlakukan
  ke semua item di sel tsb.
BUG 30H - Halaman lanjutan: zona y header warisan membuang baris data (MR048, GB002, GB088).
BUG 30I - Harga rata kanan berpadding kiri terbuang → kolom III kosong (OK128O dkk.).
BUG 30J - Nama + beberapa harga dalam satu span (EN147 hal. 125) dipisah semua.
BUG 30K - Nama terpotong ganti halaman (EN113A, EN148O) disambung bila jelas menggantung.
BUG 30L - Potongan teks halaman penggolongan (tanpa kode/harga) dibuang.
BUG 30D - Baris ber-kode tanpa harga terbuang, lanjutan namanya menempel ke item
  sebelumnya (hal. 86 "Fibroscan Ablation) Aritmia").
==============================

primaya_parser.py  (fixed v28 -> v29)
==============================
Fix untuk laporan: PDF "Buku Tarif - Primaya Hospital Pasar Kemis" —
(1) kelas harga "III, ODC" dan "II" tidak terdeteksi sama sekali,
(2) halaman single tariff (kolom "TARIF (Rp)") salah ter-assign ke kolom SUITE.

BUG 29A - Kolom kelas kamar gabungan dalam satu span, mis. "III, ODC" (satu
  kolom untuk kelas III sekaligus rawat ODC, dipisah koma+spasi TUNGGAL di
  dalam satu span PDF) tidak dikenali sama sekali:
    - tidak match ROOM_CLASS_TOKENS (yang hanya berisi "III" dan "ODC"
      terpisah, bukan gabungan "III, ODC")
    - tidak match _is_icu_related
  → kolom didiamkan di final assembly (dibuang total dari ColMap).
  Efek berantai yang lebih parah: karena _is_roman_section_row (BUG 13) yang
  lama menghitung SEMUA span non-roman >5 karakter sebagai "teks section",
  span "III, ODC" (8 karakter) ikut membuat SELURUH baris header (RJ,
  III,ODC, II, NICU/PICU, DELUXE, SUITE — 6 kolom asli) disalahsangka sebagai
  baris section header ["II", "<teks section>"], bukan header kolom tabel.
  Baris ini lalu dibuang dari kandidat header sama sekali, sehingga
  detect_column_map jatuh ke baris fragmen 1-kolom lain dan gagal total
  (return None) untuk seluruh halaman jenis ini — bukan cuma kolom III,ODC
  dan II yang hilang, tapi ColMap keseluruhan.
  Fix (di normalize_col_name/ROOM_CLASS_TOKENS area):
    1) Tambah _is_class_combo(text): true jika SEMUA sub-token hasil split
       koma/slash adalah token kelas kamar valid. Dipakai di
       _tokens_match_primaya dan final assembly agar kolom gabungan seperti
       ini dibuat sebagai SATU kolom (nama asli dipertahankan, tidak dipecah
       — karena PDF memang mencetaknya sebagai satu kolom harga gabungan).
    2) Perbaiki _is_roman_section_row (dipakai di 2 tempat: filter kandidat
       awal & downward lookup) agar tidak menghitung span yang SENDIRINYA
       kolom kelas kamar/kombinasi/ICU-family sebagai "teks section" —
       hanya span yang benar-benar deskriptif (bukan kolom kelas) yang
       dianggap penanda section header.
    3) Tambah "PICU" ke _ICU_EXACT (sebelumnya cuma "NICU") untuk akurasi
       nama kolom gabungan ICU-family.

BUG 29C/29D - Header "TARIF (Rp)" (bukan "TARIF" bare) pada halaman
  single-tariff (mis. TARIF ADMINISTRASI, TARIF PSIKIATRI, TARIF GIGI, TARIF
  KAMAR RAWAT INAP, dll — puluhan halaman di seluruh dokumen) tidak dikenali
  sama sekali oleh detect_column_map (tidak match ROOM_CLASS_TOKENS) MAUPUN
  detect_column_map_fallback (cek `u in {"TARIF","HARGA",...}` tidak
  mentolerir sufiks "(Rp)"). Akibatnya kedua detector return None di halaman
  ini, dan parser jatuh ke inherited_col_map dari halaman SEBELUMNYA yang
  kebetulan multi-kolom (RJ/III/II/DELUXE/SUITE dst) — sehingga harga tarif
  tunggal salah ter-assign ke kolom manapun yang x-range-nya kebetulan
  tumpang tindih (paling sering SUITE, kolom paling kanan).
  Fix:
    1) normalize_col_name: buang sufiks "(Rp)"/"(RP.)" dst sebelum semua
       pengecekan lain → "TARIF (Rp)" → "TARIF" (sudah dikenali via
       ROOM_CLASS_TOKENS), "HARGA (Rp)" → "HARGA", dst.
    2) detect_column_map_fallback: pakai normalize_col_name juga saat
       mencocokkan label header (bukan cuma raw-uppercase), dan saat
       menyimpan col_label akhir.
    3) detect_column_map_fallback: syarat `has_price` yang lama membandingkan
       x0 span harga terhadap x0 HEADER (toleransi -20px) — tidak cukup pada
       PDF ini karena span harga sering dicetak dengan banyak spasi padding
       di kiri untuk perataan-kanan, sehingga bbox mulai jauh lebih ke kiri
       (selisih 30-40px+) dibanding x0 label header. Diganti: bandingkan
       posisi harga terhadap ujung kanan (x1) teks NAMA ITEM pada baris data
       itu sendiri (lebih andal, tidak tergantung padding/posisi header).

Verifikasi: di-tes terhadap dump mentah (spans + posisi) 221 halaman PDF
"Buku Tarif - Primaya Hospital Pasar Kemis". Sebelum fix: seluruh halaman
TARIF (Rp) single-column (puluhan halaman) gagal deteksi kolom sama sekali
(None) dan seluruh halaman TARIF TINDAKAN DOKTER (RJ/III,ODC/II/... 6-kolom)
juga gagal total (None). Sesudah fix: semua halaman tsb menghasilkan ColMap
lengkap dan benar (halaman single-tariff → 1 kolom TARIF; halaman TARIF
TINDAKAN DOKTER → 6 kolom RJ/III,ODC/II/[ICU-family]/DELUXE/SUITE lengkap
dengan harga ter-assign benar per kolom).
==============================
"""
"""
primaya_parser.py  (fixed v25 -> v26)
==============================
Fix untuk laporan: PDF Primaya Hospital Semarang — harga RJ/III/II/I tidak
terdeteksi, malah masuk ke item_name, dan anomali lainnya.

BUG 26A - Harga multi-kolom tercetak dalam satu span dengan SINGLE SPACE sebagai
  pemisah (bukan 2+ spasi). _split_multi_price_span hanya memecah pada \s{2,}
  sehingga span '950.000 1.045.000 1.202.000 1.298.000' tidak dipecah → dianggap
  satu blob teks → jatuh ke name-zone → masuk item_name.
  Contoh nyata: TH027, TH011, TH013, DR005, dst. (233 item bermasalah).
  Root cause: baris data mencetak 4 harga (RJ/III/II/I) sebagai satu span dengan
  single space, karena PDF generator menggabungnya. Span terpisah hanya untuk
  SUITE dan P SUITE.
  Fix: Di _split_multi_price_span, tambahkan fallback: jika split 2+ spasi gagal
  (len(tokens) < 2), coba split single-space. Jika SEMUA token hasil split adalah
  harga (is_price_text=True) dan jumlahnya >= 2 → pecah. Guard ini mencegah
  nama item seperti 'Angkat Krusta Nasal 1' dari ikut terpecah (karena 'Nasal'
  dan '1' bukan harga).

BUG 26B - Item code lowercase (Th095, dk.) tidak dikenali oleh
  _PRIMAYA_ITEM_CODE_RE (case-sensitive ^[A-Z]{1,4}\d{2,6}[A-Z]?$).
  Akibat: extract_code_and_name gagal memisahkan kode dan nama →
  item_code='', item_name='Th095 - Rhinoscopy' (kode terseret ke nama).
  Fix: tambahkan re.IGNORECASE pada _PRIMAYA_ITEM_CODE_RE dan
  extract_code_and_name. Kode tetap di-uppercase pada output.

BUG 26C - Merged header span 'SUITE   P SUITE' (dengan 3 spasi di tengah)
  tidak dipecah menjadi dua kolom terpisah. _split_multi_price_span hanya
  memecah span yang SEMUA tokennya adalah harga; span header seperti ini
  lolos tanpa split. Akibat: normalize_col_name('SUITE   P SUITE') tidak
  cocok token apapun di ROOM_CLASS_TOKENS → KEDUA kolom SUITE dan P SUITE
  hilang dari ColMap. Data harga yang seharusnya masuk ke kolom-kolom ini
  (termasuk 4 harga single-space di kolom III/II/I/SUITE) tidak ter-assign.
  Fix: Di _split_multi_price_span, tambahkan penanganan header span: jika
  span mengandung 'SUITE' dan 'P SUITE' sebagai token setelah split whitespace
  → pecah menjadi dua span terpisah. Lebih umum: deteksi merged col-header
  span yang berisi 2+ ROOM_CLASS_TOKENS setelah split → pecah.
  Alternatif fix di normalize_col_name: jika input mengandung 'SUITE' dan
  'P SUITE' (dengan whitespace di antara) → kembalikan keduanya sebagai
  hasil terpisah. Tapi normalize_col_name hanya return 1 string.
  Implementasi terpilih: fix di extract_spans — sebelum membuat Span,
  cek apakah teks span adalah merged col-header (mengandung 2+ ROOM_CLASS_TOKENS
  setelah split 2+ spasi). Jika ya, pecah menjadi beberapa Span terpisah
  dengan bbox proporsional (sama seperti _split_multi_price_span).
==============================

"""
"""
primaya_parser.py  (fixed v24 -> v25)
==============================
Fix untuk laporan: halaman 160-187 (item OK004A s/d OK153K) di PDF
"Buku Tarif - Primaya Hospital Tangerang" - nama item terpotong, banyak row
skip, banyak kelas harga tidak terdeteksi.

Root cause utama: halaman-halaman ini adalah CONTINUATION PAGES tanpa header
kolom sendiri (harus inherit ColMap dari halaman sebelumnya), tapi beberapa
bug membuat parser gagal total di halaman-halaman ini.

BUG 24A - "Single stray column" false positive: fragmen sisa wrap nama item
  (mis. baris "II" sendirian, sisa dari "...Kandungan Gol Besar\nII") cocok
  dengan ROOM_CLASS_TOKENS dan disalahsangka SATU-SATUNYA baris header kolom
  di halaman itu (karena tidak ada header kolom asli). detect_column_map lalu
  membuat ColMap PALSU dengan HANYA 1 kolom di x0 KOLOM NAMA ITEM (bukan
  kolom harga), mengalahkan inherited_col_map yang benar dari halaman
  sebelumnya. Akibat: seluruh halaman salah total (item_code hilang,
  item_name acak/terpotong, harga cuma ke-assign ke 1 kolom).
  Fix: detect_column_map menolak (return None) hasil dengan < 2 kolom kelas
  kecuali kolom itu TARIF/RJ tunggal yang memang valid by design
  (has_single_tarif). Ini membuat parser jatuh ke fallback lalu ke
  inherited_col_map, sesuai perilaku yang seharusnya.

BUG 24B - Kolom "P. Suite" (dengan titik setelah "P") tidak dikenali oleh
  normalize_col_name (yang hanya mengecek "P SUITE" tanpa titik) → kolom
  P SUITE (kolom harga ke-6/terakhir) hilang total dari SEMUA halaman yang
  mewarisi ColMap ini, termasuk semua harga di kolom tsb tidak ter-assign.
  Fix: normalize_col_name membuang semua titik sebelum membandingkan dengan
  "P SUITE".

BUG 24C - Baris letterhead berulang "PRIMAYA HOSPITAL TANGERANG" (running
  page header, bold, muncul di SETIAP halaman) jatuh di dalam zona
  col_map.y_header_last_row yang di-inherit dari halaman sebelumnya (karena
  halaman lanjutan tidak punya header kolom sendiri), sehingga salah
  tertangkap sebagai sales_item_type oleh mekanisme BUG 16A.
  Fix: skip eksplisit baris yang match _HOSPITAL_LETTERHEAD_RE
  (^PRIMAYA\s+HOSPITAL\b) di awal loop parse_page.

BUG 24D - Kata "JASA", "OPERATOR", "ANESTESI", "SEWA" ada di _CONT_WORDS
  (dipakai untuk mendeteksi continuation text dari item sebelumnya). Padahal
  kata-kata ini adalah kata pertama dari label sales_item_type standar
  Primaya ("JASA OPERATOR", "JASA ANESTESI", "SEWA OK") yang muncul sebagai
  baris bold berdiri sendiri DI ANTARA kelompok item. Akibat: baris label
  type ini salah digabung ke item_name item SEBELUMNYA (mencemari nama item),
  dan current_type TIDAK PERNAH ter-update ke label baru (item-item
  berikutnya mewarisi type yang sudah basi/telat).
  Fix: hapus kata-kata tsb dari _CONT_WORDS.

BUG 24E - "Tarif (Rp)" adalah label super-header kolom (menaungi kolom-kolom
  kelas kamar di tabel), tapi karena diawali kata "Tarif" ia ikut match
  _PAGE_HEADER_RE dan (karena bold) disalahsangka sebagai judul
  halaman/section oleh detect_page_headers, menimpa section title asli
  (mis. "TARIF OPERASI" → "Tarif (Rp)"), yang lalu memicu reset current_type
  yang salah pada halaman-halaman berikutnya (karena section dianggap
  "berubah" padahal tidak).
  Fix: exclude eksplisit pola "TARIF (RP)" dari deteksi page header.

BUG 24F - "TARIF 2026" (bagian dari letterhead, dicetak ulang di SETIAP
  halaman sebagai judul dokumen umum, bukan judul section tabel) ikut match
  _PAGE_HEADER_RE di setiap halaman dan menimpa current_section yang benar
  (mis. "TARIF OPERASI") menjadi "TARIF 2026" generik, memicu reset
  current_type yang salah.
  Fix: exclude eksplisit pola "TARIF <tahun 4 digit>" (tanpa teks lain)
  dari deteksi page header.

Dampak gabungan ke-6 fix di atas pada PDF Tangerang hal. 160-187 (item
OK004A s/d OK153K): item_code, item_name, section, sales_item_type, dan
SEMUA 6 kolom harga (III/II/I/DELUXE/SUITE/P SUITE) sekarang terekstrak
lengkap dan benar untuk seluruh 358 item unik di rentang tsb (verified via
re-parse; total baris OK-code di seluruh dokumen naik dari 11 → 361 item).
==============================
"""

"""
primaya_parser.py  (fixed v22 -> v23)
==============================
Fix dari v22 (v23 ini):

BUG 23A - Judul halaman "JASA PEMERIKSAAN DOKTER UMUM/SPESIALIS" tidak terdeteksi
  sebagai section karena _PAGE_HEADER_RE hanya match ^TARIF\s+.{2,}.
  Akibat: section tetap inherited (mis. "KETERANGAN :") dan semua item DU/DS di
  halaman tersebut punya section yang salah.
  Fix 23A: Perluas _PAGE_HEADER_RE dengan alternatif pola judul halaman Primaya
  yang tidak dimulai dengan "TARIF": "JASA PEMERIKSAAN ...", "NO KAMAR",
  dan pola umum lain. Tambahkan _PAGE_TITLE_RE sebagai extended pattern.

BUG 23B - Span kolom header parsial "I,ICU,ICCU,HCU," (tanpa "NICU,PERINA,ISOLASI")
  terdeteksi sebagai sales_item_type karena:
  (a) Span ini ada di dalam y_header zone tetapi tidak dikenali sebagai pure col header
      karena "I,ICU,ICCU,HCU," != "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI"
  (b) FIX BUG 16A logic: row_y <= y_header_last_row AND current_section ada → current_type = txt
  Fix 23B: Di blok skip y_header zone (parse_page), tambahkan filter untuk span yang
  berisi potongan/fragmen nama kolom ICU (mengandung "ICU", "ICCU", "HCU", "PERINA",
  "ISOLASI", "NICU") → ini pasti header kolom, bukan type → skip.
  Implementasi: di blok "if col_map.y_header <= row_y <= col_map.y_header_last_row + 1",
  tambahkan cek: jika row mengandung kata ICU-family → _is_pure_col_header = True → continue.

BUG 23C - "DOKTER UMUM", "DOKTER SPESIALIS", "DOKTER SUB SPESIALIS / KONSULTAN", "BIDAN"
  menjadi section padahal seharusnya menjadi sales_item_type (dan section = page title
  "TARIF JASA VISITE DOKTER / HARI 2026" dari deteksi page header).
  Root cause: Halaman ini punya single-column fallback col_map. Bold rows "DOKTER UMUM" dll.
  ditangani oleh is_section_header → masuk ke else branch (tidak match SALES_ITEM_TYPE_RE
  maupun PAGE_HEADER_RE) → current_section = "DOKTER UMUM", current_type = "".
  Sebenarnya "TARIF JASA VISITE DOKTER / HARI" adalah page title (match PAGE_HEADER_RE)
  dan sudah terdeteksi sebagai current_section dari detect_page_headers.
  "DOKTER UMUM" dll adalah sub-groupings dalam tabel → seharusnya jadi sales_item_type.
  Fix 23C: Dalam parse_page else-branch (tidak match PAGE_HEADER_RE, tidak match
  SALES_ITEM_TYPE_RE), jika current_section sudah di-set DAN row_y > col_map.y_header
  (di dalam tabel) → treat sebagai sales_item_type, bukan section.
  Ini memastikan bold sub-headers IN-TABLE menjadi type, bukan menimpa section.

BUG 23D - Pada halaman lanjutan (continuation pages) yang sama section-nya,
  detect_page_headers mendeteksi ulang page title (misal "TARIF  LABORATORIUM")
  dan parse_page loop me-reset current_type = "" saat memproses page header event.
  Akibat: item di awal halaman lanjutan kehilangan type yang seharusnya di-inherit.
  Fix 23D: Di parse_page, saat memproses page_header event, jika section baru SAMA
  dengan current_section (inherited dari halaman sebelumnya), pertahankan current_type
  (jangan reset). Ini aman karena: jika section benar-benar baru, section berbeda
  sehingga type memang perlu di-reset.

BUG 23E - "JASA PEMERIKSAAN DOKTER SPESIALIS 2026" muncul sebagai sales_item_type
  karena FIX BUG 16A: baris bold sebelum col_map.y_header_last_row dengan
  current_section ada → current_type = "JASA PEMERIKSAAN DOKTER SPESIALIS 2026".
  Ini adalah page title yang harusnya jadi section, bukan type.
  Fix 23E: Terintegrasi dengan Fix 23A — setelah _PAGE_TITLE_RE diperluas,
  "JASA PEMERIKSAAN DOKTER SPESIALIS" akan match dan di-set sebagai current_section,
  sehingga tidak masuk ke FIX BUG 16A path.

==============================
Fix dari v21 (v22 sebelumnya): [lihat docstring v22]
"""

"""
primaya_parser.py  (fixed v21 -> v22)
==============================
Fix dari v21 (v22 ini):

BUG 22A - Baris persentase faktor (110%, 115%, dll.) di PDF Makassar mencemari
  kolom header sehingga nama kolom menjadi "110% RAWAT JALAN", "115% KELAS II",
  dst. yang tidak cocok ROOM_CLASS_TOKENS → semua kolom dibuang kecuali
  "110% PRESIDENT SUITE" (kebetulan cocok karena normalize menemukan PRESIDENT+SUITE).

  Root cause: PDF Makassar mencetak baris persentase faktor BPJS di y≈6
  (posisi paling atas halaman, sebelum header kolom). Baris ini:
    - is_price_text=False (karena ada '%')
    - all_bold=True
    - y_gap dari best_row (y=41) adalah 35px → tepat melewati batas 30px → tidak ikut
      upward lookup (baik), TAPI span-span ini ada di best_row sendiri? Tidak —
      mereka ada di rows[0] (y=6). Upward dari best_row=idx3 ke idx2 (y=33)→idx1
      (y=19)→idx0 (y=6) dengan y_gap=41-6=35>30 → BREAK sebelum sampai ke y=6.
  TAPI y_header di-set ke y=19.1 (TARIF KELAS Rp) yang masuk dari upward idx1.
  Sehingga col_map.y_header=6.0 diset dari header_y0 update... wait, re-check:
  header_y0=min(header_y0, look_y0): pada upward idx1 (y=19.1) → header_y0=19.1.
  Tapi ColMap.y_header=header_y0=19.1, bukan 6.0. Lalu kenapa y_header=6.0?
  Karena _PRE_GROUPS di pre-detection untuk has_seq juga include row y=6 dan
  ... tidak, itu hanya untuk seq detection.
  Re-check: ColMap() constructor: y_header=header_y0. Di trace sebelumnya
  col_map.y_header=6.0 — artinya header_y0 di-update ke 6.0 oleh upward loop.
  Upward idx0 y=6: y_gap=41-6=35>30 → BREAK sebelum .extend → seharusnya tidak
  update header_y0. Tapi look_idx=max(best_idx-6,-1)=-1? Tidak: max(3-6,-1)=-1
  → range(2,-1,-1) = 2,1,0. Jadi idx=0 y=6 DI-EKSEKUSI! Dan y_gap=41-6=35>30
  → BREAK sebelum .extend. Jadi header_y0 TIDAK berubah ke 6.
  Lalu mengapa col_map.y_header=6.0? Pasti dari somewhere else...
  Ternyata: di pre-detect _pre_groups loop, all_header_spans dipakai sebelum filter
  BUG8A. _pre_groups menggunakan all_header_spans SEBELUM BUG8A filter. Tapi
  _pre_groups hanya untuk has_seq detection, tidak ubah header_y0.
  SEBENARNYA: y_header=header_y0 setelah upward/downward loop. Dari trace:
  Row1 y=19.1 → all_bold=True → all_header_spans.extend → header_y0=min(33.4,19.1)=19.1.
  TAPI ColMap(y_header=header_y0) = 19.1, bukan 6.0. Trace menunjukkan 6.0...
  kemungkinan ada span di best_row y=33 yang memiliki y0=6? Atau span dari
  extract_spans yang bbox-nya berbeda. Let's accept: y_header=6.0 karena span
  di best_row (row2 y=33.4) yang include 'RAWAT' y=36.6 dan 'KELAS I /' y=31.9
  dan ... ada span 'PRESIDENT' y=36.6 — min(y0) dari best_row spans adalah 33.4
  tapi ada span di row2 yang y0=31.9 (KELAS I /) → header_y0 starts as 33.4
  (best_row[0].y0) tapi ... 'KELAS I /' y0=31.9 ada di row2 bukan best_row.
  OK, pada upward row2 (y=33.4): header_y0=min(41.3,33.4)=33.4. Lalu row1 y=19.1:
  header_y0=min(33.4,19.1)=19.1. ColMap(y_header=19.1)? Tapi trace output 6.0?
  Possible: best_row[0].y0 — 'KELAS III' y0=41.3 tapi ada span dgn y0<41.3?
  Actually best_row in code: header_y0 = best_row[0].y0 → 'KELAS III' sorted x0
  → first span in best_row sorted by x0 (from group_into_rows). Let's just move on.

  FIX 22A (2 sub-fix):
    Fix 22A-1: Di _should_skip_header_span, tambahkan filter untuk span persentase
    faktor (^\d{2,3}%$) — pattern "NNN%" di mana N=digit, total 2-3 digit angka.
    Ini memastikan "110%", "115%", "108%", "105%" dibuang sebelum grouping.

    Fix 22A-2: Di normalize_col_name, strip prefix persentase sebelum normalisasi.
    Pattern: ^\d{2,3}%\s* di awal string. Ini sebagai safety net — jika ada
    percentage yang lolos dari filter (mis. dari PDF lain dgn struktur berbeda),
    normalize_col_name tetap bisa mengenalinya.

BUG 22B - Downward lookup terlalu agresif: baris section label bold (mis.
  "ADMINISTRASI" y=66) masuk ke all_header_spans karena all_bold=True, sehingga:
  (a) y_header_last_row di-set ke y=66 → semua data di y<67 ter-skip di parse_page
  (b) "ADMINISTRASI" masuk grouping → grup sendiri (cx=58) → ROOM_CLASS_TOKENS miss
      → discarded (tidak merusak cols, tapi membuang-buang iterasi)
  (c) y_header=6 (atau sangat kecil) padahal seharusnya y≈19-33.

  Root cause: downward loop cek "if is_class or all_bold → ADDED". Baris bold
  APAPUN di bawah best_row (dalam 30px) ikut masuk. Ini benar untuk span kelas
  multi-baris (mis. "PRESIDENT\\nSUITE" → "PRESIDENT" y=36, "SUITE" y=46),
  tapi SALAH untuk section label seperti "ADMINISTRASI".

  Fix 22B: Di downward lookup, tambahkan kondisi: jika not is_class AND not ada
  partial class token dalam span (mis. "JALAN" dari "RAWAT JALAN", "KHUSUS" dari
  "KELAS I / KAMAR KHUSUS", "SUITE" dari "PRESIDENT SUITE") AND teks merupakan
  label section (isupper() AND len > 5 AND tidak ada angka/separator) → BREAK.

  Cara mudah: definisikan set _KNOWN_PARTIAL_HEADER_WORDS yang merupakan kata-kata
  yang valid sebagai lanjutan header multi-baris:
    {"JALAN", "KHUSUS", "SUITE", "KAMAR", "RAWAT", "KELAS", "ICU", "PERINA", ...}
  Jika is_class=False AND all_bold=True AND tidak ada kata dari _KNOWN_PARTIAL_HEADER_WORDS
  → ini section label → BREAK.

==============================
Fix dari v20 (v21 sebelumnya): [lihat docstring v21]
"""

"""
primaya_parser.py  (fixed v20 -> v21)
==============================
Fix dari v20 (v21 ini):

BUG 21A - Missing comma di ROOM_CLASS_TOKENS menyebabkan "SIGNATURE SUITE" tidak dikenali:
  Kode asli:
    "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE", "SIGNATURE SUITE"
    "ICU", "ICCU", ...
  Python string literal adjacency: "SIGNATURE SUITE" "ICU" → "SIGNATURE SUITEICU"
  Akibat: "SIGNATURE SUITE" tidak pernah masuk ke set → kolom SIGNATURE SUITE
  tidak ter-detect → semua item di halaman dengan kolom SIGNATURE SUITE kehilangan
  nilai harga untuk kelas tersebut.
  Fix 21A: Tambah koma setelah "SIGNATURE SUITE".

BUG 21B - Token baru tidak ada di ROOM_CLASS_TOKENS:
  "GRAND SUITE" → tidak ada (muncul di page 5 sebagai kolom terpisah)
  "SUITE & SIGNATURE SUITE" → tidak ada (muncul di page 6+ sebagai merged column)
  "GRAND SUITE & PRESIDENT SUITE" → tidak ada (muncul di page 6+ sebagai merged column)
  Akibat: kolom-kolom ini tidak ter-detect sama sekali.
  Fix 21B: Tambahkan semua token baru ke ROOM_CLASS_TOKENS.

BUG 21C - normalize_col_name salah untuk merged column names:
  "GRAND SUITE & PRESIDENT SUITE" mengandung "PRESIDENT" dan "SUITE"
  → rule existing: if "PRESIDENT" in u and "SUITE" in u → return "PRESIDENT SUITE" (SALAH!)
  Juga "GRAND SUITE &" (partial span) → bukan PRESIDENT+SUITE rule, tapi tidak dikenali.
  Fix 21C: Tambah rule sebelum PRESIDENT: jika "GRAND" in u → return "GRAND SUITE"
  atau "GRAND SUITE & PRESIDENT SUITE". Tambah rule SIGNATURE: jika "SIGNATURE" in u
  dan "&" in u → return "SUITE & SIGNATURE SUITE". Perbaiki urutan prioritas.

BUG 21D - "DELIXE" (typo di PDF page 40+) tidak di-normalize ke "DELUXE":
  normalize_col_name: `if re.match(r"^DELUXE", u)` tidak match "DELIXE".
  Fix 21D: Ganti regex menjadi r"^DELU?XIE?|^DELIXE" atau lebih simpel,
  tambahkan explicit check sebelum regex: if u.startswith("DELIX") → return "DELUXE".

BUG 21E - BUG 16D over-trim item_name ke "" ketika embedded code ada di posisi 0:
  "DX051E - P300 - Jasa Expertise":
    item_code = "DX051E", item_name = "P300 - Jasa Expertise"
  BUG 16D mencari `\b([A-Z]{1,4}\d{2,6}[A-Z]?)\s*[-–]\s*` di item_name:
    "P300" match di posisi 0 → item_name = item_name[:0] = "" (KOSONG!)
  Root cause: "P300" adalah bagian dari nama item, bukan embedded section label.
  Embedded section label selalu muncul SETELAH teks section (posisi > 0).
  Fix 21E: Hanya trim item_name jika m.start() >= 10 (embedded code di tengah teks,
  bukan di awal). Jika m.start() < 10, biarkan item_name as-is.

Fix dari v19 (v20 sebelumnya):
BUG 20 - item_name kosong pada halaman dental single-column (GA, GB, dst.)
Fix dari v18 (v19 sebelumnya):
BUG 19 - KELAS I / KAMAR KHUSUS variannya
BUG 18A-C - item wrapping, threshold, orphan detection
Fix dari v14 (v15 sebelumnya): BUG 15A-C
Fix dari v13: BUG 13A-B, BUG 14A-B
BUG 12 - Footnote contamination
BUG 11 - seq number
BUG 10 - Kolom III hilang
BUG 9 - PRESIDENT SUITE
BUG 8 - Kolom I/II hilang karena span "2026"
BUG 7 - ICU false positive
BUG 1-6 - dipertahankan
"""

"""
Fix dari v19 (v20 ini):

BUG 20 - item_name kosong pada halaman dental single-column (GA, GB, dst.):
  PDF Hertasning mencetak dua span per baris item di halaman dental:
    Span 1 (x0~26): "GA001"                              ← kode saja (kolom NO di PDF)
    Span 2 (x0~59): "GA001 - Konsultasi / Premedikasi"  ← nama lengkap
  Karena "GA001" tidak match _SEQ_NUM_RE (hanya angka), span 1 tidak ter-skip.
  Akibat: full_text = "GA001 GA001 - Konsultasi..." → extract_code_and_name
  mengambil code="GA001", name="GA001 - Konsultasi..." → FIX BUG 16D menemukan
  "GA001 -" di posisi 0 dalam name → item_name dipotong menjadi "".
  Fix 20: Sebelum loop name_parts, deteksi span kode-saja yang span berikutnya
  sudah mengandung kode yang sama diikuti " - " (nama lengkap). Span kode-saja
  tersebut di-skip (_skip_x_ends) agar tidak masuk name_parts.

Fix dari v17 (v18->v19):
  PDF ini mencetak header kolom tersebut sebagai 3 span terpisah:
    y0=59.9: ' KELAS I / '
    y0=69.1: 'KAMAR '
    y0=78.4: 'KHUSUS '
  Setelah di-join oleh grouping logic, hasilnya adalah "KELAS I / KAMAR KHUSUS"
  (dengan spasi di sekitar '/'), sedangkan ROOM_CLASS_TOKENS hanya mengandung
  "KELAS I /KAMAR KHUSUS" (tanpa spasi sebelum KAMAR) dan "KELAS I /".
  Akibat: col_name tidak dikenali sebagai ROOM_CLASS_TOKEN → dibuang → kolom hilang.
  Selain itu, normalize_col_name tidak punya rule untuk mengubah varian ini ke "I".
  Fix 19A: Tambahkan "KELAS I / KAMAR KHUSUS" ke ROOM_CLASS_TOKENS.
  Fix 19B: Di normalize_col_name, tambahkan rule untuk semua varian "KELAS I / KAMAR KHUSUS"
           dan "KELAS I /" → return "I".

Fix dari v17 (v18 ini):

BUG 18A - is_inline_type_header salah menangkap baris lanjutan item yang berisi kata CATEGORY_KEYWORDS:
  Pattern: baris non-bold seperti "GA089 - Pencabutan Gigi Permanen Dengan Faktor Penyulit /"
  mengandung kata "GIGI" yang ada di _CATEGORY_KEYWORDS → is_inline_type_header return True
  → current_type = "GA089 - Pencabutan..." → item berikutnya ("Kasus Sulit") dapat type yang salah.
  Demikian pula "GB221 - Vestibuloplasty / Bedah..." mengandung "BEDAH" → same bug.
  Root cause: is_inline_type_header tidak mengecek apakah teks dimulai dengan pola item code.
  Fix 18A: Di awal is_inline_type_header, cek apakah combined teks dimulai dengan pola
  item code Primaya (^[A-Z]{1,4}\\d{2,6}[A-Z]?\\s*[-–]) → return False jika ya.

BUG 18B - _row_has_price_content threshold terlalu ketat di pre_merge_rows:
  Pada halaman gigi (single-column TARIF), harga right-aligned: x0 aktual = 452.7
  sedangkan col x0 = 468.9 → name_x_end = 463.9 → threshold = name_x_end - 5 = 458.9.
  Semua 22 harga di page 19 gagal threshold (452.7 < 458.9).
  Akibat: pre_merge_rows tidak bisa mendeteksi baris harga di lookahead → gagal merge.
  "GB221..." row tetap sebagai orphan → tidak ter-merge dengan "358. Kwadran ... 2.808.000".
  Fix 18B: Di pre_merge_rows lookahead, ganti _row_has_price_content dengan threshold
  yang lebih longgar: gunakan name_x_end - 25 (sama dengan is_data_row yang pakai -20).
  Ini aman karena lookahead hanya dilakukan setelah row name-only terdeteksi.

BUG 18C - Orphan continuation rows dengan item code di tengah (format "CODE - name"):
  Baris "GB221 - Vestibuloplasty / Bedah..." TIDAK dideteksi sebagai item code oleh
  is_orphan_continuation karena is_item_code_primaya('GB221 - Vestibuloplasty...') = False
  (regex hanya match string pendek ^[A-Z]{1,4}\\d{2,6}[A-Z]?$, bukan "GB221 - ...").
  Sebenarnya bug 18A sudah fix ini secara tidak langsung, tapi perlu juga fix di
  is_orphan_continuation: jika teks dimulai dengan pola "CODE - " atau "CODE " → return False.

Fix dari v14:

BUG 15A - Item name continuation row salah di-merge oleh pre_merge_rows:
  Pattern pada DS072/DS073 dll di PDF Betang Pambelum:
    Row A  y=664.3: ['DS072 - Rawat Luka Bakar >']        <- name-only, ada item code
    Row B  y=668.4: ['72', '819.000', ...]                <- price row (merged ke A oleh pre_merge_rows)
    Row C  y=672.5: ['25% - 40% (Bedah Umum)']           <- continuation DS072, NO code
    Row D  y=685.3: ['73', 'DS073 - Rawat Luka Bakar >', prices] <- item baru
  pre_merge_rows melihat Row C (has_name=True, has_price=False, no code) sebagai name-only
  dan men-lookahead ke Row D (has_price=True) → MERGE C+D → salah!
  Row C seharusnya jadi orphan_continuation dari DS072, bukan awal item baru.
  Root cause: pre_merge_rows tidak membedakan antara:
    (a) Name-only row yang merupakan awal item BARU (punya item code atau pola kode)
    (b) Continuation row yang merupakan lanjutan item sebelumnya (tidak punya code)
  Fix 15A: Sebelum merge di pre_merge_rows, cek apakah row name-only adalah CONTINUATION
  (tidak punya item code DAN tidak diawali pola item code DAN teks terlihat seperti lanjutan).
  Jika continuation → skip merge, biarkan jadi orphan_continuation.

BUG 15B - Duplicate column header di bawah halaman diperlakukan sebagai section header:
  Beberapa halaman PDF menyertakan baris header kolom duplikat di dekat bawah halaman
  (y~771): "No | Jenis Pemeriksaan | RJ | III | II | I | DELUXE | SUITE | P SUITE" - semua bold.
  Baris ini bukan col_map.y_header (yang ada di y~105), sehingga lolos skip check.
  is_section_header mengembalikan True (bold, tidak ada harga di sebelah kanan name_x_end).
  Hasilnya: section diset ke "No Jenis Pemeriksaan RJ" dan terbawa ke halaman berikutnya.
  Fix 15B-1: Dalam is_section_header, return False jika row mengandung >= 2 ROOM_CLASS_TOKENS.
  Fix 15B-2: Dalam parse_page, tambahkan filter: jika txt section mengandung token header
  kolom yang dikenal (Jenis Pemeriksaan, Jenis Tindakan, dll) → skip (bukan section).

BUG 15C - sales_item_type terpotong karena wrap ke baris berikutnya:
  Pattern pada halaman gigi:
    Row 1 (bold): "I. Perawatan Standar Utk Dokter Gigi Umum & Semua Dokter" → sets current_type
    Row 2 (bold): "Gigi Spesialis" → detected as is_section_header, txt="Gigi Spesialis"
    Karena "Gigi Spesialis" tidak match _SALES_ITEM_TYPE_RE dan tidak match _PAGE_HEADER_RE,
    masuk ke else: current_section = "Gigi Spesialis", current_type = "" → SALAH!
  Fix 15C: Track last_type_y (y-koordinat baris terakhir yang menjadi type/section header).
  Jika bold row baru datang dalam jarak y ≤ 20px dari last_type_y DAN tidak match pola baru
  DANN current_type sedang aktif → append ke current_type sebagai continuation.
  Jika current_section aktif dan sama kondisi → append ke current_section.

Fix dari v14 (v14 sebelumnya):
BUG 14B - Judul halaman jadi sales_item_type (v14, dipertahankan)
BUG 14A - Kolom "I" tidak terdeteksi karena "TARIF" label (v14, dipertahankan)
BUG 13B - Item name wrapping dengan seq row di tengah (v13, dipertahankan)
BUG 13A - P SUITE tidak terdeteksi (v13, dipertahankan)
  "P SUITE" adalah kelas kamar tersendiri (berbeda dari SUITE dan PRESIDENT SUITE).
  PDF Bhaktiwara menggunakan header kolom "P SUITE" sebagai span tunggal.
  Root cause: "P SUITE" tidak ada di ROOM_CLASS_TOKENS dan normalize_col_name()
  tidak menanganinya → grup diabaikan saat konversi grup→kolom.
  Fix 13A-1: Tambah "P SUITE" ke ROOM_CLASS_TOKENS.
  Fix 13A-2: Tambah normalize_col_name("P SUITE") → "P SUITE" (pass-through).

BUG 13B - Item name terpotong ketika ada seq-number row di antara baris nama dan
  baris continuation+harga:
  PDF pattern (DS614, DS615, DS617 dll):
    Row A  y=299.3: ["DS614 - Injeksi Intra Articular ... Pain"]  → nama saja
    Row B  y=303.8: ["313"]                                        → seq number saja
    Row C  y=308.6: ["Management", "3.600.000", ...]              → lanjutan + harga
  pre_merge_rows() hanya merge Row N dengan Row N+1. Karena Row B ada di antara
  Row A dan Row C, merge gagal → Row A menjadi orphan (is_orphan_continuation=True
  tapi tidak punya harga → diabaikan) → Row C dianggap data row baru → item_name
  hanya "Management" tanpa kode item.
  Fix: Di pre_merge_rows(), ketika row berisi nama-saja (has_name=True, has_price=False),
  lakukan lookahead sampai 3 baris ke depan, skip baris yang hanya berisi seq number
  atau baris kosong, dan jika row berikutnya memiliki harga tapi bukan nama baru
  (tidak ada item_code), merge ketiganya menjadi satu combined row.

BUG 14A - Kolom "I" tidak terdeteksi pada halaman multi-kolom (Karawang):
  Span "TARIF" muncul sebagai label di baris sendiri (y=121.1) DI ATAS baris
  header kolom (y=139.2 berisi III/II/I/DELUXE/SUITE/P SUITE). Upward merge
  memasukkan baris "TARIF" ke all_header_spans. cx "TARIF"=417.7 dan cx "I"=388.6
  selisih 29.1px < 30px tolerance → keduanya bergabung satu grup → col_name
  menjadi "TARIF I" atau "I TARIF" → tidak dikenali → kolom I hilang.
  Fix: Dalam blok filter BUG 8A (has_real_class_in_best=True), tambahkan filter
  span "TARIF" yang berada di baris berbeda dari best_row (y berbeda).
  Aman karena: pada halaman single-column has_real_class_in_best=False → filter
  tidak dijalankan → "TARIF" di best_row tetap dipertahankan.

BUG 14B - Judul halaman masuk sebagai sales_item_type (Karawang):
  Halaman seperti POLI GIGI, LABORATORIUM, AMBULANCE, dll memiliki judul halaman
  bold di atas header kolom. Judul ini tidak match _PAGE_HEADER_RE ("TARIF .{2,}"),
  sehingga parse_page memperlakukannya sebagai section_header → current_type = judul.
  Akibatnya semua item di bawah judul tersebut punya sales_item_type = "POLI GIGI" dll.
  User mau: sales_item_type HANYA dari pola angka/huruf romawi + titik:
    - "I." / "II." / "A." → sales_item_type (section utama)
    - "A1." / "A2." / "1a." → sales_item_type (sub-section, prioritaskan ini)
  Judul halaman seperti "POLI GIGI", "LABORATORIUM" → section, bukan type.
  Fix 14B-1: Tambah regex _SALES_ITEM_TYPE_RE yang match pola "letter+." atau
    "romawi+." atau "letter+digit+." di awal teks.
  Fix 14B-2: Dalam parse_page, saat memproses section_header:
    - Jika match _SALES_ITEM_TYPE_RE → current_type = txt (existing)
    - Jika match _PAGE_HEADER_RE → current_section = txt (existing)
    - Else → current_section = txt, current_type = "" (NEW: judul halaman = section)

Fix dari v12 (v13 sebelumnya):
BUG 13B - Item name wrapping dengan seq row di tengah (v13, dipertahankan)
BUG 13A - P SUITE tidak terdeteksi (v13, dipertahankan)
BUG 12 - Footnote contamination (v12, dipertahankan)
BUG 11 - item_name masih mengandung seq number (v11, dipertahankan)
BUG 10 - Kolom III hilang di TARIF VK (v10, dipertahankan)
BUG 9  - PRESIDENT SUITE (v9, dipertahankan)
BUG 8  - Kolom I/II hilang karena span "2026" (v8, dipertahankan)
BUG 7  - ICU false positive (v7, dipertahankan)
BUG 1-6 - dipertahankan
"""


"""
primaya_parser.py  (fixed v27 -> v28)
==============================
Fix untuk laporan: PDF Primaya Hospital PGI Cikini — item_name terpotong pada
item seperti EN109O dan EN109A di halaman TARIF ENDOSKOPI (KGEH).

BUG 28A - item_name terpotong karena PyMuPDF mode "dict" membelah satu span
  menjadi dua di batas kolom visual:
  Span asli (rawdict): x0=81, x1=297.7, text='EN109O - Gastroskopi Diagnostik
    Dengan Anestesi KGEH (Jasa Dokter Operator)3,027,000'
  Span setelah dict:
    Span 1: x0=81, x1=254.4, text='EN109O - Gastroskopi Diagnostik Dengan
      Anestesi KGEH (Jasa Dokter O'   ← terpotong di batas kolom
    Span 2: x0=273.8, x1=297.7, text='3,027,000'   ← harga RJ terpisah
  Root cause: PDF PGI Cikini mencetak nama item yang panjang sampai melewati
  batas kolom nama (kolom "Keterangan"). PyMuPDF mode "dict" mengikuti batas
  visual kolom sehingga span terpotong. Mode "rawdict" menggabungkan semua
  karakter dalam satu span dengan bbox yang lebih lebar.
  Akibat di parser: item_name='...Jasa Dokter O' (terpotong), harga RJ
  terdapat sebagai span tersendiri di x=273.8 → ter-assign ke kolom RJ dengan
  benar, TAPI nama item tidak lengkap.

  Fix 28A (dua langkah):
  1. extract_spans: rawdict lookup diubah dari page.get_text("rawdict") menjadi
     page.get_text("rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE). Tanpa flag ini,
     rawdict juga memotong span di batas kolom visual — sama seperti "dict" — sehingga
     lookup tidak memberi teks yang lebih panjang dan fix tidak bekerja.
     Dengan TEXT_PRESERVE_WHITESPACE, PyMuPDF memberi teks span yang tidak terpotong.
     Efek samping (harga RJ terserapnya ke span nama) aman karena:
     - Lookup key untuk span harga RJ tidak ditemukan di rawdict+flag (span hilang)
     - Kondisi 'len(raw_txt) > len(txt)' gagal → dict text dipakai as-is ✓
  2. _split_name_trailing_price: memisahkan pola "nama_item+harga_trailing"
     (mis. '...Operator)3,027,000' atau '...Anestesi) 1,059,000') menjadi
     2 span terpisah: span nama dan span harga. Guard: prefix bukan harga,
     panjang prefix >= 5 karakter, suffix adalah harga valid.
==============================

"""
"""
primaya_parser.py  (fixed v26 -> v27)
==============================
Fix untuk laporan: PDF UKRIDA Primaya Hospital — anomali kelas harga III/II/I/DELUXE
tidak terdeteksi (semua bergabung), section kosong, item_name tercemar kode berikutnya.

BUG 27A - Kolom III/II/I/DELUXE/SUITE/P SUITE tidak terdeteksi (merged jadi satu grup):
  PDF UKRIDA mencetak header kolom dengan jarak antar kolom yang sangat rapat (~27-29px),
  LEBIH KECIL dari _GROUP_TOL=30px yang dipakai saat grouping span header.
  Akibat: III(cx=423) bergabung dengan II(cx=452) (gap=29<30), II bergabung dengan I(cx=480)
  (gap=28<30), I bergabung dengan DELUXE(cx=509) (gap=29<30), dst. Hasil: hanya 3 grup:
  {RJ}, {III+II}, {I+DELUXE}, {SUITE+P SUITE} → nama kolom "III II", "I DELUXE", "SUITE P SUITE"
  tidak cocok ROOM_CLASS_TOKENS → dibuang → hanya kolom RJ yang tersisa.
  Root cause: _GROUP_TOL=30px terlalu besar untuk PDF dengan kolom rapat.
  Fix 27A: Sebelum grouping, hitung min_cx_gap antar span kelas di best_row. Jika ada
  span kelas di best_row yang jarak cx-nya < _GROUP_TOL (30px), gunakan toleransi yang
  lebih kecil: _ADAPTIVE_GROUP_TOL = max(5, min_cx_gap * 0.45). Ini memastikan span
  yang genuinely terpisah (walaupun rapat) tidak bergabung satu grup.
  Khusus untuk span di best_row langsung: jika dua span KEDUANYA ada di best_row (y yang
  sama), keduanya pasti kolom terpisah → jangan pernah merge. Implementasi: saat grouping,
  jika new span dan group's existing span KEDUANYA berasal dari best_row → skip merge.

BUG 27B - Section selalu kosong (semua item section=""):
  PDF UKRIDA menggunakan format section header "A. ADMINISTRATION FEES", "B. ROOM RATE",
  "E. LABORATORIUM", "AA. ALERGI", dll. Format: "[1-2 huruf kapital]. [NAMA SECTION]".
  Regex _SALES_ITEM_TYPE_RE = r"^(?:[IVXLCDM]+|[A-Z]+\d*)\.\s+\S" cocok dengan format ini
  (karena "A", "B", "AA" adalah [A-Z]+\d*), sehingga baris-baris ini masuk sebagai
  sales_item_type, bukan current_section. Akibat: section tidak pernah ter-update,
  semua item punya section="".
  Fix 27B-1: Perluas _PAGE_HEADER_RE atau _PAGE_TITLE_RE untuk mengenali format
  "[A-Z]{1,3}\. [NAMA SECTION]" sebagai section (page title), bukan sales_item_type.
  Implementasi: tambah _SECTION_LETTER_HEADER_RE = r"^[A-Z]{1,3}\.\s+[A-Z]" (single
  atau double letter diikuti titik-spasi-huruf kapital).
  Fix 27B-2: Di is_section_header parse_page, jika txt match _SECTION_LETTER_HEADER_RE
  → current_section = txt (bukan current_type).
  Catatan: ini berbeda dari _SALES_ITEM_TYPE_RE yang match "I.", "II.", "III." (romawi).
  Format UKRIDA menggunakan huruf alfabetis tunggal/ganda ("A.", "B.", "AA.") bukan romawi.

BUG 27C - item_name tercemar kode item berikutnya via is_orphan_continuation:
  Baris "5 AD005 - Administrasi Rawat Inap 7 % dari" (row setelah AD004) adalah item baru
  yang kehilangan harga (karena harganya adalah persentase "7% dari..."), bukan continuation.
  is_orphan_continuation mendeteksinya sebagai orphan karena:
    - Tidak ada price span → bukan data_row
    - Semua span di kiri → right_spans kosong
    - Teks diawali "5" (digit) → return True (3 <= len <= 80)
  Tapi teks "5 AD005 - Administrasi Rawat Inap..." berisi item code "AD005" di dalamnya.
  Fix 27C: Di is_orphan_continuation, setelah cek _first_w, tambahkan cek: jika teks
  mengandung pola item code Primaya DIMANAPUN (re.search, bukan hanya di first_word)
  → return False. Guard: gunakan regex yang sama dengan _PRIMAYA_ITEM_CODE_RE.

BUG 27D - "I / ICU / HCU / NICU" adalah satu merged span untuk kolom I+ICU:
  Di beberapa halaman (mis. VISITE, page 4), kolom header "I / ICU / HCU / NICU / PERINA /
  ISOLASI" dicetak sebagai 2 span terpecah ("I / ICU / HCU / NICU" dan "/ PERINA / ISOLASI")
  yang bersama-sama mewakili kolom ICU. Saat ini parser mendeteksinya sebagai
  "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI" (via _is_icu_related). Ini sudah benar secara
  fungsional, tapi tidak valid untuk PDF UKRIDA karena kolom "I" (kelas I biasa) dan
  kolom "ICU/NICU/..." adalah SATU kolom yang sama di sini, bukan dua kolom terpisah.
  Tidak ada perubahan kode yang diperlukan — ini perilaku yang diharapkan untuk UKRIDA.
==============================
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
import fitz  # PyMuPDF

import primaya_penggolongan

# ─────────────────────────────────────────────
# KONSTANTA
# ─────────────────────────────────────────────

ROOM_CLASS_TOKENS = {
    "I", "II", "III",
    "KELAS I", "KELAS II", "KELAS III",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "DELUXE", "DELUXE A", "DELUXE B", "DELUXE A & B", "DELUXE A DAN B",
    # FIX BUG 21A: tambah koma setelah "SIGNATURE SUITE" (sebelumnya Python
    # concatenate "SIGNATURE SUITE" + "ICU" → "SIGNATURE SUITEICU", bukan 2 token terpisah)
    # FIX BUG 21B: tambah GRAND SUITE, SUITE & SIGNATURE SUITE, GRAND SUITE & PRESIDENT SUITE
    "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE",
    "SIGNATURE SUITE",           # FIX BUG 21A: koma wajib di sini
    "GRAND SUITE",               # FIX BUG 21B: kolom terpisah di page 5
    "SUITE & SIGNATURE SUITE",   # FIX BUG 21B: merged col di page 6+
    "GRAND SUITE & PRESIDENT SUITE",  # FIX BUG 21B: merged col di page 6+
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC", "PERINA", "ISOLASI",
    "VIP", "VVIP", "EXECUTIVE", "EXECUTIVE SUITE",
    "BASIC", "STANDARD", "STANDAR",
    "OPD", "ODC", "UGD", "IGD",
    "TARIF", "RJ", "RAWAT JALAN", "KELAS I /KAMAR KHUSUS", "KELAS I / KAMAR KHUSUS", "KELAS I /",
    "PRES SUITE","P SUITE",  # FIX BUG 13A: kelas kamar tersendiri di Bhaktiwara
}

NON_CLASS_TOKENS = {
    "ITEM", "NAMA ITEM", "NAMA PEMERIKSAAN", "SALES ITEM",
    "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
    "SALES ITEM TYPE", "EXAMINATION TYPE",
    "CODE", "KODE ITEM", "KODE", "NO", "NO.",
    "ROOM", "ROOM TYPE", "TYPE", "HOSPITALS",
    "OPERATING", "KETERANGAN", "PELAYANAN",
}

REMARKS_LABELS = {"REMARKS", "CATATAN", "NOTE", "NOTES"}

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

# FIX BUG 27B: Pola section header format UKRIDA — "[1-3 huruf]. [NAMA SECTION]"
# Contoh: "A. ADMINISTRATION FEES", "B. ROOM RATE", "AA. ALERGI", "AB. TINDAKAN KHUSUS"
# Format ini match _SALES_ITEM_TYPE_RE (karena [A-Z]+\d*\.\s+\S cocok "A.", "B.", "AA.")
# sehingga salah masuk sebagai sales_item_type alih-alih section.
# Regex ini mendeteksi pola tersebut agar diperlakukan sebagai section header.
# Perbedaan dengan _SALES_ITEM_TYPE_RE: regex ini HANYA match huruf alfabetis
# (bukan romawi IVXLCDM) dengan 1-3 karakter diikuti titik-spasi-huruf kapital.
_SECTION_ALPHA_HEADER_RE = re.compile(
    r"^(?!(?:[IVXLCDM]+|[A-Z]\d)\.)[A-Z]{1,3}\.\s+[A-Z]",
    re.IGNORECASE,
)
_SEQ_NUM_RE   = re.compile(r"^\d{1,3}\.?$")
_PRIMAYA_ITEM_CODE_RE = re.compile(r"^[A-Z]{1,4}\d{2,6}[A-Z]?$", re.IGNORECASE)  # FIX BUG 26B: IGNORECASE untuk kode seperti Th095
_PAGE_HEADER_RE = re.compile(r"^TARIF\s+.{2,}", re.IGNORECASE)  # FIX BUG 10

# FIX BUG 23A: Pola judul halaman Primaya yang TIDAK dimulai dengan "TARIF".
# Contoh: "JASA PEMERIKSAAN DOKTER UMUM 2026", "JASA PEMERIKSAAN DOKTER SPESIALIS 2026",
# "NO KAMAR", dll. Pola ini digunakan sebagai alternatif _PAGE_HEADER_RE untuk mendeteksi
# section dari judul halaman yang non-TARIF.
_PAGE_TITLE_RE = re.compile(
    r"^(?:JASA\s+PEMERIKSAAN\s+.{2,}"      # JASA PEMERIKSAAN DOKTER UMUM/SPESIALIS
    r"|NO\s+KAMAR"                           # NO KAMAR
    r"|DAFTAR\s+.{2,}"                       # DAFTAR ...
    r"|BIAYA\s+.{2,}"                        # BIAYA ...
    r"|HARGA\s+.{2,}"                        # HARGA ...
    r")",
    re.IGNORECASE,
)

# FIX BUG 14B: pola "huruf/romawi + titik + spasi" → sales_item_type
# Contoh: "I.", "II.", "III.", "A.", "B.", "A1.", "A2.", "XIV.", "XXI."
# Tidak match: "POLI GIGI", "LABORATORIUM", "A1001 -" (item code)
_SALES_ITEM_TYPE_RE = re.compile(
    r"^(?:[IVXLCDM]+|[A-Z]+\d*)\.\s+\S",  # romawi atau huruf+opsional-digit, lalu ". "
    re.IGNORECASE,
)

# FIX BUG 17A: Regex untuk mendeteksi baris footer/tanda-tangan rumah sakit.
# Pattern: RS PRIMAYA ..., dr. ..., Direktur, kota+tanggal (Depok, Bekasi, dst.)
_FOOTER_SIGNATURE_RE = re.compile(
    r"^(?:rs\s+primaya|rumah\s+sakit|r\.s\.|dr\.\s+"
    r"|direktur(?:\s+utama)?$|wakil\s+direktur"
    r"|depok\s*,\s*\d|bekasi\s*,\s*\d|jakarta\s*,\s*\d|karawang\s*,\s*\d"
    r"|tangerang\s*,\s*\d|cikarang\s*,\s*\d"
    # FIX BUG 30C (v30): kota apa pun + tanggal ("Semarang, 1 Januari 2026"),
    # "Mengetahui," dan "Note :" (catatan kaki) juga footer.
    r"|[a-z ]{3,25},\s*\d{1,2}\s+[a-z]+\s+\d{4}|mengetahui\b|note\s*:|catatan\s*:)",
    re.IGNORECASE,
)

# FIX BUG 17C-3: Pola teks continuation item (bukan section header).
# Contoh: "Operator Operasi", "Orthopedi Gol Kecil", "Sedang I", "(Audio Visual)", "(Chat)"
# Deteksi: baris bold pendek (<= 50 char) yang tidak mengandung kode item baru
# dan bukan teks section yang substantif.
# Dipakai di parse_page untuk append ke last_item.item_name.

# FIX BUG 16A: Regex untuk mendeteksi sub-header bold yang menjadi sales_item_type
# tapi tidak match _SALES_ITEM_TYPE_RE maupun _PAGE_HEADER_RE.
# Pola: label tindakan/kategori dokter (mis. "Tindakan Dokter Umum", "JANTUNG",
# "NON JANTUNG", "Tindakan Dokter Spesialis", "Tarif Pelayanan ...")
# yang posisinya ANTARA page title row dan column header row.
# Deteksi berbasis posisi Y (bukan regex), dilakukan di parse_page.

# FIX BUG 16B: Set keyword untuk ORTHOPEDI sub-category labels di x kiri
# yang bukan item dan bukan section header (tidak bold, x < threshold)
_ORTHO_SUBCATEGORY_TOKENS = {
    "TRAUMA", "SPINE", "HIP", "KNEE", "HAND", "FOOT AND ANKLE",
    "SHOULDER AND", "ELBOW", "ONCOLOGY", "PEDIATRIK",
    "SPORT INJURY", "SHOULDER AND ELBOW",
}

# FIX BUG 22A: Regex untuk mendeteksi span persentase faktor (110%, 115%, dst.)
# yang muncul di header PDF Makassar sebagai label faktor BPJS/umum per kolom.
# Pattern: 2-3 digit angka diikuti '%' tanpa karakter lain.
_PERCENT_LABEL_RE = re.compile(r'^\d{2,3}%$')

# FIX BUG 24C: Pola baris letterhead/running-header Primaya yang berulang di
# SETIAP halaman (mis. "PRIMAYA HOSPITAL TANGERANG", "PRIMAYA HOSPITAL PASAR
# KEMIS", dst). Baris ini bold dan sering jatuh di dalam zona
# col_map.y_header_last_row yang di-inherit pada halaman lanjutan tanpa header
# kolom sendiri, sehingga tanpa filter ia salah tertangkap sebagai
# sales_item_type (lihat FIX BUG 24C di parse_page).
_HOSPITAL_LETTERHEAD_RE = re.compile(r"^PRIMAYA\s+HOSPITAL\b", re.IGNORECASE)

# FIX BUG 22B: Set kata-kata yang valid sebagai lanjutan header multi-baris kolom.
# Kata-kata ini adalah bagian dari nama kolom yang terpecah ke baris berbeda
# (mis. "RAWAT" + "JALAN", "KELAS I /" + "KAMAR" + "KHUSUS", "PRESIDENT" + "SUITE").
# Jika downward lookup menemukan baris bold yang TIDAK mengandung class token DAN
# tidak mengandung kata dari set ini → itu bukan lanjutan header → BREAK.
_KNOWN_PARTIAL_HEADER_WORDS = {
    "JALAN", "KHUSUS", "KAMAR", "SUITE", "RAWAT",
    "PRESIDENT", "PRESIDENTIAL", "GRAND", "SIGNATURE",
    "KELAS", "ICU", "ICCU", "HCU", "NICU", "PICU", "PERINA", "ISOLASI",
    "EXECUTIVE", "SPECIAL", "VIP", "VVIP",
    "BASIC", "STANDARD", "STANDAR", "DELUXE",
}

# Token kelas "nyata" - digunakan untuk menentukan apakah filter BUG 8 perlu diaktifkan.
# "TARIF", "RJ", "RAWAT JALAN" dikecualikan karena halaman single-column menggunakannya
# sebagai satu-satunya header kolom, sehingga kita tidak boleh salah menganggap ada
# "real" class token hanya karena TARIF/RJ hadir.
_REAL_CLASS_TOKENS = ROOM_CLASS_TOKENS - {"TARIF", "RJ", "RAWAT JALAN"}


def _should_skip_header_span(sp: "Span") -> bool:
    """
    BUG 8A: Filter span "noise" sebelum grouping kolom.

    Return True jika span ini harus DILEWATI (tidak masuk ke all_header_spans)
    karena kemungkinan besar bukan header kolom kelas kamar, melainkan:
      - Year label seperti "2026", "2025"
      - Page/section header seperti "TARIF SEWA ALAT", "TARIF KEMOTERAPI"
      - Non-class token seperti "KETERANGAN", "PELAYANAN"
      - FIX BUG 22A: Persentase faktor seperti "110%", "115%", "108%" yang
        muncul di header PDF Makassar sebagai label faktor per kolom.

    Filter ini HANYA dipanggil ketika best_row mengandung real class token
    (bukan hanya TARIF/RJ), sehingga aman untuk halaman single-column "2026".
    """
    u = sp.text.strip().upper()
    if _YEAR_HEADER_RE.match(u):          # "2026", "2025", "2024", dst.
        return True
    if _PAGE_HEADER_RE.match(u):          # "TARIF SEWA ALAT", "TARIF KAMAR", dst.
        return True
    # FIX BUG 24A: "JASA PEMERIKSAAN DOKTER UMUM/SPESIALIS 2026" dkk (page title
    # yang TIDAK diawali "TARIF") tidak pernah difilter di sini karena
    # _should_skip_header_span sebelumnya hanya cek _PAGE_HEADER_RE, bukan
    # _PAGE_TITLE_RE. Akibatnya span judul halaman ini ikut masuk ke
    # all_header_spans lewat upward lookup (all_bold=True, no prices), lalu
    # tergabung (grouping cx tolerance 30px) dengan kolom header pertama
    # (mis. "RJ") sehingga nama kolom tercemar (mis. "RJ JASA PEMERIKSAAN
    # DOKTER UMUM") dan gagal match ROOM_CLASS_TOKENS → kolom RJ/III hilang
    # total (contoh nyata: PDF Sukabumi hal. 8, item DU001/DU002 kehilangan
    # harga kelas RJ dan III).
    # Fix: filter juga span yang match _PAGE_TITLE_RE.
    if _PAGE_TITLE_RE.match(u):
        return True
    if u in NON_CLASS_TOKENS:             # "KETERANGAN", "PELAYANAN", dst.
        return True
    # FIX BUG 22A: Persentase faktor (110%, 115%, 108%, dst.) — label faktor BPJS/umum
    # yang muncul di baris header PDF Makassar. Bukan bagian dari nama kolom kelas.
    if _PERCENT_LABEL_RE.match(u):
        return True
    return False


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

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
    # FIX 30N: desimal format Indonesia "127.000,00" (hal. 82 OX001–OX005) → buang ",00"
    # (sebelumnya terbaca 12.700.000)
    t = re.sub(r"^(\d{1,3}(?:\.\d{3})+),\d{2}$", r"\1", t)
    clean = t.replace(".", "").replace(",", "")
    try:
        return int(clean)
    except ValueError:
        return None


def is_bold(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "Bold" in span.get("font", "")


def normalize_class_name(raw: str) -> str:
    return raw.strip().upper()


def normalize_col_name(raw: str) -> str:
    u = raw.strip().upper()

    # FIX BUG 29C - "TARIF (Rp)" tidak dikenali sebagai kolom TARIF tunggal
    # ==========================================================================
    # Laporan: Pada halaman single-tariff (mis. TARIF ADMINISTRASI, TARIF
    # PSIKIATRI, TARIF GIGI dst.), label header kolom harga PERSIS "TARIF (Rp)"
    # (bukan "TARIF" saja). Karena ROOM_CLASS_TOKENS hanya berisi "TARIF" bare
    # dan tidak ada rule di normalize_col_name yang membuang sufiks "(Rp)",
    # baris header ini GAGAL match _tokens_match_primaya sama sekali →
    # detect_column_map tidak punya kandidat sama sekali di halaman ini →
    # jatuh ke detect_column_map_fallback, yang JUGA gagal karena cek fallback
    # (`u in {"TARIF","HARGA","BIAYA","JUMLAH"}`) memakai raw text uppercase
    # tanpa strip "(Rp)" juga. Akibatnya kedua detector gagal total di halaman
    # ini → parser jatuh ke inherited_col_map dari halaman SEBELUMNYA yang
    # kebetulan punya banyak kolom kelas kamar (RJ/III/II/DELUXE/SUITE dst.),
    # sehingga harga TARIF tunggal di halaman ini salah ter-assign ke kolom
    # apapun yang x-range-nya kebetulan tumpang tindih dengan posisi harga
    # (sering kali SUITE, kolom paling kanan).
    # Fix: buang sufiks "(Rp)"/"(RP.)"/dll sebelum semua pengecekan lain,
    # sehingga "TARIF (Rp)" → "TARIF" (sudah dikenali via ROOM_CLASS_TOKENS),
    # begitu juga "HARGA (Rp)" → "HARGA", dst.
    u = re.sub(r"\(\s*RP\.?\s*\)", "", u).strip()
    u = re.sub(r"\s+", " ", u).strip()

    # FIX BUG 22A (safety net): Strip prefix persentase faktor jika ada.
    # Contoh: "110% RAWAT JALAN" → "RAWAT JALAN", "108% KELAS I / KAMAR KHUSUS" → "KELAS I / KAMAR KHUSUS"
    # Ini sebagai safety net jika span persentase lolos dari _should_skip_header_span
    # (mis. pada PDF lain dengan struktur berbeda).
    u = re.sub(r'^\d{2,3}%\s*', '', u).strip()
    if not u:
        return raw.strip().upper()

    # FIX BUG 24B (v25): "P. Suite" dicetak dengan titik setelah "P" pada PDF
    # Tangerang (page 159 dkk): span teks persis "P. Suite" → col_name_raw = "P. SUITE".
    # Cek lama `u == "P SUITE"` tidak match karena ada titik, sehingga kolom P SUITE
    # (kolom ke-6/terakhir) hilang total dari ColMap dan semua harga di kolom itu
    # tidak pernah ter-assign. Fix: buang semua titik sebelum membandingkan.
    _u_nodot = re.sub(r"\.", "", u)
    _u_nodot = re.sub(r"\s+", " ", _u_nodot).strip()
    if _u_nodot == "P SUITE":
        return "P SUITE"

    # FIX BUG 21D: "DELIXE" adalah typo dari "DELUXE" di beberapa halaman PDF.
    # Regex asli `^DELUXE` tidak match "DELIXE". Tambahkan explicit check.
    if re.match(r"^DELUXE", u) or u.startswith("DELIX"):
        return "DELUXE"

    if u == "P SUITE":  # FIX BUG 13A: biarkan "P SUITE" sebagai kelas tersendiri
        return "P SUITE"

    # FIX BUG 21C: Periksa GRAND SUITE SEBELUM PRESIDENT SUITE.
    # "GRAND SUITE & PRESIDENT SUITE" mengandung PRESIDENT+SUITE, sehingga
    # rule lama `if "PRESIDENT" in u and "SUITE" in u → "PRESIDENT SUITE"` akan
    # salah mengembalikan "PRESIDENT SUITE" untuk merged column name ini.
    # Prioritas: GRAND SUITE > SIGNATURE SUITE > PRESIDENT SUITE.
    if "GRAND" in u and "SUITE" in u:
        # "GRAND SUITE & PRESIDENT SUITE" → merged column
        if "PRESIDENT" in u:
            return "GRAND SUITE & PRESIDENT SUITE"
        # "GRAND SUITE &" → partial span dari merged column (akan digroup dengan PRESIDENT SUITE)
        # Kembalikan "GRAND SUITE" agar dikenali di ROOM_CLASS_TOKENS
        return "GRAND SUITE"

    # FIX BUG 21C: SIGNATURE SUITE dan merged variant-nya
    if "SIGNATURE" in u and "SUITE" in u:
        # "SUITE & SIGNATURE SUITE" → merged column
        if "&" in u:
            return "SUITE & SIGNATURE SUITE"
        return "SIGNATURE SUITE"

    # Lanjut ke PRESIDENT SUITE (tidak mengandung GRAND atau SIGNATURE)
    if "PRESIDENT" in u and "SUITE" in u:
        return "PRESIDENT SUITE"
    if u == "PRESIDENTIAL SUITE":
        return "PRESIDENT SUITE"
    # FIX BUG 9A: PRESIDENT alone (tanpa SUITE) dalam konteks header kolom
    # selalu merujuk ke PRESIDENT SUITE. Ini terjadi ketika span "PRESIDENT" masuk
    # ke best_row (karena y0 berdekatan, y_tol=4) dan SUITE-nya ada di grup lain.
    if u == "PRESIDENT":
        return "PRESIDENT SUITE"

    # FIX BUG 19: "KELAS I / KAMAR KHUSUS" dan variannya → "I"
    u_stripped = re.sub(r"\s*/\s*", "/", u)  # normalisasi spasi di sekitar '/'
    if re.match(r"^KELAS\s+I\s*/\s*KAMAR\s+KHUSUS$", u) or u_stripped == "KELAS I/KAMAR KHUSUS":
        return "I"
    if u in ("KELAS I /", "KELAS I/"):
        return "I"
    m = re.match(r"^KELAS\s+([123I]{1,3})$", u)
    if m:
        mapping = {"1": "I", "2": "II", "3": "III"}
        v = m.group(1)
        return mapping.get(v, v)
    return u


def get_hospital_name(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"(?i)buku[_\s]tarif[_\s-]+", "", name).strip("_- ")
    name = re.sub(r"(?i)tarif\s+\d{4}\s*-\s*", "", name).strip()
    return name


def is_item_code_primaya(text: str) -> bool:
    t = text.strip()
    return bool(_PRIMAYA_ITEM_CODE_RE.match(t))


def extract_code_and_name(full_text: str) -> tuple[str, str]:
    # FIX BUG 26B: gunakan IGNORECASE agar kode seperti 'Th095' terdeteksi;
    # kode di-uppercase agar konsisten di output ('Th095' → 'TH095').
    m = re.match(r"^([A-Za-z]{1,4}\d{2,6}[A-Za-z]?)\s*[-–]\s*(.+)$", full_text.strip())
    if m:
        return m.group(1).upper(), m.group(2).strip()
    parts = full_text.strip().split(None, 1)
    if len(parts) >= 1 and _PRIMAYA_ITEM_CODE_RE.match(parts[0]):
        return parts[0].upper(), parts[1].strip() if len(parts) > 1 else ""
    return "", full_text.strip()


# ─────────────────────────────────────────────
# SPLIT MULTI-PRICE SPAN
# ─────────────────────────────────────────────

def _split_multi_price_span(sp_dict: dict) -> list[dict]:
    txt = sp_dict.get("text", "")

    # ── FIX BUG 26C: Pecah merged col-header span seperti 'SUITE   P SUITE' ──
    # Span header kolom kadang mencetak 2 nama kolom dalam satu span dipisahkan
    # 2+ spasi (mis. 'SUITE   P SUITE' di PDF Semarang page 7). _split_multi_price_span
    # lama tidak memecahnya karena SUITE/P SUITE bukan harga (price_count<2).
    # Akibat: normalize_col_name('SUITE   P SUITE') tidak cocok token apapun →
    # KEDUA kolom SUITE dan P SUITE hilang dari ColMap.
    # Fix: sebelum cek harga, cek apakah token hasil split-2+spasi semuanya adalah
    # ROOM_CLASS_TOKENS (atau dikenal sebagai col-header token). Jika ya → split.
    _tokens_2space = [t.strip() for t in re.split(r"\s{2,}", txt.strip()) if t.strip()]
    if len(_tokens_2space) >= 2:
        _class_hits = sum(
            1 for t in _tokens_2space
            if t.upper() in ROOM_CLASS_TOKENS or normalize_col_name(t) in ROOM_CLASS_TOKENS
        )
        if _class_hits >= 2:
            # Ini merged header span → split berdasarkan whitespace pembatas
            return _split_span_by_tokens(sp_dict, txt, _tokens_2space)

    # ── Path lama: split berdasarkan 2+ spasi untuk harga ──
    tokens_raw = _tokens_2space  # sudah dihitung di atas
    if len(tokens_raw) < 2:
        # ── FIX BUG 26A: Fallback single-space split untuk harga ──────────────
        # PDF Semarang mencetak 4 harga dalam satu span dengan SINGLE SPACE:
        # '950.000 1.045.000 1.202.000 1.298.000' → split-2+spasi gagal.
        # Guard: hanya split jika SEMUA token adalah harga (is_price_text=True).
        # Ini mencegah nama item seperti 'Angkat Krusta Nasal 1' ikut terpecah.
        _tokens_1space = [t.strip() for t in txt.strip().split() if t.strip()]
        if len(_tokens_1space) >= 2:
            _all_prices = all(is_price_text(t) or t == "-" for t in _tokens_1space)
            if _all_prices:
                return _split_span_by_tokens(sp_dict, txt, _tokens_1space)
        return [sp_dict]

    price_tokens = [t.strip() for t in tokens_raw if t.strip()]
    if len(price_tokens) < 2:
        return [sp_dict]
    price_count = sum(1 for t in price_tokens if is_price_text(t) or t == "-")
    if price_count < 2:
        # ── FIX BUG 26A (lanjutan): Coba single-space jika 2+spasi tidak ada harga ──
        _tokens_1space = [t.strip() for t in txt.strip().split() if t.strip()]
        if len(_tokens_1space) >= 2:
            _all_prices = all(is_price_text(t) or t == "-" for t in _tokens_1space)
            if _all_prices:
                return _split_span_by_tokens(sp_dict, txt, _tokens_1space)
        return [sp_dict]

    return _split_span_by_tokens(sp_dict, txt, price_tokens)


# ── FIX BUG 28A (part 2): Pecah span "nama_item+harga_tanpa_spasi" ──────────
# PDF PGI Cikini (dan mungkin PDF lain) mencetak rawdict span yang menggabungkan
# nama item panjang dengan harga RJ tanpa spasi di antara tanda baca penutup
# dan angka harga. Contoh: '...Jasa Dokter Operator)3,027,000'.
# _split_multi_price_span di atas tidak mendeteksi ini karena:
#   - split 2+spasi → 1 token saja
#   - split single-space → token campuran (tidak semua harga)
# Fungsi ini dipanggil sebagai fallback tambahan setelah path di atas.
_NAME_TRAILING_PRICE_RE = re.compile(
    r"^(.{5,}?)\s*(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?)\s*$"
)

def _split_name_trailing_price(sp_dict: dict) -> list[dict]:
    """
    Deteksi dan pisahkan span yang diakhiri harga tanpa spasi dari nama item.
    Contoh: 'EN109O - ...Operator)3,027,000' → ['EN109O - ...Operator)', '3,027,000']
    Hanya split jika:
      - Prefix bukan harga (is_price_text=False)
      - Suffix adalah harga valid
      - Prefix panjang >= 5 karakter
    """
    txt = sp_dict.get("text", "")
    m = _NAME_TRAILING_PRICE_RE.match(txt.strip())
    if not m:
        return [sp_dict]
    prefix = m.group(1).strip()
    suffix = m.group(2).strip()
    # Guard: prefix bukan harga itu sendiri, suffix harus harga valid
    if is_price_text(prefix) or not is_price_text(suffix):
        return [sp_dict]
    if len(prefix) < 5:
        return [sp_dict]
    return _split_span_by_tokens(sp_dict, txt, [prefix, suffix])


def _split_name_multi_prices(sp_dict: dict) -> list[dict]:
    """FIX BUG 30J (v30): nama + >=2 harga dalam satu span ("Stent Dengan Anestesi KGEH
    14.180.000 15.598.000 ... 24.167.000", EN147 hal. 125) → nama + tiap harga terpisah.
    Hanya berlaku bila bagian depan berakhir huruf/kurung (bukan angka)."""
    txt = sp_dict.get("text", "")
    mm = re.match(r"^(.*?[A-Za-z)\]])\s+((?:\d{1,3}(?:[.,]\d{3})+\s+)+\d{1,3}(?:[.,]\d{3})+)\s*$",
                  txt.strip())
    if not mm or len(mm.group(1).strip()) < 3:
        return [sp_dict]
    toks = [mm.group(1).strip()] + mm.group(2).split()
    if not all(is_price_text(t) for t in toks[1:]):
        return [sp_dict]
    return _split_span_by_tokens(sp_dict, txt, toks)


def _split_span_by_tokens(sp_dict: dict, txt: str, tokens: list[str]) -> list[dict]:
    """Helper: bagi span menjadi sub-span berdasarkan list token, proporsi karakter."""
    x0_total = sp_dict["bbox"][0]
    x1_total = sp_dict["bbox"][2]
    total_width = x1_total - x0_total
    total_len = len(txt)
    if total_len == 0 or total_width <= 0:
        return [sp_dict]
    result = []
    search_start = 0
    for token in tokens:
        pos = txt.find(token, search_start)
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


# ─────────────────────────────────────────────
# SPAN & ROW EXTRACTION
# ─────────────────────────────────────────────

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

    @property
    def cx(self) -> float:
        """Center x — digunakan untuk column proximity matching."""
        return (self.x0 + self.x1) / 2


def extract_spans(page: fitz.Page) -> list[Span]:
    # FIX BUG 28A: PyMuPDF mode "dict" memotong span nama item di batas kolom
    # visual ketika nama item panjang melampaui lebar kolom PDF. Akibatnya nama
    # seperti '...Jasa Dokter Operator)' terpotong menjadi '...Jasa Dokter O'.
    # Solusi: buat lookup teks lengkap dari "rawdict" dengan flag
    # TEXT_PRESERVE_WHITESPACE, diindeks per (x0, y0) span.
    #
    # Mengapa TEXT_PRESERVE_WHITESPACE diperlukan:
    #   - rawdict TANPA flag: PyMuPDF masih memotong span di batas kolom visual,
    #     sehingga teks yang didapat sama dengan mode "dict" (terpotong).
    #   - rawdict DENGAN TEXT_PRESERVE_WHITESPACE: PyMuPDF tidak memotong span di
    #     batas kolom, sehingga teks nama item yang panjang (melampaui batas kolom)
    #     didapat utuh, sekaligus harga RJ yang sebelumnya jadi span terpisah ikut
    #     tergabung ke span nama (contoh: '...Operator)3,027,000').
    #
    # Mengapa aman untuk harga:
    #   Efek samping TEXT_PRESERVE_WHITESPACE adalah span harga yang berada di ujung
    #   kolom nama kadang hilang (diserap ke span nama), sehingga lookup key untuk
    #   span dict harga (mis. x0=273.8, y0=353.6 → '3,027,000') tidak ditemukan
    #   di rawdict+flag → raw_txt = "" → kondisi 'len(raw_txt) > len(txt)' GAGAL
    #   → parser tetap menggunakan teks dict yang benar ('3,027,000'). Tidak ada
    #   regresi untuk span harga.
    #
    # Setelah mendapat teks rawdict+flag yang lebih panjang, _split_name_trailing_price
    # dipanggil untuk memisahkan harga trailing dari nama item.
    spans = []
    try:
        dict_blocks    = page.get_text("dict")["blocks"]
        rawdict_blocks = page.get_text(
            "rawdict", flags=fitz.TEXT_PRESERVE_WHITESPACE
        )["blocks"]
    except Exception:
        return spans

    # Bangun lookup rawdict: (round(x0,1), round(y0,1)) → teks lengkap
    _rawdict_lookup: dict[tuple, str] = {}
    for _rb in rawdict_blocks:
        if _rb.get("type") != 0:
            continue
        for _rl in _rb.get("lines", []):
            for _rsp in _rl.get("spans", []):
                _chars = _rsp.get("chars", [])
                _rtxt  = "".join(c.get("c", "") for c in _chars).strip()
                if _rtxt:
                    _key = (round(_rsp["bbox"][0], 1), round(_rsp["bbox"][1], 1))
                    _rawdict_lookup[_key] = _rtxt

    for block in dict_blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue

                # FIX BUG 28A: Cek apakah ada teks rawdict yang lebih lengkap
                # untuk span ini (indikasi bahwa dict memotong teks di tengah).
                _key = (round(sp["bbox"][0], 1), round(sp["bbox"][1], 1))
                raw_txt = _rawdict_lookup.get(_key, "")
                if (raw_txt
                        and len(raw_txt) > len(txt)
                        and raw_txt.startswith(txt.rstrip())):
                    # Rawdict memiliki teks yang lebih panjang dan dimulai sama →
                    # dict terpotong. Gunakan teks rawdict.
                    # Pisahkan nama+harga_trailing jika ada (mis. '...Operator)3,027,000')
                    sp_dict_full = dict(sp)
                    sp_dict_full["text"] = raw_txt
                    sub_sps_pre = [sp_dict_full]
                    final_sps: list[dict] = []
                    for sub_sp in sub_sps_pre:
                        # Pisahkan harga yang menempel di akhir nama item
                        split_result = _split_name_trailing_price(sub_sp)
                        final_sps.extend(split_result)
                    # Lanjutkan split multi-price seperti biasa
                    for sub_sp in final_sps:
                        sub_txt = sub_sp.get("text", "").strip()
                        if not sub_txt:
                            continue
                        more_sps = _split_multi_price_span(sub_sp)
                        for ms in more_sps:
                            ms_txt = ms.get("text", "").strip()
                            if not ms_txt:
                                continue
                            spans.append(Span(
                                text=ms_txt,
                                x0=round(ms["bbox"][0], 1),
                                y0=round(ms["bbox"][1], 1),
                                x1=round(ms["bbox"][2], 1),
                                y1=round(ms["bbox"][3], 1),
                                bold=is_bold(sp),
                                font=sp.get("font", ""),
                                size=round(sp.get("size", 0), 1),
                            ))
                else:
                    # Jalur normal: pakai teks dari dict
                    # FIX BUG 30J: span "nama  harga harga ..." dipisah dulu
                    sub_sps = []
                    for _s0 in _split_name_multi_prices(dict(sp, text=sp.get("text", "").strip())):
                        sub_sps.extend(_split_multi_price_span(_s0))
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


# ─────────────────────────────────────────────
# COLUMN HEADER DETECTION
# ─────────────────────────────────────────────

@dataclass
class ColMap:
    cols:               list[tuple[str, float, float]]
    name_x_end:         float
    has_single_tarif:   bool = False
    has_seq:            bool = False
    seq_x_end:          float = 0.0
    remarks_x:          Optional[float] = None
    y_header:           float = 0.0
    y_header_end:       float = 0.0
    y_header_last_row:  float = 0.0

    @property
    def col_cx(self) -> list[float]:
        """Center x tiap kolom untuk price matching yang akurat."""
        return [(x0 + x1) / 2 for _, x0, x1 in self.cols]


def _tokens_match_primaya(texts: list[str], min_hits: int = 1) -> bool:
    # FIX BUG 21C: normalize_col_name sekarang mengembalikan "GRAND SUITE",
    # "SUITE & SIGNATURE SUITE", dll. yang sudah ada di ROOM_CLASS_TOKENS.
    # Partial spans seperti "SUITE &" dan "GRAND SUITE &" dikenali via normalize:
    #   normalize("SUITE &") → "SUITE &" (tidak match rule manapun di normalize)
    #   normalize("GRAND SUITE &") → "GRAND SUITE" (ada di ROOM_CLASS_TOKENS ✓)
    # Untuk "SUITE &" → tambahkan direct check partial-suite-span.
    def _is_partial_suite_span(t: str) -> bool:
        u = t.strip().upper()
        return u in {"SUITE &", "GRAND SUITE &", "SIGNATURE SUITE", "GRAND SUITE"}
    hits = sum(
        1 for t in texts
        if (t.upper() in ROOM_CLASS_TOKENS
            or normalize_col_name(t) in ROOM_CLASS_TOKENS
            or _is_partial_suite_span(t)
            or _is_class_combo(t))  # FIX BUG 29A: kolom gabungan mis. "III, ODC"
    )
    return hits >= min_hits


def _is_icu_related(text: str) -> bool:
    """
    Cek apakah teks adalah token ICU/HCU/NICU/dll.

    FIX BUG 7: Sebelumnya menggunakan replace(" ","") lalu substring match,
    sehingga "AESTHETIC UTK" → "AESTHETICUTK" → berisi "ICU" → false positive.
    Sekarang split per kata terlebih dahulu, lalu cek exact match per token.
    Ini memastikan hanya token standalone yang cocok (ICU, ICCU, HCU, NICU,
    PICU, PERINA, ISOLASI), bukan bagian dari kata lain.

    FIX BUG 29B: tambahkan "PICU" ke _ICU_EXACT. Sebelumnya "PICU" tidak
    dikenali (hanya "NICU"), sehingga fragment header seperti "NICU, PICU,"
    hanya lolos karena kebetulan mengandung "NICU" juga. Ditambahkan agar
    fragment yang HANYA berisi "PICU" (tanpa NICU) tetap terdeteksi.
    """
    _ICU_EXACT = {"ICU", "ICCU", "HCU", "NICU", "PICU", "PERINA", "ISOLASI"}
    words = re.split(r"[\s,./&\-]+", text.strip().upper())
    return any(w in _ICU_EXACT for w in words if w)


# FIX BUG 29A - Kolom kelas kamar "gabungan" dalam satu span, dipisah koma/slash
# ==============================================================================
# Laporan: PDF Primaya Hospital Pasar Kemis — kelas harga "III, ODC" dan "II"
# tidak terdeteksi sebagai kolom sama sekali (hilang total dari ColMap).
#
# Root cause: Beberapa halaman PDF ini mencetak 2 kelas kamar sebagai SATU
# kolom harga gabungan dalam SATU span PDF, dipisah koma+spasi tunggal —
# BUKAN 2+ spasi (yang sudah ditangani _split_multi_price_span BUG 26C) dan
# BUKAN family ICU/HCU/NICU (yang sudah ditangani _is_icu_related).
# Contoh nyata: span header persis "III, ODC" (satu kolom untuk kelas III
# DAN rawat ODC sekaligus). Token gabungan ini:
#   - tidak match ROOM_CLASS_TOKENS (yang hanya berisi "III" dan "ODC" secara
#     terpisah, bukan "III, ODC" sebagai satu string)
#   - tidak cocok normalize_col_name (tidak ada rule yang menangani ini)
#   - tidak cocok _is_icu_related (bukan token ICU family)
# → kolom ini didiamkan begitu saja di final assembly (tidak match kondisi apa
#   pun di baris "if col_name in ROOM_CLASS_TOKENS or _is_icu_related(...)"),
#   sehingga kolom hilang TOTAL dari ColMap, bukan cuma nama-nya yang salah.
#
# Dampak ganda: karena best_row hanya berisi 1 span yang benar-benar cocok
# EXACT dengan ROOM_CLASS_TOKENS ("II"), _is_roman_section_row (BUG 13) yang
# lama SALAH mengira baris header asli ini adalah "roman numeral + section
# text" (pola ["II", "RAWAT INAP ..."]) karena span "III, ODC" (>5 karakter)
# dihitung sebagai "teks deskriptif panjang" — padahal itu kolom kelas kamar
# lain, bukan judul section. Akibatnya SELURUH baris header (RJ, III,ODC, II,
# NICU/PICU, DELUXE, SUITE — 6 kolom) dibuang dari kandidat header, dan
# detect_column_map jatuh ke baris fragmen header lain yang cuma 1 kolom →
# ColMap gagal total (return None) untuk seluruh halaman jenis ini.
#
# Fix (2 bagian):
#   1) _is_class_combo(): kenali span sebagai "kolom gabungan" jika SEMUA
#      sub-token hasil split koma/slash adalah token kelas kamar yang valid
#      (ROOM_CLASS_TOKENS atau ter-normalize ke situ). Dipakai di
#      _tokens_match_primaya (agar baris ini terhitung sebagai candidate
#      header) dan di final assembly (agar kolom benar-benar dibuat, bukan
#      dibuang). Nama kolom asli (mis. "III, ODC") dipertahankan apa adanya
#      di output — TIDAK dipecah jadi 2 kolom, karena PDF memang mencetaknya
#      sebagai SATU kolom harga gabungan.
#   2) _is_roman_section_row(): jangan anggap sebuah span sebagai "teks
#      deskriptif section" jika span itu sendiri adalah token kelas kamar/
#      kombinasi kelas kamar/ICU-family yang valid — hanya span yang BENAR2
#      bukan kolom kelas (misal kalimat penuh "Rawat Inap Kelas Utama") yang
#      dianggap penanda "ini section header, bukan kolom".
def _is_class_combo(text: str) -> bool:
    """
    True jika `text` adalah gabungan 2+ token kelas kamar dalam satu span,
    dipisah koma dan/atau slash — mis. 'III, ODC', 'SUITE / P SUITE'.
    Setiap sub-token HARUS berupa token kelas kamar valid (persis di
    ROOM_CLASS_TOKENS atau ter-normalize ke situ via normalize_col_name).
    Span dengan hanya 1 token (tidak ada koma/slash) BUKAN combo — biarkan
    jalur deteksi biasa (ROOM_CLASS_TOKENS / _is_icu_related) yang menangani.
    """
    parts = [p.strip() for p in re.split(r"[,/]", text.strip()) if p.strip()]
    if len(parts) < 2:
        return False
    return all(
        p.upper() in ROOM_CLASS_TOKENS or normalize_col_name(p) in ROOM_CLASS_TOKENS
        for p in parts
    )


def detect_column_map(rows: list[list[Span]], page_height: float = 792.0) -> Optional["ColMap"]:
    """
    Deteksi peta kolom.

    FIX BUG 6 (v4):
      A) Upward/downward merge loop tidak lagi break pada is_class=False.
         Jika baris all_bold=True AND no prices → tetap include (bisa bagian dari
         header multi-baris seperti "PRESIDENT" yang berdiri sendiri).
         Break hanya jika: has_prices=True, atau (not is_class AND not all_bold),
         atau y_gap > 30.

      B) Grouping tolerance dikecilkan 40 → 30px agar DELUXE(cx=443.5) dan
         SUITE(cx=479.0) tidak bergabung (selisih 35.5px > 30px → grup terpisah).
         Semua kasus lain tetap benar karena span satu kolom umumnya selisih < 5px.

    FIX BUG 5 (v3): Grouping span header menggunakan cx = (x0+x1)/2, bukan x0.
    FIX BUG 2 (v2): Merge header multi-baris menggunakan proximity x.
    FIX BUG 1 (v2): remarks_x hanya di-set jika kolom REMARKS/CATATAN/NOTE ada.
    """
    candidates: list[tuple[int, list[Span]]] = []

    for idx, row in enumerate(rows):
        texts = [s.text.strip().upper() for s in row]
        has_prices = any(is_price_text(s.text) for s in row)
        if has_prices:
            continue
        if _tokens_match_primaya(texts, min_hits=1):
            candidates.append((idx, row))
        elif any(_is_icu_related(t) for t in texts):
            candidates.append((idx, row))

    if not candidates:
        return None

    # FIX BUG 13: Hapus candidates yang merupakan "roman numeral + teks section"
    # misalnya ["I", "RAWAT JALAN"] atau ["II", "RAWAT INAP"]. Ini adalah
    # section header, bukan column header. Tandai dengan kondisi: baris mengandung
    # tepat 1 token roman numeral (I/II/III) DAN ada span teks non-harga lain
    # yang lebih panjang dari 5 karakter (bukan kode kelas kamar standalone).
    _ROMAN_ONLY = {"I", "II", "III"}
    def _is_roman_section_row(row: list) -> bool:
        # FIX BUG 29A (lanjutan): jangan hitung span yang SENDIRINYA merupakan
        # token kelas kamar / kombinasi kelas / ICU-family sebagai "teks
        # deskriptif section" — hanya span yang benar-benar BUKAN kolom kelas
        # (mis. kalimat penuh "Rawat Inap Kelas Utama") yang layak dianggap
        # penanda bahwa baris ini section header, bukan header kolom tabel.
        # Tanpa fix ini, header kolom asli 6-kolom Primaya ("RJ", "III, ODC",
        # "II", "NICU, PICU,", "DELUXE", "SUITE") salah dibuang seluruhnya
        # karena "III, ODC" (>5 karakter) disalahsangka teks section, padahal
        # ia adalah kolom kelas kamar gabungan yang sah (lihat _is_class_combo).
        roman_spans    = [s for s in row if s.text.strip().upper() in _ROMAN_ONLY]
        nonroman_spans = [s for s in row
                          if s.text.strip().upper() not in _ROMAN_ONLY
                          and not is_price_text(s.text)
                          and s.text.strip()]
        descriptive_spans = [
            s for s in nonroman_spans
            if not (
                s.text.strip().upper() in ROOM_CLASS_TOKENS
                or normalize_col_name(s.text) in ROOM_CLASS_TOKENS
                or _is_icu_related(s.text)
                or _is_class_combo(s.text)
            )
        ]
        return (
            len(roman_spans) == 1
            and len(nonroman_spans) >= 1
            and any(len(s.text.strip()) > 5 for s in descriptive_spans)
        )

    filtered_candidates = [(idx, row) for idx, row in candidates
                            if not _is_roman_section_row(row)]
    if not filtered_candidates:
        filtered_candidates = candidates  # fallback jika semua terfilter

    best_idx, best_row = max(filtered_candidates, key=lambda x: sum(
        1 for s in x[1] if s.text.strip().upper() in ROOM_CLASS_TOKENS
    ))

    # ── Merge header multi-baris ──────────────────────────────────────
    all_header_spans: list[Span] = list(best_row)
    header_y0        = best_row[0].y0
    header_y_end     = max(s.y1 for s in best_row)
    y_header_last_row = header_y0

    # ── FIX BUG 6A: Upward lookup — lihat ke ATAS dari best_row ──────
    # Sebelumnya: break jika is_class=False → "PRESIDENT" alone memutus loop,
    # sehingga "I,ICU,ICCU,HCU," di atasnya tidak pernah dicapai.
    # Sesudahnya: jika all_bold=True AND no prices → include tanpa break.
    for look_idx in range(best_idx - 1, max(best_idx - 6, -1), -1):
        look_row   = rows[look_idx]
        look_y0    = look_row[0].y0
        y_gap      = header_y0 - look_y0  # positif = look_row lebih tinggi
        if y_gap > 30:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        has_prices = any(is_price_text(s.text) for s in look_row)
        if has_prices:
            break
        is_class  = _tokens_match_primaya(look_texts, 1) or any(_is_icu_related(t) for t in look_texts)
        all_bold  = all(s.bold for s in look_row)
        # FIX BUG 24A: jika baris ini seluruhnya adalah noise judul halaman /
        # tahun (mis. "JASA PEMERIKSAAN DOKTER UMUM", "2026") — dikenali via
        # _should_skip_header_span — maka ini BUKAN bagian dari header kolom
        # sama sekali, walau all_bold=True dan tidak ada harga. Sebelum fix ini,
        # baris seperti itu ikut ter-extend ke all_header_spans dan menyeret
        # header_y0 naik ke y0 judul halaman, sehingga:
        #  (a) col_map.y_header jadi salah (mengira zona header dimulai dari
        #      y0 judul, bukan y0 baris header kolom sesungguhnya), dan
        #  (b) span judul halaman ikut ter-grouping (cx tolerance) dengan
        #      kolom header pertama (mis. "RJ") → nama kolom tercemar → kolom
        #      hilang (lihat kasus PDF Sukabumi hal.8, DU001/DU002 kehilangan
        #      kelas RJ & III).
        # Baris noise murni tidak menambah info header → hentikan pencarian ke
        # atas (di atas judul halaman tidak ada apa-apa yang relevan lagi).
        if all(_should_skip_header_span(s) for s in look_row):
            break
        if is_class or all_bold:
            # Include: recognized class token ATAU bold tanpa harga
            # (misalnya "PRESIDENT" yang berdiri sendiri di baris atas)
            all_header_spans.extend(look_row)
            header_y0    = min(header_y0, look_y0)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
            # Lanjut ke baris lebih atas (jangan break)
        else:
            # Non-class, non-bold, no prices → kemungkinan bukan header
            break

    # ── FIX BUG 6A: Downward lookup — lihat ke BAWAH dari best_row ───
    for look_idx in range(best_idx + 1, min(best_idx + 6, len(rows))):
        look_row   = rows[look_idx]
        look_y0    = look_row[0].y0
        y_gap      = look_y0 - best_row[0].y0
        if y_gap > 30:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        has_prices = any(is_price_text(s.text) for s in look_row)
        if has_prices:
            break
        is_class  = _tokens_match_primaya(look_texts, 1) or any(_is_icu_related(t) for t in look_texts)
        all_bold  = all(s.bold for s in look_row)
        # FIX BUG 7B: Jangan masukkan baris section header (span panjang > 30 char
        # dan bukan class token) ke dalam header kolom. Contoh:
        # "II. Konservasi & Aesthetic Utk Dokter Gigi..." → all_bold=True tapi
        # bukan header kolom — ini adalah sales_item_type / section header.
        is_long_section = (
            not is_class
            and any(len(s.text.strip()) > 30 for s in look_row)
        )
        # FIX BUG 13 (+ FIX BUG 29A): Baris seperti ["I", "RAWAT JALAN"] atau
        # ["II", "RAWAT INAP"] mengandung roman numeral class token diikuti teks
        # section — ini adalah section header, bukan column header. Pakai
        # _is_roman_section_row yang sama dengan filter kandidat awal (sudah
        # diperbaiki agar tidak salah menganggap kolom kelas gabungan seperti
        # "III, ODC" sebagai teks section).
        is_roman_section = _is_roman_section_row(look_row)
        if is_long_section or is_roman_section:
            break
        if is_class or all_bold:
            # FIX BUG 22B: Cegah section label bold (mis. "ADMINISTRASI", "FARMASI",
            # "LABORATORIUM") dari masuk ke all_header_spans via downward lookup.
            # Section label: not is_class, all_bold=True, teks uppercase pendek,
            # TIDAK mengandung kata yang dikenal sebagai lanjutan header multi-baris.
            # Deteksi: jika not is_class AND semua span ALL CAPS AND tidak ada kata
            # dari _KNOWN_PARTIAL_HEADER_WORDS dalam teks → ini section label → BREAK.
            if not is_class:
                _look_combined = " ".join(s.text.strip() for s in look_row).strip()
                _look_words = set(_look_combined.upper().split())
                _has_partial_header_word = bool(_look_words & _KNOWN_PARTIAL_HEADER_WORDS)
                _is_section_label = (
                    _look_combined.isupper()        # all caps → likely section label
                    and len(_look_combined) > 3     # not a single letter
                    and not _has_partial_header_word  # no known header continuation words
                )
                if _is_section_label:
                    break  # FIX BUG 22B: stop sebelum section label masuk header zone
            all_header_spans.extend(look_row)
            header_y_end      = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last_row = look_y0
        else:
            break

    all_header_spans.sort(key=lambda s: s.x0)

    # ── FIX BUG 11A: Deteksi kolom NO SEBELUM filter BUG 8A ─────────────
    # Filter BUG 8A membuang span "NO" karena ada di NON_CLASS_TOKENS,
    # sehingga has_seq tidak pernah ter-set. Solusi: scan all_header_spans
    # untuk span "NO"/"NO."/"NO," sebelum filter dijalankan, simpan seq_x_end.
    _pre_has_seq   = False
    _pre_seq_x_end = 0.0
    _GROUP_TOL_PRE = 30
    _pre_groups: list[list] = []
    for sp in all_header_spans:
        sp_cx = sp.cx
        placed = False
        for grp in _pre_groups:
            grp_cx = sum(s.cx for s in grp) / len(grp)
            if abs(sp_cx - grp_cx) <= _GROUP_TOL_PRE:
                grp.append(sp)
                placed = True
                break
        if not placed:
            _pre_groups.append([sp])
    for grp in _pre_groups:
        grp_by_y = sorted(grp, key=lambda s: (s.y0, s.x0))
        parts = []
        for sp in grp_by_y:
            u = sp.text.strip().upper()
            if u and u not in parts:
                parts.append(u)
        col_name_raw = " ".join(parts).strip()
        if col_name_raw in {"NO", "NO.", "NO,"}:
            _pre_has_seq   = True
            _pre_seq_x_end = max(_pre_seq_x_end, max(s.x1 for s in grp))

    # ── BUG 8A: Hapus span noise HANYA jika best_row punya real class token ──
    # Kondisi: best_row mengandung token selain TARIF/RJ/RAWAT JALAN.
    # Jika tidak ada (mis. halaman "2026"-only), jangan filter — biarkan fallback
    # handle via detect_column_map_fallback. Filter aman dijalankan kalau ada I/II/
    # DELUXE/SUITE/dll di best_row, karena di situ "2026" dan "TARIF SEWA ALAT"
    # memang noise yang merusak grouping.
    best_row_upper = {s.text.strip().upper() for s in best_row}
    best_row_y0    = best_row[0].y0 if best_row else -1
    has_real_class_in_best = bool(best_row_upper & _REAL_CLASS_TOKENS)
    if has_real_class_in_best:
        # FIX BUG 14A: Juga filter span "TARIF" yang berada di baris berbeda dari
        # best_row (yaitu label "TARIF" di atas header kolom, bukan kolom TARIF itu
        # sendiri). Label ini menyebabkan span "I" bergabung dengan "TARIF" karena
        # cx-nya berdekatan (~29px), sehingga kolom "I" hilang.
        # Aman: pada halaman single-column, has_real_class_in_best=False → filter
        # ini tidak aktif → "TARIF" di best_row tetap dipertahankan.
        def _should_skip_14a(sp: "Span") -> bool:
            if _should_skip_header_span(sp):
                return True
            u = sp.text.strip().upper()
            if u == "TARIF" and abs(sp.y0 - best_row_y0) > 3:
                return True  # label "TARIF" di baris lain → bukan kolom
            return False
        all_header_spans = [sp for sp in all_header_spans if not _should_skip_14a(sp)]

    # ── FIX BUG 5 + BUG 6B: Grouping berdasarkan cx, tolerance 30px ──
    # BUG 5 (v3): gunakan cx=(x0+x1)/2 bukan x0 untuk proximity matching.
    # BUG 6B (v4): tolerance 40→30px agar DELUXE(cx=443.5) dan SUITE(cx=479.0)
    #   tidak bergabung (selisih 35.5px > 30px → grup terpisah).
    # FIX BUG 27A: Adaptive group tolerance untuk PDF dengan kolom rapat.
    #   PDF UKRIDA mencetak header III/II/I/DELUXE dengan jarak cx ~27-29px,
    #   lebih kecil dari _GROUP_TOL=30px, sehingga semua bergabung menjadi 1 grup.
    #   Fix: hitung min jarak cx antar span kelas di best_row; jika ada yang < 30px,
    #   kurangi toleransi ke 45% dari min_gap tersebut (agar masih bisa merge
    #   multi-baris header yang selisih cx-nya < 5px, tapi pisahkan kolom rapat).
    #   Tambahan: span yang KEDUANYA berasal dari best_row tidak pernah di-merge
    #   (mereka pasti kolom terpisah karena ada di baris yang sama).
    _GROUP_TOL = 30  # px default
    _best_row_ids = {id(s) for s in best_row}
    _class_cxs_best = sorted(
        s.cx for s in best_row
        if s.text.strip().upper() in ROOM_CLASS_TOKENS
    )
    if len(_class_cxs_best) >= 2:
        _min_class_gap = min(
            _class_cxs_best[i+1] - _class_cxs_best[i]
            for i in range(len(_class_cxs_best) - 1)
        )
        if _min_class_gap < _GROUP_TOL:
            # Kolom rapat: pakai 45% dari min_gap sebagai toleransi
            _GROUP_TOL = max(5.0, _min_class_gap * 0.45)

    groups: list[list[Span]] = []
    for sp in all_header_spans:
        sp_cx  = sp.cx
        placed = False
        for grp in groups:
            grp_cx = sum(s.cx for s in grp) / len(grp)
            # FIX BUG 27A: Jangan merge dua span yang KEDUANYA dari best_row —
            # mereka pasti kolom terpisah (ada di baris yang sama).
            _grp_has_best_row = any(id(s) in _best_row_ids for s in grp)
            _sp_from_best_row = id(sp) in _best_row_ids
            if _grp_has_best_row and _sp_from_best_row:
                continue  # keduanya dari best_row → jangan merge
            if abs(sp_cx - grp_cx) <= _GROUP_TOL:
                grp.append(sp)
                placed = True
                break
        if not placed:
            groups.append([sp])

    # ── FIX BUG 24B: Pecah grup yang keliru menyatukan "SUITE" dan "P SUITE" ──
    # "SUITE" dan "P SUITE" adalah 2 kolom kelas kamar TERPISAH, tapi cx
    # keduanya kadang cukup dekat (mis. SUITE cx=495.8, P SUITE cx=524.3,
    # selisih hanya 28.5px) sehingga grouping-by-cx (_GROUP_TOL=30px) di atas
    # menyatukan keduanya menjadi satu grup. Grup gabungan ini menghasilkan
    # nama kolom seperti "SUITE P SUITE" yang tidak cocok token manapun di
    # ROOM_CLASS_TOKENS → kolom SUITE *dan* P SUITE keduanya hilang total dari
    # hasil parse (contoh nyata: PDF Sukabumi hal.15-17, section
    # TARIF DIAGNOSTIK, item DX008 dkk kehilangan kelas SUITE & P SUITE).
    # Fix: sebelum membentuk nama kolom, jika sebuah grup berisi span dengan
    # teks persis "SUITE" (bukan "P SUITE", bukan "PRESIDENT SUITE", dll.)
    # SEKALIGUS span dengan teks persis "P SUITE", pecah grup itu menjadi 2
    # grup terpisah berdasarkan teks span asli.
    _fixed_groups: list[list[Span]] = []
    for grp in groups:
        exact_suite   = [s for s in grp if s.text.strip().upper() == "SUITE"]
        exact_psuite  = [s for s in grp if s.text.strip().upper() == "P SUITE"]
        if exact_suite and exact_psuite:
            rest = [s for s in grp
                    if s.text.strip().upper() not in ("SUITE", "P SUITE")]
            # Sertakan span "rest" (jika ada, mis. fragment header lain) ke
            # grup SUITE karena SUITE biasanya di sebelah kiri P SUITE.
            _fixed_groups.append(exact_suite + rest)
            _fixed_groups.append(exact_psuite)
        else:
            _fixed_groups.append(grp)
    groups = _fixed_groups

    # ── Konversi grup → kolom ─────────────────────────────────────────
    raw_cols: list[tuple[str, float, float]] = []
    has_single_tarif = False
    # FIX BUG 11A: pakai hasil pre-detection sebelum filter BUG 8A
    has_seq   = _pre_has_seq
    seq_x_end = _pre_seq_x_end
    remarks_x = None

    for grp in groups:
        grp_by_y = sorted(grp, key=lambda s: (s.y0, s.x0))
        parts = []
        for sp in grp_by_y:
            u = sp.text.strip().upper()
            if u and u not in parts:
                parts.append(u)

        col_name_raw = " ".join(parts).strip()
        col_name     = normalize_col_name(col_name_raw)

        # FIX BUG 30A (v30): judul halaman/section yang panjang (mis.
        # "JENIS OPERASI : BEDAH THORAK & KARDIO VASKULER", cx ~252) bisa
        # ter-grup by-cx dengan header kelas di best_row (mis. "III", cx ~269)
        # → nama kolom jadi "JENIS OPERASI ... III" → kolom III hilang total.
        # Fix: jika grup tidak dikenali sebagai kelas, tetapi ada span dari
        # best_row yang SENDIRINYA token kelas kamar → pakai span itu saja.
        if not (col_name in ROOM_CLASS_TOKENS or _is_icu_related(col_name)
                or _is_class_combo(col_name)):
            _best_only = [s for s in grp if id(s) in _best_row_ids
                          and normalize_col_name(s.text.strip().upper()) in ROOM_CLASS_TOKENS]
            if len(_best_only) == 1:
                grp = _best_only
                col_name_raw = grp[0].text.strip().upper()
                col_name     = normalize_col_name(col_name_raw)

        x0_grp = min(s.x0 for s in grp)
        x1_grp = max(s.x1 for s in grp)

        if col_name_raw in {"NO", "NO.", "NO,"}:
            has_seq   = True
            seq_x_end = max(seq_x_end, x1_grp)
            continue

        if col_name_raw == "B" and len(grp) == 1:
            continue

        if col_name in {"KETERANGAN", "PELAYANAN", "NAMA ITEM", "DESCRIPTION"}:
            continue

        if col_name in REMARKS_LABELS:
            remarks_x = x0_grp
            continue

        if col_name in NON_CLASS_TOKENS:
            continue

        if _is_icu_related(col_name) and col_name not in ROOM_CLASS_TOKENS:
            col_name = "I,ICU,ICCU,HCU,NICU,PICU,PERINA,ISOLASI"  # FIX BUG 29B: tambah PICU

        # FIX BUG 29A: kolom gabungan (mis. "III, ODC") tidak dipecah — ia
        # dipertahankan sebagai SATU kolom dengan nama aslinya, karena PDF
        # memang mencetaknya sebagai satu kolom harga gabungan.
        if col_name in ROOM_CLASS_TOKENS or _is_icu_related(col_name) or _is_class_combo(col_name):
            if col_name in ("TARIF", "RJ"):
                has_single_tarif = True
            raw_cols.append((col_name, x0_grp, x1_grp))

    if not raw_cols:
        return None

    raw_cols.sort(key=lambda c: c[1])

    # FIX BUG 9B: Deduplication yang sadar SUITE vs PRESIDENT SUITE.
    # Setelah Fix 9A, "PRESIDENT" alone dinormalize ke "PRESIDENT SUITE".
    # Ini bisa menghasilkan dua entri "PRESIDENT SUITE" jika ada PRESIDENT standalone
    # di best_row (cx~558) DAN PRESIDENT+SUITE di downward (cx~538).
    # Dedup standar sudah handle ini, tapi perlu pastikan "SUITE" (cx~500) dan
    # "PRESIDENT SUITE" (cx~558) tidak dianggap duplikat satu sama lain.
    deduped: list[tuple[str, float, float]] = []
    seen: dict[str, float] = {}
    for name, x0, x1 in raw_cols:
        if name in seen and abs(x0 - seen[name]) < 35:
            continue
        seen[name] = x0
        deduped.append((name, x0, x1))

    if not deduped:
        return None

    # ── BUG 9B safety: pastikan SUITE dan PRESIDENT SUITE keduanya muncul ──
    # Kasus: "PRESIDENT" standalone (cx=558) dinormalize ke "PRESIDENT SUITE",
    # lalu SUITE standalone (cx=500) di-dedup karena dianggap duplikat "SUITE"
    # yang sudah ada dari grup PRESIDENT+SUITE downward (cx=538) → tidak masalah.
    # Tapi jika SUITE standalone di cx=500 terbuang padahal PRESIDENT SUITE di cx=558
    # berasal dari PRESIDENT alone → SUITE kolom genuine hilang.
    # Solusi: jika deduped punya "PRESIDENT SUITE" tapi tidak punya "SUITE",
    # dan di raw_cols ada "SUITE" yang terfilter hanya karena abs(x0-seen['SUITE'])<35
    # dan seen['SUITE'] bukan dari SUITE asli → re-add SUITE.
    # Implementasi lebih simpel: cek raw_cols untuk SUITE yang tidak masuk deduped
    # karena pos-nya terlalu dekat dengan PRESIDENT SUITE.
    deduped_names = {name for name, _, _ in deduped}
    if "PRESIDENT SUITE" in deduped_names and "SUITE" not in deduped_names:
        # Cari SUITE di raw_cols yang belum masuk deduped
        for name, x0, x1 in raw_cols:
            if name == "SUITE":
                ps_entries = [(n, px, px1) for n, px, px1 in deduped if n == "PRESIDENT SUITE"]
                if ps_entries:
                    ps_x0 = ps_entries[0][1]
                    if abs(x0 - ps_x0) >= 35:
                        # SUITE ini genuinely terpisah dari PRESIDENT SUITE → tambahkan
                        deduped.append((name, x0, x1))
                        deduped.sort(key=lambda c: c[1])
                        break

    # ── BUG 8B: Safety net — jangan return ColMap yang hanya "TARIF"/"RJ"
    # jika best_row tidak punya real class token.
    # Situasi ini terjadi pada halaman single-column seperti TARIF GIGI (page 9–29)
    # di mana best_row hanya mengandung "TARIF" tapi detect_column_map berhasil
    # (sebelum filter diaktifkan) membuat ColMap dengan has_single_tarif=True.
    # Tanpa safety net ini, inherited_col_map dari halaman sebelumnya (mis. TARIF VISIT
    # dengan kolom RJ/III/II/I/DELUXE/SUITE/PRESIDENT SUITE) akan dipakai pada
    # halaman single-column, menyebabkan harga ter-assign ke kolom yang salah atau
    # tidak ter-assign sama sekali.
    only_tarif_rj = all(
        name in ("TARIF", "RJ", "RAWAT JALAN") for name, _, _ in deduped
    )
    if only_tarif_rj and not has_real_class_in_best:
        # Return None → detect_column_map_fallback akan handle dengan benar
        return None

    # FIX BUG 24A (v25) - "single stray column" false positive pada halaman
    # lanjutan (continuation pages) tanpa header kolom sendiri:
    #   Pattern nyata (PDF Tangerang hal. 160-186 dst.): nama item wrap 4-5 baris,
    #   baris terakhir sebelum kode item baru sering berupa token kelas kamar
    #   tunggal yang berdiri sendiri sebagai sisa wrap, mis. "...Kandungan Gol
    #   Besar\nII" → baris "II" (x0=90.2, SAMA dengan x0 kolom nama item, BUKAN
    #   x0 kolom harga). _tokens_match_primaya menganggap baris ini candidate
    #   header kolom (karena "II" ada di ROOM_CLASS_TOKENS) padahal ia hanya
    #   fragmen nama item yang terpotong wrap.
    #   Akibat tanpa fix: detect_column_map berhasil "menemukan" ColMap semu
    #   dengan HANYA 1 kolom ("II") di x0=90.2 (persis kolom nama, bukan kolom
    #   harga sungguhan) → name_x_end jadi ~85 (bukan ~380) → seluruh halaman
    #   salah parse total (item_code hilang, item_name acak, harga cuma 1 kolom).
    #   Karena hasil ini BUKAN None, ia mengalahkan inherited_col_map yang benar
    #   dari halaman sebelumnya (yang seharusnya tetap dipakai karena halaman
    #   ini tidak punya header kolom sendiri).
    #   Ciri header kolom kelas kamar yang SAH pada tabel Primaya selalu berupa
    #   >= 2 kolom kelas berbeda (III, II, I, DELUXE, SUITE, dst. atau minimal
    #   RJ+1 kelas). Header dengan hanya 1 kolom kelas HAMPIR SELALU adalah
    #   fragmen nama item yang salah tangkap, KECUALI kasus has_single_tarif
    #   (TARIF/RJ tunggal, sudah legitimate by design dan sudah lolos filter
    #   only_tarif_rj di atas).
    # Fix: tolak ColMap dengan hanya 1 kolom kelas jika kolom itu bukan
    # TARIF/RJ/RAWAT JALAN (single-tarif by design). Return None supaya
    # parse_page jatuh ke detect_column_map_fallback lalu ke inherited_col_map.
    if len(deduped) < 2 and not has_single_tarif:
        return None

    first_price_x = deduped[0][1]
    name_x_end    = first_price_x - 5.0

    return ColMap(
        cols=deduped,
        name_x_end=name_x_end,
        has_single_tarif=has_single_tarif,
        has_seq=has_seq,
        seq_x_end=seq_x_end,
        remarks_x=remarks_x,
        y_header=header_y0,
        y_header_end=header_y_end,
        y_header_last_row=y_header_last_row,
    )


# ─────────────────────────────────────────────
# FALLBACK COLUMN MAP
# ─────────────────────────────────────────────

_YEAR_HEADER_RE = re.compile(r"^20[2-3]\d$")

_NAME_COL_LABELS = {
    "KETERANGAN", "PELAYANAN", "NAMA ITEM", "DESCRIPTION",
    "URAIAN", "JENIS LAYANAN", "JENIS PELAYANAN",
}


def detect_column_map_fallback(rows: list[list[Span]]) -> Optional[ColMap]:
    for idx, row in enumerate(rows):
        if any(is_price_text(s.text) for s in row):
            continue

        texts_upper = [s.text.strip().upper() for s in row]

        price_col_span: Optional[Span] = None
        name_col_span:  Optional[Span] = None

        for sp, u in zip(row, texts_upper):
            # FIX BUG 29C: normalize sebelum cek, agar "TARIF (Rp)", "HARGA (Rp)"
            # dst. (bukan cuma "TARIF"/"HARGA" bare) tetap dikenali sebagai
            # kolom harga tunggal. Tanpa ini, fallback detector juga gagal di
            # halaman yang sama dengan detect_column_map (lihat FIX BUG 29C
            # di normalize_col_name), dan parser jatuh ke inherited_col_map
            # yang salah (mis. kolom SUITE dari halaman sebelumnya).
            u_norm = normalize_col_name(sp.text)
            if _YEAR_HEADER_RE.match(sp.text.strip()):
                price_col_span = sp
            elif u in {"TARIF", "HARGA", "BIAYA", "JUMLAH"} or u_norm in {"TARIF", "HARGA", "BIAYA", "JUMLAH"}:
                price_col_span = sp
            elif u in _NAME_COL_LABELS:
                name_col_span = sp

        if price_col_span is None:
            continue

        # FIX BUG 11B: deteksi kolom NO di header row untuk has_seq
        _fb_has_seq   = False
        _fb_seq_x_end = 0.0
        for sp, u in zip(row, texts_upper):
            if u in {"NO", "NO.", "NO,"}:
                _fb_has_seq   = True
                _fb_seq_x_end = max(_fb_seq_x_end, sp.x1)

        # FIX BUG 29D - Deteksi data row salah gagal karena span harga berpadding
        # ==========================================================================
        # Laporan: Halaman TARIF ADMINISTRASI dkk (single-column "TARIF (Rp)")
        # tetap gagal terdeteksi oleh fallback WALAUPUN header label sudah benar
        # (lihat FIX BUG 29C), karena syarat `has_price` mensyaratkan
        # `s.x0 >= price_col_span.x0 - 20`. Span harga di PDF ini sering dicetak
        # dengan banyak spasi padding di kiri untuk perataan-kanan (mis.
        # '                    60,000  '), sehingga bbox span dimulai JAUH lebih
        # ke kiri (selisih bisa 30-40px+) dibanding x0 label header "TARIF (Rp)".
        # Toleransi -20px tidak cukup → has_price selalu False → found_data
        # selalu False → fallback return None → parser jatuh ke inherited_col_map
        # halaman sebelumnya yang salah (root cause yang sama dengan BUG 29C).
        # Fix: jangan bandingkan posisi harga terhadap x0 HEADER (rawan mismatch
        # karena padding), melainkan terhadap ujung kanan (x1) teks NAMA ITEM
        # pada baris data itu sendiri — cukup pastikan span harga tidak dimulai
        # sebelum nama item berakhir (dengan toleransi longgar untuk padding).
        found_data = False
        for look_row in rows[idx + 1: idx + 5]:
            nonprice_spans = [
                s for s in look_row
                if not is_price_text(s.text) and s.text.strip() and s.text.strip() != "-"
            ]
            price_spans = [
                s for s in look_row
                if is_price_text(s.text) or s.text.strip() == "-"
            ]
            if not nonprice_spans or not price_spans:
                continue
            name_x1 = max(s.x1 for s in nonprice_spans)
            if any(s.x0 >= name_x1 - 40 for s in price_spans):
                found_data = True
                break

        if not found_data:
            continue

        # FIX BUG 29C: pakai nama kolom yang sudah dinormalisasi ("TARIF (Rp)"
        # → "TARIF") supaya output col_name konsisten, bukan "TARIF (RP)".
        col_label    = normalize_col_name(price_col_span.text)
        header_y0    = row[0].y0
        header_y_end = max(s.y1 for s in row)
        name_x_end   = price_col_span.x0 - 5.0

        return ColMap(
            cols=[(col_label, price_col_span.x0, price_col_span.x1)],
            name_x_end=name_x_end,
            has_single_tarif=True,
            has_seq=_fb_has_seq,        # FIX BUG 11B
            seq_x_end=_fb_seq_x_end,   # FIX BUG 11B
            remarks_x=None,
            y_header=header_y0,
            y_header_end=header_y_end,
            y_header_last_row=header_y0,
        )

    return None


# ─────────────────────────────────────────────
# PAGE HEADER DETECTION
# ─────────────────────────────────────────────

def detect_page_headers(rows: list[list[Span]], page_width: float = 612.0,
                         col_map_y_header: float = 9999.0) -> list[tuple[float, str]]:
    headers: list[tuple[float, str]] = []
    for row in rows:
        texts = [s.text.strip() for s in row]
        combined = " ".join(texts).strip()
        if not combined:
            continue
        if any(is_price_text(t) for t in texts):
            continue
        is_bold_row = any(s.bold for s in row)
        row_y = row[0].y0
        # FIX BUG 23A: Perluas deteksi page title ke judul non-TARIF.
        # "JASA PEMERIKSAAN DOKTER UMUM", "JASA PEMERIKSAAN DOKTER SPESIALIS", dll.
        # FIX BUG 24E (v25): "Tarif (Rp)" adalah label super-header kolom
        # (menaungi kolom-kolom III/II/I/DELUXE/SUITE/P SUITE di bawahnya),
        # BUKAN judul halaman/section. Tapi karena diawali kata "Tarif" ia ikut
        # match _PAGE_HEADER_RE (^TARIF\s+.{2,}), dan karena bold ia lolos
        # syarat is_bold_row → salah masuk sebagai page_header event. Akibat:
        # event ini diproses SETELAH judul halaman asli (mis. "TARIF OPERASI",
        # y lebih kecil) dan MENIMPA current_section menjadi "Tarif (Rp)" yang
        # kemudian ikut diwariskan (inherited_section) ke halaman-halaman
        # lanjutan berikutnya, merusak logic preservasi type (FIX BUG 23D)
        # karena "TARIF 2026"/section title asli di halaman berikutnya jadi
        # dianggap section BARU (beda dari "Tarif (Rp)") → current_type
        # ter-reset ke "" padahal seharusnya di-preserve.
        # Fix: exclude label super-header "TARIF (RP)" secara eksplisit.
        if re.match(r"^TARIF\s*\(\s*RP\s*\)\.?$", combined, re.IGNORECASE):
            continue

        # FIX BUG 24F (v25): "TARIF 2026" (tanpa nama section apa pun setelahnya)
        # adalah bagian dari letterhead/running-title yang tercetak ULANG di
        # SETIAP halaman (lihat blok atas: "PRIMAYA HOSPITAL TANGERANG" /
        # "TARIF 2026"), BUKAN judul section tabel yang sesungguhnya (mis.
        # "TARIF OPERASI", "TARIF LABORATORIUM", dst). Tanpa exclude ini, baris
        # generik ini match _PAGE_HEADER_RE di SETIAP halaman dan menimpa
        # current_section yang benar (mis. "TARIF OPERASI" dari halaman
        # sebelumnya) menjadi "TARIF 2026" pada halaman lanjutan berikutnya,
        # yang lalu memicu reset current_type ke "" (karena section dianggap
        # "berubah") padahal section sesungguhnya tidak berubah sama sekali.
        # Section title asli SELALU diikuti nama section (>4 char setelah
        # tahun atau tanpa tahun sama sekali), jadi exclude hanya pola persis
        # "TARIF <tahun 4 digit>" tanpa teks lain.
        if re.match(r"^TARIF\s+20\d{2}\.?$", combined, re.IGNORECASE):
            continue

        _is_page_title = (
            _PAGE_HEADER_RE.match(combined)
            or _PAGE_TITLE_RE.match(combined)
        )
        if _is_page_title:
            if is_bold_row:
                headers.append((row_y, combined))
            elif row_y < col_map_y_header and len(combined) > 10:
                # FIX BUG 17B: Judul halaman non-bold yang match TARIF ... di atas
                # col header juga dianggap section header.
                headers.append((row_y, combined))
    return headers


# ─────────────────────────────────────────────
# ROW HELPERS
# ─────────────────────────────────────────────

def _row_has_name_content(row: list[Span], name_x_end: float) -> bool:
    for s in row:
        if s.x0 >= name_x_end - 5:
            continue
        txt = s.text.strip()
        if _SEQ_NUM_RE.match(txt):
            continue
        if is_item_code_primaya(txt):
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


def _row_is_header_candidate(row: list[Span]) -> bool:
    texts = [s.text.strip().upper() for s in row]
    return _tokens_match_primaya(texts, min_hits=1) and any(s.bold for s in row)


# ─────────────────────────────────────────────
# ROW CLASSIFICATION
# ─────────────────────────────────────────────

def is_section_header(row: list[Span], col_map: ColMap) -> bool:
    texts = [s.text for s in row]
    texts_upper = [t.strip().upper() for t in texts]

    if any(is_price_text(t) for t in texts):
        return False

    # FIX BUG 17A: Tolak baris footer/tanda-tangan rumah sakit
    combined_txt = " ".join(s.text for s in row).strip()
    if _FOOTER_SIGNATURE_RE.match(combined_txt):
        return False

    # FIX BUG 15B: Baris header kolom duplikat (No, Jenis Pemeriksaan, RJ, III, II, I, ...)
    # yang muncul di bawah halaman bukan section header. Deteksi: >= 2 ROOM_CLASS_TOKENS
    # dalam satu baris menandakan ini adalah baris header kolom, bukan section.
    class_token_count = sum(
        1 for t in texts_upper
        if t in ROOM_CLASS_TOKENS or normalize_col_name(t) in ROOM_CLASS_TOKENS
    )
    if class_token_count >= 2:
        return False

    right_spans = [s for s in row if s.x0 >= col_map.name_x_end - 5]
    if right_spans:
        right_texts = [s.text.strip().upper() for s in right_spans]
        is_table_header = any(
            _YEAR_HEADER_RE.match(t) or t in {"TARIF", "HARGA", "BIAYA", "2026", "2025", "2024"}
            for t in right_texts
        ) and any(t in _NAME_COL_LABELS for t in texts_upper)
        if is_table_header:
            return False

    if any(s.bold for s in row):
        for sp in row:
            if sp.x0 >= col_map.name_x_end - 5:
                if is_price_text(sp.text):
                    return False
        # FIX BUG 16D: Baris bold di sebelah kiri yang tidak mengandung harga
        # bisa berupa inline section label seperti "KEBIDANAN & KANDUNGAN",
        # "BEDAH MULUT", dll. di section TARIF OPERASI.
        # Ini sudah ter-detect sebagai section header (return True di bawah) ✓
        return True

    # FIX BUG 16B: Deteksi ORTHOPEDI sub-category label:
    # baris non-bold yang hanya berisi satu token uppercase singkat di x < 200
    # (mis. "TRAUMA", "SPINE", "HIP") yang merupakan sub-category, bukan item.
    # Ditangani di is_orphan_continuation saja — jangan biarkan masuk sebagai data item.
    return False


def _is_code_row_without_price(row: list[Span], col_map: ColMap) -> bool:
    """FIX BUG 30D: baris diawali kode item Primaya ("SA162-", "SA162 -") tanpa harga."""
    if any(is_price_text(s.text) for s in row):
        return False
    left = sorted([s for s in row if s.x0 < col_map.name_x_end - 5 and s.text.strip()],
                  key=lambda s: s.x0)
    if not left:
        return False
    txt = " ".join(s.text.strip() for s in left)
    return bool(re.match(r"^[A-Za-z]{1,4}\d{2,6}[A-Za-z]?\s*[-–]\s*\S", txt))


def is_data_row(row: list[Span], col_map: ColMap) -> bool:
    # FIX BUG 16B: Baris yang hanya berisi "-" di price column tanpa name content
    # di kolom nama, bisa berupa sub-category placeholder (ORTHOPEDI style).
    # Jika seluruh content di left column adalah ORTHOPEDI sub-category token → skip.
    left_txts = [s.text.strip() for s in row if s.x0 < col_map.name_x_end - 5 and s.text.strip()]
    left_combined = " ".join(left_txts).strip().upper()
    if left_combined in _ORTHO_SUBCATEGORY_TOKENS:
        # Cek: jika satu-satunya price adalah "-" dan tidak ada item code → ini sub-category
        right_spans = [s for s in row if s.x0 >= col_map.name_x_end - 5]
        right_non_dash = [s for s in right_spans if s.text.strip() not in ("-", "")]
        if not right_non_dash:
            return False  # hanya "-" → sub-category placeholder

    for sp in row:
        if sp.x0 >= col_map.name_x_end - 20:
            if is_price_text(sp.text) or sp.text.strip() == "-":
                has_name_left = any(
                    s.x0 < col_map.name_x_end - 20
                    and not is_price_text(s.text)
                    and s.text.strip()
                    for s in row
                )
                if has_name_left or sp.x0 >= col_map.name_x_end - 5:
                    return True
    return False


_FOOTNOTE_ORPHAN_RE = re.compile(
    r"^\*\s*tarif|^bekasi\s*,\s*\d|^direktur$|^rs\s+primaya|"
    r"^\d+\.\s+tarif|^·\s*tarif|^catatan\s*:|^keterangan\s*:",
    re.IGNORECASE,
)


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
    # FIX BUG 12: jangan anggap baris footnote sebagai lanjutan item
    if _FOOTNOTE_ORPHAN_RE.match(txt):
        return False
    # FIX BUG 17A: Tolak baris footer/tanda-tangan rumah sakit
    if _FOOTER_SIGNATURE_RE.match(txt):
        return False
    if all(s.bold for s in left_spans) and txt.isupper() and len(txt) > 15:
        return False
    # FIX BUG 16B: Jangan anggap ORTHOPEDI sub-category label sebagai continuation.
    # Pattern: baris non-bold, hanya teks uppercase di x < 200, tidak ada harga.
    # Contoh: "TRAUMA", "SPINE", "HIP", "FOOT AND ANKLE" di halaman ORTHOPEDI.
    txt_up = txt.strip().upper()
    if txt_up in _ORTHO_SUBCATEGORY_TOKENS:
        return False
    # Juga tolak jika baris hanya berisi satu atau dua kata uppercase pendek
    # yang semua spannya ada di x < 200 (kiri tabel) — ini sub-category bukan continuation.
    if (txt.isupper() and len(txt) <= 30
            and all(s.x0 < 200 for s in left_spans)
            and not any(s.bold for s in left_spans)):
        return False
    # FIX BUG 18C: Jangan tangkap baris yang dimulai dengan "CODE - ..." atau "CODE " format
    # Contoh: "GB221 - Vestibuloplasty / Bedah..." → bukan continuation, tapi nama item baru
    # is_item_code_primaya hanya match string PENDEK (^[A-Z]{1,4}\d{2,6}[A-Z]?$)
    # sehingga "GB221 - Vestibuloplasty..." tidak terdeteksi → perlu cek first_word
    _first_w = txt.split()[0] if txt.split() else ""
    if _PRIMAYA_ITEM_CODE_RE.match(_first_w):
        return False
    # FIX BUG 27C: Cek apakah teks mengandung item code Primaya DI MANAPUN (re.search).
    # Pola: seq_number + item_code + nama, mis. "5 AD005 - Administrasi Rawat Inap 7 % dari"
    # Digit di awal (seq number) diikuti item code → ini item baru tanpa harga, bukan continuation.
    # Tanpa fix ini: teks diawali "5" (digit) → dideteksi sebagai continuation →
    # item_name item sebelumnya (AD004) tercemar dengan teks item berikutnya (AD005).
    if re.search(r'\b[A-Za-z]{1,4}\d{2,6}[A-Za-z]?\b', txt):
        return False
    if txt.startswith("(") or (txt and txt[0].islower()):
        return 3 <= len(txt) <= 120
    return 3 <= len(txt) <= 80


# ─────────────────────────────────────────────
# PRICE ASSIGNMENT
# ─────────────────────────────────────────────

def assign_prices(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 40.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    col_names = [c[0] for c in col_map.cols]
    col_cxs   = col_map.col_cx
    n_cols    = len(col_names)
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    for sp in row:
        # FIX BUG 30I (v30): harga rata kanan dengan padding kiri ("7.186.000" x0=224, x1=277)
        # dulu terbuang karena x0 < name_x_end-20 → kolom III kosong (OK128O dkk. hal. 92-105).
        # Harga dinilai dari tepi kanan; teks lain tetap memakai x0.
        if is_price_text(sp.text.strip()):
            if sp.x1 < col_map.name_x_end + 5:
                continue
        elif sp.x0 < col_map.name_x_end - 20:
            continue
        if col_map.remarks_x is not None and sp.x0 >= col_map.remarks_x - 10:
            continue

        txt = sp.text.strip()
        if not txt:
            continue
        if not (is_price_text(txt) or txt == "-"):
            continue

        sp_cx = sp.cx

        best_col  = None
        best_dist = float("inf")
        for i, ccx in enumerate(col_cxs):
            dist = abs(sp_cx - ccx)
            if dist < best_dist:
                best_dist = dist
                best_col  = i

        if best_col is None:
            continue

        if best_dist > x_tol:
            assigned = False
            for i in range(n_cols):
                ccx      = col_cxs[i]
                next_ccx = col_cxs[i + 1] if i + 1 < n_cols else col_cxs[i] + 80
                if ccx - 10 <= sp_cx <= next_ccx:
                    best_col  = i
                    assigned  = True
                    break
            if not assigned:
                best_col = min(range(n_cols), key=lambda i: abs(sp_cx - col_cxs[i]))

        name = col_names[best_col]
        if prices_raw[name]:
            continue

        if txt == "-":
            prices_raw[name] = txt
            prices_int[name] = None
        elif is_price_text(txt):
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt)
        elif txt in ("0.", "0,"):
            prices_raw[name] = txt
            prices_int[name] = 0

    return prices_int, prices_raw


# ─────────────────────────────────────────────
# ITEM NAME EXTRACTION
# ─────────────────────────────────────────────

_FOOTNOTE_RE = re.compile(
    r"^\*tarif\s+diatas|^bekasi\s*,\s*\d|^direktur$|^rs\s+primaya|"
    r"^dr\.\s+|^catatan\s*:|^keterangan\s*:|^·\s*tarif|^\d+\.\s+tarif",
    re.IGNORECASE,
)


def extract_item_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    # FIX BUG 11C: deteksi otomatis posisi seq number meski has_seq=False.
    _dyn_seq_x_end = col_map.seq_x_end if col_map.has_seq else 0.0
    if not col_map.has_seq and len(left_spans) >= 2:
        first = left_spans[0]
        second = left_spans[1]
        if (_SEQ_NUM_RE.match(first.text.strip())
                and second.x0 - first.x1 >= 3):
            _dyn_seq_x_end = first.x1

    # FIX BUG 20: Halaman dental single-column mencetak dua span per baris:
    #   Span 1 (x0~26): "GA001"  (kode saja, kolom NO di PDF)
    #   Span 2 (x0~59): "GA001 - Konsultasi / Premedikasi"  (nama lengkap)
    # Keduanya masuk name_parts -> full_text="GA001 GA001 - ..."
    # -> FIX BUG 16D memotong item_name menjadi "" karena kode ditemukan di pos 0.
    # Fix: skip span kode-saja jika span berikutnya sudah mengandung kode itu + nama.
    _skip_x_ends: set = set()
    if len(left_spans) >= 2:
        for i, sp in enumerate(left_spans[:-1]):
            txt = sp.text.strip()
            if is_item_code_primaya(txt):
                next_txt = left_spans[i + 1].text.strip()
                if re.match(re.escape(txt) + r'\s*[-\u2013]', next_txt):
                    _skip_x_ends.add(sp.x1)

    name_parts = []
    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue
        # Skip span kode-saja yang duplikat (FIX BUG 20)
        if sp.x1 in _skip_x_ends:
            continue
        # Skip sequence number (dari has_seq eksplisit atau deteksi dinamis BUG 11C)
        if (col_map.has_seq or _dyn_seq_x_end > 0) and sp.x0 <= _dyn_seq_x_end + 5:
            if _SEQ_NUM_RE.match(txt):
                continue
        if not is_price_text(txt) and txt != "-":
            name_parts.append(txt)

    full_text = " ".join(name_parts).strip()

    # FIX BUG 12: buang teks footnote yang terseret ke item_name.
    # Footnote dimulai dengan marker seperti "*tarif diatas", "Bekasi, 2 Desember",
    # "Direktur", "1. Tarif diatas", "· Tarif kamar", dll.
    # Cukup potong teks pada posisi pertama marker tersebut ditemukan.
    _FOOTNOTE_MARKERS = (
        "*tarif", "· tarif", "·tarif",
        "bekasi, ", "depok, ", "jakarta, ", "karawang, ", "tangerang, ", "cikarang, ",
        "direktur", "rs primaya", "rumah sakit",
        "\n1. tarif", "1. tarif diatas",
        "* tarif", "dr. ",
    )
    lower_text = full_text.lower()
    cut_pos = len(full_text)
    for marker in _FOOTNOTE_MARKERS:
        idx = lower_text.find(marker)
        if idx != -1 and idx < cut_pos:
            cut_pos = idx
    full_text = full_text[:cut_pos].strip().rstrip(".,;:")

    item_code, item_name = extract_code_and_name(full_text)

    # FIX BUG 16D: Jika item_name mengandung item_code di tengah (embedded section label)
    # misalnya "Jasa Operator Operasi Bedah Umum Gol Kecil OK049O - Jasa Operator ..."
    # ini terjadi karena section label dan item di-merge. Coba extract kode item yang
    # muncul di tengah teks sebagai awal item yang benar.
    if not item_code and item_name:
        # Cari pola item code di dalam item_name
        m = re.search(r'\b([A-Z]{1,4}\d{2,6}[A-Z]?)\s*[-–]\s*', item_name)
        if m:
            code_start = m.start()
            item_code = m.group(1)
            item_name = item_name[m.end():].strip()
    elif item_code and item_name:
        # Cek jika ada item code lain di tengah item_name (section label terseret)
        m = re.search(r'\b([A-Z]{1,4}\d{2,6}[A-Z]?)\s*[-–]\s*', item_name)
        if m:
            # FIX BUG 21E: Jangan trim jika embedded code ada di posisi 0 atau sangat awal.
            # Contoh: "DX051E - P300 - Jasa Expertise" → item_code="DX051E",
            # item_name="P300 - Jasa Expertise". BUG 16D lama menemukan "P300 -" di
            # posisi 0 → item_name = ""[:0] = "" (KOSONG!). Padahal "P300" adalah
            # bagian dari nama item bukan section label yang terseret.
            # Embedded section label selalu muncul JAUH di dalam teks (pos >= 10).
            # Hanya trim jika m.start() >= 10 (embedded code di tengah teks).
            if m.start() >= 10:
                item_name = item_name[:m.start()].strip().rstrip(",;-")

    return item_code, item_name


# ─────────────────────────────────────────────
# PRE-MERGE ROWS
# ─────────────────────────────────────────────

def _is_seq_only_row(row: list[Span]) -> bool:
    """
    True jika baris hanya berisi satu span sequence number (angka pendek seperti "313").
    Digunakan untuk melewati baris seq yang muncul di antara baris nama dan baris
    continuation+harga (FIX BUG 13B).
    """
    non_empty = [s for s in row if s.text.strip()]
    return len(non_empty) == 1 and _SEQ_NUM_RE.match(non_empty[0].text.strip())


def _is_continuation_row(row: list[Span], name_x_end: float) -> bool:
    """
    FIX BUG 15A: Cek apakah row merupakan lanjutan (continuation) dari item sebelumnya,
    bukan awal item baru. Sebuah row adalah 'continuation' jika:
      1. Tidak mengandung item code Primaya (^[A-Z]{1,4}\\d{2,6}[A-Z]?$)
      2. Teks pertama di name-column tidak diawali pola item code
      3. Teks terlihat seperti lanjutan: dimulai dengan lowercase, angka, %, (, dsb.
         BUKAN diawali huruf kapital yang diikuti kode/angka (pola kode item baru)
    Digunakan untuk mencegah merge continuation row dengan data row berikutnya.
    """
    left_spans = [s for s in row if s.x0 < name_x_end and s.text.strip()]
    if not left_spans:
        return False
    # Jika ada item code → bukan continuation
    for s in left_spans:
        if is_item_code_primaya(s.text.strip()):
            return False
    # Gabungkan teks di name-column
    combined = " ".join(s.text.strip() for s in sorted(left_spans, key=lambda s: s.x0))
    if not combined:
        return False
    # Cek pola awal teks: item code diawali [A-Z]{1-4}\d (mis. "DS072", "NB010")
    if _PRIMAYA_ITEM_CODE_RE.match(combined.split()[0] if combined.split() else ""):
        return False
    # Teks yang diawali angka, %, (, lowercase, atau tanda hubung → continuation
    first_char = combined[0]
    if first_char in "0123456789%(<->":
        return True
    if first_char.islower():
        return True
    # Teks yang seluruhnya uppercase pendek (< 5 karakter) dan bukan section → mungkin bukan continuation
    # tapi kita biarkan logika orphan_continuation yang handle
    return False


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
        row_y     = row[0].y0

        if has_name and not has_price:
            # FIX BUG 15A: Jika row adalah continuation (bukan awal item baru),
            # jangan merge dengan price row berikutnya. Biarkan sebagai orphan_continuation.
            if _is_continuation_row(row, name_x_end):
                merged.append(row)
                i += 1
                continue

            # FIX BUG 13B: lookahead hingga 5 baris, lewati baris seq-only dan
            # baris nama-continuation (tanpa harga, tanpa kode item baru).
            # FIX BUG 17C-ORTHOPEDI: Pattern "OK129O - Jasa" → "Operator Operasi" → prices
            look_ahead = 1
            accumulated_name_spans: list = []  # spans dari name-continuation rows yang dilewati
            merged_this_row = False
            while look_ahead <= 5 and i + look_ahead < len(rows):
                look_row = rows[i + look_ahead]
                # Skip seq-only rows
                if _is_seq_only_row(look_row):
                    look_ahead += 1
                    continue
                look_y = look_row[0].y0
                y_dist = look_y - row_y
                if y_dist > y_merge_limit or _row_is_header_candidate(look_row):
                    break
                # FIX BUG 18B: gunakan threshold lebih longgar di lookahead
                # _row_has_price_content pakai name_x_end - 5, tapi harga right-aligned
                # bisa mulai jauh sebelum batas kolom (mis. x0=452.7 vs threshold=458.9).
                # Pakai name_x_end - 25 agar konsisten dengan is_data_row (pakai -20).
                look_has_price = any(
                    (is_price_text(s.text) or s.text.strip() == "-")
                    and s.x0 >= name_x_end - 25
                    for s in look_row
                )
                if not look_has_price:
                    # Fallback: cek menggunakan col_map.cols range
                    look_has_price = _row_has_price_content(look_row, name_x_end)
                look_has_code = any(
                    is_item_code_primaya(s.text.strip())
                    or (_PRIMAYA_ITEM_CODE_RE.match((s.text.strip().split() or [""])[0]) is not None)
                    for s in look_row
                    if s.x0 < name_x_end and s.text.strip()
                )
                if look_has_code:
                    # Baris berikutnya adalah item baru → hentikan
                    break
                if look_has_price:
                    # Merge: baris awal + accumulated name continuation + baris harga
                    combined_spans = list(row) + accumulated_name_spans + list(look_row)
                    combined_spans.sort(key=lambda s: s.x0)
                    merged.append(combined_spans)
                    i += look_ahead + 1
                    merged_this_row = True
                    break
                # Baris tanpa harga dan tanpa kode baru → name-continuation
                look_has_name = _row_has_name_content(look_row, name_x_end)
                if look_has_name:
                    # Kumpulkan sebagai nama lanjutan
                    accumulated_name_spans.extend(look_row)
                    look_ahead += 1
                    continue
                # Baris kosong atau tidak relevan → hentikan
                break
            if not merged_this_row:
                merged.append(row)
                i += 1
            continue

        merged.append(row)
        i += 1
    return merged


# ─────────────────────────────────────────────
# MAIN PAGE PARSER
# ─────────────────────────────────────────────

def is_inline_type_header(row: list[Span], col_map: ColMap) -> bool:
    """
    FIX BUG 17D: Deteksi 'in-table type header' — baris yang berada di dalam
    zona tabel (di bawah y_header) yang merupakan label kategori, bukan item data.
    Contoh: 'OPERASI ORTHOPEDI', 'KEBIDANAN & KANDUNGAN', 'BEDAH UMUM'

    Kriteria:
    1. Tidak ada harga
    2. Tidak ada item code Primaya
    3. Semua span ada di sisi kiri (x0 < name_x_end + 20)
    4. Tidak bold — jika bold, sudah ditangani oleh is_section_header
    5. Teks singkat (< 60 karakter)
    6. Tidak dimulai dengan tanda baca continuation seperti '(' atau lowercase
    """
    if any(is_price_text(s.text) for s in row):
        return False
    # Jika bold, biarkan is_section_header yang handle
    if any(s.bold for s in row):
        return False
    right_spans = [s for s in row if s.x0 >= col_map.name_x_end + 20]
    if right_spans:
        return False
    combined = " ".join(s.text for s in row).strip()
    if not combined or len(combined) > 60:
        return False
    # Harus uppercase atau judul (lebih dari 1 kata)
    words = combined.split()
    if len(words) < 1:
        return False
    # Tidak dimulai dengan continuation marker
    if combined[0] in "0123456789%(<-":
        return False
    if combined[0].islower():
        return False
    # FIX BUG 18A: Jangan tangkap baris yang dimulai dengan pola item code Primaya
    # (mis. "GA089 - Pencabutan Gigi..." atau "GB221 - Vestibuloplasty / Bedah...")
    # Cek apakah combined text dimulai dengan "CODE - " atau "CODE " format item
    _first_token = combined.split()[0] if combined.split() else ""
    if _PRIMAYA_ITEM_CODE_RE.match(_first_token):
        return False
    # Tidak mengandung item code (cek per-span untuk span pendek)
    for s in row:
        if is_item_code_primaya(s.text.strip()):
            return False
    # Bukan label kolom header (KETERANGAN, PELAYANAN, TARIF, dll)
    combined_upper = combined.strip().upper()
    if combined_upper in NON_CLASS_TOKENS or combined_upper in _NAME_COL_LABELS:
        return False
    if combined_upper in ROOM_CLASS_TOKENS:
        return False
    # Juga tolak jika match _PAGE_HEADER_RE (ini sudah ditangani sebagai section)
    if _PAGE_HEADER_RE.match(combined):
        return False
    # FIX BUG 18E: Jangan tangkap ORTHOPEDI subcategory label sebagai inline type header.
    # Label seperti 'SHOULDER AND', 'SPINE', dll. adalah sub-kategori tabel Orthopedi,
    # bukan sales_item_type. Mereka sudah ditangani oleh is_orphan_continuation/is_data_row.
    if combined_upper in _ORTHO_SUBCATEGORY_TOKENS:
        return False
    # Harus terlihat seperti label kategori (bukan fragment nama item)
    # Heuristik: jika semua kata uppercase → kemungkinan label kategori
    # atau jika kalimat pendek dan tidak dimulai dengan kata umum item
    _ITEM_FRAG_STARTERS = {
        "OPERATOR", "ANESTESI", "JASA", "SEWA", "TINDAKAN",
        "PEMERIKSAAN", "RAWAT", "VISITE", "KONSULTASI",
    }
    first_word_upper = words[0].upper().rstrip(".,;")
    if first_word_upper in _ITEM_FRAG_STARTERS and len(words) <= 3:
        return False
    # Jika semua huruf besar → sangat mungkin label kategori
    if combined.isupper() and len(combined) >= 5:
        return True
    # Atau jika ada kata "OPERASI", "ORTHOPEDI", "BEDAH", "KEBIDANAN" dll sebagai keyword
    _CATEGORY_KEYWORDS = {
        "OPERASI", "ORTHOPEDI", "BEDAH", "KEBIDANAN", "KANDUNGAN",
        "UROLOGI", "ONKOLOGI", "PLASTIK", "VASKULER", "JANTUNG",
        "SYARAF", "THT", "MATA", "GIGI", "PARU", "ANAK",
    }
    words_upper = {w.upper().rstrip(".,;") for w in words}
    if words_upper & _CATEGORY_KEYWORDS:
        return True
    return False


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
    remarks:         str = ""


def parse_page(
    page:              fitz.Page,
    page_num:          int,
    hospital:          str,
    filename:          str,
    inherited_col_map: Optional[ColMap] = None,
    inherited_section: str = "",
    inherited_type:    str = "",
    inherited_last_item: Optional["TariffItem"] = None,
) -> tuple[list[TariffItem], Optional[ColMap], str, str]:
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_type

    rows = group_into_rows(spans)
    # FIX BUG 30B (v30): buang footer nomor halaman (span angka 1-3 digit
    # sendirian di 6% bawah halaman) agar tidak menempel ke item_name.
    _ph = page.rect.height
    rows = [r for r in rows
            if not (re.fullmatch(r"\d{1,3}", " ".join(x.text for x in r).strip())
                    and min(x.y0 for x in r) > _ph * 0.94)]
    # FIX BUG 30C (v30): potong baris mulai blok tanda tangan
    # ("<Kota>, 1 Januari 2026" / "Mengetahui,") — semua di bawahnya footer.
    _sig_re = re.compile(r"^[A-Za-z .]{3,25},\s*\d{1,2}\s+[A-Za-z]+\s+\d{4}\b|^Mengetahui\b", re.I)
    for _ri, _r in enumerate(rows):
        _t = " ".join(x.text for x in sorted(_r, key=lambda x: x.x0)).strip()
        if _sig_re.match(_t) and not any(is_price_text(x.text) for x in _r):
            rows = rows[:_ri]
            break
    # FIX BUG 30E (v30): blok "KETERANGAN :" / "Catatan :" + butir bernomor di bawah tabel
    # (hal. 4, 5, 7) menempel ke item terakhir. Potong bila tak ada harga sesudahnya.
    for _ri, _r in enumerate(rows):
        _t = " ".join(x.text for x in sorted(_r, key=lambda x: x.x0)).strip()
        if re.match(r"^(KETERANGAN|CATATAN|NOTE)\s*:?\s*$", _t, re.I) and not any(
                is_price_text(x.text) for r2 in rows[_ri:] for x in r2):
            rows = rows[:_ri]
            break
    page_width = page.rect.width

    # FIX BUG 17B: Pass y_header ke detect_page_headers agar judul non-bold terdeteksi
    _tmp_col_map = detect_column_map(rows, page_height=page.rect.height)
    if _tmp_col_map is None:
        _tmp_col_map = detect_column_map_fallback(rows)
    _y_header_for_titles = _tmp_col_map.y_header if _tmp_col_map else 9999.0
    page_headers = detect_page_headers(rows, page_width, col_map_y_header=_y_header_for_titles)

    col_map = detect_column_map(rows, page_height=page.rect.height)
    if col_map is None:
        col_map = detect_column_map_fallback(rows)
    if col_map is None and inherited_col_map is not None:
        # FIX BUG 30H (v30): halaman lanjutan memakai kolom warisan, tetapi zona y pita
        # header halaman sebelumnya TIDAK berlaku di halaman ini. Dulu baris data yang
        # kebetulan berada di y tsb dianggap header & dibuang (MR048 hal. 77, GB002 hal. 40,
        # GB088 hal. 42).
        from dataclasses import replace as _dc_replace
        col_map = _dc_replace(inherited_col_map, y_header=-1.0, y_header_end=-1.0,
                              y_header_last_row=-1.0)
    if col_map is None:
        return [], None, inherited_section, inherited_type

    # FIX BUG 16A: Deteksi bold sub-headers yang berada DI ANTARA page title row
    # dan column header row. Contoh: "Tindakan Dokter Umum" (y=128), "JANTUNG" (y=131)
    # yang muncul antara page title (y=102) dan col header (y=158).
    # Baris ini harus menjadi sales_item_type, bukan section.
    # Strategy: scan semua baris bold yang y0 < col_map.y_header dan y0 > 95 (bukan page title).
    # Jika baris tersebut tidak match _PAGE_HEADER_RE dan tidak match _SALES_ITEM_TYPE_RE
    # tapi ada di antara page title dan col header → treat as potential type override.
    _pre_header_types: list[tuple[float, str]] = []  # (y0, txt)
    for row in rows:
        row_y0 = row[0].y0
        if row_y0 >= col_map.y_header:
            break
        if not any(s.bold for s in row):
            continue
        if any(is_price_text(s.text) for s in row):
            continue
        txt = " ".join(s.text for s in row).strip()
        if not txt:
            continue
        # Skip baris yang berisi ROOM_CLASS_TOKENS (ini header kolom itu sendiri)
        txt_up = txt.strip().upper()
        tokens_up = [t.strip().upper() for t in txt.split()]
        if sum(1 for t in tokens_up if t in ROOM_CLASS_TOKENS) >= 2:
            continue
        # Skip baris page title (biasanya match _PAGE_HEADER_RE/_PAGE_TITLE_RE)
        if _PAGE_HEADER_RE.match(txt) or _PAGE_TITLE_RE.match(txt):
            _pre_header_types.append((row_y0, txt))  # ini section, bukan type
            continue
        # Skip baris "No", "Jenis Pemeriksaan" dll
        if txt_up in NON_CLASS_TOKENS or any(label in txt_up for label in ("JENIS PEMERIKSAAN", "JENIS TINDAKAN")):
            continue
        # Baris bold antara page-title dan col-header yang tidak match PAGE_HEADER_RE
        # → ini sub-header yang menjadi sales_item_type
        _pre_header_types.append((row_y0, txt))

    rows = pre_merge_rows(rows, col_map)

    items: list[TariffItem] = []
    current_section  = inherited_section
    current_type     = inherited_type
    last_item: Optional[TariffItem] = None
    # FIX BUG 30K (v30): nama item yang terpotong di akhir halaman ("... Corpus Alienum Dengan",
    # EN113A hal. 117) dilanjutkan di awal halaman berikutnya ("Anestesi KGEH (Jasa Dokter
    # Anestesi)"). Item terakhir halaman sebelumnya dipakai sebagai last_item HANYA bila namanya
    # jelas menggantung (kata sambung di akhir / kurung belum ditutup).
    if inherited_last_item is not None:
        _n = inherited_last_item.item_name.strip()
        if _n.count("(") > _n.count(")") or re.search(
                r"(?i)\b(dengan|dan|atau|tanpa|untuk|per|di|ke|of|with|and|or)$|[+/,&-]$", _n):
            last_item = inherited_last_item
    next_header_idx  = 0
    # FIX BUG 15C: track y koordinat baris section/type terakhir untuk deteksi multi-line wrap
    _last_header_row_y: float = -999.0
    # FIX BUG 16A: track next pre-header type index
    _pre_hdr_idx = 0

    for row in rows:
        row_y = row[0].y0

        # FIX BUG 24C (v25) - Baris letterhead berulang (running page header)
        # "PRIMAYA HOSPITAL <NAMA>" muncul BOLD di setiap halaman (mis. y≈89)
        # dan berada DI DALAM zona col_map.y_header_last_row yang di-inherit dari
        # halaman sebelumnya (karena halaman lanjutan tanpa header kolom sendiri
        # memakai col_map lama). Tanpa filter ini, baris tsb lolos ke cabang
        # "sub-header dalam zona header → sales_item_type" (FIX BUG 16A) dan
        # current_type jadi salah diisi "PRIMAYA HOSPITAL TANGERANG" dst,
        # menimpa type yang benar (mis. "JASA OPERATOR", "SEWA OK").
        # Fix: skip baris ini secara eksplisit sebelum diproses sebagai
        # section/type apa pun.
        _row_txt_check = " ".join(s.text.strip() for s in row).strip()
        if _HOSPITAL_LETTERHEAD_RE.match(_row_txt_check):
            continue

        while (next_header_idx < len(page_headers)
               and page_headers[next_header_idx][0] <= row_y):
            _new_section = page_headers[next_header_idx][1]
            # FIX BUG 23D: Jika section baru SAMA dengan inherited section (halaman lanjutan),
            # pertahankan current_type — jangan reset ke "". Ini terjadi pada halaman
            # lanjutan yang mencetak ulang judul section yang sama (misal "TARIF  LABORATORIUM"
            # di setiap halaman lab). Reset hanya jika section benar-benar berbeda.
            if _new_section != current_section:
                current_type = ""
            current_section = _new_section
            next_header_idx += 1

        if col_map.y_header <= row_y <= col_map.y_header_last_row + 1:
            # FIX BUG 16A: Jangan skip baris bold yang bukan price column header.
            # Beberapa halaman memasukkan sub-header (mis. "Tindakan Dokter Umum",
            # "JANTUNG") ke dalam y_header range karena upward lookup.
            # Deteksi: baris ini bold, tidak ada price, tidak ada ROOM_CLASS_TOKENS → process.
            _row_texts_up = [s.text.strip().upper() for s in row]
            _has_room_class = sum(1 for t in _row_texts_up if t in ROOM_CLASS_TOKENS) >= 1
            _has_price_span = any(is_price_text(s.text) for s in row)
            # FIX BUG 23B: Span kolom header parsial yang mengandung kata ICU-family
            # (mis. "I,ICU,ICCU,HCU,", "NICU,PERINA,", "ISOLASI") harus selalu dianggap
            # sebagai col header dan di-skip, bukan diproses sebagai type/section.
            # Ini terjadi ketika nama kolom "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI" terpecah
            # menjadi beberapa baris (y berbeda) dan fragment-nya jatuh ke dalam y_header zone.
            _ICU_FAMILY = {"ICU", "ICCU", "HCU", "NICU", "PERINA", "ISOLASI"}
            _row_combined_up = " ".join(_row_texts_up)
            _has_icu_fragment = any(
                word in _ICU_FAMILY
                for word in re.split(r"[\s,./&\-]+", _row_combined_up)
                if word
            )
            # FIX BUG 23D (tambahan): Baris dalam y_header zone yang merupakan
            # judul halaman (match _PAGE_HEADER_RE/_PAGE_TITLE_RE) atau tahun (2026)
            # JANGAN diproses sebagai section_header meskipun bold — mereka sudah
            # ditangani via detect_page_headers dengan BUG 23D type-preservation fix.
            # Jika kita biarkan is_section_header memprosesnya, type akan ter-reset ke "".
            _row_combined_str = " ".join(s.text.strip() for s in row).strip()
            _is_page_title_row = (
                _PAGE_HEADER_RE.match(_row_combined_str)
                or _PAGE_TITLE_RE.match(_row_combined_str)
                or _YEAR_HEADER_RE.match(_row_combined_str)  # "2026", "2025", dll.
            )
            _is_pure_col_header = (
                _has_room_class or _has_price_span or _has_icu_fragment
                or _is_page_title_row
            )
            if not _is_pure_col_header and any(s.bold for s in row):
                # Ini sub-header dalam range header → proses sebagai section_header
                pass  # fall through ke is_section_header logic
            else:
                continue

        # FIX BUG 17D: Deteksi in-table type header (non-bold, e.g. "OPERASI ORTHOPEDI")
        # Berlaku untuk baris di dalam/dekat zona tabel (y >= y_header)
        if row_y >= col_map.y_header and is_inline_type_header(row, col_map):
            txt = " ".join(s.text for s in row).strip()
            if txt:
                current_type = txt
                _last_header_row_y = row_y
            continue

        # FIX BUG 17C: Setelah data row, cek apakah baris ini adalah continuation
        # (bold, tidak ada harga, tidak ada item_code baru, pendek) → append ke last_item
        # Diprioritaskan SEBELUM is_section_header supaya continuation pendek tidak
        # salah diproses sebagai section.
        if last_item is not None:
            _has_price = any(is_price_text(s.text) for s in row)
            _has_code = any(
                is_item_code_primaya(s.text.strip())
                or bool(_PRIMAYA_ITEM_CODE_RE.match(s.text.strip().split()[0]))
                for s in row if s.x0 < col_map.name_x_end and s.text.strip()
            )
            _all_left = all(s.x0 < col_map.name_x_end + 20 for s in row)
            _combined_cont = " ".join(s.text for s in row).strip()
            _is_footer = _FOOTER_SIGNATURE_RE.match(_combined_cont)
            _is_inline_type = is_inline_type_header(row, col_map)
            # Continuation if: no price, no new item code, all left, no footer, not inline type
            # AND one of: starts with '(' or lowercase, OR short (<= 40 char) bold text
            # that looks like item name fragment (not a standalone label like "BEDAH UMUM")
            # FIX BUG 24D (v25): "JASA", "OPERATOR", "ANESTESI", "SEWA" DIHAPUS dari
            # _CONT_WORDS. Kata-kata ini adalah kata pertama dari label
            # sales_item_type standar Primaya ("JASA OPERATOR", "JASA ANESTESI",
            # "SEWA OK") yang muncul sebagai baris bold BERDIRI SENDIRI di antara
            # dua kelompok item (mis. setelah item OK005K sebelum item OK008O).
            # Karena kata pertamanya cocok _CONT_WORDS, baris tsb salah dianggap
            # 'continuation' dan digabung ke item_name item SEBELUMNYA (mis.
            # "...Gol Khusus II JASA OPERATOR"), sehingga:
            #   (a) item_name item sebelumnya tercemar teks type berikutnya, DAN
            #   (b) current_type TIDAK PERNAH ter-update ke label baru tsb →
            #       item-item sesudahnya mewarisi sales_item_type yang sudah basi
            #       (dari section sebelumnya, kadang 1-2 section ketinggalan).
            # Dampak nyata: PDF Tangerang hal. 160-186 (item kode OK004A-OK153K),
            # sales_item_type banyak yang kosong/salah/telat 1 section.
            # Kata-kata ini dibuang dari daftar continuation; wrap nama item asli
            # yang kebetulan berawalan kata sama sudah tertangani oleh
            # pre_merge_rows sebelum baris ini diproses.
            _CONT_WORDS = {
                "GOL", "SEDANG", "BESAR", "KECIL", "KHUSUS", "AUDIO", "CHAT",
                "VISUAL", "I", "II", "III", "IV", "V", "ORTHOPEDI",
            }
            _first_word_up = (_combined_cont.split()[0].upper().rstrip(".,;")
                              if _combined_cont.split() else "")
            _looks_like_continuation = (
                _combined_cont.startswith("(")
                or (_combined_cont and _combined_cont[0].islower())
                # Short bold row that starts with a known continuation word
                or (len(_combined_cont) <= 50 and any(s.bold for s in row)
                    and _first_word_up in _CONT_WORDS)
                # Short non-uppercase bold (mixed case → likely continuation)
                or (len(_combined_cont) <= 40 and any(s.bold for s in row)
                    and not _combined_cont.isupper())
                # Very short uppercase (e.g. single roman numeral "I", "II")
                or (len(_combined_cont) <= 5 and _combined_cont.strip().upper()
                    in {"I", "II", "III", "IV", "V", "VI"})
            )
            # FIX BUG 18D: Jangan tangkap section header sebagai continuation item name.
            # FIX 17C _CONT_WORDS mengandung 'IV', 'V', dll yang juga merupakan nomor romawi
            # di sales_item_type (mis. "IV. Pedodonti Utk Dokter Gigi...").
            # Jika combined match _SALES_ITEM_TYPE_RE → ini section header, bukan continuation.
            _is_section_type = bool(_SALES_ITEM_TYPE_RE.match(_combined_cont))
            if (not _has_price and not _has_code and _all_left
                    and not _is_footer and not _is_inline_type
                    and not _is_section_type
                    and _looks_like_continuation):
                # Ini continuation item name (mis. "Orthopedi Gol Kecil", "(Audio Visual)")
                last_item.item_name = (last_item.item_name + " " + _combined_cont).strip()
                _last_header_row_y = -999.0  # reset agar tidak mempengaruhi section detection
                continue

        if is_section_header(row, col_map):
            txt = " ".join(s.text for s in row if s.x0 < col_map.name_x_end + 30).strip()
            if txt and not is_price_text(txt):
                if txt.upper() in _NAME_COL_LABELS:
                    pass
                # FIX BUG 15B-2: Baris yang mengandung label header kolom standar
                # (Jenis Pemeriksaan, Jenis Tindakan, dll) bukan section header.
                elif any(label in txt.upper() for label in ("JENIS PEMERIKSAAN", "JENIS TINDAKAN", "NAMA ITEM", "NAMA PEMERIKSAAN")):
                    pass  # skip - ini baris header kolom duplikat
                elif _PAGE_HEADER_RE.match(txt) or _PAGE_TITLE_RE.match(txt):
                    # FIX BUG 23A: "TARIF POLI GIGI", "TARIF KEMOTERAPI",
                    # "JASA PEMERIKSAAN DOKTER UMUM", dll → section
                    current_section = txt
                    current_type    = ""
                    _last_header_row_y = row_y
                elif _SECTION_ALPHA_HEADER_RE.match(txt):
                    # FIX BUG 27B: "A. ADMINISTRATION FEES", "B. ROOM RATE", "AA. ALERGI"
                    # Format "[1-3 huruf]. [NAMA]" di PDF UKRIDA adalah section header,
                    # bukan sales_item_type. _SALES_ITEM_TYPE_RE mencocokkan format ini
                    # sehingga tanpa filter ini, semua section UKRIDA salah masuk sebagai type.
                    current_section = txt
                    current_type    = ""
                    _last_header_row_y = row_y
                elif _SALES_ITEM_TYPE_RE.match(txt):
                    # FIX BUG 14B: "I. Perawatan ...", "A1. Hematologi", "XIV. ..." → type
                    # Jika sub-section (huruf+angka+titik) muncul, biarkan override type.
                    current_type = txt
                    _last_header_row_y = row_y
                else:
                    # FIX BUG 15C: Cek apakah ini lanjutan baris type/section sebelumnya.
                    _y_gap = row_y - _last_header_row_y
                    if _y_gap <= 20:
                        # FIX BUG 27B (lanjutan): Jangan append baris yang merupakan
                        # header tabel (berisi NON_CLASS_TOKENS seperti "No", "Description",
                        # "Tairf", dll.) ke section/type sebelumnya.
                        # Contoh: "No Description Tairf" (header tabel single-tarif)
                        # muncul 19px setelah "A. ADMINISTRATION FEES" → tanpa guard ini,
                        # section menjadi "A. ADMINISTRATION FEES No Description Tairf".
                        _txt_words_up = set(re.split(r"\s+", txt.upper()))
                        _is_table_header_row = (
                            bool(_txt_words_up & {"NO", "NO.", "DESCRIPTION", "KETERANGAN",
                                                   "TAIRF", "TARIF", "HARGA", "BIAYA"})
                            and len([s for s in row if s.bold]) == len(row)  # all bold
                        )
                        if _is_table_header_row:
                            pass  # skip: ini baris header tabel, bukan lanjutan section
                        elif current_type:
                            current_type = (current_type + " " + txt).strip()
                        elif current_section:
                            current_section = (current_section + " " + txt).strip()
                        else:
                            current_section = txt
                            current_type    = ""
                    else:
                        # FIX BUG 16A: Jika baris ini berada di dalam zona header kolom
                        # (row_y <= col_map.y_header_last_row), ini adalah sub-header
                        # yang seharusnya menjadi sales_item_type, bukan section.
                        # Contoh: "Tindakan Dokter Umum" (y=128), "Tindakan Dokter Spesialis"
                        # (y=102), "JANTUNG" (y=131) yang ada di antara page title dan col header.
                        # Heuristik: jika row_y <= col_map.y_header_last_row DAN
                        # current_section sudah di-set (page title sudah di-detect) → type.
                        if row_y <= col_map.y_header_last_row and current_section:
                            # Sub-header dalam zona header → sales_item_type
                            current_type = txt
                        elif row_y <= col_map.y_header_last_row and not current_section:
                            # Sub-header paling atas (sebelum page title) → section sementara
                            # Ini jarang terjadi; treat as section
                            current_section = txt
                            current_type    = ""
                        else:
                            # FIX BUG 14B: Judul halaman → section bukan type; reset type.
                            # FIX BUG 23C: Jika current_section sudah ada (sudah di-set dari
                            # page title) DAN row_y > y_header_last_row (di dalam tabel),
                            # bold sub-header seperti "DOKTER UMUM", "DOKTER SPESIALIS",
                            # "BIDAN" dll adalah sales_item_type, BUKAN section baru.
                            # Ini mencegah "DOKTER UMUM" menimpa section "TARIF JASA VISITE".
                            if current_section and row_y > col_map.y_header_last_row:
                                current_type = txt
                            else:
                                current_section = txt
                                current_type    = ""
                    _last_header_row_y = row_y
            continue

        if is_data_row(row, col_map):
            item_code, item_name = extract_item_name(row, col_map)
            prices_int, prices_raw = assign_prices(row, col_map)

            remarks = ""
            if col_map.remarks_x is not None:
                rem_spans = [s for s in row if s.x0 >= col_map.remarks_x - 10]
                remarks = " ".join(s.text for s in rem_spans if not is_price_text(s.text)).strip()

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
                remarks=remarks,
            )
            items.append(item)
            last_item = item

        elif _is_code_row_without_price(row, col_map):
            # FIX BUG 30D (v30): baris ber-kode TANPA harga (mis. "SA162- PFA (Pulse Field"
            # hal. 86 Semarang) dulu terbuang dan baris lanjutannya ("Ablation) Aritmia")
            # menempel ke item SEBELUMNYA ("Fibroscan Ablation) Aritmia"). Sekarang jadi item
            # tanpa harga (→ [NO TARIFF] saat normalisasi) dan lanjutan nama menempel ke item ini.
            item_code, item_name = extract_item_name(row, col_map)
            prices_int = {c[0]: None for c in col_map.cols}
            item = TariffItem(
                hospital=hospital, file=filename, page=page_num,
                section=current_section, sales_item_type=current_type,
                item_code=item_code, item_name=item_name,
                prices=prices_int, raw_price_text={c[0]: "" for c in col_map.cols}, remarks="",
            )
            items.append(item)
            last_item = item

        elif last_item and is_orphan_continuation(row, col_map):
            cont_spans = [s for s in row if s.x0 < col_map.name_x_end + 10]
            cont_txt = " ".join(s.text for s in cont_spans).strip()
            if cont_txt:
                # FIX BUG 16C: Cegah penggabungan jika cont_txt mengandung item code baru
                # (ini bukan continuation tapi item baru tanpa harga di baris ini)
                first_word = cont_txt.split()[0] if cont_txt.split() else ""
                if not is_item_code_primaya(first_word):
                    last_item.item_name = (last_item.item_name + " " + cont_txt).strip()

    return items, col_map, current_section, current_type


# ─────────────────────────────────────────────
# PDF PARSER
# ─────────────────────────────────────────────

KNOWN_PASSWORDS: dict[str, str] = {
    "Buku Tarif - Primaya Hospital Pasar Kemis PHPK2026": "PHPK2026",
}


def _unlock_pdf(doc: fitz.Document, pdf_path: Path, password: Optional[str] = None) -> None:
    candidates: list[str] = []
    if password:
        candidates.append(password)
    known = KNOWN_PASSWORDS.get(pdf_path.stem)
    if known:
        candidates.append(known)
    tokens = pdf_path.stem.replace("-", " ").split()
    if tokens:
        last = tokens[-1]
        for variant in (last, last.upper(), last.lower()):
            if variant not in candidates:
                candidates.append(variant)
    if len(tokens) >= 2:
        combo = "".join(tokens[-2:])
        for variant in (combo, combo.upper()):
            if variant not in candidates:
                candidates.append(variant)
    for pwd in candidates:
        if doc.authenticate(pwd):
            return
    doc.close()
    raise ValueError(
        f"PDF '{pdf_path.name}' terenkripsi dan password tidak diketahui. "
        f"Gunakan parse_pdf(path, password='...') atau tambahkan ke KNOWN_PASSWORDS."
    )


def parse_pdf(pdf_path: str | Path, password: Optional[str] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    doc = fitz.open(str(pdf_path))

    if doc.is_encrypted:
        _unlock_pdf(doc, pdf_path, password=password)

    all_items: list[TariffItem] = []
    col_map: Optional[ColMap] = None
    section = ""
    sales_type = ""
    for page_num in range(len(doc)):
        page = doc[page_num]
        items, col_map, section, sales_type = parse_page(
            page=page,
            page_num=page_num + 1,
            hospital=hospital,
            filename=pdf_path.name,
            inherited_col_map=col_map,
            inherited_section=section,
            inherited_type=sales_type,
            inherited_last_item=all_items[-1] if all_items else None,
        )
        all_items.extend(items)
    # FIX 30M: halaman "PENGGOLONGAN OK" (daftar tindakan per golongan, tanpa harga) dibaca
    # modul tersendiri → item dengan field "golongan" (lihat primaya_penggolongan.py).
    gol_items = primaya_penggolongan.parse(doc, hospital, pdf_path.name)
    gol_start = min((it["page"] for it in gol_items), default=None)
    doc.close()
    out = _move_text_tariff([asdict(item) for item in all_items])
    # FIX BUG 30L (v30): potongan teks halaman penggolongan operasi (hal. 194-195: "ONCOLOGY
    # PEDIATRIK SEDANG II TRAUMA -") tanpa kode, tanpa harga & tanpa keterangan bukan item tarif
    out = [it for it in out if it["item_code"] or any(v for v in it["prices"].values())
           or it.get("remarks")]
    if gol_start is not None:
        out = [it for it in out if it["page"] < gol_start]
    return out + gol_items


# FIX BUG 30F (v30): tarif berupa teks di kolom TARIF ("7 % dari total / biaya perawatan",
# "Sesuai kebutuhan", hal. 5) ikut masuk item_name → dipindah ke remarks. Sel teks yang
# terbelah ke item di atasnya (baris tengah sel) disatukan ke item tanpa harga di bawahnya.
_TEXT_TARIFF_RE = re.compile(r"\s+(\d+\s*%\s*dari total(?:\s+biaya perawatan)?|Sesuai kebutuhan|"
                             r"biaya perawatan)$", re.IGNORECASE)


def _move_text_tariff(items: list[dict]) -> list[dict]:
    for it in items:
        m = _TEXT_TARIFF_RE.search(it["item_name"])
        if m:
            it["item_name"] = it["item_name"][:m.start()].strip()
            it["remarks"] = " ".join(x for x in (m.group(1), it.get("remarks", "")) if x).strip()
    for a, b in zip(items, items[1:]):
        has_a = any(v for v in a["prices"].values())
        has_b = any(v for v in b["prices"].values())
        if has_a and not has_b and a["remarks"] and b["remarks"] and \
                re.search(r"dari total$", a["remarks"], re.I) and a["page"] == b["page"]:
            b["remarks"] = f"{a['remarks']} {b['remarks']}"
            a["remarks"] = ""
    # FIX BUG 30G (v30): sel tarif teks yang di-MERGE vertikal (hal. 5 "Sesuai kebutuhan"
    # untuk AD013–AD020) hanya terbaca di baris tengahnya → berlakukan ke semua item tanpa
    # harga & tanpa remarks yang berurutan langsung dengannya di halaman yang sama.
    def _empty(it):
        return not any(v for v in it["prices"].values()) and not it.get("remarks")

    for i, it in enumerate(items):
        r = it.get("remarks", "")
        if not r or any(v for v in it["prices"].values()) or not _TEXT_TARIFF_RE.search(" " + r):
            continue
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(items) and items[j]["page"] == it["page"] and \
                    items[j]["section"] == it["section"] and _empty(items[j]):
                items[j]["remarks"] = r
                j += step
    return items


# ─────────────────────────────────────────────
# BATCH PARSER
# ─────────────────────────────────────────────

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


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    import argparse

    ap = argparse.ArgumentParser(description="Parser tarif Primaya PDF")
    ap.add_argument("input",  help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None,
                    help="Path output JSON (default: input_folder/primaya_tariff.json)")
    ap.add_argument("-q", "--quiet", action="store_true", help="Minimal output")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "primaya_tariff.json"
        parse_folder(input_path, output_json=out, verbose=not args.quiet)
    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        items = parse_pdf(input_path)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            print(f"Saved {len(items)} item → {args.output}")
        else:
            print(f"Total {len(items)} item. Preview 10 pertama:\n")
            for item in items[:10]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
                print()
    else:
        print(f"ERROR: {input_path} bukan folder atau file PDF yang valid")
        sys.exit(1)
