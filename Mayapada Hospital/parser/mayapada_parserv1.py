"""
mayapada_parserv1.py
================================
Parser untuk PDF "Tarif 2026 - Mayapada Lebak Bulus" (Buku Tarif Mayapada Hospital
Jakarta Selatan 2026, 144 halaman).

Output = list of dict (JSON), skema sama dengan siloam_parserv25.py / rspi_bintaro_parserv1.py,
DITAMBAH field "golongan":

    hospital, file, page, section, item_code, item_name, sales_item_type, golongan,
    prices, raw_price_text, remarks

Kolom harga dipertahankan apa adanya (TIDAK dinormalisasi): nama kolom = label header
PDF ("GENERAL", "SUPERIOR", "JR SUITE A", "PRES. SUITE", "Tariff", "TARIF", ...).
Harga "14,500,000" → prices = 14500000, raw_price_text = "14,500,000".

KEPUTUSAN DESAIN (disepakati dengan user)
-----------------------------------------
1. hospital = dari nama file PDF: "Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf"
   → "Mayapada Lebak Bulus" (prefix "Tarif <tahun> -", suffix "pass <xxx>" & "_NoPass" dibuang).
2. section = baris judul pertama halaman (mis. "OP / IP PROCEDURE", "OPERATING THEATRE (OT)",
   "LABORATORY"). sales_item_type = baris grup bold terakhir di dalam tabel (mis. "PACKAGES",
   "HEMATOLOGY"); bila tidak ada → sub-judul tabel/halaman (mis. "GENERAL SURGERY");
   bila tidak ada → section.
3. item_code = isi kolom "No" (nomor urut di PDF). Sub-baris rincian (OPERATOR FEE, dst.) dan
   baris bertanda "-" mewarisi No baris induknya. Baris tanpa No → "".
4. Tabel rincian biaya (Cath Lab, Surgery, Dental Surgery, dll.): baris induk bernomor tanpa
   harga (mis. "1 MINOR", "1 CORONARY ANGIOGRAPHY - A") + sub-baris ber-harga → setiap sub-baris
   (termasuk TOTAL) jadi 1 item: item_name = "<INDUK> - <SUB-BARIS>", mis. "MINOR - OPERATOR FEE",
   "MINOR - TOTAL".
5. Halaman daftar tindakan per golongan (tanpa harga, mis. hal. 48 "MINOR / 1 CIRCUMCISION ...")
   → section = "DAFTAR GOLONGAN TINDAKAN OPERASI", golongan = label golongan ("MINOR",
   "SPECIAL III - (2)"), sales_item_type = sub-judul halaman (+ " - <kategori romawi>" untuk
   daftar PABIO Ortho Prof. Nicolaas, mis. "ORTHOPEDIC SURGERY - I. ONCOLOGY"),
   prices = {} dan raw_price_text = {} (sesuai contoh format dari user).
   Item lain: golongan = "".
6. Isi paket (baris TANPA No & TANPA harga di bawah item paket, mis. "ORAL PROPHYLAXIS" di bawah
   "LIGHT PACKAGE :", atau "Estimation do not include: ...") digabung ke remarks item paket
   (dipisah "; "), tidak dijadikan item.
7. Sel harga non-angka:
   - rentang "350,000 - 1,100,000" → rentang ditambahkan ke item_name dalam kurung,
     prices kolom itu = 0, raw = "350,000 - 1,100,000" (konvensi Siloam 25c / RSPI);
   - "-" → prices None, raw "-";
   - teks (mis. "50% Jasa Operator Minimum 2,010,000", "Obsgyn Fee + 25%") → prices None,
     raw = teks utuh.
8. Kolom keterangan (NOTE, DESCRIPTION, Keterangan, "Kecamatan/ Kelurahan/ Rumah Duka") →
   remarks (harga tetap di kolom harganya).
9. Header 2 baris digabung dengan spasi ("SUPERIOR OPD / ODC", "ICCU, ICU PICU, NICU"); header
   yang mengandung OPD dan GENERAL sekaligus ("OPD"/"GENERAL" atau "GENERAL"/"OPD") diseragamkan
   menjadi "OPD / GENERAL".
10. page = nomor halaman FISIK PDF (1-based). Cover, Daftar Isi, "Notes :" diabaikan. Teks
    tersembunyi (warna putih, mis. "150% 200% ..." di hal. 103) & watermark diabaikan.
11. Tabel lanjutan tanpa header (mis. hal. 27, 38) memakai kolom/konteks tabel sebelumnya.

Pemakaian:
    python mayapada_lebak_bulus_parserv1.py "Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf" -o mayapada.json
    python mayapada_lebak_bulus_parserv1.py <folder_pdf> -o mayapada.json
    tambahkan --validate untuk melihat peringatan parsing & ringkasan.
"""
import re
import json
import argparse
import sys
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

