"""
premier_jatinegara_parserv1.py
==============================
Parser untuk PDF "Buku Tarif RS Premier Jatinegara 2026" (191 hal., dokumen desain,
header tabel teks putih di pita gelap). Memakai common/tariff_engine.py.

Skema output sama dengan rspi_bintaro_parserv1.py / siloam_parserv26.py:
    hospital, file, page, section, item_code, item_name, sales_item_type,
    prices, raw_price_text, remarks

KEPUTUSAN DESAIN (mengikuti rspi_bintaro_parserv1.py)
-----------------------------------------------------
1. hospital = "RS Premier Jatinegara".
2. section  = bab induk dari halaman pembatas bab ("TARIF RAWAT JALAN", "TARIF IGD",
   "TARIF LABORATORIUM", ...), yaitu halaman berisi "R S  P R E M I E R  J A T I N E G A R A".
3. sales_item_type = baris grup bold terakhir di dalam tabel (mis. "CHEMISTRY (LANJUTAN)",
   "TINDAKAN DOKTER ANESTESI"); bila tidak ada → judul halaman/tabel
   (mis. "KLINIK SPESIALIS NEUROLOGI", "PEMERIKSAAN LABORATORIUM").
4. item_code = nomor urut kolom NO (PDF ini tidak punya kode item).
5. Kolom harga = label header PDF apa adanya ("TARIF (Rp)", "Premier / Suite",
   "Kelas II / ODC", "Rawat Jalan", ...).
6. Nama bertingkat (word-wrap di bawah nomor) disambung spasi (harga di baris pertama).
7. "Catatan:" di bawah tabel, blok "Ditetapkan oleh", footer "Buku Tarif ... Hal. x / 191"
   diabaikan. Halaman penggolongan (tanpa kolom harga) dilewati.
8. page = nomor halaman fisik PDF.
"""
import json
import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
import tariff_engine as te  # noqa: E402
import fitz  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import premier_penggolongan  # noqa: E402

CLASS_RE = re.compile(r"\b(TARIF|Premier|Suite|Kelas|Rawat\s*Jalan|ODC|RJ|VIP|ICU|HCU|NICU|UMUM|PERUSAHAAN|JUMLAH|Inap|"
                      r"PICU|Harga|Biaya)\b", re.I)

CHAPTER_MARK = re.compile(r"^R\s?S\s+P\s?R\s?E\s?M", re.I)


def _section_hook(page_no, lines, st):
    # halaman pembatas bab: "R S P R E M I E R ..." lalu nama bab
    for k, ln in enumerate(lines[:4]):
        if CHAPTER_MARK.match(ln.text.replace("  ", " ")):
            rest = [l.text.strip() for l in lines[k + 1:k + 4]
                    if not re.search(r"Buku Tarif|Hal\.", l.text)]
            if rest:
                st.table_title = ""
                st.group = ""
                return te._norm(" ".join(rest))
    return None


FRONT_MATTER = re.compile(r"^(Kata Sambutan|Cara Menggunakan|Panduan Cepat|Indeks Layanan|"
                          r"A\. Informasi Umum Tarif|Daftar Isi|Kontak Corporate)", re.I)


def _page_filter(page_no, lines):
    # halaman depan (sambutan, panduan, indeks, daftar isi) & kontak bukan tabel tarif
    return not any(FRONT_MATTER.match(l.text.strip()) for l in lines[:3])


def make_config(pdf_path: Path) -> te.Config:
    cfg = te.Config(
        hospital="RS Premier Jatinegara",
        class_re=CLASS_RE,
        name_label_re=re.compile(r"^(PELAYANAN|JENIS\b.*|NAMA\b.*|DESKRIPSI|TINDAKAN|"
                                 r"LAYANAN|ITEM|URAIAN|PEMERIKSAAN|NAMA PEMERIKSAAN)$", re.I),
        seq_label_re=re.compile(r"^(NO\.?|No\.?)$"),
        text_col_re=re.compile(r"^(KETERANGAN|SATUAN|Keterangan)$", re.I),
        mode="seq",
        seq_re=re.compile(r"^(\d{1,3}|[A-Z]|[IVX]{1,5})[.)]?$"),
        valign="top",
        tight=1.6,
        skip_line_res=[
            re.compile(r"Buku Tarif RS Premier Jatinegara", re.I),
            re.compile(r"^Hal\.\s*\d+\s*/\s*\d+$", re.I),
            re.compile(r"^Berlaku mulai tanggal", re.I),
        ],
        stop_res=[re.compile(r"^(Catatan|Keterangan\s*:|Ditetapkan oleh)", re.I)],
        title_min_size=99,
        section_hook=_section_hook,
        group_needs_bold=True,
        subheader_rows=True,
        header_color_strict=True,
        header_colors={0xFFFFFF},
        page_filter=_page_filter,
    )
    return cfg


