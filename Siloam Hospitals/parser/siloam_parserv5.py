"""
siloam_parser.py
================
Robust parser untuk semua format PDF tarif Siloam 2026.

Mendukung 4 format utama yang ditemukan:
  Format A  - Wide table, semua kelas di satu baris (ASRI, Cikarang, Semanggi, dst)
  Format B  - Section header berulang dengan nomor urut (Bekasi Timur)
  Format C  - Dengan kode item, pakai KELAS 1/2/3 (Balikpapan, Kupang, Ambon, dst)
  Format D  - Single-price / satu kolom harga (ASRI hal 3 awal)

Edge cases yang ditangani:
  - Header 2 baris (TB Simatupang: OPD EXECUTIVE terpecah)
  - Nama item wrap ke baris berikutnya (CONSULTANT) di baris orphan)
  - Desimal separator titik DAN koma (50.000 vs 50,000)
  - Nilai non-numerik di kolom harga (6% Maks 5.000.000, -, 0.)
  - Kolom DELUXE DELUXE A dalam satu span (Sentosa)
  - Kolom Remarks / keterangan di kanan (Balikpapan)
  - Header kolom tidak bold (TB Simatupang)

Output: list of dict per item:
  {
    hospital, file, page, section, item_code, item_name,
    sales_item_type,   # kalau ada (Balikpapan, Baubau)
    prices: {
      "OPD": 50000,
      "ED": 50000,
      "BASIC": None,      # "-" atau tidak ada
      "STANDARD": 75000,
      ...
    },
    raw_price_text: { "OPD": "50.000", ... },
    remarks: "",          # kolom Remarks kalau ada
  }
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

# Semua nama kolom kelas yang dikenali (normalized ke uppercase)
ROOM_CLASS_TOKENS = {
    "OPD", "ED", "IGD", "UGD", "ODC",
    "BASIC", "STANDARD", "DELUXE", "DELUXE A",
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
    "SVIP", "JUNIOR", "ROYAL",
}

# Token yang muncul dalam header tapi BUKAN nama kelas
NON_CLASS_TOKENS = {
    "ITEM", "NAMA ITEM", "NAMA PEMERIKSAAN", "SALES ITEM",
    "DESCRIPTION", "SERVICE NAME", "SERVICE CODE",
    "SALES ITEM TYPE", "EXAMINATION TYPE",
    "CODE", "KODE ITEM", "KODE", "NO", "NO.",
    "ROOM", "ROOM TYPE", "TYPE", "HOSPITALS", "REMARKS",
    "OPERATING",
}

# Kolom yang berisi keterangan, bukan harga — abaikan
REMARKS_LABELS = {"REMARKS", "CATATAN", "KETERANGAN", "NOTE", "NOTES"}

# Separator desimal: angka dengan titik atau koma sebagai ribuan
_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$"  # 1.234.567 atau 1,234,567
    r"|^\d{4,10}$"                                     # 1234567 (tanpa separator)
    r"|^\d{1,3}[.,]\d{3}$"                             # 50.000 atau 50,000
)
_YEAR_RE   = re.compile(r"^20[012]\d$")
_SHORT_RE  = re.compile(r"^\d{1,3}$")
_PERCENT_RE = re.compile(r"^\d+%")
_ZERO_RE   = re.compile(r"^0[.,]?$")


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def is_price_text(text: str) -> bool:
    raw = text.strip()
    if not raw or raw == "-":
        return False
    # Cek "0." / "0," SEBELUM strip (angka nol dengan separator)
    # "0" tanpa apapun → bukan harga (nomor urut / placeholder)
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
    # "0" tanpa separator → bukan harga (biasanya nomor urut atau kosong)
    if t == "0":
        return False
    return bool(_PRICE_RE.match(t))


def parse_price(text: str) -> Optional[int]:
    """Konversi string harga ke integer (dalam Rupiah). None kalau '-' atau kosong."""
    t = text.strip().rstrip(".,").replace(" ", "")
    if not t or t == "-":
        return None
    if _ZERO_RE.match(t):
        return 0
    # Normalkan separator: kalau ada titik AND koma, titik=ribuan koma=desimal
    # kalau hanya titik: bisa ribuan (50.000) atau desimal (50.1)
    # Heuristic: kalau pola NNN.NNN → ribuan; NNN,NNN → ribuan
    clean = t.replace(".", "").replace(",", "")
    try:
        return int(clean)
    except ValueError:
        return None


def is_bold(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "Bold" in span.get("font", "")


def normalize_class_name(raw: str) -> str:
    """Kembalikan nama kolom apa adanya (uppercase)."""
    return raw.strip().upper()


def get_hospital_name(filename: str) -> str:
    """Ekstrak nama RS dari nama file."""
    name = Path(filename).stem
    # Hapus prefix "Tarif 2026 - " atau "TARIF 2026 - "
    name = re.sub(r"(?i)tarif\s+\d{4}\s*-\s*", "", name).strip()
    return name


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
                spans.append(Span(
                    text=txt,
                    x0=round(sp["bbox"][0], 1),
                    y0=round(sp["bbox"][1], 1),
                    x1=round(sp["bbox"][2], 1),
                    y1=round(sp["bbox"][3], 1),
                    bold=is_bold(sp),
                    font=sp.get("font", ""),
                    size=round(sp.get("size", 0), 1),
                ))
    return spans


def group_into_rows(spans: list[Span], y_tol: float = 4.0) -> list[list[Span]]:
    """Kelompokkan spans ke baris berdasarkan y0."""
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
    """Peta kolom: nama_kelas → x0 anchor."""
    cols: list[tuple[str, float]]   # [("OPD", 243.6), ("ED", 279.1), ...]
    name_x_end: float               # x1 dari kolom nama/deskripsi
    has_code:   bool = False        # ada kolom kode item
    has_type:   bool = False        # ada kolom Sales Item Type
    remarks_x:  Optional[float] = None  # x0 kolom Remarks kalau ada
    y_header:   float = 0.0


def _tokens_match(texts: list[str], min_hits: int = 2) -> bool:
    hits = sum(1 for t in texts if t.upper() in ROOM_CLASS_TOKENS)
    return hits >= min_hits


def detect_column_map(rows: list[list[Span]], page_height: float = 841.0) -> Optional[ColMap]:
    """
    Deteksi baris header kolom dari halaman.
    Tangani header 2 baris (y berdekatan ≤ 12pt).
    Return ColMap atau None kalau tidak ditemukan.
    """
    # Cari kandidat baris yang mengandung keyword kelas
    candidates: list[tuple[int, list[Span]]] = []
    for idx, row in enumerate(rows):
        texts = [s.text.strip().upper() for s in row]
        if _tokens_match(texts, min_hits=2):
            candidates.append((idx, row))
        # Cek 2-token minimal untuk header yang kecil (e.g., Baubau)
        elif _tokens_match(texts, min_hits=1) and len(row) >= 4:
            candidates.append((idx, row))

    if not candidates:
        return None

    # Ambil kandidat pertama yang paling banyak hit
    best_idx, best_row = max(candidates, key=lambda x: sum(
        1 for s in x[1] if s.text.strip().upper() in ROOM_CLASS_TOKENS
    ))

    # Cek apakah ada baris kedua dari header (y berdekatan ≤ 14pt)
    merged_row = list(best_row)
    if best_idx + 1 < len(rows):
        next_row = rows[best_idx + 1]
        y_gap = next_row[0].y0 - best_row[0].y0
        if y_gap <= 14:
            # Cek kalau baris berikutnya hanya berisi token kelas (bukan data)
            next_texts = [s.text.strip().upper() for s in next_row]
            if _tokens_match(next_texts, min_hits=1) or all(
                t in ROOM_CLASS_TOKENS or t in {"SUITE", "EXECUTIVE", "DELUXE A", "NEW"}
                for t in next_texts
            ):
                merged_row = list(best_row) + list(next_row)
                merged_row.sort(key=lambda s: s.x0)

    # Pisah kolom kelas dari kolom meta (kode, nama, type, remarks)
    class_cols: list[tuple[str, float]] = []
    name_x_end = 0.0
    has_code   = False
    has_type   = False
    remarks_x  = None

    for sp in merged_row:
        u = sp.text.strip().upper()

        if u in REMARKS_LABELS:
            remarks_x = sp.x0
            continue

        # "DELUXE DELUXE A" → pisah jadi 2 kolom
        if "DELUXE DELUXE A" in u or u == "DELUXE DELUXE A":
            # Estimasi x1 tengah
            mid = (sp.x0 + sp.x1) / 2
            class_cols.append(("DELUXE", sp.x0))
            class_cols.append(("DELUXE A", mid))
            continue

        # "VVIP NEW" / "VIP NEW" dsb → nama kelas lengkap
        if u in ROOM_CLASS_TOKENS:
            class_cols.append((normalize_class_name(u), sp.x0))
            continue

        # Multi-word: "OPD EXECUTIVE", "VIP DELUXE", "KELAS 1" dsb
        norm = normalize_class_name(u)
        if norm in ROOM_CLASS_TOKENS:
            class_cols.append((norm, sp.x0))
            continue

        # Kolom meta
        if u in {"CODE", "KODE", "KODE ITEM", "SERVICE CODE", "HOPE SERVICE CODE"}:
            has_code = True
        elif "TYPE" in u or "SALES ITEM TYPE" in u:
            has_type = True
        elif u in NON_CLASS_TOKENS or any(kw in u for kw in ("NAMA", "DESCRIPTION", "SERVICE NAME", "EXAMINATION", "SALES ITEM", "ITEM")):
            # x1 dari kolom nama = x akhir span ini
            name_x_end = max(name_x_end, sp.x1)

    if not class_cols:
        return None

    # Urutkan kolom by x0
    class_cols.sort(key=lambda c: c[1])

    # Post-process: merger pasangan (EXECUTIVE + OPD) berdekatan → OPD EXECUTIVE
    # TB Simatupang: EXECUTIVE x=256.7, OPD x=263.7 (jarak < 15) → OPD EXECUTIVE
    merged_cols: list[tuple[str, float]] = []
    skip_next = False
    for i, (name, x) in enumerate(class_cols):
        if skip_next:
            skip_next = False
            continue
        if (name == "EXECUTIVE"
                and i + 1 < len(class_cols)
                and class_cols[i + 1][0] == "OPD"
                and abs(class_cols[i + 1][1] - x) < 20):
            merged_cols.append(("OPD EXECUTIVE", x))
            skip_next = True
        else:
            merged_cols.append((name, x))
    class_cols = merged_cols

    # Post-process: merge PRESIDENTIAL + SUITE yang berdekatan → PRESIDENTIAL SUITE
    merged2: list[tuple[str, float]] = []
    skip_next2 = False
    for i, (name, x) in enumerate(class_cols):
        if skip_next2:
            skip_next2 = False
            continue
        if (name == "PRESIDENTIAL"
                and i + 1 < len(class_cols)
                and class_cols[i + 1][0] == "SUITE"
                and abs(class_cols[i + 1][1] - x) < 20):
            merged2.append(("PRESIDENTIAL SUITE", x))
            skip_next2 = True
        else:
            merged2.append((name, x))
    class_cols = merged2

    # Deduplicate: kalau ada 2 kolom nama sama dan x berdekatan (< 35), ambil yang pertama
    deduped: list[tuple[str, float]] = []
    seen_names: dict[str, float] = {}
    for name, x in class_cols:
        if name in seen_names and abs(x - seen_names[name]) < 35:
            continue  # skip duplikat
        seen_names[name] = x
        deduped.append((name, x))
    class_cols = deduped

    # Fallback name_x_end
    if name_x_end == 0.0:
        name_x_end = class_cols[0][1] - 5

    return ColMap(
        cols=class_cols,
        name_x_end=name_x_end,
        has_code=has_code,
        has_type=has_type,
        remarks_x=remarks_x,
        y_header=best_row[0].y0,
    )


# ─────────────────────────────────────────────
# ROW CLASSIFICATION
# ─────────────────────────────────────────────

def is_section_header(row: list[Span], col_map: ColMap) -> bool:
    """True kalau baris ini adalah judul section (bold, tidak ada harga)."""
    texts = [s.text for s in row]
    has_price = any(is_price_text(t) for t in texts)
    if has_price:
        return False
    # Bold dan posisi di kolom nama
    if any(s.bold for s in row):
        # Pastikan tidak ada span di kolom harga
        for sp in row:
            if sp.x0 >= col_map.name_x_end - 5:
                if is_price_text(sp.text):
                    return False
        return True
    return False


def is_data_row(row: list[Span], col_map: ColMap) -> bool:
    """True kalau baris punya setidaknya 1 nilai di kolom harga."""
    for sp in row:
        if sp.x0 >= col_map.name_x_end - 5:
            if is_price_text(sp.text) or sp.text.strip() == "-":
                return True
    return False


# ─────────────────────────────────────────────
# PRICE ASSIGNMENT
# ─────────────────────────────────────────────

def assign_prices(
    row: list[Span],
    col_map: ColMap,
    x_tol: float = 20.0,
) -> tuple[dict[str, Optional[int]], dict[str, str]]:
    """
    Pasangkan span ke kolom berdasarkan kedekatan x0.
    Return: (prices_int, prices_raw)
    """
    col_names  = [c[0] for c in col_map.cols]
    col_xs     = [c[1] for c in col_map.cols]
    n_cols     = len(col_names)

    prices_int: dict[str, Optional[int]] = {c: None for c in col_names}
    prices_raw: dict[str, str]           = {c: ""   for c in col_names}

    for sp in row:
        # Abaikan span di area nama item
        if sp.x0 < col_map.name_x_end - 5:
            continue
        # Abaikan span di kolom Remarks
        if col_map.remarks_x and sp.x0 >= col_map.remarks_x - 10:
            continue

        txt = sp.text.strip()
        if not txt:
            continue

        # Cari kolom paling dekat berdasarkan x0
        best_col = None
        best_dist = float("inf")
        for i, cx in enumerate(col_xs):
            dist = abs(sp.x0 - cx)
            if dist < best_dist:
                best_dist = dist
                best_col  = i

        if best_col is None or best_dist > x_tol:
            # Coba dengan x1 span (kadang harga rata kanan)
            for i, cx in enumerate(col_xs):
                # Perkiraan lebar sel: jarak ke kolom berikutnya
                next_cx = col_xs[i + 1] if i + 1 < n_cols else col_xs[i] + 60
                cell_w  = next_cx - cx
                if cx - 5 <= sp.x0 <= cx + cell_w + 5:
                    best_col  = i
                    best_dist = abs(sp.x0 - cx)
                    break

        if best_col is None:
            continue

        name = col_names[best_col]
        # Kalau sudah ada nilai di kolom ini, skip (ambil yang pertama)
        if prices_raw[name]:
            continue

        if is_price_text(txt) or txt == "-":
            prices_raw[name] = txt
            prices_int[name] = parse_price(txt) if txt != "-" else None
        elif txt == "0." or txt == "0,":
            prices_raw[name] = txt
            prices_int[name] = 0

    return prices_int, prices_raw


# ─────────────────────────────────────────────
# ITEM NAME EXTRACTION
# ─────────────────────────────────────────────

def extract_item_name(
    row: list[Span],
    col_map: ColMap,
) -> tuple[str, str, str]:
    """
    Ekstrak (item_code, item_name, sales_item_type) dari baris.
    item_code : kalau ada kolom kode (10-digit) di kiri
    sales_item_type : kolom tengah (Balikpapan, Baubau)
    item_name : teks nama utama
    """
    # Span di area kiri (sebelum kolom harga pertama)
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 5]
    left_spans.sort(key=lambda s: s.x0)

    item_code       = ""
    item_name_parts = []
    sales_type      = ""

    # Heuristic kode item: angka 8-13 digit di x paling kiri
    code_re = re.compile(r"^\d{7,13}[A-Z]?$")

    for sp in left_spans:
        txt = sp.text.strip()
        if not txt:
            continue

        if not item_code and code_re.match(txt.replace("-", "")):
            item_code = txt
            continue

        # Sales item type: biasanya di antara kode dan nama, bukan bold
        # Heuristik: tidak mengandung huruf kecil dan bukan digit pure
        # Contoh: "Bed Rental", "Administrative Charge"
        if (col_map.has_type
                and not item_name_parts
                and len(txt) > 3
                and not is_price_text(txt)
                and not txt.isupper()):
            # Cek apakah posisi x masuk area "type" (setelah kode, sebelum nama panjang)
            sales_type = txt
            continue

        if not is_price_text(txt) and txt != "-":
            item_name_parts.append(txt)

    item_name = " ".join(item_name_parts).strip()
    return item_code, item_name, sales_type


# ─────────────────────────────────────────────
# ORPHAN CONTINUATION ROWS
# ─────────────────────────────────────────────

def is_orphan_continuation(row: list[Span], col_map: ColMap) -> bool:
    """
    True kalau baris adalah lanjutan nama item dari baris sebelumnya.
    Ciri: tidak ada harga, semua span di area nama, tidak bold, teks pendek.
    Contoh: baris yang cuma berisi "CONSULTANT)"
    """
    if is_data_row(row, col_map):
        return False
    left_spans = [s for s in row if s.x0 < col_map.name_x_end + 10]
    right_spans = [s for s in row if s.x0 >= col_map.name_x_end + 10]
    if right_spans:
        return False
    txt = " ".join(s.text for s in left_spans).strip()
    # Bukan section header (tidak bold semua)
    if all(s.bold for s in left_spans):
        return False
    # Teks pendek (<= 60 char) dan tidak mengandung kalimat panjang
    return 3 <= len(txt) <= 80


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


def parse_page(
    page: fitz.Page,
    page_num: int,
    hospital: str,
    filename: str,
    inherited_col_map: Optional[ColMap] = None,
    inherited_section: str = "",
) -> tuple[list[TariffItem], Optional[ColMap], str]:
    """
    Parse satu halaman PDF.
    Return: (items, col_map_for_next_page, last_section)
    """
    spans = extract_spans(page)
    if not spans:
        return [], inherited_col_map, inherited_section

    rows = group_into_rows(spans)

    # Deteksi col_map di halaman ini
    col_map = detect_column_map(rows, page_height=page.rect.height)
    if col_map is None:
        col_map = inherited_col_map
    if col_map is None:
        return [], None, inherited_section

    items: list[TariffItem] = []
    current_section = inherited_section
    last_item: Optional[TariffItem] = None

    for row_idx, row in enumerate(rows):
        # Skip baris header
        if abs(row[0].y0 - col_map.y_header) <= 14:
            continue

        # Section header
        if is_section_header(row, col_map):
            txt = " ".join(s.text for s in row if s.x0 < col_map.name_x_end + 20).strip()
            if txt and not is_price_text(txt):
                current_section = txt
            continue

        # Orphan continuation (nama item wrap)
        if last_item and is_orphan_continuation(row, col_map):
            continuation = " ".join(s.text for s in row if s.x0 < col_map.name_x_end + 10).strip()
            if continuation:
                last_item.item_name = (last_item.item_name + " " + continuation).strip()
            continue

        # Data row
        if is_data_row(row, col_map):
            code, name, stype = extract_item_name(row, col_map)
            prices_int, prices_raw = assign_prices(row, col_map)

            # Ambil remarks
            remarks = ""
            if col_map.remarks_x:
                rem_spans = [s for s in row if s.x0 >= col_map.remarks_x - 10]
                remarks = " ".join(s.text for s in rem_spans).strip()

            item = TariffItem(
                hospital=hospital,
                file=filename,
                page=page_num,
                section=current_section,
                item_code=code,
                item_name=name,
                sales_item_type=stype,
                prices=prices_int,
                raw_price_text=prices_raw,
                remarks=remarks,
            )
            items.append(item)
            last_item = item
        else:
            # Baris yang tidak diklasifikasi → reset last_item
            # supaya orphan tidak nyambung ke item yang salah
            row_text = " ".join(s.text for s in row).strip()
            if len(row_text) > 5 and not all(s.bold for s in row):
                last_item = None

    return items, col_map, current_section


# ─────────────────────────────────────────────
# PDF PARSER
# ─────────────────────────────────────────────

def parse_pdf(pdf_path: str | Path) -> list[dict]:
    """
    Parse seluruh PDF tarif Siloam.
    Return: list of dict (satu dict per item tarif).
    """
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
    """
    Parse semua PDF di folder.
    Kalau output_json diberikan, simpan hasilnya ke file JSON.
    """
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

    ap = argparse.ArgumentParser(description="Parser tarif Siloam PDF")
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
            # Print 5 item pertama sebagai preview
            print(f"Total {len(items)} item ditemukan. Preview 5 pertama:\n")
            for item in items[:5]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
                print()
    else:
        print(f"ERROR: {input_path} bukan folder atau file PDF yang valid")
        sys.exit(1)
