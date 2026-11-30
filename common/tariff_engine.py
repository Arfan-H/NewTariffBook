"""
tariff_engine.py
================
Engine parser tabel tarif berbasis posisi teks (PyMuPDF) yang dipakai bersama oleh
parser per-RS (Siloam, Mayapada, Eka, Premier). Output = list of dict dengan skema
SAMA dengan parser-parser sebelumnya (siloam_parserv26 / primaya_parserv29 / dst.):

    hospital, file, page, section, sales_item_type, item_code, item_name,
    prices, raw_price_text, remarks

(+ field opsional, mis. "golongan" untuk Mayapada).

Konvensi (mengikuti keputusan di parser-parser sebelumnya):
  - Nama kolom harga = label header PDF apa adanya (multi-baris digabung spasi).
  - prices[kolom] = int, atau None bila sel "-" / kosong / teks.
  - raw_price_text[kolom] = teks asli sel.
  - Teks non-angka di area kolom harga (mis. "9.5% Dari Total Tagihan") → remarks.
  - Halaman lanjutan tanpa header kolom mewarisi header halaman sebelumnya.

Cara kerja singkat:
  1. Ambil kata (words) + flag bold/ukuran dari span; buang watermark (teks miring),
     baris skip (letterhead, footer, nomor halaman) per konfigurasi.
  2. Kelompokkan kata menjadi baris (y), lalu frasa (gap horizontal kecil).
  3. Cari "pita header": baris berisi label kolom (NO / KODE / ITEM NAME / kelas kamar).
     Fragmen header dikelompokkan per kolom berdasarkan tumpang tindih x; super-header
     yang menaungi >=2 kolom (mis. "KELAS PERAWATAN", "TARIF (Rp)") dibuang.
  4. Baris data = baris dengan harga di area kolom harga. Harga ditempatkan ke kolom
     dengan posisi tepi kanan (x1) terdekat (dikalibrasi ulang dari median data).
  5. Item disusun dari baris "anchor" (nomor urut / kode / harga) + baris teks yang
     menempel rapat (wrap nama) sesuai perataan vertikal (top / center / bottom).
     Baris teks yang tidak menempel = judul grup → sales_item_type (atau section).
"""

from __future__ import annotations

import collections
import re

WS_RE = re.compile(r"\s+")
from dataclasses import dataclass, field
from pathlib import Path
from statistics import median
from typing import Callable, Optional

import fitz  # PyMuPDF

# ─────────────────────────────────────────────────────────────────────────────
# Regex umum
# ─────────────────────────────────────────────────────────────────────────────
PRICE_SEP_RE = re.compile(r"^(?:Rp\.?\s*)?\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$", re.I)
PRICE_PLAIN_RE = re.compile(r"^\d{4,10}$")
DASH_SET = {"-", "–", "—", "--", "- ", "-,-", "-.-"}


def parse_price_text(t: str, allow_plain: bool = True) -> Optional[int]:
    if t.strip().lower() in ("free", "gratis", "free of charge"):
        return 0
    t = t.strip().rstrip(",-").strip()
    t = re.sub(r"(?i)^rp\.?\s*", "", t)
    if re.fullmatch(r"\d{1,3}(\.\d{3})+,\d{1,2}", t):
        return int(t.split(",")[0].replace(".", ""))
    if re.fullmatch(r"\d{1,3}(,\d{3})+\.\d{1,2}", t):
        return int(t.split(".")[0].replace(",", ""))
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", t):
        return int(re.sub(r"[.,]", "", t))
    if allow_plain and re.fullmatch(r"\d{1,10}", t):
        return int(t)
    return None


FREE_WORDS = {"free", "gratis", "free of charge"}


def is_price_tok(t: str, allow_plain: bool = True) -> bool:
    t = t.strip()
    if t.lower() in FREE_WORDS:
        return True
    if PRICE_SEP_RE.match(t):
        return True
    if allow_plain and (PRICE_PLAIN_RE.match(t) or t == "0"):
        return True
    return False


def is_dash(t: str) -> bool:
    return t.strip() in DASH_SET


# ─────────────────────────────────────────────────────────────────────────────
# Struktur data
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Tok:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    bold: bool
    color: int = 0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Line:
    toks: list[Tok]

    @property
    def y0(self):
        return min(t.y0 for t in self.toks)

    @property
    def y1(self):
        return max(t.y1 for t in self.toks)

    @property
    def cy(self):
        return median([t.cy for t in self.toks])

    @property
    def size(self):
        return max(t.size for t in self.toks)

    @property
    def x0(self):
        return min(t.x0 for t in self.toks)

    @property
    def text(self):
        return " ".join(t.text for t in self.toks)

    @property
    def bold(self):
        return all(t.bold for t in self.toks)


@dataclass
class Column:
    label: str
    x0: float
    x1: float
    kind: str = "price"          # price | text
    ref_x1: Optional[float] = None  # tepi kanan referensi (kalibrasi data)

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2


@dataclass
class Layout:
    cols: list[Column]              # kolom harga/teks (kanan nama), urut x
    name_x0: float = 0.0            # awal kolom nama
    name_end: float = 0.0           # batas kanan area nama
    seq_x1: Optional[float] = None  # batas kanan kolom NO
    code_x: Optional[tuple[float, float]] = None  # rentang kolom KODE (bila terpisah)
    name_label: str = ""            # label kolom nama (non-baku), mis. "EQUIPMENTS"

    @property
    def price_cols(self):
        return [c for c in self.cols if c.kind == "price"]


@dataclass
class Config:
    hospital: str = ""
    # label header
    class_re: re.Pattern = re.compile(r"$^")          # token kelas kamar / kolom harga
    name_label_re: re.Pattern = re.compile(
        r"^(ITEM\s*NAME|NAMA\b.*|DESCRIPTION|DESKRIPSI|JENIS\b.*|PELAYANAN|LAYANAN|"
        r"PROCEDURE\s*NAME|NAMA\s+PEMERIKSAAN|TINDAKAN|URAIAN)$", re.I)
    code_label_re: re.Pattern = re.compile(r"^(KODE(\s+ITEM)?|CODE|ITEM\s*CODE)$", re.I)
    seq_label_re: re.Pattern = re.compile(r"^(NO\.?|No\.?)$")
    text_col_re: re.Pattern = re.compile(r"$^")       # kolom teks (bukan harga) → remarks
    type_col_re: re.Pattern = re.compile(r"$^")       # kolom teks yg isinya = sales_item_type
    name_label_as_type: bool = False  # label kolom nama non-baku → sales_item_type
    title_is_section: bool = False    # judul tebal di luar tabel → section
    # identifikasi item
    mode: str = "cluster"           # seq | code | cluster
    code_re: re.Pattern = re.compile(r"$^")           # kode item di awal teks nama
    seq_re: re.Pattern = re.compile(r"^\d{1,4}\.?$")
    valign: str = "center"          # top | center | bottom (posisi harga thd nama wrap)
    tight: float = 1.45             # jarak antarbaris (x ukuran font) yang dianggap wrap
    allow_plain_price: bool = True  # "186000" (tanpa pemisah ribuan) dianggap harga
    # filter
    skip_line_res: list = field(default_factory=list)   # baris dibuang total
    stop_res: list = field(default_factory=list)        # catatan → abaikan s/d header berikut
    drop_tok: Optional[Callable[[Tok], bool]] = None    # filter token (watermark warna dll.)
    # section / tipe
    title_min_size: float = 99.0    # baris di atas header dengan font >= ini → section
    section_from_title: bool = True
    group_to_section_re: Optional[re.Pattern] = None    # judul grup yang jadi section
    group_needs_bold: bool = False
    dash_bold_is_group: bool = True  # baris semua "-" + nama bold → judul grup
    price_rows_are_items: bool = True  # (mode seq/code) baris harga + nama tanpa nomor = item
    seq_row_is_parent: bool = False  # (mode code) baris bernomor tanpa kode = induk nama
    seq_parent_re: re.Pattern = re.compile(r"$^")     # label induk yg sah (mis. MINOR/MAJOR)
    seq_is_anchor: bool = True       # (mode code) baris bernomor tanpa kode juga awal item
    dash_rows_are_groups: bool = False  # baris nama + semua "-" tanpa nomor = judul grup
    subheader_rows: bool = False     # baris teks tak tebal tanpa harga di antara sub-item → awalan nama
    parent_prefix: bool = True       # item bernomor tanpa harga diikuti sub-item → prefix nama
    header_inherit: bool = True
    header_color_strict: bool = False   # baris pita header harus sewarna (mis. teks putih)
    drop_header_re: re.Pattern = re.compile(r"$^")   # super-header yg dibuang (mis. KELAS PERAWATAN)
    left_column_is_group: bool = False  # teks di kiri kolom nama = judul grup (sel gabungan)
    split_glued_price: bool = False  # pisah "THERAPY526000" → "THERAPY" + "526000"
    text_clip: bool = True           # False: jangan potong teks yg melewati batas sel/clip
    header_gap: float = 0.9          # ambang jarak (x ukuran font) pemisah label header
    header_colors: Optional[set] = None  # warna teks header (mis. {0xffffff}) → skor min. 2 cukup
    page_filter: Optional[Callable[[int, list[Line]], bool]] = None
    section_hook: Optional[Callable] = None   # (page_no, lines, state) -> section | None
    postprocess: Optional[Callable[[dict], Optional[dict]]] = None


