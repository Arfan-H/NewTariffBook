"""
siloam_parserv19.py
====================
Perbaikan v19 (dari v18b) — output dipisah menjadi 2 file JSON:

  FORMAT WIDE (format 1):
    Halaman yang tabelnya memiliki kelas harga sebagai kolom (ED, OPD, BASIC, dst.)
    Output: <stem>_wide.json
    Fields per item:
      hospital, file, page, section,
      item_code, item_name, sales_item_type,
      prices (dict: kelas → int),
      raw_price_text (dict: kelas → str),
      remarks

  FORMAT SHKD / PER KELAS (format 2):
    Halaman yang setiap barisnya memiliki kolom Class (1 baris = 1 kelas + 1 harga)
    Dideteksi dari kehadiran header: Organization | Sales Price | Class | Code | Name | Price | ...
    Output: <stem>_perkelas.json
    Fields per item:
      organization, sales_price, class, code,
      name, price, price_raw,
      sales_item_group, sales_item_type

  Perubahan dari v18b:
    NEW 19a – deteksi halaman SHKD via _page_is_shkd_format() berbasis teks header.
    NEW 19b – parse_pdf() memisah all_wide / all_shkd dan mereturn keduanya.
    NEW 19c – parse_shkd_page() — parser baru khusus format SHKD (group-by-Y).
    NEW 19d – parse_folder() / __main__ menyimpan 2 file JSON terpisah.
    KEEP     – Semua logika v18b untuk format wide tidak diubah sama sekali.
"""
import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional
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
}
NON_CLASS_TOKENS = {
    "ITEM", "NAMA ITEM", "NAMA PEMERIKSAAN", "SALES ITEM",
    "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
    "SALES ITEM TYPE", "EXAMINATION TYPE",
    "CODE", "KODE ITEM", "KODE", "NO", "NO.",
    "ROOM", "ROOM TYPE", "TYPE", "HOSPITALS", "REMARKS",
    "OPERATING",
}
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
_SEQ_NUM_RE   = re.compile(r"^\d{1,3}\.?$")
_ITEM_CODE_RE = re.compile(r"^\d{7,13}[A-Z]?$")
_SALES_ID_RE  = re.compile(r"^\d{5,6}$")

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
                candidate = sorted(row + next_row, key=lambda s: s.x0)
                if _has_multiple_anchor_bands(candidate, band_gap=20.0):
                    break
            row = sorted(row + next_row, key=lambda s: s.x0)
            i += 1
        merged.append(row)
        i += 1
    return merged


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
    remarks_x:          Optional[float] = None
    y_header:           float = 0.0
    y_header_end:       float = 0.0
    y_header_last_row:  float = 0.0
    inline_section_x:   Optional[float] = None
    inline_type_x:      Optional[float] = None
    sales_id_x_start:   float = 0.0
    sales_id_x_end:     float = 0.0
    is_shkd_format:     bool  = False
    shkd_name_x:        float = 0.0
    shkd_group_x:       float = 0.0
    shkd_group_x1:      float = 0.0   # x1 (right edge) dari header "Sales Item Group"
    shkd_type_x1:       float = 0.0   # x1 (right edge) dari header "Sales Item Type"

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