try:
    import pymupdf as fitz  # pymupdf >= 1.24
except ImportError:  # pragma: no cover
    import fitz  # type: ignore

# ─────────────────────────────────────────────────────────────
# KONSTANTA
# ─────────────────────────────────────────────────────────────

_HIDDEN_COLORS = {0xFFFFFF, 0xA0A0A4}                 # teks putih & watermark "STRICTLY CONFIDENTIAL"
_NUM_RE = re.compile(r"^\d{1,3}(?:,\d{3})+$|^\d{1,3}$|^\d{4,}$")      # 14,500,000 / 500
_PRICE_RE = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$")             # wajib pemisah ribuan
_RANGE_RE = re.compile(r"^(\d{1,3}(?:,\d{3})+)\s*(?:-|s/d|–)\s*(\d{1,3}(?:,\d{3})+)$", re.I)
_DASH_RE = re.compile(r"^[-–—]$")
_NO_RE = re.compile(r"^\d{1,4}$")
_NOTE_RE = re.compile(r"^(Notes?|Catatan|NOTED)\s*:?", re.IGNORECASE)
_ROMAN_CAT_RE = re.compile(r"^(I{1,3}|IV|VI{0,3}|IX|X|XI{0,3})\.\s+\S")
_REMARK_LABEL_RE = re.compile(r"^(NOTE|NOTES|DESCRIPTION|KETERANGAN|KECAMATAN)", re.I)
_GOLONGAN_SECTION = "DAFTAR GOLONGAN TINDAKAN OPERASI"

ROW_TOL = 2.5


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _strip_colon(text: str) -> str:
    return _clean(re.sub(r"\s*:\s*$", "", _clean(text)))


# ─────────────────────────────────────────────────────────────
# MODEL DATA
# ─────────────────────────────────────────────────────────────

@dataclass
class Span:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    bold: bool

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Cell:
    text: str = ""
    bold: bool = False          # semua span di sel bold
    empty: bool = True


@dataclass
class TariffItem:
    hospital:        str
    file:            str
    page:            int
    section:         str
    item_code:       str
    item_name:       str
    sales_item_type: str
    golongan:        str = ""
    prices:          dict = field(default_factory=dict)
    raw_price_text:  dict = field(default_factory=dict)
    remarks:         str = ""


# ─────────────────────────────────────────────────────────────
# UTIL
# ─────────────────────────────────────────────────────────────

def get_hospital_name(filename: str) -> str:
    """"Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf" → "Mayapada Lebak Bulus"."""
    stem = Path(filename).stem
    stem = stem.split("__")[0]
    stem = re.sub(r"_?NoPass$", "", stem, flags=re.I)
    stem = re.sub(r"^\s*tarif\s+\d{4}\s*[-–]\s*", "", stem, flags=re.I)
    stem = re.sub(r"\s+pass\s+\S+\s*$", "", stem, flags=re.I)
    return _clean(stem.replace("_", " "))


def extract_spans(page) -> list[Span]:
    """Span halaman tanpa teks tersembunyi/watermark. Span dipecah di setiap deretan ≥2 spasi
    (pakai posisi karakter), karena PDF ini kadang menyimpan 1 baris harga penuh
    ("7,350,000      7,350,000      8,250,000 ...", hal. 6) sebagai SATU span lintas kolom.
    Potongan dalam sel yang sama disambung lagi oleh cell_from_spans()."""
    out: list[Span] = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                chars = sp.get("chars", [])
                raw = "".join(c["c"] for c in chars)
                txt = _clean(raw)
                if not txt or sp.get("color", 0) in _HIDDEN_COLORS:
                    continue
                if txt.upper().startswith("STRICTLY CONFIDENTIAL"):
                    continue
                bold = bool(sp.get("flags", 0) & 16) or "Bold" in sp.get("font", "")
                pieces: list[list] = [[]]
                gap = 0
                for c in chars:
                    if c["c"].isspace():
                        gap += 1
                        continue
                    if gap >= 2 and pieces[-1]:
                        pieces.append([])
                    elif gap == 1 and pieces[-1]:
                        pieces[-1].append(None)          # penanda spasi tunggal
                    gap = 0
                    pieces[-1].append(c)
                for pc in pieces:
                    cs = [c for c in pc if c is not None]
                    if not cs:
                        continue
                    t = "".join(" " if c is None else c["c"] for c in pc)
                    out.append(Span(min(c["bbox"][0] for c in cs), min(c["bbox"][1] for c in cs),
                                    max(c["bbox"][2] for c in cs), max(c["bbox"][3] for c in cs),
                                    _clean(t), bold))
    return out