# ─────────────────────────────────────────────────────────────────────────────
# Ekstraksi token & baris
# ─────────────────────────────────────────────────────────────────────────────
def extract_tokens(page: fitz.Page, cfg: Config) -> list[Tok]:
    """Kata-kata dengan bbox presisi (dari rawdict per karakter) + flag bold/ukuran."""
    if cfg.text_clip:
        d = page.get_text("rawdict")
    else:
        # tanpa clipping: teks yang tercetak melewati batas sel Excel tetap utuh
        # (mis. "VODDER (MLDV)"); teks di luar halaman tetap dibuang di bawah
        d = page.get_text("rawdict", flags=fitz.TEXTFLAGS_RAWDICT & ~fitz.TEXT_MEDIABOX_CLIP)
    W, H = page.rect.width, page.rect.height
    toks: list[Tok] = []
    for b in d["blocks"]:
        for l in b.get("lines", []):
            dx, dy = l["dir"]
            if abs(dy) > 0.05 or dx < 0:      # watermark miring / vertikal
                continue
            for sp in l["spans"]:
                bold = bool(sp["flags"] & 16) or "bold" in sp["font"].lower()
                size = round(sp["size"], 1)
                cur: list = []

                def flush():
                    if not cur:
                        return
                    txt = "".join(c["c"] for c in cur)
                    x0 = min(c["bbox"][0] for c in cur)
                    x1 = max(c["bbox"][2] for c in cur)
                    y0 = min(c["bbox"][1] for c in cur)
                    y1 = max(c["bbox"][3] for c in cur)
                    tk = Tok(txt, x0, y0, x1, y1, size, bold, sp["color"])
                    if x1 < 0 or y1 < 0 or x0 > W or y0 > H:
                        cur.clear()
                        return
                    if not (cfg.drop_tok and cfg.drop_tok(tk)):
                        toks.append(tk)
                    cur.clear()

                def flush_split():
                    # nama yang menempel ke harga tanpa spasi ("THERAPY526000") → 2 token
                    txt = "".join(c["c"] for c in cur)
                    m = re.match(r"^(.*[A-Za-z)\]])(\d{1,3}(?:[.,]\d{3})+|\d{5,10})$", txt) \
                        if cfg.split_glued_price else None
                    if m and len(m.group(1)) >= 5:
                        k = len(m.group(1))
                        head, tail = cur[:k], cur[k:]
                        cur[:] = head
                        flush()
                        cur[:] = tail
                    flush()

                for ch in sp["chars"]:
                    if ch["c"].isspace():
                        flush_split()
                    else:
                        cur.append(ch)
                flush_split()
    return toks


def group_lines(toks: list[Tok]) -> list[Line]:
    toks = sorted(toks, key=lambda t: (t.cy, t.x0))
    rows: list[list[Tok]] = []
    for t in toks:
        placed = False
        for r in reversed(rows[-4:]):
            rcy = median([x.cy for x in r])
            tol = max(1.5, 0.35 * min(t.size, max(x.size for x in r)))
            if abs(t.cy - rcy) <= tol:
                r.append(t)
                placed = True
                break
        if not placed:
            rows.append([t])
    out = [Line(sorted(r, key=lambda t: t.x0)) for r in rows]
    out.sort(key=lambda l: l.cy)
    return out


def phrases(line: Line, allow_plain: bool, gap_factor: float = 0.9) -> list[Tok]:
    """Gabungkan kata berdekatan menjadi frasa. Token harga selalu berdiri sendiri."""
    out: list[Tok] = []
    for t in line.toks:
        tp = is_price_tok(t.text, allow_plain)
        if out:
            p = out[-1]
            pp = is_price_tok(p.text, allow_plain)
            gap = t.x0 - p.x1
            if not tp and not pp and gap < gap_factor * max(t.size, p.size):
                out[-1] = Tok(p.text + " " + t.text, p.x0, min(p.y0, t.y0), t.x1,
                              max(p.y1, t.y1), max(p.size, t.size), p.bold and t.bold, p.color)
                continue
        out.append(Tok(t.text, t.x0, t.y0, t.x1, t.y1, t.size, t.bold, t.color))
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Deteksi header kolom
# ─────────────────────────────────────────────────────────────────────────────
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def header_score(line: Line, cfg: Config) -> int:
    ph = phrases(line, cfg.allow_plain_price)
    if any(is_price_tok(p.text, False) for p in ph):
        return 0
    sc = 0
    for p in ph:
        t = _norm(p.text)
        if cfg.class_re.search(t):
            sc += 2
        if cfg.name_label_re.match(t) or cfg.code_label_re.match(t) or cfg.seq_label_re.match(t):
            sc += 2
    return sc


