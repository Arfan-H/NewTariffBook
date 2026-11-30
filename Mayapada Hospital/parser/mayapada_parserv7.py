"""
mayapada_parserv7.py
====================
Parser Buku Tarif Mayapada Hospital berbasis common/tariff_engine.py.
Diuji pada:
  - "2026_Mayapada Hospital Bandung.pdf"  (124 hal., kolom NO | KODE | ITEM NAME | kelas)
  - "2026_Mayapada Hospital Surabaya.pdf" (123 hal., kolom No | ITEM NAME | kelas)

Kenapa v7: v6 (template Jakarta Timur/Lebak Bulus) pada PDF Bandung salah membaca kolom
NO/KODE (NO masuk item_code, KODE jadi kolom harga "KODE"), banyak baris terlewat, dan
halaman PENGGOLONGAN 2 kolom dibaca sebagai tabel harga (NO → harga).

Skema output SAMA dengan v6:
    hospital, file, page, section, item_code, item_name, sales_item_type, golongan,
    prices, raw_price_text, remarks

KEPUTUSAN DESAIN (mengikuti v1-v6)
----------------------------------
1. hospital = nama file tanpa prefix tahun ("Mayapada Hospital Bandung").
2. section = baris judul pertama halaman ("OP / IP PROCEDURE", "LABORATORY", "EQUIPMENT").
3. sales_item_type = baris grup bold terakhir di dalam tabel ("INTENSIVE",
   "General Practitioners (GP)"); bila tidak ada → sub-judul tabel/halaman
   ("GENERAL SURGERY", "OPERATING THEATRE (OT)"); bila tidak ada → section.
4. item_code = kolom KODE (Bandung, 13 digit, apostrof di depan dibuang); kosong → No.
5. Kolom harga = label header apa adanya, kecuali OPD+GENERAL (2 baris, urutan mana pun)
   diseragamkan "OPD / GENERAL" (konvensi v1). "-" → None.
6. Induk bernomor tanpa harga + sub-baris → "<INDUK> - <SUB-BARIS>" (konvensi v1-4).
7. Daftar golongan (halaman tanpa harga: "PENGGOLONGAN ...", "Minor / Moderate / ..."):
   section = "DAFTAR GOLONGAN TINDAKAN OPERASI", golongan = label golongan ("MINOR I",
   "SPECIAL III", "Moderate"), sales_item_type = judul halaman, prices = {}.
   Halaman 2 kolom (Bandung) dibaca per kolom kiri lalu kanan.
"""
import collections
import json
import re
import sys
from pathlib import Path

import fitz

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
import tariff_engine as te  # noqa: E402

CLASS_RE = re.compile(r"\b(OPD|ODC|GENERAL|SUPERIOR|DELUXE|EXECUTIVE|JR\.?|SUITE|P\.|PRES\.?|"
                      r"TARIF\w*|Tarif\w*|PRICE|ICU|ICCU|HCU|NICU|PICU|IMC|REGULAR|VIP|GP|"
                      r"Specialist|KELAS|CLASS)\b", re.I)
GOL_RE = re.compile(r"^(MINOR|MODERATE|MAJOR|SPECIAL|SPESIAL|KECIL|SEDANG|BESAR|KHUSUS|"
                    r"GOLONGAN)\b(\s+[IVX0-9]+[AB]?)?", re.I)


def hospital_name(pdf_path: Path) -> str:
    return re.sub(r"^\d{4}[_ ]", "", pdf_path.stem).strip()


def _flag_unreadable(rec):
    """Font PDF tanpa ToUnicode → teks nama tidak terbaca (butuh OCR, di luar cakupan v7)."""
    if re.search(r"[^\x20-\x7e\u00a0-\u00ff\u2010-\u2027\u2264\u2265\u03b2]", rec["item_name"]) \
            or re.search(r"[\^;]{1}[A-Z]", rec["item_name"]):
        rec["remarks"] = "; ".join(x for x in (rec.get("remarks", ""),
                                   "NAMA TIDAK TERBACA (font PDF tanpa ToUnicode, perlu OCR)") if x)
    return rec