_LEVEL_RE = re.compile(r"^(.*\S)\s+(?:-\s+)?([A-E])$")


def _fill_level_names(items: list[dict]) -> list[dict]:
    """Baris tingkat "B"/"C" tanpa nama (nama induk hanya tercetak di baris "A",
    mis. Klinik Orthopedi hal. 30) → "<nama induk> B", mengikuti format hal. 25-27."""
    base = None
    parent = None
    for it in items:
        nm = (it.get("item_name") or "").strip()
        # induk tanpa harga ("Angkat cerumen 1 telinga :") + sub-baris "- Ringan" (hal. 39)
        has_num = any(isinstance(v, (int, float)) for v in (it.get("prices") or {}).values())
        if nm.startswith("- ") and not it.get("item_code") and parent \
                and parent[0] == (it["page"], it["section"], it["sales_item_type"]):
            it["item_name"] = f"{parent[1]} {nm}"
            parent[2]["_drop"] = True          # induk "-" tanpa tarif sudah diwakili sub-barisnya
        elif not nm.startswith("- "):
            parent = ((it["page"], it["section"], it["sales_item_type"]), nm.rstrip(" :;"), it) \
                if (not has_num and it.get("item_code") and nm) else None
        if re.fullmatch(r"[A-E]", nm) and base and base[0] == (it["page"], it["section"], it["sales_item_type"]):
            it["item_name"] = f"{base[1]} {nm}"
            continue
        m = _LEVEL_RE.match(nm)
        base = ((it["page"], it["section"], it["sales_item_type"]), m.group(1)) if m else None
    return [it for it in items if not it.pop("_drop", False)]


_ENDO_BASE = "TARIF TINDAKAN ENDOSKOPI"
_WORD_FIX = {"ENDOSONOGR APHIE": "ENDOSONOGRAPHIE", "Rectosigmodei skopi": "Rectosigmodeiskopi"}


def _fix_endoskopi(items: list[dict]) -> list[dict]:
    """Tarif Tindakan Endoskopi hal. 101-103 (disetujui user):
    - sub-judul "TERAPI :" di bawah GASTROSKOPI / KOLONOSKOPI / ERCP → item setelah
      "Diagnostik" masuk "<X> - TERAPI";
    - "CLIPS TERAPI" hanya 2 baris (Sederhana / Single, Sulit / Multiple) → "GASTROSKOPI -
      TERAPI - CLIPS TERAPI"; Dilatasi Esofagus s/d Mukosektomie + Skleroterapi kembali ke
      "GASTROSKOPI - TERAPI" (sewa alat sama 3.300.000);
    - Rectosigmoidoskopi, ENDOSONOGRAPHIE dan item berbintang (*) = tindakan tersendiri;
    - kata terpotong sel sempit disambung ("ENDOSONOGR APHIE" → "ENDOSONOGRAPHIE")."""
    grp, after_diag = None, False
    for it in items:
        t = it.get("sales_item_type") or ""
        if not t.startswith(_ENDO_BASE):
            continue
        nm = it["item_name"]
        for a, b in _WORD_FIX.items():
            nm = nm.replace(a, b)
        it["item_name"] = nm
        sub = t[len(_ENDO_BASE):].strip(" -")
        if sub in ("GASTROSKOPI", "KOLONOSKOPI", "ERCP") and sub != grp:
            grp, after_diag = sub, False
        elif sub == "CLIPS TERAPI":
            grp = grp or "GASTROSKOPI"
        standalone = nm.startswith("*") or nm.upper().startswith(("ENDOSONOGRAPHIE", "RECTOSIGMOD"))
        if standalone:
            it["sales_item_type"] = _ENDO_BASE
            grp, after_diag = None, False
            continue
        if grp is None:
            continue
        if nm.strip().lower() == "diagnostik":
            it["sales_item_type"] = f"{_ENDO_BASE} - {grp}"
            after_diag = True
        elif sub == "CLIPS TERAPI" and not nm.startswith("-") and nm != "Skleroterapi":
            it["sales_item_type"] = f"{_ENDO_BASE} - {grp} - TERAPI - CLIPS TERAPI"
        elif after_diag:
            it["sales_item_type"] = f"{_ENDO_BASE} - {grp} - TERAPI"
    return items


_GOL_PREFIX_RE = re.compile(r"^\s*(OPERASI (?:BESAR KHUSUS|BESAR|SEDANG|KECIL))\s+-\s+")
_DIGESTIF_RE = re.compile(r"^TARIF OPERASI DOKTER BEDAH DIGESTIF - (OPERASI .+)$")