def detect_column_map(rows: list[list[Span]], page_height: float = 841.0) -> Optional["ColMap"]:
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
        if (sp.x0 < first_price_x
                and (_SECTION_LETTER_RE.match(combined) or _SECTION_NUMBER_RE.match(combined)
                     or (sp.bold and len(combined) > 5))):
            section_in_header = combined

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

    return ColMap(
        cols=class_cols,
        name_x_end=name_x_end,
        has_code=has_code,
        has_type=has_type,
        has_seq=has_seq,
        seq_x_end=seq_x_end,
        section_in_header=section_in_header,
        remarks_x=remarks_x,
        y_header=header_y0,
        y_header_end=header_y_end,
        y_header_last_row=y_header_last_row,
        inline_section_x=inline_section_x,
        inline_type_x=inline_type_x,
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
    has_price = any(is_price_text(t) for t in texts)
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
    if any(s.bold for s in row):
        for sp in row:
            if sp.x0 >= col_map.name_x_end - 5:
                if is_price_text(sp.text):
                    return False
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
    is_bold_row = any(s.bold for s in row)
    matches_pattern = (
        _SECTION_LETTER_RE.match(combined)
        or _SECTION_NUMBER_RE.match(combined)
        or (is_bold_row and combined.isupper() and len(combined) > 5)
        or re.match(r"^\d+\.\s+\S", combined)
    )
    return bool(matches_pattern)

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
    sales_type = " ".join(sales_type_parts).strip()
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
    page:                fitz.Page,
    page_num:            int,
    hospital:            str,
    filename:            str,
    inherited_col_map:   Optional[ColMap] = None,
    inherited_section:   str = "",
) -> tuple[list[TariffItem], Optional[ColMap], str]:
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section

    rows = group_into_rows_multiline(spans)
    page_width = page.rect.width

    simple_table = detect_simple_table(rows)
    if simple_table:
        return _parse_simple_table_page(
            rows, simple_table, page_num, hospital, filename, inherited_section
        )

    standalone_sections: list[tuple[float, str]] = []
    for row in rows:
        if is_standalone_section_header(row, page_width):
            txt = " ".join(s.text for s in row).strip()
            standalone_sections.append((row[0].y0, txt))

    col_map_primary = detect_column_map(rows, page_height=page.rect.height)
    if col_map_primary is None:
        col_map_primary = inherited_col_map
    if col_map_primary is None:
        return [], None, inherited_section

    processed_ys: set[float] = set()
    all_col_maps: list[tuple[float, ColMap]] = []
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
        cm = detect_column_map(sub_rows, page_height=page.rect.height)
        if cm is not None:
            processed_ys.add(y)
            all_col_maps.append((row[0].y0, cm))

    if not all_col_maps:
        all_col_maps.append((col_map_primary.y_header, col_map_primary))

    zone_boundaries = [(cm_y, cm) for cm_y, cm in all_col_maps]
    zone_boundaries.sort(key=lambda z: z[0])

    def get_col_map_for_y(y: float) -> ColMap:
        best_cm = all_col_maps[0][1]
        for cm_y, cm in all_col_maps:
            if y >= cm_y - 5:
                best_cm = cm
        return best_cm

    def build_merged_rows(rows: list[list[Span]]) -> list[list[Span]]:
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
    last_item: Optional[TariffItem] = None
    pending:   Optional[PendingItem] = None
    active_col_map = col_map_primary
    last_col_map   = col_map_primary
    next_standalone_idx = 0
    last_inline_name_x: Optional[float] = None
    last_inline_type_x: Optional[float] = None
    carried_item_name: str = ""
    carried_sales_type: str = ""

    for row_idx, row in enumerate(rows):
        row_y = row[0].y0
        active_col_map = get_col_map_for_y(row_y)
        last_col_map   = active_col_map

        while (next_standalone_idx < len(standalone_sections)
               and standalone_sections[next_standalone_idx][0] <= row_y):
            current_section = standalone_sections[next_standalone_idx][1]
            next_standalone_idx += 1

        is_header_row = False
        for cm_y, cm in all_col_maps:
            if cm.y_header <= row_y <= cm.y_header_last_row + 1:
                is_header_row = True
                if cm.section_in_header:
                    current_section = cm.section_in_header
                break

        if is_header_row:
            continue

        if is_section_header(row, active_col_map):
            txt = " ".join(
                s.text for s in row
                if s.x0 < active_col_map.name_x_end + 20
                and s.text.strip().upper() not in {
                    "CODE", "KODE", "NAME", "NAMA", "SALES ITEM TYPE",
                    "SALES ITEM GROUP", "ITEM GROUP", "DESCRIPTION",
                    "SERVICE NAME", "SERVICE CODE", "REMARKS",
                }
            ).strip()
            if txt and not is_price_text(txt):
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
                current_section = txt
            continue

        inline_sec = extract_inline_section(row, active_col_map)
        if inline_sec:
            current_section = inline_sec

        if last_item and not pending and is_orphan_continuation(row, active_col_map):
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

        if pending and not has_only_prices(row, active_col_map) and not is_data_row(row, active_col_map):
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
            if name:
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

    return items, last_col_map, current_section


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