def _post(rec):
    # "GENERAL OPD" / "OPD GENERAL" / "OPD / GENERAL" → "OPD / GENERAL"
    def fix(lab):
        u = lab.upper()
        if "OPD" in u and "GENERAL" in u and "ODC" not in u:
            return "OPD / GENERAL"
        return lab
    rec["prices"] = {fix(k): v for k, v in rec["prices"].items()}
    rec["raw_price_text"] = {fix(k): v for k, v in rec["raw_price_text"].items()}
    # tabel menu kafetaria "NO | KATEGORI | KODE | NAMA MENU | TARIF" (hal. 120-121):
    # "BURGERS 0804110060001 Beef Burgers ..." → tipe = kategori, kode, nama
    m = re.match(r"^(?:\d{1,4}\s+)?([A-Za-z][A-Za-z &/,.-]*?)\s+'?(\d{10,15})\s+(.+)$", rec["item_name"])
    if m and len(rec["item_code"]) < 6:
        rec["sales_item_type"], rec["item_code"], rec["item_name"] = m.group(1), m.group(2), m.group(3)
    # "<No> <KODE><NAMA>" menempel tanpa spasi di PDF (Lab hal. 100-105:
    # "267 DH202314030001HPSA ...") → pisahkan nomor, kode, nama
    # kode terpisah spasi di PDF ("DH 240418003 PERIPHERAL ...")
    m = re.match(r"^([A-Z]{1,4})\s(\d{6,14})\s+(\S.*)$", rec["item_name"])
    if m and not rec["item_code"].strip():
        rec["item_code"], rec["item_name"] = m.group(1) + m.group(2), m.group(3)
    m = re.match(r"^(?:\d{1,4}\s+)?'?([A-Z]{0,4}\d{10,14})\s*([A-Za-z(].*)$", rec["item_name"])
    if m and not rec["item_code"]:
        rec["item_code"], rec["item_name"] = m.group(1), m.group(2)
    if not rec["sales_item_type"]:
        rec["sales_item_type"] = rec["section"]
    _flag_unreadable(rec)
    rec["golongan"] = ""
    # urutan field seperti v6
    keys = ["hospital", "file", "page", "section", "item_code", "item_name", "sales_item_type",
            "golongan", "prices", "raw_price_text", "remarks"]
    return {k: rec.get(k, "") for k in keys}


def _section_hook(page_no, lines, st):
    # judul pertama halaman (bold, di atas) = section
    for ln in lines[:2]:
        t = te._norm(ln.text)
        if ln.bold and ln.cy < 140 and not te.is_price_tok(t) and len(t) < 70 \
                and not re.match(r"^(NO|No)\b", t):
            return t
    return None