def group_lines(spans: list[Span]) -> list[list[Span]]:
    spans = sorted(spans, key=lambda s: (s.yc, s.x0))
    lines: list[list[Span]] = []
    for s in spans:
        if lines and abs(s.yc - sum(x.yc for x in lines[-1]) / len(lines[-1])) <= ROW_TOL:
            lines[-1].append(s)
        else:
            lines.append([s])
    for ln in lines:
        ln.sort(key=lambda s: s.x0)
    return lines


def _line_text(ln: list[Span]) -> str:
    return _clean(" ".join(s.text for s in ln))


def cell_from_spans(spans: list[Span], bbox, used: Optional[set] = None) -> Cell:
    if bbox is None:
        return Cell()
    x0, y0, x1, y1 = bbox
    inside = [s for s in spans if x0 - 1 <= s.xc <= x1 + 1 and y0 - 1 <= s.yc <= y1 + 1
              and (used is None or id(s) not in used)]
    if not inside:
        return Cell()
    if used is not None:
        used.update(id(s) for s in inside)
    text = " ".join(_line_text(ln) for ln in group_lines(inside))
    return Cell(text=_clean(text), bold=all(s.bold for s in inside), empty=False)


def classify_price(txt: str) -> tuple[str, Optional[int]]:
    """Return (kind, value). kind ∈ {"price","range","dash","text","empty"}."""
    t = _clean(txt)
    if not t:
        return "empty", None
    if _PRICE_RE.match(t) or re.fullmatch(r"\d{1,3}", t):
        return "price", int(round(float(t.replace(",", ""))))
    if _RANGE_RE.match(t):
        return "range", 0
    if _DASH_RE.match(t):
        return "dash", None
    return "text", None


def normalize_label(text: str) -> str:
    t = _clean(text)
    up = t.upper()
    if re.search(r"\bOPD\b", up) and re.search(r"\bGENERAL\b", up):
        return "OPD / GENERAL"
    return t


# ─────────────────────────────────────────────────────────────
# KONTEKS PARSER
# ─────────────────────────────────────────────────────────────

class Ctx:
    def __init__(self, hospital: str, filename: str, warnings: list):
        self.hospital = hospital
        self.filename = filename
        self.warnings = warnings
        # konteks tabel (diwarisi ke tabel lanjutan tanpa header)
        self.section = ""
        self.table_type = ""
        self.group = ""
        self.cols: Optional[dict] = None      # {"no":i,"name":i,"price":[(i,label)],"remark":[(i,label)]}
        self.ncols = 0
        self.parent: Optional[dict] = None    # {"name","code"}
        self.last_item: Optional[TariffItem] = None
        # konteks halaman judul
        self.subs: list[str] = []
        # konteks daftar golongan (diwarisi antar halaman)
        self.gol_type_key = ""
        self.gol_category = ""
        self.gol_label = ""


# ─────────────────────────────────────────────────────────────
# JUDUL HALAMAN & CAPTION TABEL
# ─────────────────────────────────────────────────────────────

def _bold_title_lines(lines: list[list[Span]], y_from: float, y_to: float,
                      skip_prices: bool = False) -> list[str]:
    out = []
    for ln in lines:
        y = ln[0].yc
        if not (y_from < y < y_to):
            continue
        txt = _line_text(ln)
        if not txt or _NOTE_RE.match(txt):
            continue
        if skip_prices and any(classify_price(s.text)[0] in ("price", "range") for s in ln):
            continue
        if all(s.bold for s in ln) and ln[0].x0 < 120:
            out.append(txt)
    return out


# ─────────────────────────────────────────────────────────────
# PARSER TABEL
# ─────────────────────────────────────────────────────────────