def build_layout(band: list[Line], cfg: Config, data_lines: list[Line]) -> Optional[Layout]:
    frags: list[Tok] = []
    for ln in band:
        # label header berdekatan (kolom sempit) dipisah dengan ambang jarak lebih kecil
        frags.extend(phrases(ln, cfg.allow_plain_price, gap_factor=cfg.header_gap))
    name_x0 = None
    name_lab_x1 = None
    seq_x1 = None
    code_x = None
    rest: list[Tok] = []
    frags = [f for f in frags if not cfg.drop_header_re.search(_norm(f.text))
             and not re.fullmatch(r"[\d.,:]+", f.text.strip())]
    # label "No" yang menyatu dengan label berikutnya ("No ITEM NAME", "NO KODE") → pisah
    split_frags = []
    for f in frags:
        m = re.match(r"^(NO\.?)\s+(.+)$", _norm(f.text), re.I)
        if m and (cfg.name_label_re.match(m.group(2)) or cfg.code_label_re.match(m.group(2))
                  or cfg.code_label_re.match(m.group(2).split()[0])):
            w = f.size * 0.6
            x_mid = f.x0 + len(m.group(1)) * w
            split_frags.append(Tok(m.group(1), f.x0, f.y0, x_mid, f.y1, f.size, f.bold, f.color))
            rest_lbl = m.group(2)
            rm = re.match(r"^(\S+)\s+(.+)$", rest_lbl)
            if rm and cfg.code_label_re.match(rm.group(1)) and cfg.name_label_re.match(rm.group(2)):
                x2 = x_mid + w + len(rm.group(1)) * w
                split_frags.append(Tok(rm.group(1), x_mid + w, f.y0, x2, f.y1, f.size, f.bold, f.color))
                split_frags.append(Tok(rm.group(2), x2 + w, f.y0, f.x1, f.y1, f.size, f.bold, f.color))
            else:
                split_frags.append(Tok(rest_lbl, x_mid + w, f.y0, f.x1, f.y1, f.size, f.bold, f.color))
        else:
            split_frags.append(f)
    frags = split_frags
    for f in frags:
        t = _norm(f.text)
        if cfg.seq_label_re.match(t) and f.x0 < 120:
            seq_x1 = f.x1
            continue
        if cfg.code_label_re.match(t):
            code_x = (f.x0, f.x1)
            continue
        if cfg.name_label_re.match(t):
            name_x0 = f.x0 if name_x0 is None else min(name_x0, f.x0)
            name_lab_x1 = f.x1 if name_lab_x1 is None else max(name_lab_x1, f.x1)
            continue
        rest.append(f)
    # label nama generik: fragmen paling kiri sebelum kolom kelas pertama
    # (mis. "DESCRIPTION", "EQUIPMENTS", "Sales Item") bila label baku tak ditemukan
    cls_frags = [f for f in rest if cfg.class_re.search(_norm(f.text)) or cfg.text_col_re.search(_norm(f.text))]
    name_label = ""
    # kolom teks paling kiri (mis. "KETERANGAN" di tabel endoskopi) tanpa label nama
    # di kirinya = label kolom nama
    if cls_frags and name_x0 is None:
        lm = min(cls_frags, key=lambda f: f.x0)
        if cfg.text_col_re.search(_norm(lm.text)) and not cfg.class_re.search(_norm(lm.text)) \
                and not any(f.x1 < lm.x0 for f in rest):
            name_x0, name_lab_x1, name_label = lm.x0, lm.x1, _norm(lm.text)
            rest = [f for f in rest if f is not lm]
            cls_frags = [f for f in cls_frags if f is not lm]
    if cls_frags:
        first_cls = min(f.x0 for f in cls_frags)
        lefts = [f for f in rest if f.x1 < first_cls - 2 and f not in cls_frags]
        if lefts:
            lefts.sort(key=lambda f: f.x0)
            name_label = _norm(" ".join(f.text for f in sorted(lefts, key=lambda f: (round(f.cy), f.x0))))
            if name_x0 is None:
                name_x0 = lefts[0].x0
                name_lab_x1 = max(f.x1 for f in lefts)
            rest = [f for f in rest if f not in lefts]
    # fragmen di kanan label nama/kode = kandidat kolom
    left_lim = max([v for v in (name_lab_x1, code_x[1] if code_x else None, seq_x1) if v is not None],
                   default=0)
    cand = [f for f in rest if f.x0 >= left_lim - 2]
    # clustering by x-overlap, dari fragmen tersempit
    cand.sort(key=lambda f: f.x1 - f.x0)
    clusters: list[list[Tok]] = []

    def ov(a0, a1, b0, b1):
        return min(a1, b1) - max(a0, b0)

    for f in cand:
        hits = []
        for ci, c in enumerate(clusters):
            cx0 = min(x.x0 for x in c)
            cx1 = max(x.x1 for x in c)
            o = ov(f.x0, f.x1, cx0, cx1)
            if o > 0.25 * min(f.x1 - f.x0, cx1 - cx0) or (o > -3 and abs(f.cx - (cx0 + cx1) / 2) < 6):
                hits.append(ci)
        if len(hits) == 1:
            clusters[hits[0]].append(f)
        elif len(hits) == 0:
            clusters.append([f])
        else:
            # super-header (menaungi >=2 kolom): buang
            continue
    cols: list[Column] = []
    for c in clusters:
        c_sorted = sorted(c, key=lambda f: (round(f.cy), f.x0))
        label = _norm(" ".join(f.text for f in c_sorted))
        label = re.sub(r"(\s+(\d{2,}|\d+[.,]\d+))+$", "", label)   # buang angka nyasar (no. halaman)
        kind = "text" if cfg.text_col_re.search(label) else "price"
        cols.append(Column(label, min(f.x0 for f in c), max(f.x1 for f in c), kind))
    cols.sort(key=lambda c: c.x0)
    seen_lab: dict[str, int] = {}
    for c in cols:
        if c.label in seen_lab:
            seen_lab[c.label] += 1
            c.label = f"{c.label} ({seen_lab[c.label]})"
        else:
            seen_lab[c.label] = 1
    # buang kolom yang bukan kelas/harga sama sekali (mis. judul nyasar) bila ada kolom kelas lain
    good = [c for c in cols if c.kind == "text" or cfg.class_re.search(c.label)]
    if good and len(good) < len(cols):
        cols = good
    if not cols:
        return None
    first = cols[0].x0
    nx0 = name_x0 if name_x0 is not None else (code_x[1] + 2 if code_x else 0)
    lay = Layout(cols=cols, name_x0=nx0, name_end=first - 2, seq_x1=seq_x1, code_x=code_x,
                 name_label=name_label)
    if name_lab_x1 is not None and lay.name_end < name_lab_x1:
        lay.name_end = name_lab_x1 + 2
    calibrate(lay, data_lines, cfg)
    return lay


def calibrate(lay: Layout, data_lines: list[Line], cfg: Config):
    """Kalibrasi posisi tepi kanan kolom harga dari data (harga rata kanan)."""
    pcs = lay.price_cols
    if not pcs:
        return
    buckets: dict[int, list[float]] = {i: [] for i in range(len(pcs))}
    for ln in data_lines[:80]:
        for p in phrases(ln, cfg.allow_plain_price):
            if p.x1 <= lay.name_end + 1:
                continue
            if not (is_price_tok(p.text, cfg.allow_plain_price) or is_dash(p.text)):
                continue
            i = _nearest_by_header(pcs, p)
            buckets[i].append(p.x1)
    for i, c in enumerate(pcs):
        if len(buckets[i]) >= 2:
            c.ref_x1 = median(buckets[i])


def _nearest_by_header(pcs: list[Column], p: Tok) -> int:
    # harga rata kanan / tengah: bandingkan pusat token dgn rentang header
    best, bd = 0, 1e9
    for i, c in enumerate(pcs):
        if c.x0 - 4 <= p.cx <= c.x1 + 4:
            d = abs(p.cx - c.cx) * 0.5
        else:
            d = min(abs(p.cx - c.x0), abs(p.cx - c.x1), abs(p.x1 - c.x1))
        if d < bd:
            best, bd = i, d
    return best


def _cols_covered(lay: Layout, p: Tok) -> list[str]:
    """Kolom harga yang tertutup teks (mis. "8.5% dari Total Billing" selebar BASIC..SUITE,
    "Sesuai kurs" satu kolom). Rentang kolom = (tepi kanan kolom sebelumnya, tepi kanan kolom)."""
    pcs = lay.price_cols
    if not pcs:
        return []
    rights = [c.ref_x1 if c.ref_x1 is not None else c.x1 for c in pcs]
    spans = []
    for i, r in enumerate(rights):
        left = rights[i - 1] if i > 0 else r - max(30.0, (rights[1] - rights[0]) if len(rights) > 1 else 60.0)
        spans.append((left, r))
    hit = []
    for c, (l, r) in zip(pcs, spans):
        ov = min(r, p.x1) - max(l, p.x0)
        if ov > 0.4 * (r - l) or (p.x0 >= l - 2 and p.x1 <= r + 6):
            hit.append(c.label)
    if hit:
        return hit
    cxs = [(l + r) / 2 for l, r in spans]
    i = min(range(len(pcs)), key=lambda i: abs(cxs[i] - p.cx))
    return [pcs[i].label] if abs(cxs[i] - p.cx) < 60 else []


