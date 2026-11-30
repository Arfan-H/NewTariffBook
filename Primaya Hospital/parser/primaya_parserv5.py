"""
primaya_parser.py  (fixed v3)
==============================
Fix dari v2:

BUG 5 – Kolom DELUXE A & B dan PRESIDENT SUITE tidak terdeteksi
  Root cause: Grouping span header menggunakan x0 untuk menghitung grp_cx.
  "I" berada di x0=397.3 dan "DELUXE A &" di x0=428.1 → selisih 30.8px ≤ 40px
  sehingga "DELUXE A &" masuk grup "I" secara salah → hanya 5 kolom terdeteksi
  (bukan 7), 2 harga terakhir (DELUXE, PRESIDENT SUITE) hilang.

  Perbaikan: gunakan cx = (x0+x1)/2 untuk proximity matching.
  Dengan cx: I.cx=400.7, DELUXE A&.cx=454.8 → selisih 54.1px > 40 → grup terpisah.
  B.cx=454.8 → bergabung dengan DELUXE (selisih 0) ✓
  PRESIDENT.cx=560.8, SUITE(2nd).cx=561.2 → bergabung ✓

BUG 1 – Harga masuk ke remarks, bukan ke kolom kelas
BUG 2 – Mismatch jumlah kolom vs jumlah nilai harga (PRESIDENT SUITE 2 baris)
BUG 3 – assign_prices x_tol terlalu ketat
BUG 4 – remarks string diisi harga yang seharusnya masuk kolom
(semua sudah difix di v2)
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

ROOM_CLASS_TOKENS = {
    "I", "II", "III",
    "KELAS I", "KELAS II", "KELAS III",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "DELUXE", "DELUXE A", "DELUXE B", "DELUXE A & B", "DELUXE A DAN B",
    "SUITE", "PRESIDENT SUITE", "PRESIDENTIAL SUITE",
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC", "PERINA", "ISOLASI",
    "VIP", "VVIP", "EXECUTIVE", "EXECUTIVE SUITE",
    "BASIC", "STANDARD", "STANDAR",
    "OPD", "ODC", "UGD", "IGD",
    "TARIF", "RJ",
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
_SEQ_NUM_RE   = re.compile(r"^\d{1,3}\.?$")
_PRIMAYA_ITEM_CODE_RE = re.compile(r"^[A-Z]{1,4}\d{2,6}[A-Z]?$")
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


def normalize_col_name(raw: str) -> str:
    u = raw.strip().upper()
    if re.match(r"^DELUXE", u):
        return "DELUXE"
    if "PRESIDENT" in u and "SUITE" in u:
        return "PRESIDENT SUITE"
    if u == "PRESIDENTIAL SUITE":
        return "PRESIDENT SUITE"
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
    m = re.match(r"^([A-Z]{1,4}\d{2,6}[A-Z]?)\s*[-–]\s*(.+)$", full_text.strip())
    if m:
        return m.group(1), m.group(2).strip()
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

    @property
    def cx(self) -> float:
        """Center x — digunakan untuk column proximity matching."""
        return (self.x0 + self.x1) / 2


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
    # cols: [(nama, x0_grp, x1_grp), ...]
    # Catatan: x0_grp dan x1_grp adalah batas fisik span header.
    # Untuk price matching, gunakan cx_grp = (x0+x1)/2 via col_cx property.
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
    hits = sum(
        1 for t in texts
        if t.upper() in ROOM_CLASS_TOKENS or normalize_col_name(t) in ROOM_CLASS_TOKENS
    )
    return hits >= min_hits


def _is_icu_related(text: str) -> bool:
    u = text.strip().upper().replace(" ", "")
    return any(tok in u for tok in ["ICU", "ICCU", "HCU", "NICU", "PERINA", "ISOLASI"])


def detect_column_map(rows: list[list[Span]], page_height: float = 792.0) -> Optional["ColMap"]:
    """
    Deteksi peta kolom.

    FIX BUG 5 (v3): Grouping span header menggunakan cx = (x0+x1)/2, bukan x0.
    Dengan cx:
      - "I".cx=400.7 vs "DELUXE A &".cx=454.8 → selisih 54.1 > 40 → grup terpisah ✓
      - "DELUXE A &".cx=454.8 vs "B".cx=454.8 → selisih 0 → grup sama ✓
      - "PRESIDENT".cx=560.8 vs "SUITE"(2nd).cx=561.2 → selisih 0.4 → grup sama ✓

    FIX BUG 2 (v2): Merge header multi-baris menggunakan proximity x.
    FIX BUG 1 (v2): remarks_x hanya di-set jika kolom REMARKS/CATATAN/NOTE sungguh ada.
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

    best_idx, best_row = max(candidates, key=lambda x: sum(
        1 for s in x[1] if s.text.strip().upper() in ROOM_CLASS_TOKENS
    ))

    # ── Merge header multi-baris ──────────────────────────────────────
    all_header_spans: list[Span] = list(best_row)
    header_y0        = best_row[0].y0
    header_y_end     = max(s.y1 for s in best_row)
    y_header_last_row = header_y0

    # FIX BUG 6: juga lihat ke ATAS (backward) dari best_row.
    # "DELUXE A &" dan "PRESIDENT" bisa berada di baris y lebih kecil
    # (baris di atas) karena teks dua baris — best_row hanya dipilih
    # berdasarkan hit count, bukan posisi y.
    for look_idx in range(best_idx - 1, max(best_idx - 6, -1), -1):
        look_row  = rows[look_idx]
        look_y0   = look_row[0].y0
        y_gap     = header_y0 - look_y0   # gap ke atas (positif = lebih tinggi)
        if y_gap > 30:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        has_prices = any(is_price_text(s.text) for s in look_row)
        is_class   = _tokens_match_primaya(look_texts, 1) or any(_is_icu_related(t) for t in look_texts)
        if is_class and not has_prices:
            all_header_spans.extend(look_row)
            header_y0    = min(header_y0, look_y0)   # perluas ke atas
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
        else:
            break

    # Lihat ke BAWAH (forward) dari best_row
    for look_idx in range(best_idx + 1, min(best_idx + 6, len(rows))):
        look_row  = rows[look_idx]
        look_y0   = look_row[0].y0
        y_gap     = look_y0 - best_row[0].y0   # gap dari best_row ke bawah
        if y_gap > 30:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        has_prices = any(is_price_text(s.text) for s in look_row)
        is_class   = _tokens_match_primaya(look_texts, 1) or any(_is_icu_related(t) for t in look_texts)
        if is_class and not has_prices:
            all_header_spans.extend(look_row)
            header_y_end = max(header_y_end, max(s.y1 for s in look_row))
            y_header_last_row = look_y0
        else:
            break

    all_header_spans.sort(key=lambda s: s.x0)

    # ── FIX BUG 5: Grouping span header berdasarkan cx, bukan x0 ──────
    # cx = (x0+x1)/2 memisahkan kolom yang x0-nya berdekatan tapi cx-nya jauh.
    # Contoh: "I" x0=397.3 cx=400.7 vs "DELUXE A &" x0=428.1 cx=454.8
    #   Pakai x0: |428.1-397.3| = 30.8 ≤ 40 → SALAH (masuk grup I)
    #   Pakai cx: |454.8-400.7| = 54.1 > 40  → BENAR (grup terpisah)
    groups: list[list[Span]] = []
    for sp in all_header_spans:
        sp_cx = sp.cx  # (x0+x1)/2
        placed = False
        for grp in groups:
            grp_cx = sum(s.cx for s in grp) / len(grp)
            if abs(sp_cx - grp_cx) <= 40:
                grp.append(sp)
                placed = True
                break
        if not placed:
            groups.append([sp])

    # ── Konversi grup → kolom ─────────────────────────────────────────
    raw_cols: list[tuple[str, float, float]] = []  # (nama, x0_min, x1_max)
    has_single_tarif = False
    has_seq   = False
    seq_x_end = 0.0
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
        x0_grp   = min(s.x0 for s in grp)
        x1_grp   = max(s.x1 for s in grp)

        if col_name_raw in {"NO", "NO.", "NO,"}:
            has_seq   = True
            seq_x_end = max(seq_x_end, x1_grp)
            continue

        # Skip token "B" standalone (sisa "DELUXE A & B" yang terpotong salah)
        if col_name_raw == "B" and len(grp) == 1:
            continue

        # KETERANGAN/PELAYANAN adalah kolom nama item, bukan remarks
        if col_name in {"KETERANGAN", "PELAYANAN", "NAMA ITEM", "DESCRIPTION"}:
            continue

        # Hanya REMARKS/CATATAN/NOTE yang jadi remarks_x
        if col_name in REMARKS_LABELS:
            remarks_x = x0_grp
            continue

        if col_name in NON_CLASS_TOKENS:
            continue

        if _is_icu_related(col_name) and col_name not in ROOM_CLASS_TOKENS:
            col_name = "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI"

        if col_name in ROOM_CLASS_TOKENS or _is_icu_related(col_name):
            if col_name in ("TARIF", "RJ"):
                has_single_tarif = True
            raw_cols.append((col_name, x0_grp, x1_grp))

    if not raw_cols:
        return None

    raw_cols.sort(key=lambda c: c[1])

    # Deduplikasi (same name + close x)
    deduped: list[tuple[str, float, float]] = []
    seen: dict[str, float] = {}
    for name, x0, x1 in raw_cols:
        if name in seen and abs(x0 - seen[name]) < 35:
            continue
        seen[name] = x0
        deduped.append((name, x0, x1))

    if not deduped:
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
# FALLBACK COLUMN MAP  (halaman single-price tanpa header kelas)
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
            if _YEAR_HEADER_RE.match(sp.text.strip()):
                price_col_span = sp
            elif u in {"TARIF", "HARGA", "BIAYA", "JUMLAH"}:
                price_col_span = sp
            elif u in _NAME_COL_LABELS:
                name_col_span = sp

        if price_col_span is None:
            continue

        found_data = False
        for look_row in rows[idx + 1: idx + 5]:
            has_name  = any(
                not is_price_text(s.text) and s.text.strip() and s.text.strip() != "-"
                for s in look_row if s.x0 < price_col_span.x0
            )
            has_price = any(
                (is_price_text(s.text) or s.text.strip() == "-")
                and s.x0 >= price_col_span.x0 - 20
                for s in look_row
            )
            if has_name and has_price:
                found_data = True
                break

        if not found_data:
            continue

        col_label = price_col_span.text.strip().upper()
        header_y0    = row[0].y0
        header_y_end = max(s.y1 for s in row)
        name_x_end   = price_col_span.x0 - 5.0

        return ColMap(
            cols=[(col_label, price_col_span.x0, price_col_span.x1)],
            name_x_end=name_x_end,
            has_single_tarif=True,
            has_seq=False,
            seq_x_end=0.0,
            remarks_x=None,
            y_header=header_y0,
            y_header_end=header_y_end,
            y_header_last_row=header_y0,
        )

    return None