def _is_header_row(cells: list[Cell]) -> bool:
    texts = [c.text.upper() for c in cells]
    if any(t in ("NO", "NO.") for t in texts[:2]):
        return True
    return any("ITEM NAME" in t for t in texts)


def _is_header_cont_row(cells: list[Cell], cols: dict) -> bool:
    """Baris ke-2 header (mis. 'GENERAL' di bawah 'OPD')."""
    if cells[cols["no"]].text if cols["no"] is not None else "":
        return False
    if cols["name"] is not None and cells[cols["name"]].text:
        return False
    vals = [cells[i] for i, _ in cols["price"] if not cells[i].empty]
    if not vals:
        return False
    return all(c.bold and classify_price(c.text)[0] == "text" for c in vals)


def _build_cols(header_rows: list[list[Cell]]) -> dict:
    n = len(header_rows[0])
    labels = []
    for i in range(n):
        parts = [r[i].text for r in header_rows if i < len(r) and r[i].text]
        labels.append(_clean(" ".join(parts)))
    no_i = next((i for i, l in enumerate(labels) if l.upper() in ("NO", "NO.")), None)
    name_i = next((i for i, l in enumerate(labels) if "ITEM NAME" in l.upper()), None)
    if name_i is None:
        name_i = (no_i + 1) if no_i is not None else 0
    price, remark = [], []
    for i, l in enumerate(labels):
        if i in (no_i, name_i):
            continue
        if not l:
            continue                    # sisa grid tanpa header (hal. 24) — dicek di parse_table
        if _REMARK_LABEL_RE.match(l):
            remark.append((i, l))
        else:
            price.append((i, normalize_label(l)))
    return {"no": no_i, "name": name_i, "price": price, "remark": remark}


def _guess_cols(rows: list[list[Cell]], ncols: int) -> dict:
    """Tabel tanpa header & tanpa konteks yang cocok (mis. 'Nurse Companion Rates' hal. 100):
    kolom angka-harga = kolom harga ("TARIF"), kolom teks lain setelahnya = remarks."""
    kinds = {i: {"price": 0, "text": 0, "no": 0} for i in range(ncols)}
    for r in rows:
        for i, c in enumerate(r):
            if c.empty:
                continue
            k = classify_price(c.text)[0]
            if _NO_RE.match(c.text) and i == 0:
                kinds[i]["no"] += 1
            elif k in ("price", "range", "dash"):
                kinds[i]["price"] += 1
            else:
                kinds[i]["text"] += 1
    no_i = 0 if kinds[0]["no"] > kinds[0]["text"] else None
    name_i = 1 if no_i == 0 else 0
    price, remark = [], []
    for i in range(ncols):
        if i in (no_i, name_i):
            continue
        if kinds[i]["price"] >= kinds[i]["text"]:
            price.append((i, "TARIF"))
        else:
            remark.append((i, "KETERANGAN"))
    return {"no": no_i, "name": name_i, "price": price, "remark": remark}


class Segment:
    """Potongan tabel find_tables. Satu tabel dipecah di 'baris raksasa' (tinggi > 40pt, mis.
    hal. 35: area Notes antara tabel ESWL & ESWT dibaca find_tables sebagai 1 sel gabungan
    sehingga 2 tabel menyatu) supaya caption di antaranya terbaca & sel raksasa tidak
    menelan isi tabel berikutnya."""

    def __init__(self, rows: list):
        self.rows = rows
        self.bbox = (min(r.bbox[0] for r in rows), min(r.bbox[1] for r in rows),
                     max(r.bbox[2] for r in rows), max(r.bbox[3] for r in rows))


GIANT_ROW = 40.0


def split_segments(tab) -> list[Segment]:
    segs: list[Segment] = []
    cur: list = []
    for r in tab.rows:
        if r.bbox[3] - r.bbox[1] > GIANT_ROW and any(c is None for c in r.cells):
            if cur:
                segs.append(Segment(cur))
            cur = []
            continue
        cur.append(r)
    if cur:
        segs.append(Segment(cur))
    return segs