def assign_col(lay: Layout, p: Tok) -> Optional[int]:
    pcs = lay.price_cols
    if not pcs:
        return None
    if all(c.ref_x1 is not None for c in pcs) and (is_price_tok(p.text) or is_dash(p.text)):
        refs = [c.ref_x1 for c in pcs]
        # dash biasanya rata tengah/kanan: pakai pusat bila dash
        x = p.x1 if not is_dash(p.text) else p.cx
        best = min(range(len(pcs)), key=lambda i: abs(x - refs[i]) if not is_dash(p.text)
                   else abs(x - (refs[i] - (pcs[i].x1 - pcs[i].x0) / 2)))
        return best
    return _nearest_by_header(pcs, p)


# ─────────────────────────────────────────────────────────────────────────────
# Parser halaman
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class State:
    layout: Optional[Layout] = None
    section: str = ""
    table_title: str = ""
    group: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class RowInfo:
    line: Line
    seq: str = ""
    code: str = ""
    name: str = ""
    name_x0: float = 0.0
    prices: dict = field(default_factory=dict)   # label -> raw text
    texts: list = field(default_factory=list)    # teks di area harga (label, text)
    has_price: bool = False
    dash_only: bool = False
    type_text: str = ""
    name_bold: bool = False
    ranges: list = field(default_factory=list)
    left_group: str = ""            # isi kolom kategori di kiri nama ("OPD/Rawat Jalan")
    text_cols: list = field(default_factory=list)   # [(teks di area harga, kolom yg ditutupi)]


def analyse_line(ln: Line, lay: Layout, cfg: Config) -> RowInfo:
    ri = RowInfo(ln)
    ph = phrases(ln, cfg.allow_plain_price)
    # tarif rentang "450.000 - 700.000" / "450.000 s/d 700.000" dalam satu sel → 1 token
    merged: list[Tok] = []
    k = 0
    while k < len(ph):
        if k + 2 < len(ph) and is_price_tok(ph[k].text, False) and is_price_tok(ph[k + 2].text, False) \
                and ph[k + 1].text.strip().lower() in ("-", "–", "s/d", "s.d", "sd", "s/d.", "hingga") \
                and ph[k + 2].x0 - ph[k].x1 < 60 and ph[k].x1 > lay.name_end \
                and (len(lay.price_cols) == 1 or assign_col(lay, ph[k]) == assign_col(lay, ph[k + 2])):
            a, b = ph[k], ph[k + 2]
            merged.append(Tok(f"{a.text} s/d {b.text}", a.x0, min(a.y0, b.y0), b.x1, max(a.y1, b.y1),
                              a.size, a.bold, a.color))
            k += 3
            continue
        # teks tarif yang diakhiri "Rp." / "Max" + angka di sel yang sama ("6% Max Rp. 2.000.000")
        if k + 1 < len(ph) and not is_price_tok(ph[k].text, cfg.allow_plain_price) \
                and re.search(r"(?i)(\brp\.?|\bmax\.?|maks\w*|maximal|\+)$", ph[k].text.strip()) \
                and is_price_tok(ph[k + 1].text, False) and ph[k].x1 > lay.name_end \
                and ph[k + 1].x0 - ph[k].x1 < 2 * ph[k].size:
            a, b = ph[k], ph[k + 1]
            merged.append(Tok(f"{a.text} {b.text}", a.x0, min(a.y0, b.y0), b.x1, max(a.y1, b.y1),
                              a.size, a.bold, a.color))
            k += 2
            continue
        merged.append(ph[k])
        k += 1
    ph = merged
    left: list[Tok] = []
    pcs = lay.price_cols
    tcols_all = [c for c in lay.cols if c.kind == "text"]
    for p in ph:
        # token yang tumpang tindih kolom teks (nilai rata kiri bisa mulai sebelum label)
        if not is_price_tok(p.text, cfg.allow_plain_price) and not is_dash(p.text):
            tc = next((c for c in tcols_all if p.x1 > c.x0 + 2 and p.x0 < c.x1 + 6
                       and p.x0 > lay.name_x0 + 40), None)
            if tc is not None and (p.x1 - max(p.x0, c.x0 if False else tc.x0)) > 0.3 * (p.x1 - p.x0):
                if cfg.type_col_re.search(tc.label):
                    ri.type_text = (ri.type_text + " " + p.text).strip()
                else:
                    ri.texts.append((tc.label, p.text))
                continue
        in_price_area = p.x0 >= lay.name_end - 1 or (p.x1 > lay.name_end + 4 and
                                                      (is_price_tok(p.text) or is_dash(p.text)))
        if not in_price_area:
            # teks yang jauh dari nama & melewati batas area harga (mis. "9.5% Dari Total
            # Tagihan" di kolom TARIF) → teks kolom harga
            if left and p.x1 > lay.name_end + 5 and p.x0 - left[-1].x1 > 3 * p.size \
                    and not is_price_tok(p.text, cfg.allow_plain_price):
                ri.texts.append(("", p.text))
                ri.text_cols.append((p.text, _cols_covered(lay, p)))
                continue
            left.append(p)
            continue
        # kolom teks (mis. KAMAR OPERASI)?
        tcols = [c for c in lay.cols if c.kind == "text" and c.x0 - 6 <= p.cx <= c.x1 + 6]
        if tcols and not is_price_tok(p.text, cfg.allow_plain_price):
            if cfg.type_col_re.search(tcols[0].label):
                ri.type_text = (ri.type_text + " " + p.text).strip()
            else:
                ri.texts.append((tcols[0].label, p.text))
            continue
        if " s/d " in p.text:
            i = _nearest_by_header(pcs, Tok(p.text, p.x1 - 30, p.y0, p.x1, p.y1, p.size, p.bold)) if pcs else None
            if i is not None:
                ri.prices[pcs[i].label] = p.text
                ri.ranges.append(p.text)
            continue
        if is_price_tok(p.text, cfg.allow_plain_price) or is_dash(p.text):
            i = assign_col(lay, p)
            if i is None:
                continue
            lab = pcs[i].label
            if lab in ri.prices and ri.prices[lab]:
                # dua token jatuh ke kolom sama → geser ke kolom kosong terdekat
                free = [j for j in range(len(pcs)) if pcs[j].label not in ri.prices]
                if free:
                    j = min(free, key=lambda j: abs(j - i))
                    lab = pcs[j].label
                else:
                    continue
            ri.prices[lab] = p.text
        else:
            ri.texts.append(("", p.text))
            ri.text_cols.append((p.text, _cols_covered(lay, p)))
    vals = list(ri.prices.values())
    ri.has_price = any(is_price_tok(v, cfg.allow_plain_price) or " s/d " in v for v in vals)
    ri.dash_only = bool(vals) and all(is_dash(v) for v in vals)
    # kiri: seq, kode, nama
    left.sort(key=lambda t: t.x0)
    if left and cfg.mode in ("seq",) or (left and lay.seq_x1 is not None):
        t0 = left[0]
        near_seq = lay.seq_x1 is None or t0.x0 < lay.seq_x1 + 25
        # romawi/huruf rata dengan kolom nama = sambungan nama ("Tingkat" | "II"), bukan nomor
        in_name_col = lay.seq_x1 is not None and t0.x0 >= max(lay.name_x0 - 6, lay.seq_x1 + 8) \
            and not t0.text.strip().rstrip(".").isdigit()
        if cfg.seq_re.match(t0.text.strip()) and near_seq and not in_name_col:
            ri.seq = t0.text.strip().rstrip(".")
            left = left[1:]
        elif (cfg.mode == "seq" and near_seq and (
                (lay.seq_x1 is not None and t0.x0 < lay.name_x0 - 2) or
                (lay.seq_x1 is None and t0.x0 < lay.name_x0 + 30))) or (
                cfg.mode == "code" and lay.seq_x1 is not None and near_seq and
                t0.x0 + len(t0.text.split()[0]) * t0.size * 0.6 <= lay.seq_x1 + 6):
            # nomor menempel ke nama dalam satu frasa ("329 GIC Gigi Sulung")
            m = re.match(r"^(\S+)\s+(.+)$", t0.text.strip())
            if m and cfg.seq_re.match(m.group(1)):
                ri.seq = m.group(1).rstrip(".")
                left[0] = _tail_tok(t0, len(t0.text.strip()) - len(m.group(2)), m.group(2))
    # mode kode: "<nomor> <KODE> nama" bisa menyatu dalam satu frasa / nomor tanpa label NO
    if left and cfg.mode == "code" and not ri.seq:
        t0 = left[0]
        mm = re.match(r"^(\d{1,4}|[IVX]{1,5})\.?(?:\s+(.*))?$", t0.text.strip())
        if mm:
            rest = (mm.group(2) or "").strip()
            nxt = rest or (left[1].text.strip() if len(left) > 1 else "")
            if (not rest and len(left) == 1) or cfg.code_re.match(nxt):
                ri.seq = mm.group(1)
                if rest:
                    left[0] = _tail_tok(t0, len(t0.text.strip()) - len(rest), rest)
                else:
                    left = left[1:]
    if left:
        t0 = left[0]
        m = cfg.code_re.match(t0.text.strip())
        if m:
            ri.code = m.group("code").strip().lstrip("'")
            rest_txt = t0.text.strip()[m.end():].strip()
            rest_txt = re.sub(r"^[-–:]\s*", "", rest_txt)
            if rest_txt:
                left[0] = _tail_tok(t0, len(t0.text) - len(rest_txt), rest_txt)
            else:
                left = left[1:]
    if left and cfg.left_column_is_group and lay.name_x0 > 100:
        lg = [t for t in left if t.x1 < lay.name_x0 - 5]
        rest_l = [t for t in left if t not in lg]
        if lg and rest_l and rest_l[0].x0 - lg[-1].x1 > 3 * lg[-1].size and \
                lg[0].x0 < lay.name_x0 - 40:
            ri.left_group = _norm(" ".join(t.text for t in lg))
            left = [t for t in left if t not in lg]
    if left:
        ri.name = _norm(" ".join(t.text for t in left))
        ri.name_x0 = left[0].x0
        ri.name_bold = all(t.bold for t in left)
    return ri


