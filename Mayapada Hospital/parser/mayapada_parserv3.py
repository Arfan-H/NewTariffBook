"""
mayapada_parserv3.py
================================
Parser untuk PDF Buku Tarif Mayapada Hospital. Diuji pada:
  - "Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf" (144 hal.)        [v1]
  - "BUKU TARIF MHKN 25 APRIL 2026 MHKNREV2026 - Mayapada Hospital Kuningan_NoPas.pdf"
    (145 hal.)                                                                       [v2]
  - "Tarif 2026 - Mayapada Bogor pass Mayapada12345_NoPass.pdf" (140 hal.)         [v3]
Output Lebak Bulus & Kuningan v3 identik 100% dengan v2 (diuji regresi).

=== v3 (penyesuaian untuk PDF Mayapada Hospital Bogor) ===

  3a. Header kolom berupa PITA (teks putih di atas latar biru) di puncak tiap halaman,
      TERPISAH dari tabel data dan tidak terdeteksi find_tables. Teks putih kini dipakai
      bila latar TERATAS di titik itu gelap (luminans < 0.6; dicek per-rect di dalam path
      sehingga path garis tabel LB tidak dianggap latar) — teks putih tersembunyi di latar
      putih (LB hal. 103 "150% 200% ...") tetap dibuang.
  3b. Label pita dikelompokkan per kolom (tumpang tindih horizontal):
      "NO", "DESKRIPSI", "OPD/ODC", "KELAS III / GENERAL", ..., "KELAS PRESIDENT SUITE".
      Kolom tiap tabel data (tanpa header) dipetakan ke label pita berdasarkan posisi x
      (sel tersempit per kolom, abaikan sel gabungan) → tabel 1-kolom-harga (ADMINISTRASI,
      KONSULTASI, AMBULANCE) mendapat label "OPD/ODC" sesuai posisi kolomnya.
  3c. Judul besar di antara tabel pada halaman berpita ("RUANGAN", "ADMINISTRASI",
      "PAIN CLINIC - TINDAKAN KEPALA", "OPERASI BEDAH UMUM") = section baru; sales_item_type
      = section (tidak ada baris grup di dalam tabel Bogor).
  3d. Daftar golongan berbentuk TABEL KOLOM di halaman landscape ("Kecil | Sedang | Besar |
      Besar Khusus I | ... | Besar Khusus IIV", tiap sel = 1 tindakan, tanpa nomor):
      golongan = label kolom (apa adanya), item_code = "", sales_item_type = sub-judul
      ("BEDAH UMUM"), urut per kolom. Teks diambil via find_tables().extract() karena
      halaman diputar. Teks sel pertama yang meluber menimpa header ("Besar Khusus IIV
      Anterior and Posterior surgery in spinal", hal. 112-114) dikembalikan ke item tsb.
  3e. Label golongan regex ditambah KECIL / SEDANG / BESAR.

=== v2 (penyesuaian untuk PDF Mayapada Hospital Kuningan) ===

  2a. hospital dari nama file dibuat generik: bagian SETELAH " - " terakhir, buang
      "_NoPas"/"_NoPass", " pass <xxx>", prefix "Tarif <tahun> -"
      → "Mayapada Hospital Kuningan" / "Mayapada Lebak Bulus".
  2b. Halaman SEBELUM Daftar Isi dilewati (Kuningan hal. 4 = surat pengantar perubahan
      tarif yang memuat tabel Thoracic & Cardiovascular — duplikat tabel di hal. 101).
      Daftar Isi Kuningan: nomor bab tidak bold → deteksi bab cukup nama bab bold.
  2c. Harga/rentang dengan pemisah ribuan titik ("350.000 - 1.000.000", hal. 7).
  2d. Span PDF "harga + teks" lintas kolom ("3,500,000 Cilegon", hal. 143; "12,500 Harga
      per Kilometer", hal. 144) dipecah: harga di depan & teks sisanya jadi span terpisah.
  2e. Label kolom nama baru: "PROCEDURE NAME" (hal. 30), "DESKRIPSI" (Dental, hal. 112).
      Label kolom keterangan baru: "KET." → remarks; "KM" (Ambulance) → remarks "KM: 12".
  2f. Tabel aturan non-tarif (header "KONDISI" / "KETENTUAN ...", hal. 39) dilewati.
      "Tabel semu" find_tables (tanpa header & tanpa satu pun sel harga, hal. 57 daftar
      golongan) tidak diperlakukan sebagai tabel.
  2g. Sel No digabung vertikal (ODC hal. 26: "1" untuk 3 baris) → baris di bawahnya
      mewarisi item_code; sel tidak lagi dipotong di batas baris berikutnya bila baris
      berikutnya memang tidak punya sel di kolom itu (sel gabungan sungguhan).
      Baris harga tanpa nama dengan harga bold (baris total ODC) → item_name "TOTAL".
  2h. Daftar golongan:
      - juga dibaca di BAWAH tabel pada halaman bertabel (hal. 40 tabel MINOR/... lalu
        daftar tindakan), hanya setelah ada label golongan (MINOR/MODERATE/MAJOR/
        SPECIAL...) supaya catatan bernomor ("1 COMPLEX Operator Tariff ...") tidak ikut;
      - halaman lanjutan tanpa judul (hal. 43) / judul hanya "OPERATING THEATRE (OT)"
        (hal. 96) mewarisi sub-judul halaman sebelumnya;
      - nomor & nama dalam 1 span ("14 Pleurodesis", hal. 82) dipecah;
      - sub-kategori bold di dalam golongan ("Pain Management:", "Tumor", "Spine", hal. 90;
        "Prosedur Neuro-intervensi Non – Kompleks", hal. 92) → ditambahkan ke
        sales_item_type ("NEUROLOGY SURGERY - Pain Management"), golongan tetap "SPECIAL I";
      - sub-baris "- Hymenoplasty" / "* Higroma colli" (hal. 47, 54) → remarks tindakan
        di atasnya; footnote "*LA: Lokal Anestesi" diabaikan; blok "Catatan :" diabaikan.
  2i. Footer "Page 34" (Kuningan) / "2026  44" (Lebak Bulus) dibuang berdasar pola,
      bukan batas y tetap (daftar golongan Kuningan bisa sampai y≈745).

=== v1 (Mayapada Lebak Bulus) ===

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
    python mayapada_parserv3.py "Tarif 2026 - Mayapada Bogor pass Mayapada12345_NoPass.pdf" -o mayapada_bogor.json
    python mayapada_parserv3.py "BUKU TARIF MHKN ... - Mayapada Hospital Kuningan_NoPas.pdf" -o mayapada_kuningan.json
    python mayapada_parserv3.py "Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf" -o mayapada_lebak_bulus.json
    python mayapada_parserv3.py <folder_pdf> -o mayapada.json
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
_PRICE_RE = re.compile(r"^\d{1,3}(?:,\d{3})+(?:\.\d+)?$|^\d{1,3}(?:\.\d{3})+$")  # 1,500,000 / 1.500.000
_THOU = r"\d{1,3}(?:[.,]\d{3})+"
_RANGE_RE = re.compile(rf"^({_THOU})\s*(?:-|s/d|–)\s*({_THOU})$", re.I)
_LEAD_PRICE_RE = re.compile(rf"^({_THOU})\s+(\D.*)$")                 # "3,500,000 Cilegon"
_NAME_LABEL_RE = re.compile(r"(ITEM|PROCEDURE)\s+NAME|^DESKRIPSI$", re.I)
_SKIP_TABLE_RE = re.compile(r"^(KONDISI|KETENTUAN)\b", re.I)
_GOL_LABEL_RE = re.compile(r"^(MINOR|MOD\w*|MA[JY]OR|SPE[CS]IAL|KECIL|SEDANG|BESAR)\b", re.I)
_FOOTER_RE = re.compile(r"^(Page\s*\d+|\d{1,4}|\d{4}_V\d+)$", re.I)
_FOOTNOTE_RE = re.compile(r"^\*\s*[A-Za-z]{1,5}\s*:")                 # "*LA: Lokal Anestesi"
_SUBLINE_RE = re.compile(r"^[-*•]\s*\S")                               # "- Hymenoplasty"
_DASH_RE = re.compile(r"^[-–—]$")
_NO_RE = re.compile(r"^\d{1,4}$")
_NOTE_RE = re.compile(r"^(Notes?|Catatan|NOTED)\s*:?", re.IGNORECASE)
_ROMAN_CAT_RE = re.compile(r"^(I{1,3}|IV|VI{0,3}|IX|X|XI{0,3})\.\s+\S")
_REMARK_LABEL_RE = re.compile(r"^(NOTE|NOTES|DESCRIPTION|KETERANGAN|KECAMATAN|KET\.?$|KM$)", re.I)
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
    dark: bool = False          # v3: teks putih di atas latar gelap (header pita biru Bogor)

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
    merged: bool = False        # sel None dari find_tables (bagian sel gabungan)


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
    """"Tarif 2026 - Mayapada Lebak Bulus pass mhjs111_NoPass.pdf" → "Mayapada Lebak Bulus";
    "BUKU TARIF MHKN ... MHKNREV2026 - Mayapada Hospital Kuningan_NoPas.pdf"
    → "Mayapada Hospital Kuningan"."""
    stem = Path(filename).stem
    stem = stem.split("__")[0]
    stem = re.sub(r"_?NoPass?$", "", stem, flags=re.I)
    stem = re.sub(r"^\s*tarif\s+\d{4}\s*[-–]\s*", "", stem, flags=re.I)
    if re.search(r"\s[-–]\s", stem):
        stem = re.split(r"\s[-–]\s", stem)[-1]
    stem = re.sub(r"\s+pass\s+\S+\s*$", "", stem, flags=re.I)
    return _clean(stem.replace("_", " "))


def extract_spans(page) -> list[Span]:
    """Span halaman tanpa teks tersembunyi/watermark. Span dipecah di setiap deretan ≥2 spasi
    (pakai posisi karakter), karena PDF ini kadang menyimpan 1 baris harga penuh
    ("7,350,000      7,350,000      8,250,000 ...", hal. 6) sebagai SATU span lintas kolom.
    Potongan dalam sel yang sama disambung lagi oleh cell_from_spans()."""
    out: list[Span] = []
    dark_rects = None
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                chars = sp.get("chars", [])
                raw = "".join(c["c"] for c in chars)
                txt = _clean(raw)
                if not txt:
                    continue
                on_dark = False
                if sp.get("color", 0) in _HIDDEN_COLORS:
                    # v3: teks putih DI ATAS latar gelap (header pita biru Mayapada Bogor) tetap
                    # dipakai; teks putih di latar putih (LB hal. 103 "150% 200% ...") dibuang
                    if sp.get("color", 0) != 0xFFFFFF:
                        continue
                    if dark_rects is None:
                        dark_rects = _fill_rects(page)
                    x0, y0, x1, y1 = sp["bbox"]
                    if not _on_dark_bg(dark_rects, (x0 + x1) / 2, (y0 + y1) / 2):
                        continue
                    on_dark = True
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
                    for sub in _split_lead_price(pc):
                        cs = [c for c in sub if c is not None]
                        if not cs:
                            continue
                        t = "".join(" " if c is None else c["c"] for c in sub)
                        out.append(Span(min(c["bbox"][0] for c in cs),
                                        min(c["bbox"][1] for c in cs),
                                        max(c["bbox"][2] for c in cs),
                                        max(c["bbox"][3] for c in cs), _clean(t), bold,
                                        on_dark))
    return out


def _fill_rects(page) -> list[tuple]:
    """Semua rect ber-fill urut gambar: (x0, y0, x1, y1, luminans)."""
    out = []
    try:
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001
        return out
    for d in drawings:
        fill = d.get("fill")
        if not fill or len(fill) < 3:
            continue
        lum = 0.299 * fill[0] + 0.587 * fill[1] + 0.114 * fill[2]
        # per rect di dalam path (1 path LB = 53 rect tipis garis tabel; bbox gabungannya
        # menutupi seluruh tabel tetapi isinya hanya garis)
        for it in d.get("items", []):
            if it[0] == "re":
                r = it[1]
            elif it[0] == "qu":
                r = it[1].rect
            else:
                continue
            if (r.x1 - r.x0) > 3 and (r.y1 - r.y0) > 3:
                out.append((r.x0, r.y0, r.x1, r.y1, lum))
    return out


def _on_dark_bg(rects: list[tuple], cx: float, cy: float) -> bool:
    """Latar di titik (cx, cy) = fill TERAKHIR yang digambar menutupi titik itu. Gelap bila
    luminans < 0.6 (pita biru Bogor). LB hal. 103: tabel punya rect hitam besar di bawah sel
    putih → latar teratas putih → teks putih "150% ..." tetap dianggap tersembunyi."""
    bg = None
    for x0, y0, x1, y1, lum in rects:
        if x0 <= cx <= x1 and y0 <= cy <= y1:
            bg = lum
    return bg is not None and bg < 0.6


def _split_lead_price(pc: list) -> list[list]:
    """v2 (2d): "3,500,000 Cilegon" (1 span lintas kolom TARIFF | Kecamatan) → 2 potongan."""
    t = "".join(" " if c is None else c["c"] for c in pc)
    m = _LEAD_PRICE_RE.match(t)
    if not m:
        return [pc]
    k = len(m.group(1))                     # jumlah karakter harga (1 char = 1 elemen pc)
    return [pc[:k], pc[k + 1:]]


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
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t):                       # 1.500.000 (titik ribuan)
        return "price", int(t.replace(".", ""))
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
        self.tbl_section = ""                 # section saat header tabel terakhir dibaca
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
        self.gol_subcat = ""                  # sub-kategori dalam golongan (KN Neurology)
        self.gol_section = ""                 # judul utama halaman golongan terakhir
        self.page_type_key = ""               # sub-judul halaman terakhir (utk pewarisan)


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
            txt = _clean(re.sub(r"[\s\-–:]+$", "", txt))          # "PAKET PEDODONTIC -"
            if out and txt.upper().startswith(out[-1].upper()) and len(out) > 1:
                out[-1] = txt     # "OBGYN SURGERY" + "OBGYN SURGERY - PROFESSOR" → yang kedua
            elif txt:
                out.append(txt)
    return out


# ─────────────────────────────────────────────────────────────
# PARSER TABEL
# ─────────────────────────────────────────────────────────────

def _is_header_row(cells: list[Cell]) -> bool:
    texts = [c.text.upper() for c in cells]
    if any(t in ("NO", "NO.") for t in texts[:2]):
        return True
    return any(_NAME_LABEL_RE.search(t) for t in texts)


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
    name_i = next((i for i, l in enumerate(labels) if _NAME_LABEL_RE.search(l)), None)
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
        # sel yang tingginya menembus baris berikutnya (garis pemisah tidak tercetak, LB hal. 12
        # baris 11-12) dipotong di awal baris berikutnya — HANYA bila baris berikutnya punya
        # sel sendiri di kolom itu (v2 2g: sel No gabungan vertikal KN hal. 26 tidak dipotong)
        nxt = rws[k + 1] if k + 1 < len(rws) else None
        nxt_y0 = nxt.bbox[1] if nxt is not None else None
        clip_y = nxt_y0 if (nxt_y0 is not None and ry0 + 2 < nxt_y0 < ry1) else None

        def clip(i, cb):
            if clip_y is None or nxt is None:
                return cb
            if i < len(nxt.cells) and nxt.cells[i] is None:
                # baris berikutnya tak punya sel di kolom ini: sel gabungan sungguhan (KN hal. 26,
                # 1 teks "1") ATAU garis pemisah tak tercetak (LB hal. 12: sel berisi teks 2 baris,
                # di atas & di bawah batas baris berikutnya) → potong hanya kasus kedua
                ins = [s for s in spans if cb[0] - 1 <= s.xc <= cb[2] + 1 and cb[1] - 1 <= s.yc <= cb[3] + 1]
                if not (any(s.yc < clip_y for s in ins) and any(s.yc > clip_y for s in ins)):
                    return cb
            return (cb[0], cb[1], cb[2], min(cb[3], clip_y))
        row = [cell_from_spans(spans, clip(i, cb), used) if cb is not None else None
               for i, cb in enumerate(r.cells)]
        ry1c = clip_y if clip_y is not None else ry1
        for i, cb in enumerate(r.cells):
            if cb is None:
                c = (cell_from_spans(spans, (colx[i][0], ry0, colx[i][1], ry1c), used)
                     if colx[i] is not None else Cell())
                c.merged = True
                row[i] = c
        out.append(row)
    return out


def table_row_bboxes(tab) -> list[tuple]:
    return [tuple(r.bbox) for r in tab.rows]


def band_header(spans: list[Span]) -> Optional[list]:
    """v3: header kolom berupa pita (teks putih di latar gelap, Mayapada Bogor) →
    [(x0, x1, label)] urut kiri→kanan; None bila halaman tidak punya pita header."""
    dark = [s for s in spans if s.dark]
    if not dark:
        return None
    clusters: list[list[Span]] = []
    for s in sorted(dark, key=lambda s: s.x0):
        for c in clusters:
            cx0, cx1 = min(t.x0 for t in c), max(t.x1 for t in c)
            if s.x0 <= cx1 + 1 and s.x1 >= cx0 - 1:            # tumpang tindih horizontal
                c.append(s)
                break
        else:
            clusters.append([s])
    out = []
    for c in clusters:
        label = _clean(" ".join(_line_text(ln) for ln in group_lines(c)))
        out.append((min(t.x0 for t in c), max(t.x1 for t in c), label))
    out.sort()
    labels = [l.upper() for _, _, l in out]
    if not any(l in ("NO", "NO.") for l in labels) or not any(_NAME_LABEL_RE.search(l) for l in labels):
        return None
    return out


def cols_from_band(tab, band: list) -> dict:
    ncol = len(tab.rows[0].cells) if tab.rows else 0
    colx: list[Optional[tuple]] = [None] * ncol
    for r in tab.rows:                       # sel TERSEMPIT per kolom (abaikan sel gabungan)
        for i, cb in enumerate(r.cells):
            if cb is not None and (colx[i] is None or cb[2] - cb[0] < colx[i][1] - colx[i][0]):
                colx[i] = (cb[0], cb[2])
    labels = []
    for i in range(ncol):
        if colx[i] is None:
            labels.append("")
            continue
        x0, x1 = colx[i]
        best = max(band, key=lambda b: min(x1, b[1]) - max(x0, b[0]))
        labels.append(best[2] if min(x1, best[1]) - max(x0, best[0]) > 0 else "")
    no_i = next((i for i, l in enumerate(labels) if l.upper() in ("NO", "NO.")), None)
    name_i = next((i for i, l in enumerate(labels) if _NAME_LABEL_RE.search(l)), None)
    if name_i is None:
        name_i = (no_i + 1) if no_i is not None else 0
    price, remark = [], []
    for i, l in enumerate(labels):
        if i in (no_i, name_i) or not l:
            continue
        if _REMARK_LABEL_RE.match(l):
            remark.append((i, l))
        else:
            price.append((i, normalize_label(l)))
    return {"no": no_i, "name": name_i, "price": price, "remark": remark}


def parse_golongan_column_tables(page, page_num: int, ctx: Ctx, items: list) -> bool:
    """v3: daftar golongan berbentuk TABEL KOLOM (Mayapada Bogor, halaman landscape):
    baris label "Kecil | Sedang | Besar | Besar Khusus I | ..." lalu tiap sel = 1 tindakan
    (tanpa nomor). Teks diambil dari find_tables().extract() (halaman diputar sehingga
    koordinat span tidak sejajar dengan koordinat tabel). Return True bila halaman ditangani."""
    handled = False
    for t in page.find_tables().tables:
        rows = t.extract()
        lab_i = None
        for k, r in enumerate(rows[:4]):
            if sum(1 for c in r if c and _GOL_LABEL_RE.match(_clean(c))) >= 3:
                lab_i = k
                break
        if lab_i is None:
            continue
        handled = True
        # judul: teks halaman sebelum label golongan pertama ("OPERATING THEATRE (OT)", "BEDAH UMUM")
        title = []
        for tl in page.get_text("text").splitlines():
            tl = _clean(tl)
            if not tl:
                continue
            if _GOL_LABEL_RE.match(tl):
                break
            title.append(tl)
        if len(title) >= 2:
            type_key = " - ".join(title[1:])
        elif title and _toc_key(title[0]) != _toc_key(ctx.gol_section):
            type_key = title[0]
        else:
            type_key = ctx.page_type_key or ctx.gol_type_key
        if title:
            ctx.gol_section = title[0]
        ctx.page_type_key = ctx.gol_type_key = type_key
        for ci, cell in enumerate(rows[lab_i]):
            parts = [p for p in (cell or "").split("\n") if _clean(p)]
            if not parts:
                continue
            # label = baris pertama sel header; sisa baris = teks sel data pertama yang meluber
            # ke atas menimpa header (Bogor hal. 112-114 kolom "Besar Khusus IIV")
            lab = _clean(parts[0])
            overflow = _clean(" ".join(parts[1:]))
            first = True
            for r in rows[lab_i + 1:]:
                if ci >= len(r) or not r[ci] or not _clean(r[ci]):
                    continue
                name = _clean(r[ci])
                if first and overflow:
                    name = _clean(f"{overflow} {name}")
                first = False
                items.append(TariffItem(hospital=ctx.hospital, file=ctx.filename, page=page_num,
                                        section=_GOLONGAN_SECTION, item_code="",
                                        item_name=name, sales_item_type=type_key,
                                        golongan=lab, prices={}, raw_price_text={}, remarks=""))
    return handled


def parse_table(tab, spans: list[Span], page_num: int, type_for_table: str, ctx: Ctx,
                items: list, lines: Optional[list] = None, first_on_page: bool = True,
                band: Optional[list] = None) -> None:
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
        if type_for_table or ctx.section != ctx.tbl_section or not first_on_page:
            ctx.table_type = type_for_table
            ctx.group = ""
        # v2: halaman lanjutan (judul sama, tanpa sub-judul baru) yang mengulang header kolom
        # (Radiologi/Lab KN hal. 120-138) → grup bold terakhir halaman sebelumnya tetap berlaku
        ctx.parent, ctx.last_item = None, None
    elif band:
        # v3: header berupa pita teks putih di atas latar biru, TERPISAH dari tabel data
        # (Mayapada Bogor) → kolom tabel data dipetakan ke label pita berdasarkan posisi x
        # (tabel 1-kolom-harga ADMINISTRASI pun dapat label "OPD/ODC" sesuai posisinya)
        cols = cols_from_band(tab, band)
        ctx.cols, ctx.ncols = cols, ncols
        if type_for_table or ctx.section != ctx.tbl_section or not first_on_page:
            ctx.table_type = type_for_table
            ctx.group = ""
        ctx.parent, ctx.last_item = None, None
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
    ctx.tbl_section = ctx.section

    i = start
    prev_code = ""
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
        rem_txt = "; ".join((f"{lb}: {cells[ci].text}" if lb.upper() == "KM" else cells[ci].text)
                            for ci, lb in cols["remark"] if cells[ci].text)
        # v2 (2g): sel No gabungan vertikal → warisi No baris sebelumnya
        if not no_txt and no_c.merged and prev_code:
            no_txt = inherited_code = prev_code
        else:
            inherited_code = ""
        # v2 (2g): baris total tanpa nama (harga bold), mis. ODC KN hal. 26
        if not name and has_price and all(c.bold for _, c in pcells if not c.empty):
            name = "TOTAL"

        if not name and not has_price and not no_txt and not rem_txt:
            continue                                                  # baris kosong

        known = {cols["no"], cols["name"]} | {ci for ci, _ in cols["price"]} | \
            {ci for ci, _ in cols["remark"]}
        for ci, c in enumerate(cells):
            if ci not in known and c.text:
                ctx.warnings.append(f"hal.{page_num}: teks di kolom tanpa header diabaikan: "
                                    f"{c.text!r} ({name!r})")
        numbered = bool(_NO_RE.match(no_txt)) and not inherited_code
        if numbered:
            prev_code = no_txt
        elif not no_c.merged:
            prev_code = ""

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
            if ctx.parent is not None and ctx.parent["n_sub"] > 0 and \
                    (not name_c.bold or name.strip().upper() == "TOTAL"):
                # v2: baris grup bold ("Intervensi", "CITO", "Jasa Transportasi - Mobil", KN)
                # tetap grup; hanya sub-baris biasa / "TOTAL" yang jadi item harga kosong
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

def _strip_footer(lines: list[list[Span]]) -> list[list[Span]]:
    """v2 (2i): buang footer halaman ("Page 34" KN, "2026  44" LB) berdasar pola teks."""
    return [ln for ln in lines
            if not (ln[0].yc > 740 and all(_FOOTER_RE.match(s.text) for s in ln))]


def _split_num_name(ln: list[Span], left: float) -> tuple[Optional[str], list[str]]:
    """Return (nomor, [teks nama]) baris daftar golongan. Nomor bisa span sendiri ("1") atau
    menyatu dgn nama dalam 1 span ("14 Pleurodesis", KN hal. 82)."""
    first = ln[0]
    if first.x0 < left + 25:
        if _NO_RE.match(first.text) and first.x1 < left + 30:
            return first.text, [s.text for s in ln[1:]]
        m = re.match(r"^(\d{1,4})\s+(.+)$", first.text)
        if m:
            return m.group(1), [m.group(2)] + [s.text for s in ln[1:]]
    return None, [s.text for s in ln]


def parse_golongan_lines(body: list[list[Span]], page_num: int, type_key: str, ctx: Ctx,
                         items: list, left: float, require_label: bool) -> None:
    """Parse daftar tindakan per golongan (tanpa harga).
    require_label=True (di bawah tabel): baris baru dibaca setelah ada label golongan
    (MINOR/MODERATE/MAJOR/SPECIAL ...) di blok ini — catatan bernomor di bawah tabel
    ("1 COMPLEX Operator Tariff increased by 30%", LB hal. 46) tidak ikut."""
    if type_key != ctx.gol_type_key:
        ctx.gol_type_key, ctx.gol_category, ctx.gol_label = type_key, "", ""
        ctx.gol_subcat = ""
    active = not require_label
    in_notes = False
    entries: list[dict] = []            # {"y","no","parts","golongan","category","sub"}
    pending_names: list[tuple[float, str]] = []
    for ln in body:
        txt = _line_text(ln)
        first = ln[0]
        all_bold = all(s.bold for s in ln)
        if _NOTE_RE.match(txt):
            in_notes = True                                   # blok "Catatan :" diabaikan
            continue
        if all_bold and _ROMAN_CAT_RE.match(txt):
            ctx.gol_category, ctx.gol_subcat = txt, ""
            in_notes = False
            continue
        if all_bold:
            if _GOL_LABEL_RE.match(txt):
                ctx.gol_label, ctx.gol_subcat = txt, ""
                active, in_notes = True, False
            elif active and ctx.gol_label and (not require_label or not in_notes):
                # v2: sub-kategori di dalam golongan ("Pain Management:", "Tumor", KN hal. 90;
                # "Prosedur Neuro-intervensi Non – Kompleks", KN hal. 92)
                ctx.gol_subcat = _strip_colon(re.sub(r"^\d{1,4}\s+", "", txt))
                in_notes = False
            elif require_label:
                active = False                                # judul lain (mis. GENERAL TERMS)
            else:
                ctx.gol_label, ctx.gol_subcat = txt, ""       # label golongan non-standar
                in_notes = False
            continue
        if not active or in_notes:
            continue
        no, name_parts = _split_num_name(ln, left)
        name_txt = _clean(" ".join(name_parts))
        if no is not None:
            entries.append({"y": first.yc, "no": no,
                            "parts": [(first.yc, name_txt)] if name_txt else [],
                            "golongan": ctx.gol_label, "category": ctx.gol_category,
                            "subcat": ctx.gol_subcat, "sub": []})
        elif name_txt:
            pending_names.append((first.yc, name_txt))
        else:
            ctx.warnings.append(f"hal.{page_num}: baris golongan tak dikenal: {txt!r}")

    for y, txt in pending_names:
        if _FOOTNOTE_RE.match(txt):
            continue                                          # "*LA: Lokal Anestesi"
        cand = [e for e in entries if abs(e["y"] - y) <= 9]
        if cand and not _SUBLINE_RE.match(txt):               # nama ter-wrap 2 baris
            e = min(cand, key=lambda e: (len(e["parts"]) > 0, abs(e["y"] - y)))
            e["parts"].append((y, txt))
            continue
        above = [e for e in entries if e["y"] < y]
        if _SUBLINE_RE.match(txt) and above:                  # "- Hymenoplasty" → remarks
            max(above, key=lambda e: e["y"])["sub"].append(re.sub(r"^[-*•]\s*", "", txt))
            continue
        if cand:
            e = min(cand, key=lambda e: abs(e["y"] - y))
            e["parts"].append((y, txt))
            continue
        ctx.warnings.append(f"hal.{page_num}: nama golongan tanpa nomor: {txt!r}")

    for e in entries:
        name = _clean(" ".join(t for _, t in sorted(e["parts"])))
        if not name:
            ctx.warnings.append(f"hal.{page_num}: nomor golongan {e['no']} tanpa nama")
            continue
        if not e["golongan"]:
            ctx.warnings.append(f"hal.{page_num}: tindakan tanpa label golongan: {name!r}")
        sit = type_key + (f" - {e['category']}" if e["category"] else "") + \
            (f" - {e['subcat']}" if e["subcat"] else "")
        items.append(TariffItem(hospital=ctx.hospital, file=ctx.filename, page=page_num,
                                section=_GOLONGAN_SECTION, item_code=e["no"], item_name=name,
                                sales_item_type=sit, golongan=e["golongan"],
                                prices={}, raw_price_text={}, remarks="; ".join(e["sub"])))


def parse_golongan_page(lines: list[list[Span]], page_num: int, ctx: Ctx, items: list) -> None:
    """Halaman TANPA tabel berisi daftar golongan."""
    title: list[str] = []
    body: list[list[Span]] = []
    in_title = True
    lines = _strip_footer(lines)
    if not lines:
        return
    left = min(ln[0].x0 for ln in lines)                      # margin kiri halaman (bisa bergeser)
    for ln in lines:
        txt = _line_text(ln)
        if in_title and all(s.bold for s in ln) and ln[0].x0 < left + 3 \
                and not _ROMAN_CAT_RE.match(txt) and not _GOL_LABEL_RE.match(txt):
            title.append(txt)
            continue
        in_title = False
        body.append(ln)
    subs = [t for t in title[1:] if not re.match(r"^(PENGGOLONGAN|DOKTER SPECIALIS)", t, re.I)]
    if subs:
        type_key = " - ".join(subs)
        ctx.page_type_key = type_key
    elif title and _toc_key(title[0]) not in (_toc_key(ctx.section), _toc_key(ctx.gol_section)):
        type_key = title[0]                                   # KN hal. 77: judul = sub-judul
        ctx.page_type_key = type_key
    else:
        # v2 (2h): tanpa judul (KN hal. 43) / judul hanya "OPERATING THEATRE (OT)" (KN hal. 96)
        type_key = ctx.page_type_key or ctx.gol_type_key or (title[0] if title else "")
        if not type_key:
            ctx.warnings.append(f"hal.{page_num}: halaman golongan tanpa judul")
            return
    if title:
        ctx.gol_section = title[0]
    parse_golongan_lines(body, page_num, type_key, ctx, items, left, require_label=False)


# ─────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────

def _toc_key(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", text.upper()).strip()


def _is_toc_page(spans: list[Span]) -> bool:
    return any("DAFTAR ISI" in s.text.upper() for s in spans)


def parse_toc_chapters(doc) -> tuple[list, int]:
    """Nama bab utama Daftar Isi ("1 ADMINISTRATIVE CHARGES 1", nama bab bold) → list kunci
    (urut), + index halaman Daftar Isi pertama (-1 bila tidak ada)."""
    out: list = []
    first = -1
    for pi in range(min(10, len(doc))):
        spans = extract_spans(doc[pi])
        if not _is_toc_page(spans):
            continue
        if first < 0:
            first = pi
        for ln in group_lines(spans):
            if len(ln) < 2 or not _NO_RE.match(ln[0].text) or not ln[1].bold:
                continue
            name = ln[1].text
            if name.upper() in ("PAGE",):
                continue
            key = _toc_key(re.sub(r"\s*:\s*$", "", name))
            if key not in out:
                out.append(key)
    return out, first


def trim_title_rows(seg, spans: list[Span]):
    """v2: find_tables kadang ikut menelan judul halaman sebagai baris tabel (KN hal. 108
    "OPERATING THEATRE (OT) DENTAL SURGERY" di atas header NO/ITEM NAME). Baris tanpa harga
    sebelum header (≤3 baris teratas) dibuang dari segmen supaya judul terbaca normal."""
    rows = table_cells(seg, spans)
    for k, r in enumerate(rows[:4]):
        if _is_header_row(r):
            if k == 0:
                return seg
            if any(classify_price(c.text)[0] in ("price", "range") for rr in rows[:k] for c in rr):
                return seg
            return Segment(seg.rows[k:])
    return seg


def _is_next_chapter(toc: list, current: str, caption: str) -> bool:
    ck, kk = _toc_key(current), _toc_key(caption)
    if kk not in toc:
        return False
    if ck not in toc:
        return False
    return 0 < toc.index(kk) - toc.index(ck) <= 2


def classify_segment(seg, spans: list[Span]) -> str:
    """"table" | "skip" (tabel aturan KONDISI/KETENTUAN) | "pseudo" (tanpa header & tanpa
    satu pun sel harga — bukan tabel tarif, mis. daftar golongan KN hal. 57)."""
    rows = table_cells(seg, spans)
    has_header = False
    for r in rows:
        if _is_header_row(r):
            has_header = True
            if any(_SKIP_TABLE_RE.match(c.text) for c in r):
                return "skip"
    if has_header:
        return "table"
    for r in rows:
        for c in r:
            # hanya angka berpemisah ribuan (bukan nomor urut "18", KN hal. 57)
            if _PRICE_RE.match(c.text) or _RANGE_RE.match(c.text):
                return "table"
    return "pseudo"


def parse_pdf(pdf_path: str | Path, warnings: Optional[list] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    warnings = warnings if warnings is not None else []
    ctx = Ctx(get_hospital_name(pdf_path.name), pdf_path.name, warnings)
    items: list[TariffItem] = []
    doc = fitz.open(str(pdf_path))
    toc, toc_first = parse_toc_chapters(doc)
    for pi in range(len(doc)):
        if pi < toc_first:
            continue          # v2 (2b): cover / surat pengantar sebelum Daftar Isi (KN hal. 4)
        page = doc[pi]
        page_num = pi + 1
        spans = extract_spans(page)
        if not spans:
            continue
        alltxt = " ".join(s.text for s in spans).upper()
        if _is_toc_page(spans) or "BUKU TARIF" in alltxt[:40]:
            continue                                            # cover & daftar isi
        # v3: header pita (Bogor) — teksnya tidak ikut deteksi judul/caption
        band = band_header(spans)
        lines = group_lines([s for s in spans if not s.dark])
        if parse_golongan_column_tables(page, page_num, ctx, items):
            continue                                            # v3: golongan tabel kolom
        segs = sorted([trim_title_rows(sg, spans)
                       for t in page.find_tables().tables for sg in split_segments(t)],
                      key=lambda t: t.bbox[1])
        kinds = [classify_segment(sg, spans) for sg in segs]
        tabs = [sg for sg, k in zip(segs, kinds) if k == "table"]
        skip_tops = [sg.bbox[1] for sg, k in zip(segs, kinds) if k == "skip"]
        if not tabs:
            if any(_NO_RE.match(s.text) or re.match(r"^\d{1,4}\s+\S", s.text) for s in spans):
                parse_golongan_page(lines, page_num, ctx, items)
            continue

        first_top = tabs[0].bbox[1]
        title = _bold_title_lines(lines, 0, first_top)
        if title:
            ctx.section = title[0]
            ctx.subs = title[1:]
            page_type = " - ".join(ctx.subs)
            if ctx.subs:
                ctx.page_type_key = page_type
        else:
            page_type = ""                                       # halaman lanjutan
        prev_bottom = None
        for t in tabs:
            if prev_bottom is None:
                tt = page_type
            else:
                cap = _bold_title_lines(lines, prev_bottom, t.bbox[1])
                if cap and band:
                    # v3 (Bogor): tiap judul besar di antara tabel = bab baru ("ADMINISTRASI",
                    # "KONSULTASI", "PAIN CLINIC - TINDAKAN LAIN-LAIN")
                    ctx.section = cap[0]
                    ctx.subs = cap[1:]
                    tt = " - ".join(ctx.subs)
                elif cap and _is_next_chapter(toc, ctx.section, cap[0]):
                    # caption = bab Daftar Isi berikutnya (LB hal. 5 "IN PATIENT VISITE",
                    # hal. 34 "ENDOSCOPY"); v2: harus bab SESUDAH bab halaman ini (KN hal. 21
                    # caption "OTHERS" ≠ bab 24 "OTHERS")
                    ctx.section = cap[0]
                    ctx.subs = cap[1:]
                    tt = " - ".join(ctx.subs)
                elif cap:
                    cap_txt = " - ".join(cap)
                    subs = ctx.subs[:-1] + [cap_txt] if len(ctx.subs) >= 2 else [cap_txt]
                    tt = " - ".join(subs)
                else:
                    tt = ctx.table_type
            parse_table(t, spans, page_num, tt, ctx, items, lines, first_on_page=prev_bottom is None,
                        band=band)
            prev_bottom = t.bbox[3]

        # v2 (2h): daftar golongan di BAWAH tabel terakhir (KN hal. 40, 52, 55, ...)
        bottom = max(t.bbox[3] for t in tabs)
        stop = min([y for y in skip_tops if y > bottom], default=1e9)
        below = [ln for ln in _strip_footer(lines) if bottom + 1 < ln[0].yc < stop]
        if below and any(_GOL_LABEL_RE.match(_line_text(ln)) and all(s.bold for s in ln)
                         for ln in below):
            left = min(ln[0].x0 for ln in lines)
            type_key = ctx.page_type_key or page_type or ctx.section
            parse_golongan_lines(below, page_num, type_key, ctx, items, left,
                                 require_label=True)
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
    ap = argparse.ArgumentParser(description="Parser tarif Mayapada Hospital PDF v3")
    ap.add_argument("input", help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None, help="Path output JSON")
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--validate", action="store_true",
                    help="Tampilkan peringatan parsing & cek isi item")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "mayapada_tariff.json"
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