def table_cells(tab, spans: list[Span]) -> list[list[Cell]]:
    """Isi sel tabel. Sel None dari find_tables (sel gabungan, ATAU baris pertama tabel yang
    garis atasnya tidak tercetak — hal. 28 baris 70) diisi dari batas kolom × batas baris,
    tetapi hanya dengan span yang belum dipakai sel lain (agar teks sel gabungan tidak ganda)."""
    ncol = len(tab.rows[0].cells) if tab.rows else 0
    colx: list[Optional[tuple]] = [None] * ncol
    for r in tab.rows:
        for i, cb in enumerate(r.cells):
            if cb is not None and colx[i] is None:
                colx[i] = (cb[0], cb[2])
    out: list[list[Cell]] = []
    used: set = set()
    rws = list(tab.rows)
    for k, r in enumerate(rws):
        _, ry0, _, ry1 = r.bbox
        # sel yang tingginya menembus baris berikutnya (garis pemisah tidak tercetak, hal. 12
        # baris 11-12) dipotong di awal baris berikutnya
        nxt_y0 = rws[k + 1].bbox[1] if k + 1 < len(rws) else None
        if nxt_y0 is not None and ry0 + 2 < nxt_y0 < ry1:
            ry1 = nxt_y0

        def clip(cb):
            return (cb[0], cb[1], cb[2], min(cb[3], ry1))
        row = [cell_from_spans(spans, clip(cb), used) if cb is not None else None for cb in r.cells]
        for i, cb in enumerate(r.cells):
            if cb is None:
                row[i] = (cell_from_spans(spans, (colx[i][0], ry0, colx[i][1], ry1), used)
                          if colx[i] is not None else Cell())
        out.append(row)
    return out


def table_row_bboxes(tab) -> list[tuple]:
    return [tuple(r.bbox) for r in tab.rows]


