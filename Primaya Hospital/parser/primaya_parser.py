"""
primaya_parser.py
=================
Parser tarif PDF untuk Rumah Sakit Primaya.
Diadaptasi dari siloam_parserv12.py.

Perbedaan utama format Primaya vs Siloam:
  1. Kolom nama item: "KETERANGAN" atau "PELAYANAN" (bukan "NAMA ITEM"/"DESCRIPTION")
  2. Dua jenis tabel:
       a. Multi-kelas: kolom III, II, I, DELUXE, SUITE, PRESIDENT SUITE
          (mirip Siloam tapi label beda: tidak ada BASIC/STANDARD/VVIP dsb)
       b. Single-tarif: hanya kolom "Tarif" (satu harga flat)
  3. Item code: pola huruf+angka di awal nama, misal "DR003", "DU025", "AD001"
     (berbeda dari Siloam yang 7-13 digit angka)
  4. Section (sub-kategori): baris bold di dalam tabel, misal "DOKTER UMUM",
     "DOKTER SPESIALIS", "RAWAT JALAN", "RAWAT INAP"
  5. Page header (section utama): baris bold besar di atas tabel, misal
     "TARIF JASA KONSULTASI", "TARIF JASA VISITE DOKTER / HARI"
  6. "PRESIDENT SUITE" (Primaya) vs "PRESIDENTIAL SUITE" (Siloam)
  7. Kolom "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI" merupakan satu kolom gabungan
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
import fitz  # PyMuPDF

# ─────────────────────────────────────────────
# KONSTANTA
# ─────────────────────────────────────────────

# Token kelas kamar yang dikenali di header kolom Primaya
ROOM_CLASS_TOKENS = {
    # Kelas numerik Primaya
    "I", "II", "III",
    "KELAS I", "KELAS II", "KELAS III",
    "KELAS 1", "KELAS 2", "KELAS 3",
    # Nama kelas Primaya
    "DELUXE", "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE",
    # Kelas ICU / khusus
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC", "PERINA", "ISOLASI",
    # Kelas umum (mungkin muncul di halaman lain)
    "VIP", "VVIP", "EXECUTIVE", "EXECUTIVE SUITE",
    "BASIC", "STANDARD", "STANDAR",
    "OPD", "ODC", "UGD", "IGD",
    # Tarif tunggal (single price column)
    "TARIF", "RJ",
}

# Kolom gabungan yang sering muncul di Primaya (diperlakukan sebagai satu kolom)
COMBINED_CLASS_TOKENS = {
    "I,ICU,ICCU,HCU,",
    "NICU,PERINA,",
    "NICU,PERINA, ISOLASI",
    "ISOLASI",
    "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI",
    "I,ICU,ICCU,HCU, NICU,PERINA, ISOLASI",
}

NON_CLASS_TOKENS = {
    "ITEM", "NAMA ITEM", "NAMA PEMERIKSAAN", "SALES ITEM",
    "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
    "SALES ITEM TYPE", "EXAMINATION TYPE",
    "CODE", "KODE ITEM", "KODE", "NO", "NO.",
    "ROOM", "ROOM TYPE", "TYPE", "HOSPITALS", "REMARKS",
    "OPERATING", "KETERANGAN", "PELAYANAN",
}

REMARKS_LABELS = {"REMARKS", "CATATAN", "KETERANGAN", "NOTE", "NOTES"}

# Regex harga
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
_SEQ_NUM_RE   = re.compile(r"^\d{1,3}\.?$")

# Item code Primaya: 2 huruf + 3 digit, mis. DR003, DU025, AD001, LA042
# Atau kode lain: AB2213, DU102 (huruf+angka campur)
_PRIMAYA_ITEM_CODE_RE = re.compile(r"^[A-Z]{1,4}\d{2,6}[A-Z]?$")

# Page header (judul halaman): "TARIF XXXX" di bagian atas halaman
_PAGE_HEADER_RE = re.compile(r"^TARIF\s+.{3,}", re.IGNORECASE)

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
    # Hapus prefix "Buku_Tarif_-_" jika ada
    name = re.sub(r"(?i)buku[_\s]tarif[_\s-]+", "", name).strip("_- ")
    name = re.sub(r"(?i)tarif\s+\d{4}\s*-\s*", "", name).strip()
    return name


def is_item_code_primaya(text: str) -> bool:
    """
    Deteksi kode item Primaya: pola huruf+angka seperti DR003, DU025, AD001.
    Catatan: kode ini muncul di AWAL string nama item, diikuti " - ".
    """
    t = text.strip()
    return bool(_PRIMAYA_ITEM_CODE_RE.match(t))


def extract_code_and_name(full_text: str) -> tuple[str, str]:
    """
    Pisahkan kode item dari nama item.
    Contoh: "DR003 - Konsultasi Dokter Umum" → ("DR003", "Konsultasi Dokter Umum")
    Contoh: "Kamar Perawatan" → ("", "Kamar Perawatan")
    """
    # Pola: KODE - Nama atau KODE  Nama (spasi banyak)
    m = re.match(r"^([A-Z]{1,4}\d{2,6}[A-Z]?)\s*[-–]\s*(.+)$", full_text.strip())
    if m:
        return m.group(1), m.group(2).strip()
    # Kode standalone (tanpa dash)
    parts = full_text.strip().split(None, 1)
    if len(parts) >= 1 and _PRIMAYA_ITEM_CODE_RE.match(parts[0]):
        return parts[0], parts[1].strip() if len(parts) > 1 else ""
    return "", full_text.strip()


# ─────────────────────────────────────────────
# SPLIT MULTI-PRICE SPAN
# ─────────────────────────────────────────────

def _split_multi_price_span(sp_dict: dict) -> list[dict]:
    txt = sp_dict.get("text", "")
    tokens_raw = re.split(r"\s{2,}", txt.strip())
    if len(tokens_raw) < 2:
        return [sp_dict]
    price_tokens = [t.strip() for t in tokens_raw if t.strip()]
    if len(price_tokens) < 2:
        return [sp_dict]
    price_count = sum(1 for t in price_tokens if is_price_text(t) or t == "-")
    if price_count < 2:
        return [sp_dict]
    x0_total = sp_dict["bbox"][0]
    x1_total = sp_dict["bbox"][2]
    total_width = x1_total - x0_total
    total_len = len(txt)
    if total_len == 0 or total_width <= 0:
        return [sp_dict]
    result = []
    search_start = 0
    for token in price_tokens:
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


def extract_spans(page: fitz.Page) -> list[Span]:
    spans = []
    try:
        blocks = page.get_text("dict")["blocks"]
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


# ─────────────────────────────────────────────
# COLUMN HEADER DETECTION
# ─────────────────────────────────────────────

@dataclass
class ColMap:
    cols:               list[tuple[str, float]]   # [(nama_kelas, x0), ...]
    name_x_end:         float                      # batas kanan zona nama item
    has_single_tarif:   bool = False               # True jika hanya ada kolom "Tarif"
    has_seq:            bool = False
    seq_x_end:          float = 0.0
    remarks_x:          Optional[float] = None
    y_header:           float = 0.0
    y_header_end:       float = 0.0
    y_header_last_row:  float = 0.0


def _tokens_match_primaya(texts: list[str], min_hits: int = 1) -> bool:
    """
    Cek apakah baris mengandung token kelas kamar Primaya.
    Single-tarif ("Tarif") juga dihitung.
    """
    hits = sum(1 for t in texts if t.upper() in ROOM_CLASS_TOKENS)
    return hits >= min_hits


def _is_combined_icu_header(texts: list[str]) -> bool:
    """
    Deteksi header kolom gabungan "I,ICU,ICCU,HCU, NICU,PERINA, ISOLASI"
    yang sering tersebar di beberapa span.
    """
    combined = " ".join(texts).upper().replace(" ", "")
    return "ICU" in combined and "NICU" in combined and ("PERINA" in combined or "ISOLASI" in combined)


def detect_column_map(rows: list[list[Span]], page_height: float = 792.0) -> Optional[ColMap]:
    """
    Deteksi peta kolom untuk halaman Primaya.

    Dua format:
    A) Multi-kelas: III, II, I/ICU/.../ISOLASI, DELUXE, SUITE, PRESIDENT SUITE
    B) Single-tarif: hanya kolom "Tarif" atau "RJ" (rawat jalan)
    """
    candidates: list[tuple[int, list[Span]]] = []

    for idx, row in enumerate(rows):
        texts = [s.text.strip().upper() for s in row]
        if _tokens_match_primaya(texts, min_hits=1):
            # Pastikan bukan baris data biasa
            has_prices = any(is_price_text(s.text) for s in row)
            if not has_prices:
                candidates.append((idx, row))
        # Deteksi header "I,ICU,ICCU,HCU, NICU,PERINA, ISOLASI" multi-span
        elif _is_combined_icu_header(texts):
            has_prices = any(is_price_text(s.text) for s in row)
            if not has_prices:
                candidates.append((idx, row))

    if not candidates:
        return None

    # Pilih kandidat terbaik (paling banyak token kelas)
    best_idx, best_row = max(candidates, key=lambda x: sum(
        1 for s in x[1] if s.text.strip().upper() in ROOM_CLASS_TOKENS
    ))

    # Merge header multi-baris (misal "PRESIDENT" dan "SUITE" di baris berbeda)
    merged_row = list(best_row)
    header_y0    = best_row[0].y0
    header_y_end = max(s.y1 for s in best_row)
    y_header_last_row = header_y0

    for look_idx in range(best_idx + 1, min(best_idx + 4, len(rows))):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = look_y0 - header_y0
        if y_gap > 20:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        is_class_row = _tokens_match_primaya(look_texts, min_hits=1)
        has_prices   = any(is_price_text(s.text) for s in look_row)
        if is_class_row and not has_prices:
            merged_row.extend(look_row)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last_row = look_y0
        elif _is_combined_icu_header(look_texts) and not has_prices:
            merged_row.extend(look_row)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last_row = look_y0
        else:
            break

    merged_row.sort(key=lambda s: s.x0)

    # ── Ekstrak kolom kelas ───────────────────────────────────────────
    raw_class_candidates: list[tuple[str, float]] = []
    has_seq   = False
    seq_x_end = 0.0
    remarks_x = None
    has_single_tarif = False

    # Deteksi kolom ICU gabungan di merged_row
    # Kumpulkan semua span, gabungkan yang merupakan satu header ICU
    icu_spans: list[Span] = []
    other_spans: list[Span] = []

    for sp in merged_row:
        u = sp.text.strip().upper().replace(" ", "")
        # Deteksi bagian dari header ICU gabungan
        if any(tok in u for tok in ["ICU", "ICCU", "HCU", "NICU", "PERINA", "ISOLASI"]):
            # Cek apakah ini token kelas berdiri sendiri
            clean_u = sp.text.strip().upper()
            if clean_u in ROOM_CLASS_TOKENS:
                # Standalone ICU/ICCU/HCU/NICU/PERINA/ISOLASI: mungkin bagian header gabungan
                icu_spans.append(sp)
            else:
                icu_spans.append(sp)
        else:
            other_spans.append(sp)

    # Proses ICU spans: jika ada beberapa ICU-related spans, jadikan satu kolom gabungan
    if icu_spans:
        # Kolom gabungan dimulai dari x0 span ICU pertama
        icu_spans_sorted = sorted(icu_spans, key=lambda s: s.x0)
        icu_x0 = icu_spans_sorted[0].x0
        # Cek apakah ini memang header gabungan (ada "I" atau ada multiple ICU tokens)
        icu_texts = [s.text.strip().upper() for s in icu_spans]
        combined_txt = ",".join(icu_texts).replace(" ", "")
        if len(icu_spans) >= 2 or "," in "".join(icu_texts):
            raw_class_candidates.append(("I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI", icu_x0))
        else:
            # Standalone ICU tokens → tambahkan masing-masing
            for sp in icu_spans:
                u = sp.text.strip().upper()
                if u in ROOM_CLASS_TOKENS:
                    raw_class_candidates.append((u, sp.x0))

    for sp in other_spans:
        u = sp.text.strip().upper()
        if u in REMARKS_LABELS:
            remarks_x = sp.x0
            continue
        if u in {"NO", "NO.", "NO,"}:
            has_seq   = True
            seq_x_end = max(seq_x_end, sp.x1)
            continue
        if u in ROOM_CLASS_TOKENS:
            if u in ("TARIF", "RJ"):
                has_single_tarif = True
            raw_class_candidates.append((normalize_class_name(u), sp.x0))
            continue
        if u in NON_CLASS_TOKENS:
            continue
        # Span lain yang tidak dikenali → skip

    if not raw_class_candidates:
        return None

    raw_class_candidates.sort(key=lambda c: c[1])

    # Merge "PRESIDENT" + "SUITE" jika adjacent
    merged_cols: list[tuple[str, float]] = []
    skip_next = False
    for i, (name, x) in enumerate(raw_class_candidates):
        if skip_next:
            skip_next = False
            continue
        if (name == "PRESIDENT"
                and i + 1 < len(raw_class_candidates)
                and raw_class_candidates[i + 1][0] == "SUITE"
                and abs(raw_class_candidates[i + 1][1] - x) < 40):
            merged_cols.append(("PRESIDENT SUITE", x))
            skip_next = True
        else:
            merged_cols.append((name, x))

    # Deduplikasi
    deduped: list[tuple[str, float]] = []
    seen_names: dict[str, float] = {}
    for name, x in merged_cols:
        if name in seen_names and abs(x - seen_names[name]) < 35:
            continue
        seen_names[name] = x
        deduped.append((name, x))

    class_cols = deduped
    if not class_cols:
        return None

    first_price_x = class_cols[0][1]
    name_x_end    = first_price_x - 5.0

    return ColMap(
        cols=class_cols,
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
# PAGE HEADER DETECTION
# ─────────────────────────────────────────────

def detect_page_headers(rows: list[list[Span]], page_width: float = 612.0) -> list[tuple[float, str]]:
    """
    Deteksi judul halaman (section utama) dari teks bold di bagian atas halaman.
    Contoh: "TARIF JASA KONSULTASI", "TARIF KAMAR PERAWATAN"
    """
    headers: list[tuple[float, str]] = []
    for row in rows:
        texts = [s.text.strip() for s in row]
        combined = " ".join(texts).strip()
        if not combined:
            continue
        # Skip baris dengan harga
        if any(is_price_text(t) for t in texts):
            continue
        is_bold_row = any(s.bold for s in row)
        if is_bold_row and _PAGE_HEADER_RE.match(combined):
            headers.append((row[0].y0, combined))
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
    """
    Baris section (sub-kategori dalam tabel): bold, tidak ada harga.
    Contoh: "DOKTER UMUM", "DOKTER SPESIALIS", "RAWAT JALAN", "RAWAT INAP"
    """
    texts = [s.text for s in row]
    if any(is_price_text(t) for t in texts):
        return False
    if any(s.bold for s in row):
        for sp in row:
            if sp.x0 >= col_map.name_x_end - 5:
                if is_price_text(sp.text):
                    return False
        return True
    return False


def is_data_row(row: list[Span], col_map: ColMap) -> bool:
    for sp in row:
        if sp.x0 >= col_map.name_x_end - 5:
            if is_price_text(sp.text) or sp.text.strip() == "-":
                return True
    return False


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
    if all(s.bold for s in left_spans) and txt.isupper() and len(txt) > 15:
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
    x_tol: float = 25.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    col_names  = [c[0] for c in col_map.cols]
    col_xs     = [c[1] for c in col_map.cols]
    n_cols     = len(col_names)
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    for sp in row:
        if sp.x0 < col_map.name_x_end - 5:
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


# ─────────────────────────────────────────────
# ITEM NAME EXTRACTION
# ─────────────────────────────────────────────

def extract_item_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    """
    Ekstrak (item_code, item_name) dari baris data.

    Di Primaya, kode item ada di dalam teks nama (misal "DR003 - Konsultasi Dokter Umum").
    Fungsi ini mengambil semua teks di zona kiri, lalu memisahkan kode dan nama.
    """
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    name_parts = []
    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue
        # Skip nomor urut
        if col_map.has_seq and sp.x0 <= col_map.seq_x_end + 5:
            if _SEQ_NUM_RE.match(txt):
                continue
        if not is_price_text(txt) and txt != "-":
            name_parts.append(txt)

    full_text = " ".join(name_parts).strip()
    item_code, item_name = extract_code_and_name(full_text)
    return item_code, item_name


# ─────────────────────────────────────────────
# PRE-MERGE ROWS
# ─────────────────────────────────────────────

def pre_merge_rows(
    rows: list[list[Span]],
    col_map: ColMap,
    y_merge_limit: float = 80.0,
) -> list[list[Span]]:
    """
    Gabungkan baris nama-only dengan baris harga berikutnya jika terpisah.
    """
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

        # Nama-only diikuti baris harga
        if has_name and not has_price and i + 1 < len(rows):
            next_row  = rows[i + 1]
            next_y    = next_row[0].y0
            y_dist    = next_y - row_y
            if y_dist <= y_merge_limit and not _row_is_header_candidate(next_row):
                next_has_name  = _row_has_name_content(next_row, name_x_end)
                next_has_price = _row_has_price_content(next_row, name_x_end)
                if next_has_price and not next_has_name:
                    combined_spans = list(row) + list(next_row)
                    combined_spans.sort(key=lambda s: s.x0)
                    merged.append(combined_spans)
                    i += 2
                    continue

        merged.append(row)
        i += 1

    return merged


# ─────────────────────────────────────────────
# MAIN PAGE PARSER
# ─────────────────────────────────────────────

@dataclass
class TariffItem:
    hospital:        str
    file:            str
    page:            int
    section:         str           # judul halaman, misal "TARIF JASA KONSULTASI"
    sales_item_type: str           # sub-kategori dalam tabel, misal "DOKTER UMUM"
    item_code:       str           # kode item, misal "DR003"
    item_name:       str           # nama item, misal "Konsultasi Dokter Umum"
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
) -> tuple[list[TariffItem], Optional[ColMap], str, str]:
    """
    Parse satu halaman PDF Primaya.

    Returns: (items, col_map, current_section, current_sales_type)
    """
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_type

    rows = group_into_rows(spans)
    page_width = page.rect.width

    # ── Deteksi judul halaman (section utama) ──────────────────────────
    page_headers = detect_page_headers(rows, page_width)

    # ── Deteksi peta kolom ─────────────────────────────────────────────
    col_map = detect_column_map(rows, page_height=page.rect.height)
    if col_map is None:
        col_map = inherited_col_map
    if col_map is None:
        return [], None, inherited_section, inherited_type

    # ── Pre-merge baris nama+harga yang terpisah ───────────────────────
    rows = pre_merge_rows(rows, col_map)

    items: list[TariffItem] = []
    current_section  = inherited_section
    current_type     = inherited_type
    last_item: Optional[TariffItem] = None
    next_header_idx  = 0

    for row in rows:
        row_y = row[0].y0

        # ── Update section dari page header ───────────────────────────
        while (next_header_idx < len(page_headers)
               and page_headers[next_header_idx][0] <= row_y):
            current_section = page_headers[next_header_idx][1]
            current_type    = ""  # reset sub-kategori saat masuk section baru
            next_header_idx += 1

        # ── Skip baris header kolom ────────────────────────────────────
        if col_map.y_header <= row_y <= col_map.y_header_last_row + 1:
            continue

        # ── Baris section (sub-kategori) ───────────────────────────────
        if is_section_header(row, col_map):
            txt = " ".join(s.text for s in row if s.x0 < col_map.name_x_end + 30).strip()
            if txt and not is_price_text(txt):
                # Cek apakah ini page header (TARIF ...) bukan sub-kategori
                if _PAGE_HEADER_RE.match(txt):
                    current_section = txt
                    current_type    = ""
                else:
                    current_type = txt
            continue

        # ── Baris data ─────────────────────────────────────────────────
        if is_data_row(row, col_map):
            item_code, item_name = extract_item_name(row, col_map)
            prices_int, prices_raw = assign_prices(row, col_map)
            remarks = ""
            if col_map.remarks_x:
                rem_spans = [s for s in row if s.x0 >= col_map.remarks_x - 10]
                remarks = " ".join(s.text for s in rem_spans).strip()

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

        elif last_item and is_orphan_continuation(row, col_map):
            # Tempel teks lanjutan ke item_name terakhir
            cont_spans = [s for s in row if s.x0 < col_map.name_x_end + 10]
            cont_txt = " ".join(s.text for s in cont_spans).strip()
            if cont_txt:
                last_item.item_name = (last_item.item_name + " " + cont_txt).strip()

    return items, col_map, current_section, current_type


# ─────────────────────────────────────────────
# PDF PARSER
# ─────────────────────────────────────────────

def parse_pdf(pdf_path: str | Path) -> list[dict]:
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    doc = fitz.open(str(pdf_path))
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
        )
        all_items.extend(items)
    doc.close()
    return [asdict(item) for item in all_items]


# ─────────────────────────────────────────────
# BATCH PARSER
# ─────────────────────────────────────────────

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