# ─────────────────────────────────────────────
# PAGE HEADER DETECTION
# ─────────────────────────────────────────────

def detect_page_headers(rows: list[list[Span]], page_width: float = 612.0) -> list[tuple[float, str]]:
    headers: list[tuple[float, str]] = []
    for row in rows:
        texts = [s.text.strip() for s in row]
        combined = " ".join(texts).strip()
        if not combined:
            continue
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
    texts = [s.text for s in row]
    texts_upper = [t.strip().upper() for t in texts]

    if any(is_price_text(t) for t in texts):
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
        return True
    return False


def is_data_row(row: list[Span], col_map: ColMap) -> bool:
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
# PRICE ASSIGNMENT  (menggunakan col_cx untuk matching)
# ─────────────────────────────────────────────

def assign_prices(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 40.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    col_names = [c[0] for c in col_map.cols]
    # FIX BUG 5: gunakan cx=(x0+x1)/2 kolom header untuk matching yang akurat
    col_cxs   = col_map.col_cx   # list[float]
    n_cols    = len(col_names)
    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    for sp in row:
        if sp.x0 < col_map.name_x_end - 20:
            continue

        if col_map.remarks_x is not None and sp.x0 >= col_map.remarks_x - 10:
            continue

        txt = sp.text.strip()
        if not txt:
            continue
        if not (is_price_text(txt) or txt == "-"):
            continue

        # cx sub-span harga untuk matching
        sp_cx = sp.cx

        # Cari kolom terdekat berdasarkan cx
        best_col  = None
        best_dist = float("inf")
        for i, ccx in enumerate(col_cxs):
            dist = abs(sp_cx - ccx)
            if dist < best_dist:
                best_dist = dist
                best_col  = i

        if best_col is None:
            continue

        # Fallback jika masih di luar toleransi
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
        if prices_raw[name]:  # sudah terisi → skip duplikat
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

def extract_item_name(row: list[Span], col_map: ColMap) -> tuple[str, str]:
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)
    name_parts = []
    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue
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
) -> tuple[list[TariffItem], Optional[ColMap], str, str]:
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section, inherited_type

    rows = group_into_rows(spans)
    page_width = page.rect.width

    page_headers = detect_page_headers(rows, page_width)

    col_map = detect_column_map(rows, page_height=page.rect.height)
    if col_map is None:
        col_map = detect_column_map_fallback(rows)
    if col_map is None:
        col_map = inherited_col_map
    if col_map is None:
        return [], None, inherited_section, inherited_type

    rows = pre_merge_rows(rows, col_map)

    items: list[TariffItem] = []
    current_section  = inherited_section
    current_type     = inherited_type
    last_item: Optional[TariffItem] = None
    next_header_idx  = 0

    for row in rows:
        row_y = row[0].y0

        while (next_header_idx < len(page_headers)
               and page_headers[next_header_idx][0] <= row_y):
            current_section = page_headers[next_header_idx][1]
            current_type    = ""
            next_header_idx += 1

        if col_map.y_header <= row_y <= col_map.y_header_last_row + 1:
            continue

        if is_section_header(row, col_map):
            txt = " ".join(s.text for s in row if s.x0 < col_map.name_x_end + 30).strip()
            if txt and not is_price_text(txt):
                if txt.upper() in _NAME_COL_LABELS:
                    pass
                elif _PAGE_HEADER_RE.match(txt):
                    current_section = txt
                    current_type    = ""
                else:
                    current_type = txt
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

        elif last_item and is_orphan_continuation(row, col_map):
            cont_spans = [s for s in row if s.x0 < col_map.name_x_end + 10]
            cont_txt = " ".join(s.text for s in cont_spans).strip()
            if cont_txt:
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