def parse_table(tab, spans: list[Span], page_num: int, type_for_table: str, ctx: Ctx,
                items: list, lines: Optional[list] = None) -> None:
    rows = table_cells(tab, spans)
    rboxes = table_row_bboxes(tab)
    if not rows:
        return
    ncols = len(rows[0])

    # ── header ──
    start = 0
    if _is_header_row(rows[0]):
        hdr = [rows[0]]
        cols = _build_cols(hdr)
        j = 1
        while j < len(rows) and _is_header_cont_row(rows[j], cols):
            hdr.append(rows[j])
            j += 1
        cols = _build_cols(hdr)
        start = j
        ctx.cols, ctx.ncols = cols, ncols
        ctx.table_type = type_for_table
        ctx.group, ctx.parent, ctx.last_item = "", None, None
    elif ctx.cols is not None and ctx.ncols == ncols:
        cols = ctx.cols                               # tabel lanjutan halaman sebelumnya
        if type_for_table:
            ctx.table_type = type_for_table
    else:
        cols = _guess_cols(rows, ncols)
        ctx.warnings.append(f"hal.{page_num}: tabel tanpa header ({ncols} kolom) → kolom ditebak "
                            f"{[l for _, l in cols['price']]}")
        ctx.cols, ctx.ncols = cols, ncols
        ctx.table_type = type_for_table or ctx.table_type
        ctx.group, ctx.parent, ctx.last_item = "", None, None

    i = start
    while i < len(rows):
        cells = rows[i]
        i += 1
        # header di tengah tabel (beberapa tabel menempel dalam 1 grid, mis. hal. 26-27):
        # caption bold di atas header (di luar sel) menjadi sub-judul tabel baru
        if _is_header_row(cells):
            if lines is not None and i >= 2:
                prev = rows[i - 2]
                cap: list[str] = []
                if not any(not prev[ci].empty for ci, _ in cols["price"]):
                    cap = _bold_title_lines(lines, rboxes[i - 2][1] - 0.5, rboxes[i - 1][1],
                                            skip_prices=True)
                if cap:
                    cap_txt = " - ".join(cap)
                    subs = ctx.subs[:-1] + [cap_txt] if len(ctx.subs) >= 2 else [cap_txt]
                    ctx.table_type = " - ".join(subs)
            ctx.group = ""
            hdr = [cells]
            cols = _build_cols(hdr)
            while i < len(rows) and _is_header_cont_row(rows[i], cols):
                hdr.append(rows[i])
                i += 1
            cols = _build_cols(hdr)
            ctx.cols, ctx.ncols = cols, ncols
            ctx.parent, ctx.last_item = None, None
            continue

        no_c = cells[cols["no"]] if cols["no"] is not None else Cell()
        name_c = cells[cols["name"]] if cols["name"] is not None else Cell()
        no_txt = no_c.text
        name = name_c.text
        if not name and no_txt and not _NO_RE.match(no_txt) and not _DASH_RE.match(no_txt):
            # sel No+Nama digabung (hal. 34 "FEES FOR ANESTHESIOLOGIST") → teks adalah nama
            name, name_c, no_txt = no_txt, no_c, ""
        pcells = [(lb, cells[ci]) for ci, lb in cols["price"]]
        has_price = any(not c.empty for _, c in pcells)
        rem_txt = "; ".join(cells[ci].text for ci, _ in cols["remark"] if cells[ci].text)

        if not name and not has_price and not no_txt and not rem_txt:
            continue                                                  # baris kosong

        known = {cols["no"], cols["name"]} | {ci for ci, _ in cols["price"]} | \
            {ci for ci, _ in cols["remark"]}
        for ci, c in enumerate(cells):
            if ci not in known and c.text:
                ctx.warnings.append(f"hal.{page_num}: teks di kolom tanpa header diabaikan: "
                                    f"{c.text!r} ({name!r})")
        numbered = bool(_NO_RE.match(no_txt))

        if not has_price:
            if _NOTE_RE.match(name) and not numbered:
                continue                          # "Note : ..." yang ikut masuk grid (hal. 26)
            if not name:
                if rem_txt and ctx.last_item is not None:
                    _add_remark(ctx.last_item, rem_txt)
                continue
            if numbered and re.match(r"^[(*]", name) and ctx.last_item is not None:
                _add_remark(ctx.last_item, name)          # hal. 27 "34 (*Minimal 20 Unit)"
                continue
            if numbered:                                              # induk rincian / paket
                ctx.parent = {"name": _strip_colon(name), "code": no_txt, "n_sub": 0}
                ctx.last_item = None
                continue
            if ctx.parent is not None and ctx.parent["n_sub"] > 0:
                # sub-baris rincian tanpa harga di tengah induk yang sudah punya sub-baris
                # (hal. 112 ORTHOGNATHIC SURGERY - ANAESTHETIST FEE / TOTAL) → item, harga kosong
                pass                                                  # lanjut ke pembuatan item
            elif name_c.bold:                                         # grup bold
                ctx.group = _strip_colon(name)
                ctx.parent, ctx.last_item = None, None
                continue
            elif ctx.last_item is not None:                           # isi paket / catatan
                _add_remark(ctx.last_item, name)
                continue
            else:
                ctx.warnings.append(f"hal.{page_num}: baris tanpa harga diabaikan: {name!r}")
                continue

        # ── baris ber-harga ──
        if not name:
            ctx.warnings.append(f"hal.{page_num}: harga tanpa nama (no={no_txt!r}) diabaikan")
            continue
        if numbered:
            ctx.parent = None
            item_name, code = name, no_txt
        elif ctx.parent is not None:
            item_name = f"{ctx.parent['name']} - {name}"
            code = ctx.parent["code"]
            ctx.parent["n_sub"] += 1
        else:
            item_name, code = name, ("" if not no_txt or _DASH_RE.match(no_txt) else no_txt)

        prices, raw = {}, {}
        ranges = []
        for lb, c in pcells:
            kind, val = classify_price(c.text)
            if lb in prices and raw.get(lb):
                ctx.warnings.append(f"hal.{page_num}: kolom {lb!r} ganda pada {item_name!r}")
                continue
            prices[lb] = val if kind in ("price", "range") else None
            raw[lb] = c.text
            if kind == "range":
                ranges.append(_clean(c.text))
        for rg in dict.fromkeys(ranges):
            item_name = f"{item_name} ({rg})"

        it = TariffItem(hospital=ctx.hospital, file=ctx.filename, page=page_num,
                        section=ctx.section, item_code=code, item_name=item_name,
                        sales_item_type=ctx.group or ctx.table_type or ctx.section,
                        golongan="", prices=prices, raw_price_text=raw, remarks=rem_txt)
        items.append(it)
        ctx.last_item = it


def _add_remark(it: TariffItem, txt: str) -> None:
    txt = _clean(txt)
    if not txt:
        return
    it.remarks = f"{it.remarks}; {txt}" if it.remarks else txt


# ─────────────────────────────────────────────────────────────
# HALAMAN DAFTAR GOLONGAN (tanpa tabel)
# ─────────────────────────────────────────────────────────────

