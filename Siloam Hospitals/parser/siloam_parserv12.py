"""
siloam_parserv12.py
===================
Perbaikan v12 (dari v11):

  FIX 11a – Kasus Agora: Kolom "Standar" (Indonesian) tidak terdeteksi karena
    ROOM_CLASS_TOKENS hanya punya "STANDARD". Tambah "STANDAR".

  FIX 11b – Kasus Purwakarta: Gap antar kolom teks hanya 15px (ANESTHETIST x1=418.4
    → ANESTHETIST FEE x0=433.4 = 15px gap). Threshold lama 20px melewatkannya sehingga
    "ANESTHETIST" dan "ANESTHETIST FEE SPECIALIST" melebur menjadi satu zona section.
    Fix: turunkan threshold ke 12px.

  FIX 11c – Kasus Purwakarta: Dengan 3+ boundaries, kode lama hanya ambil 2 boundary
    PERTAMA. Jika ada 3 boundaries [341.7, 433.4, 571.1], boundary terkiri bukan batas
    item_name. Fix: ambil 2 boundary TERAKHIR (rightmost) sebagai mid_x dan name_x.

  FIX 11d – Semantic swap: Pada format Purwakarta/Yogyakarta, kolom KIRI adalah section
    (kategori, misal "ANESTHETIST"), kolom TENGAH adalah sales_item_type ("ANESTHETIST
    FEE SPECIALIST"). Kebalikan dari format Agora (kiri=type, tengah=section).
    Heuristik: jika teks tengah STARTS WITH atau CONTAINS teks kiri → kiri adalah
    kategori/section, tengah adalah type.
    Contoh: left="ANESTHETIST", mid="ANESTHETIST FEE SPECIALIST"
      → "ANESTHETIST FEE SPECIALIST".startswith("ANESTHETIST") = True
      → left_is_section=True → kiri=section, tengah=type ✓
    Contoh Agora: left="SURCHARGE IGD", mid="ADMINISTRATION"
      → tidak startswith → left_is_section=False → kiri=type, tengah=section ✓

  FIX 11e – Kasus Purwakarta: "SPECIALIST" muncul sebagai orphan row (y0 berbeda,
    x0=433.4) dan ikut ditempel ke item_name. Seharusnya ditempel ke sales_item_type
    karena x0-nya ada di zona type/section (< name_x=571.1).
    Fix: track last_inline_name_x dari data row terakhir; di orphan handler, cek x0
    orphan — jika < name_x → tempel ke sales_item_type, bukan item_name.

  FIX 11f – Exclude separator "-" dari left_spans di _detect_inline_columns agar
    tidak dihitung sebagai kolom teks.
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
    "OPD", "ED", "IGD", "UGD", "ODC",
    "BASIC", "STANDARD", "STANDAR",          # FIX 11a: tambah STANDAR (Indonesian)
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

_MULTI_PRICE_RE = re.compile(
    r"^[\d,.\-]+(?:\s{2,}[\d,.\-]+){2,}$"
)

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
    name = re.sub(r"(?i)tarif\s+\d{4}\s*-\s*", "", name).strip()
    return name

def is_item_code(text: str) -> bool:
    return bool(_ITEM_CODE_RE.match(text.strip().replace("-", "")))

# ─────────────────────────────────────────────
# FIX 9: Split multi-price span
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
# FIX 8b: Multi-line block grouping
# ─────────────────────────────────────────────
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
            row_xs   = set(round(s.x0 / 30) for s in row)
            next_xs  = set(round(s.x0 / 30) for s in next_row)
            overlap  = row_xs & next_xs
            if overlap:
                break
            row = sorted(row + next_row, key=lambda s: s.x0)
            i += 1
        merged.append(row)
        i += 1
    return merged


# ─────────────────────────────────────────────
# COLUMN HEADER DETECTION
# ─────────────────────────────────────────────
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

def _tokens_match(texts: list[str], min_hits: int = 2) -> bool:
    hits = sum(1 for t in texts if t.upper() in ROOM_CLASS_TOKENS)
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
        texts = [s.text.strip().upper() for s in row]
        if _tokens_match(texts, min_hits=2):
            candidates.append((idx, row))
        elif _tokens_match(texts, min_hits=1) and len(row) >= 4:
            candidates.append((idx, row))
    if not candidates:
        return None

    best_idx, best_row = max(candidates, key=lambda x: sum(
        1 for s in x[1] if s.text.strip().upper() in ROOM_CLASS_TOKENS
    ))

    merged_row = list(best_row)
    header_y0    = best_row[0].y0
    header_y_end = max(s.y1 for s in best_row)
    y_header_last_row = header_y0

    for look_idx in range(best_idx + 1, min(best_idx + 4, len(rows))):
        look_row = rows[look_idx]
        look_y0  = look_row[0].y0
        y_gap    = look_y0 - header_y0
        if y_gap > 16:
            break
        look_texts = [s.text.strip().upper() for s in look_row]
        is_class_row = _tokens_match(look_texts, min_hits=1)
        is_sub_label = all(
            t in ROOM_CLASS_TOKENS or t in {"SUITE", "EXECUTIVE", "DELUXE A", "NEW", "DELUXE", "ODC"}
            for t in look_texts if t
        )
        if is_class_row or is_sub_label:
            merged_row.extend(look_row)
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

    for sp in merged_row:
        u = sp.text.strip().upper()
        if u in REMARKS_LABELS:
            remarks_x = sp.x0
            continue
        if "DELUXE DELUXE A" in u or u == "DELUXE DELUXE A":
            mid = (sp.x0 + sp.x1) / 2
            raw_class_candidates.append(("DELUXE", sp.x0))
            raw_class_candidates.append(("DELUXE A", mid))
            continue
        if u in ROOM_CLASS_TOKENS:
            raw_class_candidates.append((normalize_class_name(u), sp.x0))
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
    )

# ─────────────────────────────────────────────
# PRE-MERGE ROWS
# ─────────────────────────────────────────────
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
    texts = [s.text.strip().upper() for s in row]
    return _tokens_match(texts, min_hits=1) and any(s.bold for s in row)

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

        # Pola B: nama-only diikuti kode+harga (format Sentosa)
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

        # FIX 6/7 – Pola C: nama-only diikuti continuation text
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

        # Pola A: nama/kode tanpa harga diikuti baris harga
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

# ─────────────────────────────────────────────
# ROW CLASSIFICATION
# ─────────────────────────────────────────────
def is_section_header(row: list[Span], col_map: ColMap) -> bool:
    texts = [s.text for s in row]
    has_price = any(is_price_text(t) for t in texts)
    if has_price:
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

# ─────────────────────────────────────────────
# PRICE ASSIGNMENT
# ─────────────────────────────────────────────
def assign_prices(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 20.0,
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
                next_cx = col_xs[i + 1] if i + 1 < n_cols else col_xs[i] + 60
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
# ITEM NAME EXTRACTION  (FIX 8 / FIX 10 / FIX 11)
# ─────────────────────────────────────────────
def _detect_inline_columns(
    row: list[Span],
    col_map: ColMap,
) -> tuple[Optional[float], Optional[float], Optional[float], bool]:
    """
    FIX 8 / FIX 10 / FIX 11: Deteksi batas kolom teks di zona kiri (< name_x_end).

    Returns (type_x, section_x, name_x, left_is_section) where:

      left_is_section=False (default):
        leftmost zone = sales_item_type, middle zone = section, rightmost = item_name
        Contoh Agora: left="SURCHARGE IGD", mid="ADMINISTRATION" → left=type ✓

      left_is_section=True:
        leftmost zone = section (kategori), middle zone = sales_item_type, rightmost = item_name
        Contoh Purwakarta: left="ANESTHETIST", mid="ANESTHETIST FEE SPECIALIST"
          → mid starts with left → left_is_section=True ✓

    FIX 11b: threshold diturunkan 20→12px untuk menangkap gap 15px di Purwakarta.
    FIX 11c: dengan 3+ boundaries, ambil 2 TERAKHIR (rightmost) sebagai mid/name.
    FIX 11d: deteksi semantic swap via startswith / contains heuristic.
    FIX 11f: exclude separator "-" dari left_spans.
    """
    left_spans = [
        s for s in row
        if s.x0 < col_map.name_x_end + 5
        and not is_item_code(s.text)
        and not _SEQ_NUM_RE.match(s.text)
        and not is_price_text(s.text)
        and s.text.strip() not in ("", "-")   # FIX 11f: skip separator "-"
    ]
    left_spans.sort(key=lambda s: s.x0)

    if len(left_spans) < 2:
        return None, None, None, False

    # Hitung semua gap antar span (x1 → x0 berikutnya)
    all_gaps: list[tuple[float, int]] = []
    for i in range(len(left_spans) - 1):
        gap = left_spans[i + 1].x0 - left_spans[i].x1
        all_gaps.append((gap, i))

    if not all_gaps:
        return None, None, None, False

    # FIX 11b: threshold 12px (turun dari 20px) untuk menangkap gap ≥12px
    THRESHOLD = 12.0
    sig_gaps = [(g, idx) for g, idx in all_gaps if g >= THRESHOLD]

    if not sig_gaps:
        return None, None, None, False

    # FIX 11c: ambil SEMUA boundaries lalu gunakan 2 terakhir sebagai mid/name
    sig_gaps_sorted = sorted(sig_gaps, key=lambda x: x[1])  # sort by position
    all_boundaries = sorted([left_spans[idx + 1].x0 for _, idx in sig_gaps_sorted])

    if len(all_boundaries) == 1:
        # 2 zona saja: [type_zone | name_zone]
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
        # 3+ zona: gunakan 2 boundary TERAKHIR sebagai mid_x dan name_x
        name_x = all_boundaries[-1]
        mid_x  = all_boundaries[-2]

        # FIX 11d: deteksi semantic swap
        # Kumpulkan teks di zona kiri (x0 < mid_x) dan zona tengah (mid_x <= x0 < name_x)
        leftmost_texts = [
            s.text for s in left_spans if s.x0 < mid_x - 5
        ]
        mid_texts = [
            s.text for s in left_spans if mid_x - 5 <= s.x0 < name_x - 5
        ]
        left_combined = " ".join(leftmost_texts).strip().upper()
        mid_combined  = " ".join(mid_texts).strip().upper()

        # Jika teks tengah dimulai dengan / mengandung teks kiri →
        # kiri adalah kategori/section, tengah adalah sales_item_type
        left_is_section = bool(
            left_combined
            and mid_combined
            and (
                mid_combined.startswith(left_combined)
                or left_combined in mid_combined
            )
        )

        # type_x dan section_x keduanya = mid_x (batas antara kiri dan tengah)
        return mid_x, mid_x, name_x, left_is_section


def extract_item_name(
    row: list[Span],
    col_map: ColMap,
) -> tuple[str, str, str]:
    """
    Ekstrak (item_code, item_name, sales_item_type) dari baris.

    FIX 8 / FIX 10 / FIX 11: Layout kolom inline di zona kiri:
      [sales_type_zone] | [section_zone] | [item_name_zone] | item_code | prices
    atau (left_is_section=True):
      [section_zone] | [sales_type_zone] | [item_name_zone] | item_code | prices

    _detect_inline_columns() mengembalikan (type_x, section_x, name_x, left_is_section).
    Jika left_is_section=True: kiri=section (di-skip di sini, ditangani extract_inline_section),
                                tengah=sales_type, kanan=item_name.
    Jika left_is_section=False: kiri=sales_type, tengah=section (di-skip), kanan=item_name.
    """
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    item_code        = ""
    item_name_parts  = []
    sales_type_parts = []

    # FIX 11: unpack 4-tuple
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

        if has_inline:
            # ── Zona kanan: item_name ──────────────────────────────────────
            if sp.x0 >= name_x - 5:
                if not is_price_text(txt) and txt != "-":
                    item_name_parts.append(txt)
                continue

            # ── Zona tengah ────────────────────────────────────────────────
            if section_x is not None and sp.x0 >= section_x - 5:
                if left_is_section:
                    # Tengah = sales_item_type
                    if not is_price_text(txt) and txt != "-":
                        sales_type_parts.append(txt)
                # else: tengah = section → ditangani extract_inline_section, skip di sini
                continue

            # ── Zona kiri ──────────────────────────────────────────────────
            if not left_is_section:
                # Kiri = sales_item_type (default)
                if not is_price_text(txt) and txt != "-":
                    sales_type_parts.append(txt)
            # else: kiri = section → ditangani extract_inline_section, skip di sini
            continue

        # Mode normal (tanpa inline cols)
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


def extract_inline_section(row: list[Span], col_map: ColMap) -> str:
    """
    FIX 8 / FIX 10 / FIX 11: Ekstrak section yang ter-embed di dalam baris data.

    left_is_section=False: zona section = tengah (section_x <= x0 < name_x)
    left_is_section=True:  zona section = kiri   (x0 < section_x)
      Contoh Purwakarta: "ANESTHETIST" di kiri → section="ANESTHETIST"
    """
    type_x, section_x, name_x, left_is_section = _detect_inline_columns(row, col_map)

    # Butuh name_x dan section_x untuk ada zona section
    if name_x is None:
        return ""
    # Pada 2-zona (section_x=None, left_is_section=False) tidak ada inline section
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
        txt = sp.text.strip()
        if not txt or txt == "-":
            continue

        if left_is_section:
            # Zona section = kiri: x0 < section_x (= mid_x)
            if sp.x0 < section_x - 5:
                if not is_price_text(txt):
                    section_parts.append(txt)
        else:
            # Zona section = tengah: section_x-5 <= x0 < name_x-5
            if section_x - 5 <= sp.x0 < name_x - 5:
                if not is_price_text(txt):
                    section_parts.append(txt)

    return " ".join(section_parts).strip()


# ─────────────────────────────────────────────
# ORPHAN CONTINUATION ROWS
# ─────────────────────────────────────────────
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

# ─────────────────────────────────────────────
# NAME-ONLY ROW DETECTION
# ─────────────────────────────────────────────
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

# ─────────────────────────────────────────────
# MAIN PAGE PARSER
# ─────────────────────────────────────────────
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
        texts = [s.text.strip().upper() for s in row]
        if not _tokens_match(texts, min_hits=2):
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
    # FIX 11e: track name_x dari data row terakhir, untuk orphan handler
    last_inline_name_x: Optional[float] = None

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
            txt = " ".join(s.text for s in row if s.x0 < active_col_map.name_x_end + 20).strip()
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

        # FIX 8: Cek inline section di baris data sebelum processing lain
        inline_sec = extract_inline_section(row, active_col_map)
        if inline_sec:
            current_section = inline_sec

        # FIX 6b / FIX 11e: Orphan continuation untuk last_item
        if last_item and not pending and is_orphan_continuation(row, active_col_map):
            cont_spans = [s for s in row if s.x0 < active_col_map.name_x_end + 10]
            cont_txt = " ".join(s.text for s in cont_spans).strip()
            if cont_txt and cont_spans:
                # FIX 11e: cek x0 orphan vs last_inline_name_x untuk pilih field yang tepat
                first_x = cont_spans[0].x0
                if last_inline_name_x is not None and first_x < last_inline_name_x - 5:
                    # Orphan ada di zona type/section → tempel ke sales_item_type
                    last_item.sales_item_type = (
                        last_item.sales_item_type + " " + cont_txt
                    ).strip()
                else:
                    # Orphan ada di zona item_name atau tidak diketahui → tempel ke item_name
                    last_item.item_name = (last_item.item_name + " " + cont_txt).strip()
            continue

        # FIX 6c / FIX 7: Lanjutan nama saat pending aktif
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
            code, name, stype = extract_item_name(row, active_col_map)
            prices_int, prices_raw = assign_prices(row, active_col_map)
            remarks = ""
            if active_col_map.remarks_x:
                rem_spans = [s for s in row if s.x0 >= active_col_map.remarks_x - 10]
                remarks = " ".join(s.text for s in rem_spans).strip()
            item = TariffItem(
                hospital=hospital, file=filename, page=page_num,
                section=current_section,
                item_code=code, item_name=name,
                sales_item_type=stype,
                prices=prices_int,
                raw_price_text=prices_raw,
                remarks=remarks,
            )
            items.append(item)
            last_item = item
            # FIX 11e: simpan name_x dari data row ini untuk orphan handler berikutnya
            _, _, _name_x_inline, _ = _detect_inline_columns(row, active_col_map)
            last_inline_name_x = _name_x_inline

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
                last_inline_name_x = None  # reset saat pending baru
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
    for page_num in range(len(doc)):
        page = doc[page_num]
        items, col_map, section = parse_page(
            page=page,
            page_num=page_num + 1,
            hospital=hospital,
            filename=pdf_path.name,
            inherited_col_map=col_map,
            inherited_section=section,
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

    ap = argparse.ArgumentParser(description="Parser tarif Siloam PDF v12")
    ap.add_argument("input",  help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None,
                    help="Path output JSON (default: input_folder/siloam_tariff.json)")
    ap.add_argument("-q", "--quiet", action="store_true", help="Minimal output")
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