# ═══════════════════════════════════════════════════════════════════════════
# NEW v19 – SHKD PAGE DETECTION & PARSER
# ═══════════════════════════════════════════════════════════════════════════

_SHKD_HEADER_REQUIRED = {"organization", "class", "code", "name"}

def _page_is_shkd_format(page: fitz.Page) -> bool:
    """Return True jika halaman menggunakan format SHKD (per-kelas).

    Deteksi dilakukan dengan mencari teks header khas format SHKD:
    Organization, Class, Code, Name — semuanya harus ada di halaman yang sama.
    Cukup dicek dari teks mentah halaman (cepat, tanpa parse span detail).
    """
    try:
        text_lower = page.get_text("text").lower()
    except Exception:
        return False
    return all(kw in text_lower for kw in _SHKD_HEADER_REQUIRED)


_SHKD_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$"
    r"|^\d{4,10}$"
    r"|^\d{1,3}[.,]\d{3}$"
)

def _shkd_is_price(txt: str) -> bool:
    t = txt.strip().rstrip(".,").replace(" ", "")
    return bool(t and _SHKD_PRICE_RE.match(t))

def _shkd_parse_price(txt: str) -> Optional[int]:
    t = txt.strip().rstrip(".,").replace(" ", "").replace(".", "").replace(",", "")
    try:
        return int(t)
    except ValueError:
        return None

# Threshold X kolom untuk format SHKD (diverifikasi dari PDF Yogyakarta 2026).
# Urutan dari kanan ke kiri — pertama threshold yang cocok menang.
_SHKD_COL_THRESHOLDS: list[tuple[float, str]] = [
    (720, "sales_item_type"),
    (615, "sales_item_group"),
    (560, "price"),
    (295, "name"),
    (240, "code"),
    (160, "class"),
    (110, "sales_price"),
    (  0, "organization"),
]

def _shkd_assign_col(x: float) -> str:
    for threshold, col in _SHKD_COL_THRESHOLDS:
        if x >= threshold:
            return col
    return "organization"

_SHKD_HEADER_TOKENS = {
    "organization", "sales price", "class", "code",
    "name", "price", "sales item group", "sales item type",
}

def _shkd_row_is_header(row_spans: list[tuple[float, str]]) -> bool:
    """True jika baris adalah baris header SHKD."""
    texts = {txt.strip().lower() for _, txt in row_spans}
    # cek single-token
    if _SHKD_HEADER_REQUIRED & texts:
        return True
    # cek 2-token berurutan
    txts_list = [txt.strip().lower() for _, txt in row_spans]
    for i in range(len(txts_list) - 1):
        combined = txts_list[i] + " " + txts_list[i+1]
        if combined in _SHKD_HEADER_TOKENS:
            return True
    return False

def _shkd_row_is_garbage(row_spans: list[tuple[float, str]]) -> bool:
    """Buang baris footer / watermark (semua span di x > 300 tanpa Code/Name)."""
    if not row_spans:
        return True
    min_x = min(x for x, _ in row_spans)
    return min_x > 300


