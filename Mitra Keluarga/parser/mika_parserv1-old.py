"""
mika_parser.py
==============
Parser tarif Mitra Keluarga (MIKA) dari file JSON hasil pre-extraction.

Format JSON input (per halaman):
  {
    "file": "...",
    "pages": [
      {
        "page": 1,
        "blocks": [
          {
            "block_index": 0,
            "lines": [
              {
                "line_index": 0,
                "spans": [
                  {
                    "si": 0,
                    "text": "...",
                    "x0": ..., "cx": ..., "x1": ...,
                    "y0": ..., "y1": ...,
                    "bold": false,
                    "size": ...,
                    "font": "..."
                  }
                ]
              }
            ]
          }
        ]
      }
    ]
  }

Perbedaan utama MIKA vs Siloam:
  - Tidak pakai room_class_token untuk deteksi header kolom harga.
    Header MIKA: "SUITE", "EKSEKUTIF", "Kelas 1", "Kelas 2", "Kelas 3 / ODC", "Rawat Jalan", dll.
    (Fleksibel, per halaman bisa berbeda jumlah kolomnya.)
  - Ada dua format tabel:
      A) Multi-price: beberapa kolom harga (per kelas ruangan)
      B) Single-price: satu kolom "Tarif"
  - Kolom kiri: [No] [Service/Service Code] [Short Text / Description Service]
  - Section headers: baris teks tanpa kode item dan tanpa harga, x0 dekat kiri
  - Separator dots ("......") dan "Page N" harus di-skip
  - Harga MIKA pakai format "1.234.000" (titik sebagai ribuan, tanpa desimal)
  - Kode item: alfanumerik ~10 karakter, contoh: ADMA000001, RUAA010001, RKM0000001
"""

import re
import json
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

# ─────────────────────────────────────────────
# KONSTANTA
# ─────────────────────────────────────────────

# Token header kolom harga MIKA (case-insensitive match)
MIKA_PRICE_COL_TOKENS = {
    "SUITE", "EKSEKUTIF", "EXECUTIVE",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "KELAS 1 / ISOLASI", "KELAS 3 / ODC", "KELAS 3, ODC",
    "ICU", "ICCU", "NICU", "NINT", "INT", "PERINA", "IMC", "ISO",
    "RAWAT JALAN", "TARIF",
    "ODC", "ISOLASI",
}

# Kata kunci header kolom non-harga (identifikasi kolom kiri)
NON_PRICE_HEADER_TOKENS = {
    "NO", "NO.", "SERVICE", "SERVICE CODE", "KODE SERVICE", "KODE",
    "SHORT TEXT", "SHORT TEXT (SERVICE DESCRIPTION)",
    "DESCRIPTION SERVICE", "DESCRIPTION",
}

# Pattern kode item MIKA: 3-5 huruf diikuti 6-9 digit, kadang akhiran huruf
_ITEM_CODE_RE = re.compile(r"^[A-Z]{2,6}\d{5,9}[A-Z]?$", re.IGNORECASE)

# Pattern harga: angka dengan titik sebagai separator ribuan
_PRICE_RE = re.compile(
    r"^\d{1,3}(?:\.\d{3})+$"       # 1.234.000 atau 10.300.000
    r"|^\d{4,10}$"                  # tanpa pemisah
    r"|^\d{1,3}\.\d{3}$"           # 100.000 (hanya satu pemisah)
)
_YEAR_RE    = re.compile(r"^20[012]\d$")
_SEQ_RE     = re.compile(r"^\d{1,3}\.?$")
_DOTS_RE    = re.compile(r"^\.{5,}$")
_PAGE_RE    = re.compile(r"^Page\s+\d+$", re.IGNORECASE)
_PERCENT_RE = re.compile(r"^\d+%")


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def is_price_text(text: str) -> bool:
    t = text.strip()
    if not t or t == "-":
        return False
    if _YEAR_RE.match(t):
        return False
    if _SEQ_RE.match(t) and len(t) <= 3:
        return False
    if _PERCENT_RE.match(t):
        return False
    return bool(_PRICE_RE.match(t))


def parse_price(text: str) -> Optional[int]:
    t = text.strip()
    if not t or t == "-":
        return None
    clean = t.replace(".", "").replace(",", "")
    try:
        return int(clean)
    except ValueError:
        return None