def _tail_tok(t: Tok, consumed: int, rest: str) -> Tok:
    """Sisa frasa setelah `consumed` karakter pertama dibuang (kode/nomor), dengan x0
    diperkirakan proporsional terhadap panjang teks."""
    full = t.text
    frac = min(1.0, consumed / max(1, len(full)))
    nx0 = t.x0 + (t.x1 - t.x0) * frac
    return Tok(rest, nx0, t.y0, t.x1, t.y1, t.size, t.bold, t.color)


def _matches_any(res, s):
    return any(r.search(s) for r in res)


def find_header_band(lines: list[Line], start: int, cfg: Config) -> Optional[tuple[int, int]]:
    """Cari pita header mulai dari index start. Return (i0, i1) inklusif."""
    for i in range(start, len(lines)):
        hs = header_score(lines[i], cfg)
        if hs >= 4 or (cfg.header_colors and hs >= 2
                       and all(t.color in cfg.header_colors for t in lines[i].toks)):
            i0 = i1 = i
            hcolors = {t.color for t in lines[i].toks}

            def same_color(l):
                return not cfg.header_color_strict or all(t.color in hcolors for t in l.toks)
            # perluas ke atas (fragmen header multi-baris)
            while i0 - 1 >= start:
                pl = lines[i0 - 1]
                gap = lines[i0].cy - pl.cy
                if gap < 2.2 * lines[i0].size and header_score(pl, cfg) > 0 and same_color(pl) \
                        and not _matches_any(cfg.skip_line_res, pl.text):
                    i0 -= 1
                else:
                    break
            # fragmen tanpa skor (mis. "OPD /" di atas, "GENERAL" di bawah)
            while i0 - 1 >= start:
                pl = lines[i0 - 1]
                gap = lines[i0].cy - pl.cy
                ph = phrases(pl, cfg.allow_plain_price)
                if gap < 1.6 * lines[i0].size and len(pl.text) < 40 and same_color(pl) and \
                        not any(is_price_tok(p.text, False) for p in ph) and \
                        pl.x0 > 0.3 * (lines[i0].toks[-1].x1) and not pl.bold is None:
                    i0 -= 1
                else:
                    break
            while i1 + 1 < len(lines):
                nl = lines[i1 + 1]
                gap = nl.cy - lines[i1].cy
                ph = phrases(nl, cfg.allow_plain_price)
                if gap < 2.0 * lines[i1].size and same_color(nl) and not any(
                        is_price_tok(p.text, cfg.allow_plain_price) or is_dash(p.text) for p in ph) \
                        and (header_score(nl, cfg) > 0 or (len(nl.text) < 40 and nl.x0 > 120)
                             or cfg.header_color_strict):
                    i1 += 1
                else:
                    break
            return i0, i1
    return None


def parse_page(page: fitz.Page, page_no: int, cfg: Config, st: State, filename: str) -> list[dict]:
    toks = extract_tokens(page, cfg)
    lines = [l for l in group_lines(toks) if not _matches_any(cfg.skip_line_res, l.text)]
    if cfg.page_filter and not cfg.page_filter(page_no, lines):
        return []
    if not lines:
        return []
    if cfg.section_hook:
        sec = cfg.section_hook(page_no, lines, st)
        if sec is not None:
            if sec != st.section:
                st.group = ""
                st.table_title = ""
            st.section = sec
    # dua tabel berdampingan (header "NO ... TARIF   NO ... TARIF") → kiri lalu kanan
    split_x = _dual_split_x(lines, cfg, page.rect.width)
    if split_x is not None:
        out: list[dict] = []
        for side in (lambda t: t.cx < split_x, lambda t: t.cx >= split_x):
            sub = group_lines([t for t in toks if side(t)])
            sub = [l for l in sub if not _matches_any(cfg.skip_line_res, l.text)]
            out.extend(_parse_lines(sub, page_no, cfg, st, filename))
        return out
    return _parse_lines(lines, page_no, cfg, st, filename)


def _dual_split_x(lines: list[Line], cfg: Config, width: float) -> Optional[float]:
    for ln in lines:
        if header_score(ln, cfg) < 4:
            continue
        ph = phrases(ln, cfg.allow_plain_price)
        seqs = [p for p in ph if cfg.seq_label_re.match(_norm(p.text))]
        names = [p for p in ph if cfg.name_label_re.match(_norm(p.text))]
        for grp in (seqs, names):
            if len(grp) >= 2 and grp[1].x0 - grp[0].x0 > 0.3 * width:
                ref = seqs[1] if len(seqs) >= 2 else grp[1]
                return ref.x0 - 3
    return None