def parse_shkd_page(
    page: fitz.Page,
    page_num: int,
    hospital: str,
    filename: str,
) -> list[dict]:
    """Parse satu halaman format SHKD → list of dict (1 dict = 1 baris / 1 kelas).

    Kolom output:
      organization, sales_price, class, code,
      name, price, price_raw, sales_item_group, sales_item_type
    """
    try:
        blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
    except Exception:
        return []

    # Kumpulkan semua span (y0, x0, text) dari seluruh halaman
    all_spans: list[tuple[float, float, str]] = []
    for block in blocks:
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if txt:
                    all_spans.append((
                        round(sp["bbox"][1], 0),   # y0
                        round(sp["bbox"][0], 1),   # x0
                        txt,
                    ))

    if not all_spans:
        return []

    # Group by Y dengan toleransi 3px
    all_spans.sort()
    y_groups: dict[float, list[tuple[float, str]]] = {}
    for y, x, txt in all_spans:
        placed = False
        for ky in y_groups:
            if abs(y - ky) <= 3:
                y_groups[ky].append((x, txt))
                placed = True
                break
        if not placed:
            y_groups[y] = [(x, txt)]

    rows: list[dict] = []
    for y in sorted(y_groups.keys()):
        row_spans = sorted(y_groups[y], key=lambda s: s[0])  # sort by x

        if _shkd_row_is_header(row_spans):
            continue
        if _shkd_row_is_garbage(row_spans):
            continue

        # Assign setiap span ke kolom
        row: dict[str, str] = {
            "organization": "", "sales_price": "", "class": "", "code": "",
            "name": "", "price_raw": "", "sales_item_group": "", "sales_item_type": "",
        }
        for x, txt in row_spans:
            col = _shkd_assign_col(x)
            col_key = col if col != "price" else "price_raw"
            row[col_key] = (row[col_key] + " " + txt).strip() if row[col_key] else txt

        # Filter baris kosong
        if not row["code"] and not row["name"] and not row["class"]:
            continue
        if not row["class"] and not row["code"]:
            continue

        # Konversi harga
        price_val: Optional[int] = None
        if row["price_raw"] and _shkd_is_price(row["price_raw"]):
            price_val = _shkd_parse_price(row["price_raw"])

        rows.append({
            "hospital":         hospital,
            "file":             filename,
            "page":             page_num,
            "organization":     row["organization"],
            "sales_price":      row["sales_price"],
            "class":            row["class"],
            "code":             row["code"],
            "name":             row["name"],
            "price":            price_val,
            "price_raw":        row["price_raw"],
            "sales_item_group": row["sales_item_group"],
            "sales_item_type":  row["sales_item_type"],
        })

    return rows


# ═══════════════════════════════════════════════════════════════════════════
# parse_pdf – menghasilkan 2 list terpisah (wide & shkd)
# ═══════════════════════════════════════════════════════════════════════════

def parse_pdf(
    pdf_path: str | Path,
) -> tuple[list[dict], list[dict]]:
    """Parse satu PDF → (wide_items, shkd_items).

    wide_items : format lebar (kelas sebagai kolom), struktur sama dengan v18b.
    shkd_items : format per-kelas (SHKD), 1 baris = 1 kelas + 1 harga.

    Deteksi format per halaman: jika halaman mengandung header SHKD
    (Organization / Class / Code / Name) → parse_shkd_page(); selain itu
    → parse_page() seperti biasa.
    """
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    doc = fitz.open(str(pdf_path))

    all_wide:  list[TariffItem] = []
    all_shkd:  list[dict]       = []
    col_map:   Optional[ColMap] = None
    section:   str              = ""
    # Setelah pertama kali menemukan halaman SHKD, semua halaman berikutnya
    # dianggap SHKD juga (format tidak berbalik ke wide di tengah PDF).
    shkd_mode: bool = False

    for page_num in range(len(doc)):
        page = doc[page_num]

        if not shkd_mode and _page_is_shkd_format(page):
            shkd_mode = True

        if shkd_mode:
            shkd_rows = parse_shkd_page(
                page=page, page_num=page_num + 1,
                hospital=hospital, filename=pdf_path.name,
            )
            all_shkd.extend(shkd_rows)
        else:
            items, col_map, section = parse_page(
                page=page, page_num=page_num + 1,
                hospital=hospital, filename=pdf_path.name,
                inherited_col_map=col_map, inherited_section=section,
            )
            all_wide.extend(items)

    doc.close()
    return [asdict(item) for item in all_wide], all_shkd


# ═══════════════════════════════════════════════════════════════════════════
# parse_folder – simpan 2 JSON per PDF (atau 2 JSON gabungan jika folder)
# ═══════════════════════════════════════════════════════════════════════════

def _save_json(data: list[dict], path: Path, label: str, verbose: bool) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    if verbose:
        size_kb = path.stat().st_size / 1024
        print(f"    → {path.name} ({len(data)} item, {size_kb:.1f} KB) [{label}]")