def is_item_code(text: str) -> bool:
    return bool(_ITEM_CODE_RE.match(text.strip()))


def should_skip_span(text: str) -> bool:
    """Skip dots, page numbers, dan teks kosong."""
    t = text.strip()
    if not t:
        return True
    if _DOTS_RE.match(t):
        return True
    if _PAGE_RE.match(t):
        return True
    return False


def normalize_header_token(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().upper())


# ─────────────────────────────────────────────
# SPAN & ROW
# ─────────────────────────────────────────────

@dataclass
class Span:
    text:  str
    x0:    float
    y0:    float
    x1:    float
    y1:    float
    bold:  bool
    size:  float
    font:  str = ""


def page_to_spans(page_data: dict) -> list[Span]:
    """Konversi blok JSON satu halaman menjadi list Span datar."""
    spans = []
    for block in page_data.get("blocks", []):
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue
                if should_skip_span(txt):
                    continue
                spans.append(Span(
                    text=txt,
                    x0=round(sp.get("x0", 0), 1),
                    y0=round(sp.get("y0", 0), 1),
                    x1=round(sp.get("x1", 0), 1),
                    y1=round(sp.get("y1", 0), 1),
                    bold=bool(sp.get("bold", False)),
                    size=round(sp.get("size", 0), 1),
                    font=sp.get("font", ""),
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
# DETEKSI KOLOM HEADER MIKA
# ─────────────────────────────────────────────

@dataclass
class MikaColMap:
    """Peta kolom hasil deteksi header MIKA."""
    price_cols:    list[tuple[str, float]]   # [(nama_kolom, x0), ...]
    name_x_end:    float                      # batas kanan zona item_name
    has_seq:       bool = False
    seq_x_end:     float = 0.0
    has_code:      bool = False
    code_x:        float = 0.0
    desc_x:        float = 0.0               # x0 kolom deskripsi/nama item
    y_header:      float = 0.0
    y_header_end:  float = 0.0


def _is_mika_price_header_token(text: str) -> bool:
    """Cek apakah token termasuk label kolom harga MIKA."""
    u = normalize_header_token(text)
    if u in MIKA_PRICE_COL_TOKENS:
        return True
    # Fuzzy: mengandung kata kunci kelas/tarif
    if re.search(r"\bKELAS\s+\d\b", u):
        return True
    if "TARIF" in u:
        return True
    if u in {"SUITE", "EKSEKUTIF", "RAWAT JALAN"}:
        return True
    return False


def _merge_multiline_header_rows(
    rows: list[list[Span]],
    start_idx: int,
    max_lookahead: int = 4,
    y_gap_limit: float = 30.0,
) -> tuple[list[Span], int]:
    """
    Gabung baris header multi-baris (kolom harga bisa split menjadi 2-3 baris).
    Return (merged_spans, last_consumed_idx).
    """
    base_row = rows[start_idx]
    merged = list(base_row)
    base_y  = base_row[0].y0
    last_idx = start_idx

    for look in range(start_idx + 1, min(start_idx + max_lookahead + 1, len(rows))):
        look_row = rows[look]
        look_y   = look_row[0].y0
        if look_y - base_y > y_gap_limit:
            break
        # Baris berikutnya dianggap bagian header jika ada span harga-header atau
        # tidak ada item code dan tidak ada harga
        look_texts = [s.text.strip() for s in look_row]
        has_code  = any(is_item_code(t) for t in look_texts)
        has_price = any(is_price_text(t) for t in look_texts)
        has_seq   = any(_SEQ_RE.match(t) and len(t) <= 3 for t in look_texts)
        if has_code or has_price or has_seq:
            break
        merged.extend(look_row)
        last_idx = look

    merged.sort(key=lambda s: (s.y0, s.x0))
    return merged, last_idx


def detect_mika_col_map(rows: list[list[Span]]) -> Optional[MikaColMap]:
    """
    Deteksi header kolom MIKA dari baris-baris teks.
    Strategi:
      1. Cari baris yang mengandung ≥1 token kolom harga MIKA.
      2. Gabung baris header multi-baris.
      3. Identifikasi kolom No, Service Code, Description, dan kolom-kolom harga.
    """
    for row_idx, row in enumerate(rows):
        texts = [s.text.strip() for s in row]
        price_hits = sum(1 for t in texts if _is_mika_price_header_token(t))
        if price_hits < 1:
            continue

        # Cek bukan baris data (kode item / harga nyata)
        if any(is_item_code(t) for t in texts):
            continue
        if sum(1 for t in texts if is_price_text(t)) > price_hits:
            continue

        # Gabung header multi-baris
        merged_spans, last_header_idx = _merge_multiline_header_rows(rows, row_idx)

        # Pilah kolom kiri (non-harga) vs kanan (harga)
        # Pertama cari x_threshold: x0 span harga pertama
        price_xs = [s.x0 for s in merged_spans if _is_mika_price_header_token(s.text)]
        if not price_xs:
            continue
        first_price_x = min(price_xs)

        # Kelompokkan span harga (kanan) berdasarkan x0
        # Gabungkan span yang sangat berdekatan ke satu kolom (multi-baris label)
        price_col_spans: list[Span] = [
            s for s in merged_spans
            if s.x0 >= first_price_x - 10 and _is_mika_price_header_token(s.text)
        ]

        # Cluster span harga ke kolom berdasarkan kedekatan x
        price_cols: list[tuple[str, float]] = []
        used = set()
        for sp in sorted(price_col_spans, key=lambda s: s.x0):
            if id(sp) in used:
                continue
            # Ambil semua span dalam radius ±30px x0
            cluster = [
                s for s in price_col_spans
                if abs(s.x0 - sp.x0) <= 30 and id(s) not in used
            ]
            for s in cluster:
                used.add(id(s))
            label = " ".join(s.text.strip() for s in sorted(cluster, key=lambda s: s.y0))
            label = re.sub(r"\s+", " ", label).strip()
            x_pos = min(s.x0 for s in cluster)
            price_cols.append((label, x_pos))

        price_cols.sort(key=lambda c: c[1])

        if not price_cols:
            continue

        # Identifikasi kolom kiri
        left_spans = [s for s in merged_spans if s.x0 < first_price_x - 10]
        left_spans.sort(key=lambda s: s.x0)

        has_seq   = False
        seq_x_end = 0.0
        has_code  = False
        code_x    = 0.0
        desc_x    = first_price_x - 5  # default

        for sp in left_spans:
            u = normalize_header_token(sp.text)
            if u in {"NO", "NO."}:
                has_seq   = True
                seq_x_end = max(seq_x_end, sp.x1)
            elif "CODE" in u or u in {"SERVICE", "KODE SERVICE", "KODE"}:
                if "CODE" in u or u == "KODE SERVICE" or u == "KODE":
                    has_code = True
                    code_x   = sp.x0
                elif u == "SERVICE" and not has_code:
                    has_code = True
                    code_x   = sp.x0
            elif any(kw in u for kw in ("SHORT TEXT", "DESCRIPTION", "SERVICE DESCRIPTION")):
                desc_x = sp.x0

        name_x_end = first_price_x - 5

        return MikaColMap(
            price_cols=price_cols,
            name_x_end=name_x_end,
            has_seq=has_seq,
            seq_x_end=seq_x_end,
            has_code=has_code,
            code_x=code_x,
            desc_x=desc_x,
            y_header=rows[row_idx][0].y0,
            y_header_end=max(s.y1 for s in merged_spans),
        )

    return None


# ─────────────────────────────────────────────
# KLASIFIKASI BARIS
# ─────────────────────────────────────────────

def is_data_row(row: list[Span], col_map: MikaColMap) -> bool:
    """Baris data: ada harga di zona kanan."""
    return any(
        s.x0 >= col_map.name_x_end - 5
        and (is_price_text(s.text) or s.text.strip() == "-")
        for s in row
    )


def is_section_header_row(row: list[Span], col_map: MikaColMap) -> bool:
    """
    Section header MIKA: baris tanpa kode item, tanpa harga, tanpa nomor urut,
    teks ada di zona kiri (dekat x0 kiri), tidak bold wajib (MIKA tidak pakai bold).
    """
    texts = [s.text.strip() for s in row]
    if any(is_price_text(t) for t in texts):
        return False
    if any(is_item_code(t) for t in texts):
        return False
    if any(_SEQ_RE.match(t) and len(t) <= 3 and s.x0 < col_map.desc_x + 30
           for t, s in zip(texts, row)):
        return False
    # Semua span harus di zona kiri
    if any(s.x0 >= col_map.name_x_end - 5 for s in row):
        return False
    combined = " ".join(texts).strip()
    if not combined or len(combined) < 3:
        return False
    # Jangan anggap header jika isinya hanya angka/tanda
    if re.match(r"^[\d\s\.\-\/\%]+$", combined):
        return False
    return True


def is_page_title_row(row: list[Span]) -> bool:
    """Judul halaman: baris dengan size font besar (>11) di tengah halaman."""
    if not row:
        return False
    avg_size = sum(s.size for s in row) / len(row)
    if avg_size < 11:
        return False
    # Cek x0 tidak terlalu kiri (bukan section kiri)
    min_x = min(s.x0 for s in row)
    if min_x < 100:
        return False
    texts = [s.text.strip() for s in row]
    combined = " ".join(texts)
    # Jangan anggap page title jika ada harga
    if any(is_price_text(t) for t in texts):
        return False
    if any(is_item_code(t) for t in texts):
        return False
    return bool(combined)


# ─────────────────────────────────────────────
# EKSTRAKSI NAMA & HARGA
# ─────────────────────────────────────────────

def extract_item_fields(row: list[Span], col_map: MikaColMap) -> tuple[str, str, str]:
    """
    Ekstrak (item_code, item_name, seq_no) dari baris.
    Returns (item_code, item_name, seq_no).
    """
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    seq_no    = ""
    item_code = ""
    name_parts: list[str] = []

    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue

        # Nomor urut
        if (col_map.has_seq
                and _SEQ_RE.match(txt)
                and sp.x0 <= col_map.seq_x_end + 15):
            seq_no = txt
            continue

        # Kode item
        if not item_code and is_item_code(txt):
            item_code = txt
            continue

        # Nama item: span di zona deskripsi
        if not is_price_text(txt) and txt != "-":
            name_parts.append(txt)

    item_name = " ".join(name_parts).strip()
    return item_code, item_name, seq_no


def assign_prices(
    row: list[Span],
    col_map: MikaColMap,
    x_tol: float = 25.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    """Assign harga ke kolom berdasarkan posisi x0."""
    col_names = [c[0] for c in col_map.price_cols]
    col_xs    = [c[1] for c in col_map.price_cols]
    n_cols    = len(col_names)

    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    price_spans = [
        s for s in row
        if s.x0 >= col_map.name_x_end - 5
        and (is_price_text(s.text) or s.text.strip() in ("-", "0"))
    ]

    for sp in price_spans:
        txt = sp.text.strip()
        if not txt:
            continue

        # Cari kolom terdekat
        best_col  = None
        best_dist = float("inf")
        for i, cx in enumerate(col_xs):
            dist = abs(sp.x0 - cx)
            if dist < best_dist:
                best_dist = dist
                best_col  = i

        if best_col is None or best_dist > x_tol:
            # Fallback: cek apakah sp.x0 jatuh dalam cell
            for i in range(n_cols):
                cx      = col_xs[i]
                next_cx = col_xs[i + 1] if i + 1 < n_cols else col_xs[i] + 80
                if cx - 5 <= sp.x0 <= next_cx:
                    best_col = i
                    break

        if best_col is None:
            continue

        name = col_names[best_col]
        if prices_raw[name]:
            continue  # sudah terisi

        prices_raw[name] = txt
        if txt == "-" or txt == "0":
            prices_int[name] = None if txt == "-" else 0
        else:
            prices_int[name] = parse_price(txt)

    return prices_int, prices_raw


# ─────────────────────────────────────────────
# DETEKSI HALAMAN "SINGLE-PRICE" (hanya kolom Tarif)
# ─────────────────────────────────────────────

def is_single_price_page(col_map: MikaColMap) -> bool:
    """Halaman dengan satu kolom harga (TARIF)."""
    return (
        len(col_map.price_cols) == 1
        and normalize_header_token(col_map.price_cols[0][0]) in {"TARIF", "TARIFF"}
    )


# ─────────────────────────────────────────────
# PAGE TITLE EXTRACTION
# ─────────────────────────────────────────────

def extract_page_title(rows: list[list[Span]], y_header: float) -> str:
    """Ambil judul halaman dari baris di atas header kolom."""
    title_parts = []
    for row in rows:
        if row[0].y0 >= y_header:
            break
        if is_page_title_row(row):
            part = " ".join(s.text.strip() for s in row).strip()
            if part:
                title_parts.append(part)
    return " ".join(title_parts).strip()


# ─────────────────────────────────────────────
# DATA STRUCTURES
# ─────────────────────────────────────────────

@dataclass
class TariffItem:
    hospital:       str
    file:           str
    page:           int
    page_title:     str
    section:        str
    seq_no:         str
    item_code:      str
    item_name:      str
    prices:         dict = field(default_factory=dict)
    raw_price_text: dict = field(default_factory=dict)
    remarks:        str = ""


# ─────────────────────────────────────────────
# PARSER SATU HALAMAN
# ─────────────────────────────────────────────

def parse_mika_page(
    page_data:          dict,
    hospital:           str,
    filename:           str,
    inherited_col_map:  Optional[MikaColMap] = None,
    inherited_section:  str = "",
    inherited_title:    str = "",
) -> tuple[list[TariffItem], Optional[MikaColMap], str, str]:
    """
    Parse satu halaman MIKA.
    Returns (items, col_map, current_section, page_title).
    """
    page_num = page_data.get("page", 0)
    spans    = page_to_spans(page_data)

    if not spans:
        return [], inherited_col_map, inherited_section, inherited_title

    rows = group_into_rows(spans)

    # Deteksi kolom header
    col_map = detect_mika_col_map(rows)
    if col_map is None:
        col_map = inherited_col_map
    if col_map is None:
        return [], None, inherited_section, inherited_title

    # Ambil judul halaman
    page_title = extract_page_title(rows, col_map.y_header)
    if not page_title:
        page_title = inherited_title

    current_section = inherited_section
    items: list[TariffItem] = []
    last_item: Optional[TariffItem] = None

    for row in rows:
        row_y = row[0].y0

        # Skip baris header
        if col_map.y_header <= row_y <= col_map.y_header_end + 1:
            continue

        # Skip baris sebelum header (judul, dll.)
        if row_y < col_map.y_header:
            continue

        texts = [s.text.strip() for s in row]
        combined_text = " ".join(texts).strip()

        # Skip baris kosong / page marker
        if not combined_text:
            continue
        if _PAGE_RE.match(combined_text):
            continue

        # Deteksi baris data
        if is_data_row(row, col_map):
            item_code, item_name, seq_no = extract_item_fields(row, col_map)
            prices_int, prices_raw       = assign_prices(row, col_map)

            # Jika tidak ada item_name tapi ada item_code, nama = ""
            item = TariffItem(
                hospital=hospital,
                file=filename,
                page=page_num,
                page_title=page_title,
                section=current_section,
                seq_no=seq_no,
                item_code=item_code,
                item_name=item_name,
                prices=prices_int,
                raw_price_text=prices_raw,
            )
            items.append(item)
            last_item = item
            continue

        # Deteksi section header
        if is_section_header_row(row, col_map):
            # Pastikan bukan teks keterangan panjang (Catatan, dll.)
            if any(kw in combined_text.lower() for kw in
                   ("catatan", "harga dapat berubah", "keterangan", "aturan")):
                continue
            current_section = combined_text
            last_item = None
            continue

        # Orphan continuation (lanjutan nama item di baris berikutnya)
        if last_item and not is_data_row(row, col_map):
            left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
            if left_spans and not any(is_price_text(s.text) for s in left_spans):
                cont_txt = " ".join(s.text for s in left_spans).strip()
                if (cont_txt
                        and len(cont_txt) <= 150
                        and not any(is_item_code(t) for t in cont_txt.split())
                        and not any(kw in cont_txt.lower() for kw in
                                    ("catatan", "harga dapat", "page "))):
                    # Lanjutkan ke item_name jika teks terlihat seperti continuation
                    if (cont_txt.startswith("(")
                            or (cont_txt and cont_txt[0].islower())
                            or ("/" in cont_txt and len(cont_txt) < 50)):
                        last_item.item_name = (last_item.item_name + " " + cont_txt).strip()
                    continue

    return items, col_map, current_section, page_title


# ─────────────────────────────────────────────
# PARSER UTAMA (seluruh JSON)
# ─────────────────────────────────────────────

def get_hospital_name(filename: str) -> str:
    """Ekstrak nama RS dari nama file."""
    name = Path(filename).stem
    # Buang tahun dan kata-kata generik
    name = re.sub(r"(?i)buku[\s_]*tarif[\s_]*", "", name)
    name = re.sub(r"(?i)tarif[\s_]*\d{4}[\s_]*", "", name)
    name = re.sub(r"[\s_]+tahun[\s_]*\d{4}", "", name, flags=re.IGNORECASE)
    name = re.sub(r"_raw$", "", name, flags=re.IGNORECASE)
    name = name.replace("_", " ").strip()
    return name or Path(filename).stem


def parse_mika_json(json_path: str | Path, verbose: bool = True) -> list[dict]:
    """
    Parse file JSON MIKA dan return list item tarif.
    """
    json_path = Path(json_path)
    if verbose:
        print(f"Membaca: {json_path.name}")

    with open(json_path, encoding="utf-8") as f:
        data = json.load(f)

    filename = data.get("file", json_path.name)
    hospital = get_hospital_name(filename)
    pages    = data.get("pages", [])

    if verbose:
        print(f"  Rumah Sakit : {hospital}")
        print(f"  Total halaman: {len(pages)}")

    all_items:   list[TariffItem] = []
    col_map:     Optional[MikaColMap] = None
    section:     str = ""
    page_title:  str = ""

    for page_data in pages:
        items, col_map, section, page_title = parse_mika_page(
            page_data=page_data,
            hospital=hospital,
            filename=filename,
            inherited_col_map=col_map,
            inherited_section=section,
            inherited_title=page_title,
        )
        all_items.extend(items)

    if verbose:
        print(f"  Total item  : {len(all_items)}")

    return [asdict(item) for item in all_items]


def parse_mika_folder(
    folder: str | Path,
    output_json: Optional[str | Path] = None,
    verbose: bool = True,
) -> list[dict]:
    """Parse semua file JSON MIKA di folder."""
    folder    = Path(folder)
    json_files = sorted(folder.rglob("*_raw.json")) or sorted(folder.rglob("*.json"))

    if verbose:
        print(f"Ditemukan {len(json_files)} JSON di {folder}")

    all_results: list[dict] = []
    for jf in json_files:
        try:
            items = parse_mika_json(jf, verbose=verbose)
            all_results.extend(items)
        except Exception as e:
            if verbose:
                print(f"  ERROR {jf.name}: {e}")

    if output_json:
        output_json = Path(output_json)
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        if verbose:
            size_kb = output_json.stat().st_size / 1024
            print(f"\nSaved {len(all_results)} item → {output_json} ({size_kb:.1f} KB)")

    return all_results


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    import argparse

    ap = argparse.ArgumentParser(description="Parser tarif MIKA dari JSON v1")
    ap.add_argument("input",  help="Path ke file JSON atau folder berisi JSON")
    ap.add_argument("-o", "--output", default=None,
                    help="Path output JSON hasil parsing")
    ap.add_argument("-q", "--quiet", action="store_true", help="Minimal output")
    ap.add_argument("--preview", type=int, default=5,
                    help="Jumlah item yang ditampilkan sebagai preview (default: 5)")
    args = ap.parse_args()

    input_path = Path(args.input)

    if input_path.is_dir():
        out = args.output or input_path / "mika_tariff.json"
        parse_mika_folder(input_path, output_json=out, verbose=not args.quiet)

    elif input_path.is_file() and input_path.suffix.lower() == ".json":
        items = parse_mika_json(input_path, verbose=not args.quiet)

        if args.output:
            out_path = Path(args.output)
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            print(f"Saved {len(items)} item → {out_path}")
        else:
            print(f"\nTotal {len(items)} item. Preview {args.preview} pertama:\n")
            for item in items[:args.preview]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
                print()
    else:
        print(f"ERROR: {input_path} bukan folder atau file JSON yang valid")
        sys.exit(1)