def _parse_lines(lines: list[Line], page_no: int, cfg: Config, st: State, filename: str) -> list[dict]:
    items: list[dict] = []
    i = 0
    # segmentasi: [pra-header] [header] [data ...] [header] [data] ...
    segments: list[tuple[list[Line], Optional[Layout]]] = []
    pre: list[Line] = []
    while i < len(lines):
        band = find_header_band(lines, i, cfg)
        if band is None:
            segments.append((pre + lines[i:], None))
            break
        i0, i1 = band
        pre_lines = pre + lines[i:i0]
        # data setelah header s/d header berikutnya
        nb = find_header_band(lines, i1 + 1, cfg)
        j = nb[0] if nb else len(lines)
        data = lines[i1 + 1:j]
        lay = build_layout(lines[i0:i1 + 1], cfg, data)
        if lay is None:
            pre = pre_lines + lines[i0:i1 + 1]
            i = i1 + 1
            continue
        segments.append((pre_lines, "PRE"))
        segments.append((data, lay))
        pre = []
        i = j
    first_table_seen = False
    for seg_lines, lay in segments:
        if lay == "PRE" or lay is None:
            # teks sebelum header: bila memuat baris harga & ada layout warisan
            # (halaman lanjutan, header tabel berikut ada di bawah) → parse sbg data.
            k_first = next((k for k, ln in enumerate(seg_lines)
                            if any(is_price_tok(p.text, cfg.allow_plain_price)
                                   for p in phrases(ln, cfg.allow_plain_price))), None)
            if k_first is None or not st.layout or not cfg.header_inherit:
                _handle_titles(seg_lines, cfg, st, before_table=True)
                continue
            # judul di atas baris harga pertama (yg tidak menempel) → judul
            k0 = k_first
            while k0 > 0 and abs(seg_lines[k0].cy - seg_lines[k0 - 1].cy) <= cfg.tight * seg_lines[k0].size:
                k0 -= 1
            _handle_titles(seg_lines[:k0], cfg, st, before_table=True)
            items.extend(_parse_table(seg_lines[k0:], st.layout, cfg, st, page_no, filename))
            continue
        if lay is None:
            if not cfg.header_inherit:
                _handle_titles(seg_lines, cfg, st, before_table=True)
                continue
            lay = st.layout
        else:
            st.layout = lay
            first_table_seen = True
            if cfg.name_label_as_type and lay.name_label:
                st.table_title = lay.name_label
                st.group = ""
        items.extend(_parse_table(seg_lines, lay, cfg, st, page_no, filename))
    return items


def _handle_titles(seg_lines: list[Line], cfg: Config, st: State, before_table: bool):
    for ln in seg_lines:
        t = _norm(ln.text)
        if not t or _matches_any(cfg.stop_res, t) or t == st.section:
            continue
        # baris persen di atas kolom harga ("10% 20% 40%", Mayapada Surabaya hal. 21) = super-header
        if re.fullmatch(r"(?:\d{1,3}(?:[.,]\d+)?\s?%\s*)+", t):
            continue
        if ln.size >= cfg.title_min_size and cfg.section_from_title:
            if t != st.section:
                st.section = t
                st.group = ""
                st.table_title = ""
        elif ln.bold and len(t) <= 90 and not is_price_tok(t):
            if cfg.title_is_section:
                if t != st.section:
                    st.section = t
                    st.group = ""
                    st.table_title = ""
            else:
                st.table_title = t
                st.group = ""


def _is_group_text(ri: RowInfo, cfg: Config) -> bool:
    if not ri.name:
        return False
    if cfg.group_needs_bold and not ri.name_bold:
        return False
    if re.search(r"\d{7,}", ri.name):     # memuat kode/angka panjang → bukan judul grup
        return False
    if cfg.name_label_re.match(ri.name) or cfg.code_label_re.match(ri.name):
        return False                        # label header kolom ("PROCEDURE NAME") bukan grup
    return True


