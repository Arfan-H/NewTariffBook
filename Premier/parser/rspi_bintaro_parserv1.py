"""
rspi_bintaro_parserv1.py
========================
Parser untuk PDF "TARIF 2026 RS Pondok Indah - Bintaro Jaya" (RSPIBJ2026).

Output = list of dict (JSON), skema SAMA dengan emc_parserv3.py / siloam_parserv25.py:

    hospital, file, page, section, item_code, item_name, sales_item_type,
    prices, raw_price_text, remarks

Kolom harga dipertahankan apa adanya (TIDAK dinormalisasi): nama kolom = label header
PDF persis, termasuk perbedaan tanda strip ("KLS III - II" vs "KLS III – II"),
"RAWAT JALAN", "KLS I KE ATAS", "VIP - SUITE", dst. Harga "14.500.000" → prices = 14500000,
raw_price_text = "14.500.000".

KEPUTUSAN DESAIN (disepakati dengan user)
-----------------------------------------
1. hospital = "RSPI Bintaro" (dari nama file, bagian sebelum "__").
2. section = bab induk Daftar Isi tanpa nomor romawi (mis. "TARIF POLIKLINIK",
   "TARIF OPERASI", "TARIF PENUNJANG MEDIS"). Nomor halaman cetak tiap halaman dibaca
   dari angka besar di kanan atas halaman, lalu dipetakan ke halaman awal bab di Daftar Isi.
3. sales_item_type = baris grup bold terakhir (mis. "POLIKLINIK ANAK",
   "TARIF PENGGUNAAN ALAT"); bila tidak ada → judul halaman
   (mis. "TARIF KAMAR PERAWATAN", "OPERASI: BEDAH ANAK"). Bila halaman punya sub-judul
   (hal. 36-38 Orthopedi) → "<judul> - <sub-judul>".
   Grup bold diwarisi ke halaman berikutnya selama judul halaman sama.
4. item_code = "" (PDF ini tidak punya kolom NO / kode).
5. Tarif rentang ("450.000" ... "s/d 700.000") mengikuti konvensi Siloam 25c:
   masuk dalam kurung ke item_name, prices = 0 di semua kolom,
   raw_price_text = "450.000 s/d 700.000".
6. Nama bertingkat (word-wrap) disambung dengan spasi; kata terpotong "xxx-" + "yyy"
   disambung tanpa spasi. Baris harga yang berada di TENGAH nama 2 baris
   (hal. 32, 46) ditangani.
7. Teks "Catatan:" di bawah tabel (ketentuan CITO, Admin Fee, dsb.) diabaikan.
8. page = nomor halaman FISIK PDF (1-based). Halaman tanpa tabel
   (cover, kata pengantar, Daftar Isi) dilewati.

Pemakaian:
    python rspi_bintaro_parserv1.py "RSPI_Bintaro__RSPIBJ2026_NoPass.pdf" -o rspi_bintaro_tariff.json
    python rspi_bintaro_parserv1.py <folder_pdf> -o rspi_bintaro_tariff.json
    tambahkan --validate untuk melihat peringatan parsing & ringkasan per halaman.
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

_WHITE = 0xFFFFFF
_WATERMARK = 0xBFBFBF                                      # "STRICTLY CONFIDENTIAL ..."
_NUM_RE = re.compile(r"^\d{1,3}(?:\.\d{3})+$")             # 14.500.000
_RANGE_RE = re.compile(r"^s/d\s+\d{1,3}(?:\.\d{3})+$", re.IGNORECASE)   # s/d 700.000
_DIGITS_RE = re.compile(r"^\d+$")
_NOTE_RE = re.compile(r"^(Notes?|Catatan)\s*:?", re.IGNORECASE)
_ROMAN_HEAD_RE = re.compile(r"^(I{1,3}|IV|VI{0,3}|IX|X)\.\s*(.+)$")
_TITLE_CONT_RE = re.compile(r"^(DAN|ATAU|&|DI|DENGAN)\b", re.IGNORECASE)

CHAIN_GAP = 14.0          # jarak-y maksimum baris lanjutan nama terhadap baris sebelumnya
CENTER_GAP = 8.0          # jarak-y maksimum baris harga-saja yang berada di tengah nama
ROW_TOL = 2.5             # toleransi-y pengelompokan baris


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _join_text(parts: list[str]) -> str:
    """Sambung potongan nama (word-wrap): "xxx-" + "yyy" → "xxx-yyy"; selain itu pakai spasi."""
    out = ""
    for p in parts:
        p = _clean(p)
        if not p:
            continue
        if not out:
            out = p
        elif out.endswith("-") and len(out) >= 2 and out[-2] not in " -":
            out += p
        else:
            out += " " + p
    return out


def _label(text: str) -> str:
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
    size: float

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def xc(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def is_price(self) -> bool:
        return bool(_NUM_RE.match(self.text) or _RANGE_RE.match(self.text))

    @property
    def is_range(self) -> bool:
        return bool(_RANGE_RE.match(self.text))


@dataclass
class Row:
    spans: list
    y: float

    @property
    def text(self) -> str:
        return _clean(" ".join(s.text for s in self.spans))

    @property
    def prices(self) -> list:
        return [s for s in self.spans if s.is_price]

    @property
    def names(self) -> list:
        return [s for s in self.spans if not s.is_price]

    @property
    def name_text(self) -> str:
        return _join_text([s.text for s in sorted(self.names, key=lambda s: s.x0)])

    @property
    def all_bold(self) -> bool:
        return bool(self.spans) and all(s.bold for s in self.spans)

    @property
    def only_range(self) -> bool:
        return bool(self.prices) and not self.names and all(s.is_range for s in self.prices)

    @property
    def only_plain_price(self) -> bool:
        return bool(self.prices) and not self.names and not any(s.is_range for s in self.prices)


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
class Page:
    num: int
    printed: Optional[int]
    title: str
    subtitle: str
    header: list                # span label kolom (tanpa DESKRIPSI)
    body: list                  # Row data


# ─────────────────────────────────────────────────────────────
# EKSTRAKSI SPAN & BARIS
# ─────────────────────────────────────────────────────────────

def get_hospital_name(filename: str) -> str:
    stem = Path(filename).stem
    stem = stem.split("__")[0]
    return re.sub(r"\s+", " ", stem.replace("_", " ")).strip()


def _tokens(chars: list) -> list[dict]:
    toks: list[dict] = []
    cur: list = []
    gap = 0
    pending = 0
    for c in chars:
        if c["c"].isspace():
            if cur:
                toks.append({"t": "".join(x["c"] for x in cur), "chars": cur, "gap": pending})
                cur = []
                gap = 0
            gap += 1
        else:
            if not cur:
                pending = gap
            cur.append(c)
    if cur:
        toks.append({"t": "".join(x["c"] for x in cur), "chars": cur, "gap": pending})
    return toks


def _merge_range_tokens(toks: list[dict]) -> list[dict]:
    """Gabungkan token "s/d" + "700.000" menjadi satu token harga-rentang."""
    out: list[dict] = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t["t"].lower() == "s/d" and i + 1 < len(toks) and _NUM_RE.match(toks[i + 1]["t"]):
            n = toks[i + 1]
            out.append({"t": f"s/d {n['t']}", "chars": t["chars"] + n["chars"], "gap": t["gap"]})
            i += 2
        else:
            out.append(t)
            i += 1
    return out


def _is_pt(t: str) -> bool:
    return bool(_NUM_RE.match(t) or _RANGE_RE.match(t))


def _span_from_chars(chars: list, text: str, bold: bool, size: float) -> Span:
    return Span(min(c["bbox"][0] for c in chars), min(c["bbox"][1] for c in chars),
                max(c["bbox"][2] for c in chars), max(c["bbox"][3] for c in chars),
                text, bold, size)


def extract_spans(page) -> list[Span]:
    """Span halaman (tanpa watermark / teks putih). Span yang memuat >1 harga
    ("23.500.000   23.500.000") dipecah per harga memakai posisi karakter."""
    spans: list[Span] = []
    for b in page.get_text("rawdict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                color = sp.get("color", 0)
                if color in (_WHITE, _WATERMARK):
                    continue
                chars = sp.get("chars", [])
                raw = "".join(c["c"] for c in chars)
                txt = _clean(raw)
                if not txt or txt.upper().startswith("STRICTLY CONFIDENTIAL"):
                    continue
                size = sp["size"]
                if size < 5:                                  # teks siluman (mis. "4" ukuran 1pt)
                    continue
                bold = bool(sp.get("flags", 0) & 16) or "Bold" in sp.get("font", "")
                toks = _merge_range_tokens(_tokens(chars))
                if toks and all(_is_pt(t["t"]) for t in toks) and len(toks) >= 2:
                    for t in toks:                            # beberapa harga dalam 1 span
                        spans.append(_span_from_chars(t["chars"], t["t"], bold, size))
                    continue
                k = 0                                          # nama + deretan harga menyatu
                for t in reversed(toks):
                    if _is_pt(t["t"]) and t["gap"] >= 3:
                        k += 1
                    else:
                        break
                if k >= 1 and len(toks) > k:
                    prefix, tail = toks[:len(toks) - k], toks[len(toks) - k:]
                    pch = [c for t in prefix for c in t["chars"]]
                    spans.append(_span_from_chars(pch, _clean(" ".join(t["t"] for t in prefix)),
                                                  bold, size))
                    for t in tail:
                        spans.append(_span_from_chars(t["chars"], t["t"], bold, size))
                    continue
                x0, y0, x1, y1 = sp["bbox"]
                spans.append(Span(x0, y0, x1, y1, txt, bold, size))
    return spans


def group_rows(spans: list[Span]) -> list[Row]:
    spans = sorted(spans, key=lambda s: (s.yc, s.x0))
    rows: list[Row] = []
    for s in spans:
        if rows and abs(s.yc - rows[-1].y) <= ROW_TOL:
            rows[-1].spans.append(s)
        else:
            rows.append(Row([s], s.yc))
    for r in rows:
        r.spans.sort(key=lambda s: s.x0)
    return rows


# ─────────────────────────────────────────────────────────────
# DAFTAR ISI  →  section per halaman cetak
# ─────────────────────────────────────────────────────────────

def parse_toc(page_spans: list[list[Span]]) -> list[dict]:
    """Return [{"name","start_printed"}] terurut. Judul bab = baris bold "I. TARIF RAWAT INAP";
    halaman awal = nomor halaman pada baris anak pertama yang bernomor."""
    groups: list[dict] = []
    cur: Optional[dict] = None
    for spans in page_spans[:8]:
        rows = group_rows(spans)
        if not any("DAFTAR ISI" in r.text.upper() for r in rows):
            continue
        for r in rows:
            m = _ROMAN_HEAD_RE.match(r.text)
            if m and r.all_bold:
                cur = {"name": _clean(m.group(2)), "start_printed": None}
                groups.append(cur)
                continue
            if cur is None or cur["start_printed"] is not None or len(r.spans) < 2:
                continue
            last = r.spans[-1]
            if _DIGITS_RE.match(last.text) and last.x0 > 480:
                cur["start_printed"] = int(last.text)
    out = [g for g in groups if g["start_printed"] is not None]
    out.sort(key=lambda g: g["start_printed"])
    return out


def section_for_printed(groups: list[dict], printed: Optional[int]) -> str:
    if printed is None:
        return ""
    sec = ""
    for g in groups:
        if g["start_printed"] <= printed:
            sec = g["name"]
    return sec


# ─────────────────────────────────────────────────────────────
# ANALISIS HALAMAN
# ─────────────────────────────────────────────────────────────

def analyze_page(num: int, rows: list[Row]) -> Optional[Page]:
    hdr = next((r for r in rows if any(s.bold and s.text.upper() == "DESKRIPSI" for s in r.spans)),
               None)
    if hdr is None:
        return None                                       # cover, kata pengantar, Daftar Isi

    top = [r for r in rows if r.y < hdr.y - ROW_TOL]
    printed: Optional[int] = None
    title_rows: list[str] = []
    for r in top:
        for s in r.spans:
            if s.bold and s.size >= 13.5 and _DIGITS_RE.match(s.text):
                printed = int(s.text)
        ts = [s for s in r.spans if s.bold and 11.5 <= s.size <= 12.5]
        if ts:
            title_rows.append(_join_text([s.text for s in ts]))
    title, subtitle = "", ""
    if title_rows:
        title = title_rows[0]
        for t in title_rows[1:]:
            if _TITLE_CONT_RE.match(t):
                title = _join_text([title, t])
            else:
                subtitle = _join_text([subtitle, t])

    labels = [s for s in hdr.spans if s.text.upper() != "DESKRIPSI"]
    body: list[Row] = []
    for r in rows:
        if r.y <= hdr.y + ROW_TOL:
            continue
        if _NOTE_RE.match(r.text):
            break
        body.append(r)
    return Page(num=num, printed=printed, title=title, subtitle=subtitle,
                header=labels, body=body)


# ─────────────────────────────────────────────────────────────
# KOLOM HARGA
# ─────────────────────────────────────────────────────────────

def _cluster(values: list[float], tol: float = 10.0) -> list[float]:
    if not values:
        return []
    vals = sorted(values)
    groups = [[vals[0]]]
    for v in vals[1:]:
        if v - groups[-1][-1] <= tol:
            groups[-1].append(v)
        else:
            groups.append([v])
    return [sum(g) / len(g) for g in groups]


def _price_columns(pg: Page, warnings: list) -> tuple[list[float], list[str]]:
    """Pusat kolom harga (tepi-kanan x1) + label kolom (persis header PDF), urut kiri→kanan."""
    xs = [s.x1 for r in pg.body for s in r.prices]
    centers = _cluster(xs, tol=10.0)
    heads = sorted(pg.header, key=lambda s: s.x0)
    if len(heads) == len(centers):
        labels = [_clean(h.text) for h in heads]
    else:
        warnings.append(f"hal.{pg.num}: jumlah kolom harga ({len(centers)}) ≠ jumlah header "
                        f"({len(heads)}: {[h.text for h in heads]})")
        labels = []
        for i, c in enumerate(centers):
            if heads:
                h = min(heads, key=lambda h: abs(h.xc - (c - 20)))
                labels.append(_clean(h.text))
            else:
                labels.append(f"KOLOM_{i + 1}")
    return centers, labels


def _col_of(s: Span, centers: list[float]) -> Optional[int]:
    if not centers:
        return None
    i = min(range(len(centers)), key=lambda i: abs(centers[i] - s.x1))
    return i if abs(centers[i] - s.x1) <= 20 else None


def _price_int(txt: str) -> int:
    return int(txt.replace(".", ""))


# ─────────────────────────────────────────────────────────────
# PARSER HALAMAN TARIF
# ─────────────────────────────────────────────────────────────

class Ctx:
    def __init__(self, hospital: str, filename: str, warnings: list):
        self.hospital = hospital
        self.filename = filename
        self.warnings = warnings
        self.state: dict = {"title": None, "group": ""}


def parse_page(pg: Page, section: str, ctx: Ctx) -> list[TariffItem]:
    if not any(r.prices for r in pg.body):
        return []
    centers, labels = _price_columns(pg, ctx.warnings)
    page_title = pg.title if not pg.subtitle else f"{pg.title} - {pg.subtitle}"

    # grup bold diwarisi antar halaman selama judul halaman sama
    if ctx.state["title"] != page_title:
        ctx.state["title"] = page_title
        ctx.state["group"] = ""

    rows = pg.body
    items: list[TariffItem] = []

    def make_item(name: str, group: str, price_spans: list[Span], range_note: str = ""
                  ) -> TariffItem:
        prices = {lb: None for lb in labels}
        raw = {lb: "" for lb in labels}
        if range_note:                                        # konvensi Siloam FIX 25c
            name = f"{name} ({range_note})"
            prices = {lb: 0 for lb in labels}
            raw = {lb: range_note for lb in labels}
        else:
            for s in price_spans:
                ci = _col_of(s, centers)
                if ci is None:
                    ctx.warnings.append(f"hal.{pg.num}: harga {s.text!r} di luar kolom ({name!r})")
                    continue
                lb = labels[ci]
                if raw[lb]:
                    ctx.warnings.append(f"hal.{pg.num}: 2 nilai di kolom {lb!r} pada {name!r}")
                    continue
                prices[lb] = _price_int(s.text)
                raw[lb] = s.text
        it = TariffItem(hospital=ctx.hospital, file=ctx.filename, page=pg.num, section=section,
                        item_code="", item_name=name, sales_item_type=group or page_title,
                        prices=prices, raw_price_text=raw, remarks="")
        items.append(it)
        return it

    cur: Optional[dict] = None          # item terakhir yang bisa menerima lanjutan nama
    pending: list[str] = []             # nama yang harganya ada di baris berikutnya (harga di tengah)
    pending_y = 0.0
    prev_y: Optional[float] = None
    i = 0
    while i < len(rows):
        r = rows[i]
        nxt = rows[i + 1] if i + 1 < len(rows) else None
        nxt2 = rows[i + 2] if i + 2 < len(rows) else None

        # ── baris grup bold tanpa harga ──
        if r.all_bold and not r.prices:
            ctx.state["group"] = _label(r.name_text)
            cur, pending = None, []
            prev_y = r.y
            i += 1
            continue
        group = ctx.state["group"]

        # ── nama + harga satu baris ──
        if r.names and r.prices:
            parts = list(pending) + [r.name_text]             # pending = baris-1 nama di atas harga
            it = make_item(_join_text(parts), group, r.prices)
            cur = {"item": it, "parts": parts, "group": group, "ps": r.prices}
            pending = []

        # ── baris harga saja ──
        elif r.prices and not r.names:
            if pending:                                       # nama dibuka di baris atas
                nm = _join_text(pending)
                it = make_item(nm, group, r.prices)
                cur = {"item": it, "parts": list(pending), "group": group, "ps": r.prices}
                pending = []
            elif (r.only_plain_price and nxt is not None and nxt.names and not nxt.prices
                  and nxt2 is not None and nxt2.only_range
                  and nxt.y - r.y <= CENTER_GAP and nxt2.y - nxt.y <= CENTER_GAP):
                # tarif rentang: "450.000" / <nama> / "s/d 700.000"
                note = f"{r.prices[0].text} {nxt2.prices[0].text}"
                make_item(nxt.name_text, group, [], range_note=note)
                cur = None
                prev_y = nxt2.y
                i += 3
                continue
            else:
                ctx.warnings.append(f"hal.{pg.num}: baris harga tanpa nama: {r.text!r}")
                cur = None

        # ── baris nama saja ──
        elif r.names and not r.prices:
            starts_centered = (nxt is not None and nxt.only_plain_price
                               and nxt.y - r.y <= CENTER_GAP)
            chained = cur is not None and prev_y is not None and r.y - prev_y <= CHAIN_GAP
            prefix_of_next = (nxt is not None and nxt.names and nxt.prices
                              and nxt.y - r.y <= CHAIN_GAP and not chained)
            if starts_centered:                               # nama baris-1, harga di tengah
                pending = [r.name_text]
                cur = None
            elif prefix_of_next:                              # nama baris-1, baris-2 + harga di bawah
                pending = [r.name_text]
                cur = None
            elif chained:
                cur["parts"].append(r.name_text)              # lanjutan nama (word-wrap)
                cur["item"].item_name = _join_text(cur["parts"])
            else:
                ctx.warnings.append(f"hal.{pg.num}: lanjutan tanpa item: {r.text!r}")
        prev_y = r.y
        i += 1
    if pending:
        ctx.warnings.append(f"hal.{pg.num}: awalan nama tanpa baris harga: {pending!r}")
    return items


# ─────────────────────────────────────────────────────────────
# PDF
# ─────────────────────────────────────────────────────────────

def parse_pdf(pdf_path: str | Path, warnings: Optional[list] = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    hospital = get_hospital_name(pdf_path.name)
    warnings = warnings if warnings is not None else []
    doc = fitz.open(str(pdf_path))
    page_spans = [extract_spans(doc[i]) for i in range(len(doc))]
    doc.close()

    groups = parse_toc(page_spans)
    if not groups:
        warnings.append("Daftar Isi tidak terbaca — section kosong")
    ctx = Ctx(hospital, pdf_path.name, warnings)

    items: list[TariffItem] = []
    last_printed: Optional[int] = None
    for i, spans in enumerate(page_spans):
        page_num = i + 1
        pg = analyze_page(page_num, group_rows(spans))
        if pg is None:
            continue
        if pg.printed is None and last_printed is not None:
            pg.printed = last_printed + 1
        last_printed = pg.printed
        section = section_for_printed(groups, pg.printed)
        if not section:
            warnings.append(f"hal.{page_num}: section tidak ditemukan (halaman cetak {pg.printed})")
        items.extend(parse_page(pg, section, ctx))
    return [asdict(it) for it in items]


# ─────────────────────────────────────────────────────────────
# VALIDASI (opsional)
# ─────────────────────────────────────────────────────────────

def validate(items: list[dict]) -> list[str]:
    msgs: list[str] = []
    for it in items:
        if not it["item_name"]:
            msgs.append(f"hal.{it['page']} item_name kosong")
        if all(v is None for v in it["prices"].values()):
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
    ap = argparse.ArgumentParser(description="Parser tarif RSPI Bintaro PDF v1")
    ap.add_argument("input", help="Path ke folder PDF atau satu file PDF")
    ap.add_argument("-o", "--output", default=None, help="Path output JSON")
    ap.add_argument("-q", "--quiet", action="store_true")
    ap.add_argument("--validate", action="store_true",
                    help="Tampilkan peringatan parsing & cek isi item")
    args = ap.parse_args()

    input_path = Path(args.input)
    if input_path.is_dir():
        out = args.output or input_path / "rspi_bintaro_tariff.json"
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