def parse_golongan_page(lines: list[list[Span]], page_num: int, ctx: Ctx, items: list) -> None:
    # judul: baris bold di kiri (x0 < 75) di bagian atas
    title: list[str] = []
    body: list[list[Span]] = []
    in_title = True
    lines = [ln for ln in lines if ln[0].yc <= 740]           # buang footer "2026 / 44"
    if not lines:
        return
    left = min(ln[0].x0 for ln in lines)                      # margin kiri halaman (bisa bergeser)
    for ln in lines:
        txt = _line_text(ln)
        if in_title and all(s.bold for s in ln) and ln[0].x0 < left + 3 \
                and not _ROMAN_CAT_RE.match(txt):
            title.append(txt)
            continue
        in_title = False
        body.append(ln)
    if not title:
        ctx.warnings.append(f"hal.{page_num}: halaman golongan tanpa judul")
        return
    section_title = title[0]
    subs = [t for t in title[1:] if not re.match(r"^(PENGGOLONGAN|DOKTER SPECIALIS)", t, re.I)]
    type_key = " - ".join(subs) or section_title
    if type_key != ctx.gol_type_key:
        ctx.gol_type_key, ctx.gol_category, ctx.gol_label = type_key, "", ""

    # entri: nomor (x0 < 84) + nama (x0 ≥ 84); nama 2 baris dipasangkan ke nomor terdekat (y)
    entries: list[dict] = []            # {"y","no","name_parts","golongan","category"}
    pending_names: list[tuple[float, str]] = []
    for ln in body:
        txt = _line_text(ln)
        first = ln[0]
        if _ROMAN_CAT_RE.match(txt) and all(s.bold for s in ln):
            ctx.gol_category = txt
            continue
        if all(s.bold for s in ln):
            ctx.gol_label = txt
            continue
        nums = [ln[0]] if _NO_RE.match(ln[0].text) and ln[0].x1 < left + 20 else []
        names = ln[1:] if nums else ln
        name_txt = _clean(" ".join(s.text for s in names))
        if nums:
            entries.append({"y": first.yc, "no": nums[0].text,
                            "parts": [(first.yc, name_txt)] if name_txt else [],
                            "golongan": ctx.gol_label, "category": ctx.gol_category})
        elif name_txt:
            pending_names.append((first.yc, name_txt))
        else:
            ctx.warnings.append(f"hal.{page_num}: baris golongan tak dikenal: {txt!r}")

    for y, txt in pending_names:                                # nama ter-wrap
        cand = [e for e in entries if abs(e["y"] - y) <= 9]
        if not cand:
            ctx.warnings.append(f"hal.{page_num}: nama golongan tanpa nomor: {txt!r}")
            continue
        e = min(cand, key=lambda e: (len(e["parts"]) > 0, abs(e["y"] - y)))
        e["parts"].append((y, txt))

    for e in entries:
        name = _clean(" ".join(t for _, t in sorted(e["parts"])))
        if not name:
            ctx.warnings.append(f"hal.{page_num}: nomor golongan {e['no']} tanpa nama")
            continue
        sit = type_key + (f" - {e['category']}" if e["category"] else "")
        items.append(TariffItem(hospital=ctx.hospital, file=ctx.filename, page=page_num,
                                section=_GOLONGAN_SECTION, item_code=e["no"], item_name=name,
                                sales_item_type=sit, golongan=e["golongan"],
                                prices={}, raw_price_text={}, remarks=""))


# ─────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────

def _toc_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()


def parse_toc_chapters(doc) -> set:
    """Nama bab utama Daftar Isi ("1 ADMINISTRATIVE CHARGES 1", baris bold) → set kunci."""
    out: set = set()
    for pi in range(min(8, len(doc))):
        spans = extract_spans(doc[pi])
        if not any("DAFTAR ISI" in s.text.upper() for s in spans):
            continue
        for ln in group_lines(spans):
            if not all(s.bold for s in ln) or len(ln) < 2 or not _NO_RE.match(ln[0].text):
                continue
            name = ln[1].text
            if name.upper() in ("PAGE",):
                continue
            out.add(_toc_key(re.sub(r"\s*:\s*$", "", name)))
    return out