def make_config(pdf_path: Path) -> te.Config:
    return te.Config(
        hospital=hospital_name(pdf_path),
        class_re=CLASS_RE,
        name_label_re=re.compile(r"^(ITEM\s*NAME|PROCEDURE\s*NAME|DESKRIPSI|DESCRIPTION|"
                                 r"ORDER\s+ITEM\s+NAME|NAMA\b.*|NEMA\b.*|NAMA IETM)$", re.I),
        code_label_re=re.compile(r"^(KODE|CODE|Code)$", re.I),
        seq_label_re=re.compile(r"^(NO\.?|No\.?)$"),
        text_col_re=re.compile(r"^(KET\.?|KETERANGAN|NOTE|DESCRIPTION|Keterangan|KM|KATEGORI)$", re.I),
        type_col_re=re.compile(r"^KATEGORI$", re.I),
        mode="seq",
        code_re=re.compile(r"^(?P<code>'?(?:\d{10,15}|[A-Z]{1,4}\d{6,12}))(?=\s|$)"),
        seq_re=re.compile(r"^\d{1,4}\.?$"),
        valign="center",
        tight=1.45,
        skip_line_res=[re.compile(r"^(CATATAN|NOTE)\s*:?$", re.I),
                       re.compile(r"^\d{4}\s+\d{1,3}$"),
                       re.compile(r"^REV\d+-\d{4}(\s+\d{1,3})?$", re.I)],
        stop_res=[re.compile(r"^(CATATAN|Catatan)\s*:", re.I)],
        section_hook=_section_hook,
        title_min_size=99,
        group_needs_bold=False,
        dash_rows_are_groups=True,
        header_gap=0.6,
        text_clip=False,   # teks melewati batas sel Excel tetap utuh
        split_glued_price=True,
        postprocess=_post,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Daftar golongan
# ─────────────────────────────────────────────────────────────────────────────
def _is_golongan_page(lines) -> bool:
    txt = " ".join(l.text for l in lines[:6])
    if re.search(r"PENGGOLONGAN", txt, re.I):
        return True
    n_price = sum(1 for l in lines for t in l.toks if te.PRICE_SEP_RE.match(t.text))
    n_gol = sum(1 for l in lines if GOL_RE.match(te._norm(l.text)))
    n_seq = sum(1 for l in lines if l.toks and re.fullmatch(r"\d{1,3}", l.toks[0].text))
    return n_price == 0 and n_gol >= 1 and n_seq >= 5


def _parse_golongan_page(page, page_no, cfg, st, filename) -> list[dict]:
    toks = te.extract_tokens(page, cfg)
    lines = [l for l in te.group_lines(toks) if l.text.strip()]
    if not lines:
        return []
    # judul halaman
    title_lines = []
    for l in lines[:3]:
        t = te._norm(l.text)
        if l.bold and not re.match(r"^(NO|No)\b", t) and not GOL_RE.match(t) \
                and not re.match(r"^\d", t):
            title_lines.append(t)
        else:
            break
    title = " - ".join(title_lines[-2:]) if title_lines else st.extra.get("gol_title", "")
    if title_lines:
        st.extra["gol_title"] = title
    # kolom kiri/kanan: posisi label "NO" kedua
    no_x = sorted({round(t.x0) for l in lines for t in l.toks if t.text in ("NO", "No")})
    splits = []
    if len(no_x) >= 2 and no_x[-1] - no_x[0] > 150:
        splits = [no_x[-1] - 5]
    bounds = [(-1, splits[0]), (splits[0], 1e9)] if splits else [(-1, 1e9)]
    out = []
    for (bx0, bx1) in bounds:
        sub = []
        for l in lines:
            tk = [t for t in l.toks if bx0 <= t.x0 < bx1]
            if tk:
                sub.append(te.Line(tk))
        gol = st.extra.get("gol_label", "")
        items = []
        for l in sub:
            t = te._norm(l.text)
            if t in title_lines or re.search(r"PENGGOLONGAN", t, re.I):
                continue
            # header "NO KODE SPECIAL III" → label golongan
            m = re.match(r"^(NO|No)\s+(KODE\s+)?(.+)$", t)
            if m and GOL_RE.match(m.group(3)):
                gol = m.group(3).strip("() ")
                continue
            if GOL_RE.match(t) and len(t) < 30 and t.count("(") == t.count(")"):
                gol = t.strip("() ")
                continue
            first = l.toks[0].text
            if re.fullmatch(r"\d{1,3}", first):
                rest = l.toks[1:]
                code = ""
                if rest and re.fullmatch(r"'?\d{10,15}", rest[0].text):
                    code = rest[0].text.lstrip("'")
                    rest = rest[1:]
                items.append({"seq": first, "code": code, "cy": l.cy,
                              "name": [(l.cy, te._norm(" ".join(x.text for x in rest)))],
                              "gol": gol, "size": l.size})
            else:
                items.append({"text": t, "cy": l.cy, "size": l.size})
        # sambung baris teks ke item bernomor terdekat (nama wrap di atas/bawah nomor)
        anchors = [it for it in items if "seq" in it]
        for it in items:
            if "seq" in it or not anchors:
                continue
            a = min(anchors, key=lambda a: abs(a["cy"] - it["cy"]))
            if abs(a["cy"] - it["cy"]) <= 2.2 * it["size"]:
                a["name"].append((it["cy"], it["text"]))
            elif not it["text"].endswith(":"):
                pass
        for a in anchors:
            name = te._norm(" ".join(n for _, n in sorted(a["name"]) if n))
            out.append(_flag_unreadable({
                "hospital": cfg.hospital, "file": filename, "page": page_no,
                "section": "DAFTAR GOLONGAN TINDAKAN OPERASI",
                "item_code": a["code"] or a["seq"], "item_name": name,
                "sales_item_type": title, "golongan": a["gol"],
                "prices": {}, "raw_price_text": {}, "remarks": "",
            }))
        if anchors:
            st.extra["gol_label"] = anchors[-1]["gol"]
    return out


TOTAL_RE = re.compile(r"^(TOTAL|TOTAL BIAYA|SUB\s?TOTAL|GRAND TOTAL)$", re.I)


_ROLE_SUFFIX_RE = re.compile(r"(?i)\s+(dokter\s+(operator|anest\w*)|equipment|operator|anest\w*)$")


def _name_totals(items: list[dict]) -> list[dict]:
    """Baris "TOTAL" tanpa kode di blok paket (Cath Lab hal. 27, Broncos-Endos hal. 22-25)
    → "<nama blok> - TOTAL" agar tidak menjadi nama generik "TOTAL".
    Nama blok = item pertama blok; bila item pertama sama di banyak blok (mis. "Endoscopy
    Room" di tiap paket endoskopi) dipakai item pertama yang unik, tanpa akhiran peran
    ("COLONOSCOPY Dokter Operator" → "COLONOSCOPY", paket ESWL → "ESWL 1")."""
    blocks = []          # (section, [item...], total_rec)
    cur, sec = [], None
    for rec in items:
        if rec["section"] != sec:
            cur, sec = [], rec["section"]
        if not rec["prices"]:
            continue
        nm = rec["item_name"].strip()
        if TOTAL_RE.match(nm.split(" - ")[-1].strip()):
            # "MINOR - TOTAL" (sudah berawalan induk bernomor) = penutup blok, namanya tetap
            if cur and TOTAL_RE.match(nm):
                blocks.append((sec, cur, rec))
            cur = []
        else:
            cur.append(rec)
    member = collections.Counter((sec, r["item_name"].strip().upper()) for sec, blk, _ in blocks for r in blk)
    for sec, blk, tot in blocks:
        name = blk[0]["item_name"].strip()
        if member[(sec, name.upper())] > 1:
            # item pertama bukan pembeda paket → item pertama yang unik di section ini
            uniq = [r["item_name"].strip() for r in blk if member[(sec, r["item_name"].strip().upper())] == 1]
            if uniq:
                name = _ROLE_SUFFIX_RE.sub("", uniq[0]) or uniq[0]
        tot["item_name"] = f"{name} - {tot['item_name'].strip()}"
        tot["_block"] = name
    # komponen generik paket ("OT ROOM" di tiap paket Pain Clinic, tarif berbeda per paket)
    # → "<nama blok> - OT ROOM" agar tidak bentrok antar paket
    prices_by = collections.defaultdict(set)
    for sec, blk, _ in blocks:
        for r in blk[1:]:
            prices_by[(sec, r["item_name"].strip().upper())].add(tuple(sorted(r["prices"].items())))
    for sec, blk, tot in blocks:
        for r in blk[1:]:
            if len(prices_by[(sec, r["item_name"].strip().upper())]) > 1 \
                    and not r["item_name"].upper().startswith(tot["_block"].upper()):
                r["item_name"] = f"{tot['_block']} - {r['item_name'].strip()}"
        tot.pop("_block", None)
    return items


def parse_pdf(pdf_path) -> list[dict]:
    pdf_path = Path(pdf_path)
    cfg = make_config(pdf_path)
    doc = fitz.open(str(pdf_path))
    # PDF dengan kolom KODE di tiap baris (Bandung): KODE = penanda awal item. Nomor urut
    # dicetak di tengah blok induk (hal. 27 Cath Lab) dan bisa sejajar dengan harga baris
    # lain, jadi nomor urut saja tidak dijadikan awal item.
    n_code = sum(1 for pi in range(min(12, len(doc)))
                 for w in doc[pi].get_text("words") if re.fullmatch(r"'?\d{13}", w[4]))
    # (blok paket: baris "TOTAL" tanpa kode diberi nama item pertama blok, lihat _name_totals)
    if n_code > 100:
        cfg.mode = "code"
        cfg.seq_is_anchor = False
        cfg.seq_row_is_parent = True
        cfg.seq_parent_re = re.compile(r"^(MINOR|MODERATE|MAJOR|SPECIAL|SPESIAL|SC\b|KECIL|SEDANG|"
                                       r"BESAR|KHUSUS|GOLONGAN)", re.I)
    st = te.State()
    out = []
    started = False
    for pi in range(len(doc)):
        page = doc[pi]
        lines = te.group_lines(te.extract_tokens(page, cfg))
        head = " ".join(l.text for l in lines[:3])
        if re.search(r"DAFTAR ISI", head, re.I) or not lines:
            continue
        # bab ketentuan (aturan tarif bedah, deposit, dll.) bukan tabel tarif (konvensi v4)
        if re.search(r"\bKETENTUAN\b", head, re.I):
            continue
        if not started:
            # halaman sebelum tabel pertama (sampul, kata pengantar) dilewati
            if not any(te.header_score(l, cfg) >= 4 for l in lines):
                continue
            started = True
        if _is_golongan_page(lines):
            out.extend(_parse_golongan_page(page, pi + 1, cfg, st, pdf_path.name))
            continue
        out.extend(te.parse_page(page, pi + 1, cfg, st, pdf_path.name))
    doc.close()
    return _name_totals(out)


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