def _golongan_priced(items: list[dict]) -> list[dict]:
    """Tabel bertarif yang juga menyebut golongan (Bedah Saraf "… DAN PENGGOLONGANNYA",
    Bedah Digestif) → isi field golongan; nama & tarif tetap seperti buku tarif."""
    out = []
    gol = ""
    for it in items:
        typ = it.get("sales_item_type", "")
        if typ == "TARIF OPERASI DOKTER BEDAH SARAF DAN PENGGOLONGANNYA":
            it["item_name"] = it["item_name"].strip()
            # kode romawi yang menempel ke nama ("XVIIIPemasangan Traksi Vertikal")
            m = re.match(r"^(.*? - )?((?:X{0,3})(?:IX|IV|V?I{0,3}))([A-Z][a-z].*)$", it["item_name"])
            if m and m.group(2) and not it.get("item_code"):
                it["item_code"] = m.group(2)
                it["item_name"] = (m.group(1) or "") + m.group(3)
            m = _GOL_PREFIX_RE.match(it["item_name"])
            has_price = any(isinstance(v, (int, float)) for v in (it.get("prices") or {}).values())
            if m:
                gol = m.group(1)
            elif not has_price and re.fullmatch(r"TINDAKAN LAIN", it["item_name"].strip(), re.I):
                gol = it["item_name"].strip()           # baris judul golongan "D. TINDAKAN LAIN"
                continue
            if has_price and gol:
                it["golongan"] = gol
        else:
            gol = ""
            m = _DIGESTIF_RE.match(typ)
            if m:
                it["golongan"] = m.group(1)
        out.append(it)
    return out


_SARAF = "TARIF OPERASI DOKTER BEDAH SARAF DAN PENGGOLONGANNYA"


def _saraf_bands(items: list[dict], doc) -> list[dict]:
    """Bedah Saraf hal. 116-117: pita sub-judul di tengah tabel ("1. NEOPLASMA BASIS KRANIUM",
    "2. AVM / ANEURISMA", "1. FUSI KORPUS VERTEBRA", ...) membedakan baris a./b. yang namanya
    sama ("a. Lama operasi > 4 jam"). Pita berlaku untuk baris berhuruf di bawahnya sampai baris
    bernomor berikutnya / induk romawi → disisipkan ke nama: "... - 1. NEOPLASMA BASIS
    KRANIUM - a. Lama operasi > 4 jam"."""
    by_page = collections.defaultdict(list)
    for it in items:
        if it.get("sales_item_type") == _SARAF:
            by_page[it["page"]].append(it)
    for pno, its in by_page.items():
        page = doc[pno - 1]
        mid = page.rect.width / 2
        rows = []                                   # (y, jenis, teks)
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                t = re.sub(r"\s+", " ", "".join(sp["text"] for sp in l["spans"])).strip()
                if not t:
                    continue
                x0, y0, x1, y1 = l["bbox"]
                bold = bool(l["spans"][0]["flags"] & 16)
                if bold and x0 > 150 and abs((x0 + x1) / 2 - mid) < 60 and re.match(r"^\d+\.\s", t):
                    rows.append((y0, "band", t))
                elif x0 < 62 and re.fullmatch(r"[IVXL]+|[A-E]", t):
                    rows.append((y0, "parent", t))
                elif 62 <= x0 < 240:
                    rows.append((y0, "jenis", t))
        if not any(k == "band" for _, k, _ in rows):
            continue
        rows.sort()
        ptr, band = 0, None
        for it in its:
            seg = it["item_name"].rsplit(" - ", 1)[-1].strip()
            while ptr < len(rows):
                y, kind, t = rows[ptr]
                ptr += 1
                if kind == "band":
                    band = t
                elif kind == "parent" or re.match(r"^\d+\.\s", t) and not seg.startswith(t):
                    band = None
                elif kind == "jenis" and seg.startswith(t):
                    if re.match(r"^\d+\.\s", t):
                        band = None
                    break
            else:
                raise ValueError(f"Premier bedah saraf hal. {pno}: baris {seg!r} tidak ditemukan")
            if band and re.match(r"^[a-z]\.\s", seg):
                head = it["item_name"].rsplit(" - ", 1)[0]
                it["item_name"] = f"{head} - {band} - {seg}"
    return items


def parse_pdf(pdf_path) -> list[dict]:
    pdf_path = Path(pdf_path)
    items = _fix_endoskopi(_fill_level_names(te.parse_pdf(pdf_path, make_config(pdf_path))))
    items = _golongan_priced(items)
    # halaman "PENGGOLONGAN …" (tanpa harga) → modul tersendiri, item ber-field golongan
    with fitz.open(pdf_path) as doc:
        items = _saraf_bands(items, doc)
        gol_items = premier_penggolongan.parse(doc, items[0]["hospital"] if items else "",
                                               pdf_path.name)
    gol_pages = {it["page"] for it in gol_items}
    items = [it for it in items if it["page"] not in gol_pages] + gol_items
    items.sort(key=lambda it: it["page"])               # sort stabil: urutan dalam halaman tetap
    return items


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    a = ap.parse_args()
    r = parse_pdf(Path(a.input))
    print(f"{len(r)} item")
    if a.output:
        Path(a.output).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