def parse_pdf(pdf_path: str | Path, warnings: Optional[list] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    warnings = warnings if warnings is not None else []
    ctx = Ctx(get_hospital_name(pdf_path.name), pdf_path.name, warnings)
    items: list[TariffItem] = []
    doc = fitz.open(str(pdf_path))
    toc = parse_toc_chapters(doc)
    for pi in range(len(doc)):
        page = doc[pi]
        page_num = pi + 1
        spans = extract_spans(page)
        if not spans:
            continue
        lines = group_lines(spans)
        alltxt = " ".join(s.text for s in spans).upper()
        if "DAFTAR ISI" in alltxt or "BUKU TARIF" in alltxt[:40]:
            continue                                            # cover & daftar isi
        tabs = page.find_tables().tables
        if not tabs:
            if any(_NO_RE.match(s.text) for s in spans):
                parse_golongan_page(lines, page_num, ctx, items)
            continue

        tabs = sorted([sg for t in tabs for sg in split_segments(t)], key=lambda t: t.bbox[1])
        if not tabs:
            continue
        first_top = tabs[0].bbox[1]
        title = _bold_title_lines(lines, 0, first_top)
        if title:
            ctx.section = title[0]
            ctx.subs = title[1:]
            page_type = " - ".join(ctx.subs)
        else:
            page_type = ""                                       # halaman lanjutan
        prev_bottom = None
        for t in tabs:
            if prev_bottom is None:
                tt = page_type
            else:
                cap = _bold_title_lines(lines, prev_bottom, t.bbox[1])
                if cap and _toc_key(cap[0]) in toc:
                    # caption = bab Daftar Isi (hal. 5 "IN PATIENT VISITE", hal. 34 "ENDOSCOPY")
                    ctx.section = cap[0]
                    ctx.subs = cap[1:]
                    tt = " - ".join(ctx.subs)
                elif cap:
                    cap_txt = " - ".join(cap)
                    subs = ctx.subs[:-1] + [cap_txt] if len(ctx.subs) >= 2 else [cap_txt]
                    tt = " - ".join(subs)
                else:
                    tt = ctx.table_type
            parse_table(t, spans, page_num, tt, ctx, items, lines)
            prev_bottom = t.bbox[3]
    doc.close()
    return [asdict(it) for it in items]


# ─────────────────────────────────────────────────────────────
# VALIDASI (opsional)
# ─────────────────────────────────────────────────────────────

def validate(items: list[dict]) -> list[str]:
    msgs: list[str] = []
    for it in items:
        if not it["item_name"]:
            msgs.append(f"hal.{it['page']} item_name kosong")
        if it["section"] != _GOLONGAN_SECTION and it["prices"] and \
                all(v is None for v in it["prices"].values()) and \
                not any(it["raw_price_text"].values()):
            msgs.append(f"hal.{it['page']} semua harga kosong: {it['item_name']!r}")
        if not it["section"]:
            msgs.append(f"hal.{it['page']} section kosong: {it['item_name']!r}")
    return msgs


def parse_folder(folder: str | Path, output_json: Optional[str | Path] = None,
                 verbose: bool = True) -> list[dict]:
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
        except Exception as e:  # noqa: BLE001
            stats[pdf_path.name] = -1
            if verbose:
                print(f"ERROR: {e}")
    if output_json:
        output_json = Path(output_json)
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2)
        if verbose:
            print(f"\nSaved {len(all_results)} item → {output_json} "
                  f"({output_json.stat().st_size / 1024:.1f} KB)")
    if verbose:
        print("\n── Ringkasan ──")
        for fname, count in stats.items():
            print(f"  {fname}: {f'{count} item' if count >= 0 else 'GAGAL'}")
        print(f"\nTotal: {len(all_results)} item dari {len(pdf_files)} PDF")
    return all_results


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Parser tarif Mayapada Lebak Bulus PDF v1")
    ap.add_argument("input", help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None, help="Path output JSON")
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--validate", action="store_true",
                    help="Tampilkan peringatan parsing & cek isi item")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "mayapada_lebak_bulus_tariff.json"
        parse_folder(input_path, output_json=out, verbose=not args.quiet)
    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        warns: list[str] = []
        items = parse_pdf(input_path, warnings=warns)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            print(f"Saved {len(items)} item → {args.output}")
        else:
            print(f"Total {len(items)} item. Preview 5 pertama:\n")
            for item in items[:5]:
                print(json.dumps(item, ensure_ascii=False, indent=2))
                print()
        if args.validate:
            problems = warns + validate(items)
            print(f"\n── Validasi: {len(problems)} catatan ──")
            for m in problems:
                print("  -", m)
    else:
        print(f"ERROR: {input_path} bukan folder atau file PDF yang valid")
        sys.exit(1)
