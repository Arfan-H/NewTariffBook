"""
Mika_parserv3.py
================
Parser untuk PDF Buku Tarif RS Mitra Keluarga (MIKA).

Perubahan dari v2 (hasil audit terhadap PDF "Mika - Kemayoran 2026 (V1)"):

1. FIX kolom "PRESIDENT SUITE" hilang / tertimpa kolom "SUITE" lain.
   Header 2-kata (mis. "PRESIDENT SUITE", "PRESIDENTIAL SUITE") sering
   dicetak PDF dalam 2 baris terpisah ("PRESIDENT" di atas, "SUITE" di
   bawah). Kode lama menolak menggabungkan keduanya karena kata pertama
   ("PRESIDENT") sendirian tidak dikenali sebagai token kelas harga →
   kolom "PRESIDENT SUITE" hilang total dan harganya nyasar/menimpa
   kolom "SUITE" asli (nilai SUITE yang benar ikut hilang). Terdampak di
   17 halaman tabel kamar/tindakan. Perbaikan: tambah
   MIKA_CLASS_PREFIX_TOKENS + longgarkan aturan merge baris/kolom multi-
   baris berdasarkan y0 aktual, bukan "sama-sama dari best_row".

2. FIX section title yang tidak diawali kata "TARIF" tidak pernah
   dikenali (mis. "POLI SPESIALIS BEDAH UMUM", "SEWA ALAT MEDIS & GAS
   MEDIS"). Section lama pun "menempel" keliru ke banyak halaman
   berikutnya (contoh: "TARIF POLI SPESIALIS BEDAH THORAX" salah nempel
   ke 907 item dari 29 halaman, padahal cuma milik 1 halaman ~31 item).
   Perbaikan: deteksi judul halaman lewat sinyal posisi — baris judul
   MIKA selalu diikuti tepat oleh baris "PER <bulan> <tahun>" di
   bawahnya, terlepas ada/tidaknya kata "TARIF" di depannya.

3. FIX baris "TOTAL" (subtotal paket tindakan, mis. di halaman ESWL)
   yang kadang ikut tertangkap sebagai item kosong (tanpa kode & nama,
   hanya harga) → baris tanpa kode DAN tanpa nama sekarang dilewati.

4. Rapikan label kolom gabungan ICU (mis. "INT,ICU,PERINA,NICU,ISO,
   KELAS,I" → "INT/ICU/PERINA/NICU/ISO/KELAS I"): "KELAS" tidak lagi
   terpecah dari angka romawi setelahnya, dan pemisah pakai "/" agar
   konsisten dengan gaya label di PDF.

Ringkasan dampak pada PDF "Mika - Kemayoran 2026 (V1)":
  - Kolom "SUITE" ganda (bug #1) di 17 halaman → 0
  - Section terdeteksi: 38 → 72 (lebih akurat, tidak ada lagi section
    raksasa yang salah nempel)
  - Kolom "PRESIDENT SUITE" muncul konsisten di 2.272 item dengan nilai
    yang benar
  - 1 baris "TOTAL" kosong (tanpa kode & nama) tidak lagi ikut masuk
  - Total item: 4.481 → 4.480 (hanya baris TOTAL kosong yang dibuang,
    tidak ada item asli yang hilang)

Perbedaan utama dari Primaya:
  - Kode item ada di kolom tersendiri (kolom "SERVICE"), BUKAN digabung
    dengan nama item di satu kolom. Format: PDMJ000003, ADMJ000001, dst.
  - Nama item ada di kolom "TINDAKAN" (bukan "NAMA ITEM" atau gabungan).
  - Tidak ada kolom NO/seq number terpisah.
  - Sub-header (sales_item_type) adalah baris yang hanya punya teks di
    kolom SERVICE (atau tanpa kode) dan TIDAK punya nilai harga. Contoh:
    "Tindakan Poli Penyakit Dalam" → sales_item_type.
  - Kolom harga bervariasi per section:
      VIP | I, ICU, INT, NICU, PICU, PERINA, ISOLASI | II | III | RJ
    dan mungkin berbeda per tabel (bisa ada VVIP, SUITE, dst.).
  - Section title adalah header halaman bold tebal, mis.
    "TARIF TINDAKAN POLI PENYAKIT DALAM MITRA KELUARGA SLAWI PER JANUARI 2026"
    → section = "TARIF TINDAKAN POLI PENYAKIT DALAM"

Struktur kolom tabel MIKA:
  [SERVICE] | [TINDAKAN] | [VIP] | [I,ICU,...] | [II] | [III] | [RJ]
   kode item    nama item    harga    harga        harga  harga  harga

Output per item:
  {
    "hospital": "Mitra Keluarga Slawi",
    "file": "Buku_Tarif_...",
    "page": 1,
    "section": "TARIF TINDAKAN POLI PENYAKIT DALAM",
    "sales_item_type": "Tindakan Poli Penyakit Dalam",
    "item_code": "PDMJ000003",
    "item_name": "Aspirasi Sendi",
    "prices": {"VIP": 1175000, "I,ICU,INT,NICU,PICU,PERINA,ISOLASI": 1057000, ...},
    "raw_price_text": {"VIP": "1.175.000", ...}
  }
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
    # Suite / executive
    "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE",
    "EXECUTIVE", "EXECUTIVE SUITE",
    "DELUXE", "DELUXE A", "DELUXE B",
    "BASIC", "STANDARD", "STANDAR",
    # Kolom harga tunggal
    "TARIF", "HARGA", "BIAYA",
    # Label kolom kode / nama (NON-harga, digunakan untuk skip)
    # (tidak dimasukkan ke MIKA_CLASS_TOKENS, cukup di NON_CLASS)
}

# Prefix kata pertama dari token kelas multi-kata (mis. "PRESIDENT SUITE" →
# "PRESIDENT"). Header PDF MIKA sering mencetak label kelas 2-kata dalam DUA
# baris terpisah ("PRESIDENT" di baris atas, "SUITE" di baris bawah). Tanpa
# ini, kata pertama ("PRESIDENT") tidak dikenali sebagai token kelas sehingga
# proses grouping menolak menggabungkannya dengan "SUITE" di bawahnya →
# kolom "PRESIDENT SUITE" hilang / harganya nyasar ke kolom "SUITE" lain.
MIKA_CLASS_PREFIX_TOKENS = {
    tok.split()[0] for tok in MIKA_CLASS_TOKENS if " " in tok
}

NON_CLASS_TOKENS = {
    "SERVICE", "TINDAKAN", "KETERANGAN", "DESCRIPTION",
    "NAMA ITEM", "ITEM", "CODE", "KODE", "NO", "NO.",
    "PELAYANAN", "JENIS", "JENIS LAYANAN", "SERVICE RUANG  PERAWATAN TARIF",
    "MITRA", "KELUARGA",
}

# Baris "MITRA KELUARGA <cabang> PER <bulan> <tahun>" (dan variasi cabang/bulan apa pun)
# adalah baris ke-2 dari judul halaman (bukan section, bukan sales_item_type).
# Dicocokkan secara generik agar tidak perlu hardcode tiap cabang/bulan.
_MITRA_KELUARGA_LINE_RE = re.compile(
    r"^MITRA\s+KELUARGA\b.*(\bPER\s+\S+.*\d{4}\s*)?$",
    re.IGNORECASE,
)

# Regex kode item MIKA: prefix huruf 2–8 char, diikuti campuran huruf/digit
# sepanjang 5–10 karakter yang WAJIB mengandung setidaknya satu digit.
# Contoh: PDMJ000003, ADMJ000001, RBMJ000001, OK000001, EN109O,
#         LABA342200, LABA34A000 (kode lab dengan huruf di tengah angka),
#         LABA3A1100.
_MIKA_CODE_RE = re.compile(r"^[A-Za-z]{2,8}(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{5,10}$")

_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$"
    r"|^\d{4,10}$"
    r"|^\d{1,3}[.,]\d{3}$"
)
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


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────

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


def is_mika_item_code(text: str) -> bool:
    return bool(_MIKA_CODE_RE.match(text.strip()))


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


def _is_class_combo(text: str) -> bool:
    """
    True jika teks adalah gabungan 2+ token kelas dalam satu span,
    dipisah koma/slash. Mis: "I, ICU, INT, NICU, PICU, PERINA, ISOLASI"
    """
    parts = [p.strip() for p in re.split(r"[,/]", text.strip()) if p.strip()]
    if len(parts) < 2:
        return False
    return all(
        p.upper() in MIKA_CLASS_TOKENS
        or normalize_col_name_mika(p) in MIKA_CLASS_TOKENS
        or _is_icu_related(p)
        for p in parts
    )


def _tokens_match_mika(texts: list[str], min_hits: int = 1) -> bool:
    hits = sum(
        1 for t in texts
        if (t.upper() in MIKA_CLASS_TOKENS
            or normalize_col_name_mika(t) in MIKA_CLASS_TOKENS
            or _is_icu_related(t)
            or _is_class_combo(t))
    )
    return hits >= min_hits


def get_hospital_name(filename: str) -> str:
    name = Path(filename).stem
    # Mis: "Buku_Tarif_Mitra_Keluarga_Slawi_2026" → "Mitra Keluarga Slawi"
    name = re.sub(r"(?i)buku[_\s]tarif[_\s-]+", "", name).strip("_- ")
    name = re.sub(r"[_]+", " ", name)
    name = re.sub(r"\s*\d{4}$", "", name).strip()
    return name


def clean_section_title(raw: str) -> str:
    """Hapus suffix lokasi/tanggal dari judul section MIKA."""
    s = _MIKA_SUFFIX_RE.sub("", raw).strip()
    s = _PER_DATE_RE.sub("", s).strip()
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


def _split_multi_price_span(sp_dict: dict) -> list[dict]:
    """Pecah span yang berisi beberapa harga (dipisah 2+ spasi atau 1 spasi)."""
    txt = sp_dict.get("text", "")
    # Coba split 2+ spasi
    tokens = [t.strip() for t in re.split(r"\s{2,}", txt.strip()) if t.strip()]
    if len(tokens) >= 2:
        # Cek: apakah semua token adalah harga/kelas?
        all_prices = all(is_price_text(t) or t == "-" for t in tokens)
        if all_prices:
            return _split_by_tokens(sp_dict, txt, tokens)
        # Cek: apakah semua token adalah kelas kamar (merged header)?
        all_class = sum(
            1 for t in tokens
            if t.upper() in MIKA_CLASS_TOKENS or normalize_col_name_mika(t) in MIKA_CLASS_TOKENS
        ) >= 2
        if all_class:
            return _split_by_tokens(sp_dict, txt, tokens)

    # Coba split 1 spasi (semua harga)
    tokens1 = [t.strip() for t in txt.strip().split() if t.strip()]
    if len(tokens1) >= 2:
        all_prices = all(is_price_text(t) or t == "-" for t in tokens1)
        if all_prices:
            return _split_by_tokens(sp_dict, txt, tokens1)

    return [sp_dict]


def _split_by_tokens(sp_dict: dict, txt: str, tokens: list[str]) -> list[dict]:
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


def extract_spans(page: fitz.Page) -> list[Span]:
    spans = []
    try:
        dict_blocks = page.get_text("dict")["blocks"]
    except Exception:
        return spans
    for block in dict_blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue
                sub_sps = _split_multi_price_span(sp)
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


# ─────────────────────────────────────────────────────────────
# COLUMN MAP DETECTION
# ─────────────────────────────────────────────────────────────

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

    @property
    def col_cx(self) -> list[float]:
        return [(x0 + x1) / 2 for _, x0, x1 in self.cols]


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


def detect_column_map(rows: list[list[Span]]) -> Optional["ColMap"]:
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
    candidates: list[tuple[int, list[Span]]] = []

    for idx, row in enumerate(rows):
        texts  = [s.text.strip().upper() for s in row]
        if any(is_price_text(s.text) for s in row):
            continue
        if _tokens_match_mika(texts, min_hits=1) or any(_is_icu_related(t) for t in texts):
            candidates.append((idx, row))

    if not candidates:
        return None

    best_idx, best_row = max(
        candidates,
        key=lambda x: sum(
            1 for s in x[1]
            if s.text.strip().upper() in MIKA_CLASS_TOKENS
        ),
    )

    # ── Merge header multi-baris ──
    all_header_spans: list[Span] = list(best_row)
    header_y0        = best_row[0].y0
    header_y_end     = max(s.y1 for s in best_row)
    y_header_last    = header_y0
    best_row_y0      = header_y0

    # Upward
    for look_idx in range(best_idx - 1, max(best_idx - 8, -1), -1):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = header_y0 - look_y0
        if y_gap > 40:
            break
        if any(is_price_text(s.text) for s in look_row):
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        combined_up = " ".join(s.text for s in look_row).strip()
        is_class   = (_tokens_match_mika(look_texts, 1)
                      or any(_is_icu_related(t) for t in look_texts)
                      or any(t in MIKA_CLASS_PREFIX_TOKENS for t in look_texts))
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
        look_texts = [s.text.strip().upper() for s in look_row]
        is_class   = (_tokens_match_mika(look_texts, 1)
                      or any(_is_icu_related(t) for t in look_texts)
                      or any(t in MIKA_CLASS_PREFIX_TOKENS for t in look_texts))
        all_bold   = all(s.bold for s in look_row)
        # Jangan masukkan baris section panjang
        combined = " ".join(s.text for s in look_row).strip()
        if len(combined) > 60 and not is_class:
            break
        if is_class or all_bold:
            all_header_spans.extend(look_row)
            header_y_end  = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last = look_y0
        else:
            break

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
        u = sp.text.strip().upper()
        return (u in MIKA_CLASS_TOKENS or normalize_col_name_mika(u) in MIKA_CLASS_TOKENS
                or _is_icu_related(u) or u in MIKA_CLASS_PREFIX_TOKENS)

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

    for grp in groups:
        grp_sorted = sorted(grp, key=lambda s: (s.y0, s.x0))
        parts = []
        for sp in grp_sorted:
            u = sp.text.strip().upper()
            # Skip NON_CLASS: SERVICE, TINDAKAN, dll.
            if u in NON_CLASS_TOKENS:
                if u == "SERVICE":
                    code_x_end = max(code_x_end, sp.x1)
                elif u == "TINDAKAN":
                    name_x_end_raw = max(name_x_end_raw, sp.x1)
                continue
            # Skip year
            if _YEAR_HEADER_RE.match(u):
                continue
            if u and u not in parts:
                parts.append(u)

        if not parts:
            continue

        col_name_raw = " ".join(parts).strip()
        # Normalkan — untuk ICU combo, gabungkan semua sub-token ICU
        if _is_icu_related(col_name_raw) or _is_class_combo(col_name_raw):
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
            col_name = normalize_col_name_mika(col_name_raw)

        x0_grp = min(s.x0 for s in grp)
        x1_grp = max(s.x1 for s in grp)

        # Hanya masukkan kolom yang dikenali sebagai kelas harga
        if (col_name in MIKA_CLASS_TOKENS
                or _is_icu_related(col_name)
                or _is_class_combo(col_name_raw)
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
    # Else: gunakan x0 kolom harga pertama - gap kecil
    if name_x_end_raw > 0:
        name_x_end = name_x_end_raw
    else:
        name_x_end = first_price_x - 5.0

    # Heuristik code_x_end:
    # Jika SERVICE header ditemukan, code_x_end sudah ter-set.
    # Jika tidak, coba deteksi dari data: kolom kode MIKA biasanya x0 < 80
    # dan kolom nama x0 ~ 80-200. Kita set default kecil.
    if code_x_end == 0.0:
        code_x_end = 80.0  # default fallback

    return ColMap(
        cols=deduped,
        code_x_end=code_x_end,
        name_x_end=name_x_end,
        y_header=header_y0,
        y_header_last_row=y_header_last,
        y_header_end=header_y_end,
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
    for idx, row in enumerate(rows):
        combined = " ".join(s.text.strip() for s in row).strip()
        if not combined:
            continue
        if any(is_price_text(s.text) for s in row):
            continue
        is_bold_row = any(s.bold for s in row)
        row_y = row[0].y0

        # Skip header kolom
        texts_up = [s.text.strip().upper() for s in row]
        if sum(1 for t in texts_up if t in MIKA_CLASS_TOKENS) >= 2:
            continue

        # Baris ini sendiri adalah baris "MITRA KELUARGA ..." atau "PER ...
        # <tahun>" → bukan judul, jangan pernah diproses sebagai section.
        if is_mitra_keluarga_title_line(combined) or _PER_DATE_LINE_RE.match(combined):
            continue

        is_title_by_prefix = bool(_PAGE_HEADER_RE.match(combined))

        is_title_by_position = False
        if row_y < col_map_y_header:
            for nxt in range(idx + 1, min(idx + 4, n)):
                nrow = rows[nxt]
                ncombined = " ".join(s.text.strip() for s in nrow).strip()
                ny = nrow[0].y0
                if ny - row_y > 40:
                    break
                if _PER_DATE_LINE_RE.match(ncombined):
                    is_title_by_position = True
                    break
                if is_mitra_keluarga_title_line(ncombined):
                    # baris "MITRA KELUARGA <cabang>" di antara judul dan
                    # baris tanggal → lanjut cari baris tanggalnya
                    continue
                # baris lain yang tak terkait → hentikan pencarian
                break

        if is_title_by_prefix or is_title_by_position:
            if is_bold_row or row_y < col_map_y_header:
                cleaned = clean_section_title(combined)
                headers.append((row_y, cleaned))

    return headers


# ─────────────────────────────────────────────────────────────
# ROW CLASSIFICATION
# ─────────────────────────────────────────────────────────────

def is_section_header_mika(row: list[Span], col_map: ColMap) -> bool:
    """
    Baris section/sub-header MIKA:
    - Bold
    - Tidak ada harga
    - Tidak ada kode item MIKA di kolom harga/data (kode boleh ada di sub-header
      berkode, ditangani terpisah sebagai sales_item_type dengan kode)
    """
    if any(is_price_text(s.text) for s in row):
        return False
    if not any(s.bold for s in row):
        return False
    # Baris hanya berisi kelas kamar token (= baris header kolom) → skip
    texts_up = [s.text.strip().upper() for s in row]
    if sum(1 for t in texts_up if t in MIKA_CLASS_TOKENS) >= 2:
        return False
    return True


def is_mitra_keluarga_title_line(combined: str) -> bool:
    """True jika baris adalah baris ke-2 judul halaman: 'MITRA KELUARGA ... PER ... 2026'."""
    return bool(_MITRA_KELUARGA_LINE_RE.match(combined.strip()))


def is_sales_item_type_with_code(row: list[Span], col_map: ColMap) -> tuple[bool, str]:
    """
    Deteksi pola sales_item_type paling umum di MIKA:
    baris punya kode item (di kolom SERVICE), teksnya BOLD, TIDAK ada harga
    di kolom kelas manapun. Ini BUKAN data row (data row berkode selalu
    disertai harga), melainkan sub-header/kategori seperti:
      "IGDJ000000  Tindakan Igd"
    Mengembalikan (True, nama_type) jika cocok.
    """
    if any(is_price_text(s.text) for s in row):
        return False, ""
    if not any(s.bold for s in row):
        return False, ""
    code_spans = [
        s for s in row
        if s.x0 < col_map.code_x_end + 10 and is_mika_item_code(s.text.strip())
    ]
    if not code_spans:
        return False, ""
    # Ambil semua teks selain si kode sebagai nama type
    code_texts = {s.text.strip() for s in code_spans}
    name_parts = [
        s.text.strip() for s in sorted(row, key=lambda s: s.x0)
        if s.text.strip() and s.text.strip() not in code_texts
    ]
    type_name = " ".join(name_parts).strip()
    return bool(type_name), type_name


def is_data_row_mika(row: list[Span], col_map: ColMap) -> bool:
    """
    Baris data MIKA: ada harga di kolom kanan DAN ada teks di kolom nama/kode.
    """
    has_price = any(
        (is_price_text(s.text) or s.text.strip() == "-")
        and s.x0 >= col_map.name_x_end - 25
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
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    for sp in row:
        if sp.x0 < col_map.name_x_end - 25:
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
            d = abs(sp_cx - ccx)
            if d < best_dist:
                best_dist = d
                best_col  = i

        if best_col is None:
            continue

        # Fallback range assignment
        if best_dist > x_tol:
            n = len(col_cxs)
            for i in range(n):
                next_cx = col_cxs[i + 1] if i + 1 < n else col_cxs[i] + 80
                if col_cxs[i] - 10 <= sp_cx <= next_cx:
                    best_col = i
                    break

        name = col_names[best_col]
        if prices_raw[name]:
            continue
        if txt == "-":
            prices_raw[name] = txt
            prices_int[name] = None
        elif is_price_text(txt):
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt)

    return prices_int, prices_raw


_BULLET_NOTE_RE = re.compile(r"^[•·▪●\-–−]\s*")
# Poin berlabel huruf kecil: "a. ...", "b. ..." — pola umum untuk catatan/syarat
# di bawah tabel MIKA (mis. "a. Biaya Administrasi RS..."). HANYA huruf KECIL,
# karena huruf besar + titik dipakai juga sebagai singkatan nama item yang sah
# (mis. "V. Cervical AP" = singkatan "Vertebrae Cervical AP").
_LETTERED_NOTE_RE = re.compile(r"^[a-z]\.\s+\S")
_FOOTNOTE_KEYWORD_RE = re.compile(
    r"^(catatan\s*:?|keterangan\s*:?|note|tarif\s+diatas|tarif\s+tindakan\s+belum|"
    r"rev\.?\s*\d|berlaku\s+efektif|harga\s+dapat\s+berubah|"
    r"biaya\s+administrasi|jasa\s+konsultasi|biaya\s+alkes)",
    re.IGNORECASE,
)


def _looks_like_facility_note(text: str) -> bool:
    """
    True jika teks adalah baris catatan/fasilitas/footnote, bukan nama item.
    Mencakup dua pola MIKA:
    1. Kolom FASILITAS di halaman kamar: daftar '• ...' di antara kolom nama
       dan kolom harga.
    2. Footnote di bawah tabel: '− Tarif diatas belum termasuk ...',
       '− Tarif diatas dapat berubah ...', 'Rev. 00', dll. (memakai bullet
       minus U+2212 atau dash biasa, dan/atau memuat kata kunci footnote).
    Baik satu maupun keduanya TIDAK boleh ikut masuk ke item_name.
    """
    t = text.strip()
    if _BULLET_NOTE_RE.match(t):
        return True
    if _LETTERED_NOTE_RE.match(t):
        return True
    if _FOOTNOTE_KEYWORD_RE.match(t):
        return True
    return False


def extract_item_code_and_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    """
    Ekstrak kode item (dari kolom SERVICE, x0 kecil) dan
    nama item (dari kolom TINDAKAN, x0 setelah kolom SERVICE).

    MIKA: Kolom SERVICE adalah kolom paling kiri (x0 < code_x_end).
          Kolom TINDAKAN adalah kolom kedua dari kiri (x0 antara code_x_end dan name_x_end).
    """
    code_spans = [
        s for s in row
        if s.x0 < col_map.code_x_end + 10
        and not is_price_text(s.text)
        and s.text.strip()
    ]
    name_spans = [
        s for s in row
        if s.x0 >= col_map.code_x_end - 5
        and s.x0 < col_map.name_x_end + 10
        and not is_price_text(s.text)
        and s.text.strip()
        and not _looks_like_facility_note(s.text)
    ]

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

    # Nama: semua span di kolom nama, diurutkan kiri-kanan
    name_spans_sorted = sorted(name_spans, key=lambda s: s.x0)
    name_parts = [s.text.strip() for s in name_spans_sorted
                  if s.text.strip() and not is_price_text(s.text)]

    # Buang kode dari nama jika terseret
    if item_code and name_parts and name_parts[0].upper() == item_code:
        name_parts = name_parts[1:]

    item_name = " ".join(name_parts).strip()

    # Fallback: jika nama masih mengandung kode di awal (format "CODE - Nama")
    m = re.match(r"^([A-Za-z]{2,8}\d{3,9}[A-Za-z]?)\s*[-–]\s*(.+)$", item_name.strip())
    if m and not item_code:
        item_code = m.group(1).upper()
        item_name = m.group(2).strip()

    return item_code, item_name


# ─────────────────────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────────────────────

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


# ─────────────────────────────────────────────────────────────
# PAGE PARSER
# ─────────────────────────────────────────────────────────────

def parse_page(
    page:              fitz.Page,
    page_num:          int,
    hospital:          str,
    filename:          str,
    inherited_col_map: Optional[ColMap] = None,
    inherited_section: str = "",
    inherited_type:    str = "",
) -> tuple[list[TariffItem], Optional[ColMap], str, str]:

    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_type

    rows = group_into_rows(spans)

    # Deteksi col_map
    col_map = detect_column_map(rows)
    if col_map is None:
        col_map = inherited_col_map
    if col_map is None:
        return [], None, inherited_section, inherited_type

    # Deteksi section titles
    page_headers = detect_page_headers(rows, col_map_y_header=col_map.y_header)

    items: list[TariffItem] = []
    current_section = inherited_section
    current_type    = inherited_type
    next_hdr_idx    = 0
    last_item: Optional[TariffItem] = None
    last_header_y: float = -999.0

    for row in rows:
        row_y = row[0].y0

        # Proses section title events
        while (next_hdr_idx < len(page_headers)
               and page_headers[next_hdr_idx][0] <= row_y):
            new_section = page_headers[next_hdr_idx][1]
            if new_section != current_section:
                current_type = ""
            current_section = new_section
            next_hdr_idx += 1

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
                has_class = sum(1 for t in texts_up if t in MIKA_CLASS_TOKENS) >= 1
                has_price = any(is_price_text(s.text) for s in row)
                has_icu   = any(_is_icu_related(t) for t in texts_up)
                if has_class or has_price or has_icu:
                    continue  # ini baris header kolom → skip
                # else: bold sub-header di zona header → proses sebagai type

        # Section / sub-header?
        if is_section_header_mika(row, col_map):
            combined_full = " ".join(s.text for s in sorted(row, key=lambda s: s.x0)).strip()
            combined = " ".join(s.text for s in row
                                if s.x0 < col_map.name_x_end + 40).strip()

            # Baris judul halaman ke-2: "MITRA KELUARGA ... PER ... 2026" → SKIP total,
            # jangan pernah masuk ke section maupun sales_item_type.
            if is_mitra_keluarga_title_line(combined_full):
                continue

            if combined and not is_price_text(combined):
                texts_up = combined.strip().upper()
                if texts_up in NON_CLASS_TOKENS:
                    pass  # skip label kolom
                elif _PAGE_HEADER_RE.match(combined):
                    current_section = clean_section_title(combined)
                    current_type    = ""
                else:
                    # Sub-header dalam tabel → sales_item_type
                    has_code, type_from_code = is_sales_item_type_with_code(row, col_map)
                    type_text = type_from_code if has_code else combined
                    y_gap = row_y - last_header_y
                    if y_gap <= 20 and current_type and not has_code:
                        # Lanjutan type sebelumnya (multi-baris, tanpa kode)
                        current_type = (current_type + " " + type_text).strip()
                    else:
                        current_type = type_text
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
            )
            items.append(item)
            last_item = item
            continue

        # Orphan continuation (lanjutan nama item yang wrap ke baris berikutnya)
        if last_item is not None:
            left_spans = [
                s for s in row
                if s.x0 < col_map.name_x_end + 10
                and not _looks_like_facility_note(s.text)
            ]
            has_price  = any(is_price_text(s.text) for s in row)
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

    return items, col_map, current_section, current_type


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
        )
        all_items.extend(items)

    doc.close()
    return [asdict(item) for item in all_items]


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