def _parse_table(lines: list[Line], lay: Layout, cfg: Config, st: State,
                 page_no: int, filename: str) -> list[dict]:
    rows: list[RowInfo] = []
    stopped = False
    for ln in lines:
        t = _norm(ln.text)
        if _matches_any(cfg.stop_res, t):
            stopped = True
        if stopped:
            continue
        rows.append(analyse_line(ln, lay, cfg))
    if not rows:
        return []

    # label di satu baris & harganya di baris tepat di bawah tanpa nama ("TOTAL" /
    # "35.764.500 ...", Mayapada hal. 46) → satu baris item
    for k in range(len(rows) - 1):
        a, b = rows[k], rows[k + 1]
        if a.name and not (a.has_price or a.dash_only or a.seq or a.code or a.texts) \
                and (b.has_price) and not (b.name or b.seq or b.code) \
                and abs(b.line.cy - a.line.cy) <= cfg.tight * max(a.line.size, b.line.size) \
                and re.match(r"(?i)^(sub\s?total|total|grand total|jumlah)\b", a.name):
            b.name, b.name_x0, b.name_bold = a.name, a.name_x0, a.name_bold
            a.name = ""

    # anchor
    def is_anchor(r: RowInfo) -> bool:
        if r.dash_only and cfg.dash_bold_is_group and r.name_bold and not r.seq and not r.code:
            return False
        if cfg.mode in ("seq", "code"):
            if r.code or (r.seq and (cfg.seq_is_anchor or cfg.mode == "seq")):
                return True
            # baris ber-harga dengan nama sendiri (sub-item tanpa nomor/kode) = item baru
            if cfg.price_rows_are_items and (r.has_price or (r.dash_only and not cfg.dash_rows_are_groups)) \
                    and bool(r.name):
                return True
            # baris nama + teks di kolom harga (mis. "PASIEN UMUM | 9.5% Dari Total Tagihan")
            return bool(r.texts) and bool(r.name) and not r.name_bold and not r.has_price
        return r.has_price or r.dash_only or bool(r.texts and r.name) or bool(r.type_text and r.name)

    def tight0(a: int, b: int) -> bool:
        ra, rb = rows[a].line, rows[b].line
        return abs(rb.cy - ra.cy) <= cfg.tight * max(ra.size, rb.size)

    anchors = []
    for k, r in enumerate(rows):
        if not is_anchor(r):
            continue
        # kode/nomor sendirian (tanpa nama & harga) tepat di atas baris nama+harga → satu item
        if anchors and not (r.seq or r.code):
            pa = anchors[-1]
            pr = rows[pa]
            if (pr.seq or pr.code) and not pr.name and not pr.has_price and pa == k - 1 and tight0(pa, k):
                continue
        anchors.append(k)
    owner: dict[int, int] = {}   # row index -> anchor index
    for a in anchors:
        owner[a] = a

    def tight(a: int, b: int) -> bool:
        ra, rb = rows[a].line, rows[b].line
        sz = max(ra.size, rb.size)
        return abs(rb.cy - ra.cy) <= cfg.tight * sz

    # baris non-anchor yang membawa harga (mode seq/code) → tempel ke anchor terdekat yg rapat
    n = len(rows)
    blocked: set = set()
    for k in range(n):
        if k in owner:
            continue
        r = rows[k]
        if r.dash_only and cfg.dash_bold_is_group and r.name_bold and not r.has_price:
            continue
        if r.dash_only and cfg.dash_rows_are_groups and r.name and not r.seq and not r.code:
            continue
        prev_a = max([a for a in anchors if a < k], default=None)
        next_a = min([a for a in anchors if a > k], default=None)
        # kandidat via rantai rapat
        cand = []
        if prev_a is not None and all(tight(x, x + 1) for x in range(prev_a, k)) \
                and all(x not in owner or owner[x] == prev_a for x in range(prev_a, k)) \
                and not any(x in blocked for x in range(prev_a, k)):
            cand.append(prev_a)
        if next_a is not None and all(tight(x, x + 1) for x in range(k, next_a)) \
                and not any(x in blocked for x in range(k + 1, next_a)):
            cand.append(next_a)
        if not cand:
            continue
        # nama berulang: teks + nama baris kode berikut = "<awalan> " + nama lengkap item
        # sebelumnya ("CATHLAB ROOM PERCUTANEUS ..." | "ANGIOPLASTY (PTCA) COMPLEX") → milik berikut
        if next_a in cand and prev_a is not None and r.name and not r.has_price \
                and rows[next_a].name and all(x not in owner for x in range(k, next_a)):
            prev_full = " ".join(rows[x].name for x in range(max(0, prev_a - 3), k)
                                 if (x == prev_a or owner.get(x) == prev_a) and rows[x].name)
            joined = WS_RE.sub(" ", f"{r.name} {rows[next_a].name}").upper()
            prev_full = WS_RE.sub(" ", prev_full).upper().strip()
            if len(prev_full) >= 12 and joined.endswith(prev_full) and len(joined) > len(prev_full) + 3:
                owner[k] = next_a
                continue
        # anchor nomor/kode TANPA nama (nama dicetak rata tengah: di atas & bawah nomor)
        d_next = abs(rows[next_a].line.cy - r.line.cy) if next_a is not None else 1e9
        d_prev = abs(rows[prev_a].line.cy - r.line.cy) if prev_a in cand else 1e9
        if next_a in cand and not rows[next_a].name and (rows[next_a].seq or rows[next_a].code) \
                and not r.has_price and all(x not in owner for x in range(k, next_a)) \
                and (d_next <= d_prev or cfg.valign == "bottom"):
            owner[k] = next_a
            continue
        if cfg.valign == "top":
            choice = prev_a if prev_a in cand else None
            if choice is None and (r.has_price or r.dash_only) and next_a in cand:
                choice = next_a
        elif cfg.valign == "bottom":
            choice = next_a if next_a in cand else None
            if choice is None and prev_a in cand and (r.has_price or not rows[prev_a].has_price):
                choice = prev_a
        else:
            choice = min(cand, key=lambda a: abs(rows[a].line.cy - r.line.cy))
            if len(cand) == 2 and not r.has_price:
                # petunjuk isi: nama baris kode yang berupa sambungan ("(PERIPHERAL)") atau
                # nama yang menggantung ("... DENGAN") menarik baris teks di dekatnya
                def _incomplete_start(a):
                    nm = rows[a].name
                    return bool(nm) and (nm[0] in "(-/&+," or nm[0].islower())
                def _incomplete_end(a):
                    nm = rows[a].name
                    return bool(nm) and (nm.count("(") > nm.count(")") or
                                         re.search(r"(?i)\b(dengan|dan|atau|with|and|or|of)$|[+/,&-]$", nm))
                pa, na = cand[0], cand[1]

                # perataan tengah: anchor sebelumnya sudah punya nama 1 baris di barisnya sendiri
                # (tanpa baris di atasnya) → nama itu lengkap; teks di bawahnya = awal nama
                # anchor berikut yg barisnya berisi sambungan ("CATHLAB ROOM ... NERVE" |
                # "ROOT BLOCK", Mayapada Cath Lab hal. 28/30)
                def _own_single(a):
                    return bool(rows[a].name) and not any(
                        owner.get(x) == a and rows[x].name for x in range(max(0, a - 3), a))
                if pa < k < na and _own_single(pa) and rows[na].name and rows[na].code \
                        and all(x == k or not (rows[x].name or rows[x].code or rows[x].texts)
                                for x in range(pa + 1, na)) \
                        and not _incomplete_end(pa) and not rows[na].name[:1].isdigit() \
                        and r.name and r.name[:1].isupper():
                    choice = na
                elif na == k + 1 and _incomplete_start(na) and not (pa == k - 1 and _incomplete_end(pa)):
                    choice = na
                elif pa == k - 1 and _incomplete_end(pa) and not (na == k + 1 and _incomplete_start(na)):
                    choice = pa
            if len(cand) == 1 and cfg.mode != "cluster" and not r.has_price:
                a = cand[0]
                # simetri untuk perataan tengah: baris di atas anchor wajib punya pasangan di bawah
                if a > k:
                    above = sum(1 for x in range(prev_a + 1 if prev_a is not None else 0, a)
                                if x not in owner and tight(x, a) or (x in owner and owner[x] == a))
                    below = 0
                    x = a + 1
                    while x < n and x not in anchors and tight(x - 1, x):
                        below += 1
                        x += 1
                    if below < 1 and not rows[a].name:
                        choice = a
                    elif below < 1:
                        choice = None
        if choice is not None and r.name and r.name_bold and not rows[choice].name_bold \
                and not r.has_price and not r.dash_only and not r.code and not r.seq:
            choice = None          # baris tebal di antara item biasa = judul grup
            blocked.add(k)
        if choice is not None:
            # nama dari baris teks harus sejajar kolom nama (bukan judul tengah)
            if r.name and not r.has_price and cfg.mode != "cluster" and rows[choice].name \
                    and abs(r.name_x0 - rows[choice].name_x0) > 25 and not r.code:
                continue
            owner[k] = choice

    items: list[dict] = []
    built: dict[int, dict] = {}
    pctx = (st.section, st.table_title)
    if st.extra.get("seq_parent_ctx") != pctx:
        st.extra["seq_parent"] = ""
        st.extra["seq_parent_ctx"] = pctx
    for k, r in enumerate(rows):
        if r.left_group:
            st.group = r.left_group
        if k in owner:
            a = owner[k]
            it = built.get(a)
            if it is None:
                it = {"_rows": []}
                built[a] = it
                items.append(it)
                it["_type"] = st.group or st.table_title or ""
                it["_section"] = st.section
                it["_parent"] = st.extra.get("seq_parent", "")
                if r.seq or r.code:
                    st.extra["subhdr"] = ""
                it["_sub"] = st.extra.get("subhdr", "")
            it["_rows"].append(r)
            continue
        # baris teks bebas → judul grup / section
        t = r.name or _norm(r.line.text)
        if not t or is_price_tok(t):
            continue
        if r.texts and not r.name:
            # sub-judul tebal di tengah tabel, tercetak di area kolom harga ("SEWA KAMAR
            # OPERASI" / "HONOR DOKTER BEDAH ONKOLOGI", Premier hal. 122) → judul grup
            if not r.has_price and not r.seq and not r.code and r.line.bold \
                    and re.fullmatch(r"[A-Z][A-Z &/()\-.,]{3,80}", t) \
                    and not cfg.class_re.search(t):
                outline = re.match(r"^[A-Z]{1,3}\.\s", t)     # "F. RADIOLOGY" = bagian baru
                st.group = t if outline or not st.table_title or t in st.table_title \
                    else f"{st.table_title} - {t}"
            continue
        if cfg.subheader_rows and r.name and not r.name_bold and not r.has_price and not r.seq \
                and not r.code and abs(r.name_x0 - lay.name_x0) < 12 and len(r.name) <= 40 \
                and not re.match(r"^(\d{1,3}|[A-Za-z])[.)]\s", r.name):
            # "Hari Senin - Sabtu" di antara "1 HD Standar" dan "VIP 2.800.000" (Premier hal. 105)
            nxt = next((x for x in range(k + 1, len(rows)) if x in owner), None)
            if nxt is not None and owner[nxt] == nxt and rows[nxt].has_price \
                    and not rows[nxt].seq and not rows[nxt].code:
                st.extra["subhdr"] = r.name
                continue
        if not _is_group_text(r, cfg):
            continue
        if cfg.seq_row_is_parent and r.seq and not r.code and not r.has_price:
            # baris induk bernomor tanpa kode/harga berlabel golongan ("1 MINOR") → awalan
            # nama sub-baris ("MINOR - OT ROOM"), konvensi Mayapada v1-v6
            if cfg.seq_parent_re.search(r.name):
                st.extra["seq_parent"] = r.name
                continue
            st.extra["seq_parent"] = ""
        if cfg.group_to_section_re and cfg.group_to_section_re.search(t):
            st.section = t
            st.group = ""
        else:
            st.group = t
    out = []
    for it in items:
        rs = sorted(it["_rows"], key=lambda r: r.line.cy)
        seq = next((r.seq for r in rs if r.seq), "")
        code = next((r.code for r in rs if r.code), "")
        name = _norm(" ".join(r.name for r in rs if r.name))
        if it.get("_sub") and name:
            name = f"{it['_sub']} - {name}"
        if it.get("_parent") and name and not name.upper().startswith(it["_parent"].upper()):
            name = f"{it['_parent']} - {name}"
        name = re.sub(r"(\w)- (\w)", r"\1-\2", name) if False else name
        raw: dict[str, str] = {}
        for r in rs:
            for lab, v in r.prices.items():
                if lab not in raw or (not raw[lab] and v):
                    raw[lab] = v
        texts = [(lab, v) for r in rs for lab, v in r.texts]
        # lanjutan nama yang tercetak menjorok ke area kolom harga ("... (CBC + DIFF COUNT"
        # + "+ LED)") → sambung ke nama bila nama masih menggantung
        cont = [v for lab, v in texts if not lab and not is_price_tok(v)]
        cj = " ".join(cont)
        if cont and name and (name.count("(") > name.count(")") or re.search(r"[,+&/(-]$", name)
                              or cj.count(")") > cj.count("(")):
            if cont:
                name = _norm(name + " " + " ".join(cont))
                texts = [(lab, v) for lab, v in texts if lab or is_price_tok(v)]
        ttxt = _norm(" ".join(r.type_text for r in rs if r.type_text))
        if ttxt:
            it["_type"] = ttxt
        # tarif berupa teks (persen / keterangan, mis. "8.5% dari Total Billing", "Sesuai kurs",
        # "Manual Input") → raw_price_text kolom yang ditutupinya; prices kolom tsb = None
        labels = [c.label for c in lay.price_cols]
        remaining = collections.Counter(v for lab, v in texts if not lab)  # belum dipakai jadi nama
        used = collections.Counter()
        for r in rs:
            for v, cols in r.text_cols:
                if not name or not cols or used[v] >= remaining[v]:
                    continue
                if len(cols) >= 2:
                    # sel gabungan: teks dicetak di tengah sel yang lebih lebar dari teksnya
                    # ("8.5% dari Total Billing" di sel BASIC..SUITE) → perluas ke kolom kosong
                    idx = sorted(labels.index(c) for c in cols if c in labels)
                    lo, hi = idx[0], idx[-1]
                    while lo - 1 >= 0 and not raw.get(labels[lo - 1]):
                        lo -= 1
                    while hi + 1 < len(labels) and not raw.get(labels[hi + 1]):
                        hi += 1
                    cols = labels[lo:hi + 1]
                for col in cols:
                    if not raw.get(col) or is_dash(raw[col]):
                        raw[col] = v
                used[v] += 1
        kept = []
        for lab, v in texts:
            if not lab and used[v] > 0:
                used[v] -= 1
                continue
            kept.append((lab, v))
        texts = kept
        if not name and not code and not raw:
            continue
        if not name and not code and not any(is_price_tok(v, cfg.allow_plain_price) for v in raw.values()):
            continue
        prices: dict[str, Optional[int]] = {}
        for c in lay.price_cols:
            v = raw.get(c.label)
            if v is None:
                continue
            if " s/d " in v:
                prices[c.label] = 0      # konvensi Siloam 25c: rentang → 0, teks di nama
                continue
            prices[c.label] = parse_price_text(v, cfg.allow_plain_price) if not is_dash(v) else None
        rngs = [r for rr in rs for r in rr.ranges]
        if rngs:
            name = f"{name} ({'; '.join(dict.fromkeys(rngs))})"
        remarks = "; ".join((f"{lab}: {v}" if lab else v) for lab, v in texts)
        rec = {
            "hospital": cfg.hospital,
            "file": filename,
            "page": page_no,
            "section": it["_section"],
            "sales_item_type": it["_type"],
            "item_code": code or (seq if cfg.mode == "seq" else ""),
            "item_name": name,
            "prices": prices,
            "raw_price_text": {k: v for k, v in raw.items()},
            "remarks": remarks,
        }
        rec["_key"] = bool(seq or code)
        rec["_noprice"] = not raw
        out.append(rec)
    # parent: item bernomor/berkode TANPA harga yang diikuti sub-item → jadi prefix nama
    # sub-item (bertingkat: huruf A/B > romawi I/II > angka 1/2). Disimpan di State agar
    # berlanjut ke halaman berikutnya selama judul tabel sama.
    if cfg.parent_prefix and cfg.mode in ("seq", "code"):
        ctx = (st.section, st.table_title)
        if st.extra.get("parent_ctx") != ctx:
            st.extra["parents"] = []
            st.extra["parent_ctx"] = ctx
        stack: list = st.extra["parents"]

        def rank(key: str) -> int:
            k = key.strip().rstrip(".)")
            if k in ("I", "V", "X") and any(rk == 0 for rk, _ in stack):
                return 1           # "I" di bawah induk huruf (A, B) = romawi
            if re.fullmatch(r"[A-Z]", k):
                return 0
            if re.fullmatch(r"[IVX]{1,5}", k):
                return 1
            return 2

        res = []
        for k, rec in enumerate(out):
            nxt = out[k + 1] if k + 1 < len(out) else None
            if rec["_key"]:
                r = rank(rec["item_code"]) if cfg.mode == "seq" else 2
                while stack and stack[-1][0] >= r:
                    stack.pop()
                nr = rank(nxt["item_code"]) if nxt is not None and nxt["_key"] else 9
                if nxt is not None and r == 0 and nxt["item_code"].strip(".)") in ("I", "V", "X"):
                    nr = 1
                if rec["_noprice"] and (nxt is None or not nxt["_key"] or
                                        (nxt["_noprice"] and nr > r)):
                    stack.append((r, rec["item_name"]))
                    continue           # baris induk bukan item tarif
            if stack:
                child = re.sub(r"^[-–]\s*", "", rec["item_name"])
                rec["item_name"] = " - ".join([n for _, n in stack] + [child])
            res.append(rec)
        out = res
    final = []
    for rec in out:
        rec.pop("_key", None)
        rec.pop("_noprice", None)
        # baris pemisah kosong yang seluruh selnya "-" (Palembang hal. 41) bukan item
        if re.fullmatch(r"[-–—\s]*", rec.get("item_name") or "") and not rec.get("item_code") \
                and not any(isinstance(v, (int, float)) for v in (rec.get("prices") or {}).values()):
            continue
        if cfg.postprocess:
            rec = cfg.postprocess(rec)
            if rec is None:
                continue
        final.append(rec)
    return final


def parse_pdf(pdf_path: str | Path, cfg: Config, pages: Optional[range] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    doc = fitz.open(str(pdf_path))
    st = State()
    out: list[dict] = []
    rng = pages or range(len(doc))
    for pi in rng:
        out.extend(parse_page(doc[pi], pi + 1, cfg, st, pdf_path.name))
    doc.close()
    return out