def parse_folder(
    folder: str | Path,
    output_dir: Optional[str | Path] = None,
    verbose: bool = True,
) -> tuple[list[dict], list[dict]]:
    """Parse semua PDF dalam folder → 2 file JSON (wide + per-kelas).

    File output:
      <output_dir>/siloam_wide.json      — semua item format lebar
      <output_dir>/siloam_perkelas.json  — semua item format per-kelas (SHKD)
    """
    folder = Path(folder)
    out_dir = Path(output_dir) if output_dir else folder
    out_dir.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(folder.rglob("*.pdf"))
    if verbose:
        print(f"Ditemukan {len(pdf_files)} PDF di {folder}")

    all_wide:  list[dict] = []
    all_shkd:  list[dict] = []
    stats: dict[str, tuple[int, int]] = {}

    for pdf_path in pdf_files:
        if verbose:
            print(f"  Parsing: {pdf_path.name} ... ", end="", flush=True)
        try:
            wide, shkd = parse_pdf(pdf_path)
            all_wide.extend(wide)
            all_shkd.extend(shkd)
            stats[pdf_path.name] = (len(wide), len(shkd))
            if verbose:
                print(f"{len(wide)} wide, {len(shkd)} per-kelas")
        except Exception as e:
            stats[pdf_path.name] = (-1, -1)
            if verbose:
                print(f"ERROR: {e}")

    wide_path = out_dir / "siloam_wide.json"
    shkd_path = out_dir / "siloam_perkelas.json"
    _save_json(all_wide, wide_path, "wide", verbose)
    _save_json(all_shkd, shkd_path, "per-kelas", verbose)

    if verbose:
        print("\n── Ringkasan ──")
        for fname, (w, s) in stats.items():
            if w < 0:
                print(f"  {fname}: GAGAL")
            else:
                print(f"  {fname}: {w} wide, {s} per-kelas")
        print(f"\nTotal wide    : {len(all_wide)} item")
        print(f"Total per-kelas: {len(all_shkd)} item")

    return all_wide, all_shkd


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    import argparse

    ap = argparse.ArgumentParser(
        description="Parser tarif Siloam PDF v19 — output 2 JSON (wide & per-kelas)"
    )
    ap.add_argument("input", help="Path ke folder PDF atau satu file PDF")
    ap.add_argument(
        "-o", "--output", default=None,
        help=(
            "Untuk single PDF : prefix output, misal 'out/result' "
            "→ out/result_wide.json + out/result_perkelas.json. "
            "Untuk folder     : direktori output (default: sama dengan folder input)."
        ),
    )
    ap.add_argument("-q", "--quiet", action="store_true")
    args = ap.parse_args()

    input_path = Path(args.input)

    if input_path.is_dir():
        parse_folder(input_path, output_dir=args.output, verbose=not args.quiet)

    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        wide, shkd = parse_pdf(input_path)

        if args.output:
            prefix = Path(args.output)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            wide_path = prefix.parent / (prefix.stem + "_wide.json")
            shkd_path = prefix.parent / (prefix.stem + "_perkelas.json")
        else:
            stem = input_path.stem
            wide_path = input_path.parent / f"{stem}_wide.json"
            shkd_path = input_path.parent / f"{stem}_perkelas.json"

        with open(wide_path, "w", encoding="utf-8") as f:
            json.dump(wide, f, ensure_ascii=False, indent=2)
        with open(shkd_path, "w", encoding="utf-8") as f:
            json.dump(shkd, f, ensure_ascii=False, indent=2)

        if not args.quiet:
            print(f"Wide     : {len(wide)} item → {wide_path}")
            print(f"Per-kelas: {len(shkd)} item → {shkd_path}")

            if wide:
                print("\nPreview wide (1 item):")
                print(json.dumps(wide[0], ensure_ascii=False, indent=2))
            if shkd:
                print("\nPreview per-kelas (1 item):")
                print(json.dumps(shkd[0], ensure_ascii=False, indent=2))
    else:
        print(f"ERROR: {input_path} bukan folder atau file PDF yang valid")
        sys.exit(1)
