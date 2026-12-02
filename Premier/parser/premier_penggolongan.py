"""
premier_penggolongan.py
=======================
Halaman "PENGGOLONGAN ..." buku tarif RS Premier Jatinegara (daftar tindakan per golongan,
TANPA harga) → item JSON dengan field ``golongan``. Tiga tata letak:

  1. Matriks — golongan sebagai kolom (KEBIDANAN, MATA, TUMOR MATA, THT, TUMOR, UMUM,
     UROLOGI):  | SEDERHANA | GOLONGAN I | … | GOLONGAN KHUSUS |, tiap sel = 1 tindakan.
     Halaman lanjutan mengulang baris judul kolom tanpa judul tabel.
  2. Daftar bernomor (VASKULER DAN ENDOVASKULER): | No. | JENIS PENYAKIT | dengan baris pita
     golongan ("SEDANG (TANPA PEMBIUSAN)", "BESAR I", …).
  3. ORTHOPEDI DAN TRAUMATOLOGI: | NO | JENIS PENYAKIT | NAMA PENYAKIT - TINDAKAN (2 kolom) |
     dengan pita "GOLONGAN KECIL" dst.; satu sel memuat beberapa tindakan bernomor
     "1. …", "2. …" (kolom kiri lalu kanan).

Item: section = judul bab ("TARIF KAMAR OPERASI & TINDAKAN BEDAH"), sales_item_type = judul
tabel (Ortopedi: + " - <jenis penyakit>"), item_code kosong, prices {}, golongan apa adanya.
"""
from __future__ import annotations

import re

import fitz

SECTION = "TARIF KAMAR OPERASI & TINDAKAN BEDAH"
_TITLE_RE = re.compile(r"^PENGGOLONGAN\s+\S")
_HEAD_RE = re.compile(r"^(SEDERHANA|GOLONGAN\b|GOL\s+KHUSUS)")


def _undouble(t: str) -> str:
    """Teks tebal yang tercetak dobel ("SSEEDDEERRHHAANNAA") → "SEDERHANA"."""
    if t and len(t) % 2 == 0 and all(t[i] == t[i + 1] for i in range(0, len(t), 2)):
        return t[::2]
    # "GGOOLLOONNGGAANN I I" → per kata
    words = t.split(" ")
    if len(words) > 1 and all(len(w) % 2 == 0 and w[::2] == w[1::2] for w in words if w):
        return " ".join(w[::2] for w in words if w)
    return t


def _clean_cell(c: str | None) -> str:
    if not c:
        return ""
    out = ""
    for ln in (x.strip() for x in c.split("\n")):
        if not ln:
            continue
        if out.endswith("-") and ln[:1].islower():
            out += ln                                   # "Salpingo-" + "ooforektomi"
        else:
            out = f"{out} {ln}" if out else ln
    return re.sub(r"\s{2,}", " ", out).strip()


def _lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            if t:
                x0, y0, x1, y1 = l["bbox"]
                out.append(dict(x0=x0, x1=x1, y0=y0, yc=(y0 + y1) / 2, t=t,
                                bold=bool(l["spans"][0]["flags"] & 16)))
    out.sort(key=lambda z: (round(z["yc"]), z["x0"]))
    return out


def _item(hospital, filename, pno, typ, name, gol):
    return dict(hospital=hospital, file=filename, page=pno, section=SECTION,
                sales_item_type=typ, item_code="", item_name=name, prices={},
                raw_price_text="", remarks="", golongan=gol)


def _is_head(c) -> bool:
    c = (c or "").replace(" ", "")
    return bool(c) and bool(re.match(r"^(SEDERHANA|GOLONGAN|GOLKHUSUS)", _undouble(c)))


def _matrix(page, pno, title, ctx, hospital, filename):
    out = []
    for tab in page.find_tables().tables:
        rows = tab.extract()
        hi = next((i for i, r in enumerate(rows) if sum(1 for c in r if _is_head(c)) >= 2), None)
        if hi is None:
            continue
        cols = {j: _undouble(c.strip()) for j, c in enumerate(rows[hi]) if c and c.strip()}
        # judul kolom yang terbaca di baris berikutnya (sel kepala setinggi 2 baris, hal. 149)
        while hi + 1 < len(rows) and any(_is_head(c) for c in rows[hi + 1]):
            hi += 1
            cols.update({j: _undouble(c.strip()) for j, c in enumerate(rows[hi]) if _is_head(c)})
        cols = dict(sorted(cols.items()))
        # judul kolom halaman lanjutan bisa tercetak dobel tak beraturan ("GGOOLLOONNGGAANN I III")
        # → pakai judul kolom halaman sebelumnya bila jumlah kolomnya sama
        prev = ctx.get("cols")
        if any(not _HEAD_RE.match(v) for v in cols.values()):
            if not prev or len(prev) != len(cols):
                raise ValueError(f"Premier penggolongan hal. {pno}: judul kolom tak terbaca {cols}")
            cols = dict(zip(cols, prev))
        ctx["cols"] = list(cols.values())
        for r in rows[hi + 1:]:
            for j, gol in cols.items():
                name = _clean_cell(r[j] if j < len(r) else "")
                if name:
                    out.append(_item(hospital, filename, pno, title, name, gol))
    return out


def _vascular(lines, pno, title, ctx, hospital, filename):
    out = []
    nums = [l for l in lines if l["x0"] < 100 and re.fullmatch(r"\d{1,3}", l["t"])]
    for l in lines:
        if l["bold"] and l["x0"] > 150 and l["t"] not in ("JENIS PENYAKIT",) \
                and not _TITLE_RE.match(l["t"]) and l["yc"] > 45:
            ctx["gol"] = l["t"]
            continue
        if l["x0"] < 110 or l["bold"] or l["yc"] > page_bottom(lines):
            continue
        if not any(abs(n["yc"] - l["yc"]) < 4 for n in nums):
            raise ValueError(f"Premier vaskuler hal. {pno}: nama tanpa nomor {l['t']!r}")
        out.append((l["yc"], _item(hospital, filename, pno, title, l["t"], ctx["gol"])))
    # urutan baca: pita golongan & baris sudah urut y
    return [it for _, it in sorted(out, key=lambda z: z[0])]


def page_bottom(lines):
    foot = [l["yc"] for l in lines if l["t"].startswith(("Buku Tarif", "Hal. "))]
    end = [l["yc"] for l in lines if re.match(r"^(Ditetapkan oleh|Catatan)", l["t"])]
    if end:
        return min(end) - 2
    return min(foot) - 20 if foot else 1e9


_ORTHO_NUM_RE = re.compile(r"^(\d{1,2})\.\s*(.*)$")


def _ortho(lines, pno, title, ctx, hospital, filename):
    """ctx: gol, jenis, no, last (item terakhir, untuk sambungan antarhalaman)."""
    out = []
    bottom = page_bottom(lines)
    body = [l for l in lines if l["yc"] < bottom and not (l["bold"] and l["t"] in (
        "NO", "JENIS PENYAKIT", "NAMA PENYAKIT - TINDAKAN"))
        and not _TITLE_RE.match(l["t"]) and not l["t"].startswith("Berlaku mulai")]
    # potong jadi baris tabel: pita golongan / baris NO+JENIS memulai baris baru
    rows: list[dict] = []
    for l in body:
        if l["bold"] and l["t"].upper().startswith("GOLONGAN"):
            rows.append(dict(gol=l["t"], no=None, jenis=None, a=[], b=[]))
            continue
        if l["x0"] < 70 and re.fullmatch(r"\d{1,2}", l["t"]):
            rows.append(dict(gol=None, no=l["t"], jenis="", a=[], b=[], y=l["yc"]))
            continue
        if not rows:
            rows.append(dict(gol=None, no=None, jenis=None, a=[], b=[]))   # sambungan
        r = rows[-1]
        if l["x0"] < 200:
            r["jenis"] = f"{r['jenis'] or ''} {l['t']}".strip()
        elif l["x0"] < 380:
            r["a"].append(l["t"])
        else:
            r["b"].append(l["t"])
    for r in rows:
        if r["gol"]:
            ctx["gol"] = r["gol"]
            continue
        cont = False
        if r["no"] is None or (r["no"] == ctx.get("no") and r["jenis"] == ctx.get("jenis")):
            cont = True                                  # baris terbelah antarhalaman
        else:
            ctx["no"], ctx["jenis"] = r["no"], r["jenis"]
        typ = f"{title} - {ctx['jenis']}"
        cur = None
        for t in r["a"] + r["b"]:
            m = _ORTHO_NUM_RE.match(t)
            if m:
                cur = _item(hospital, filename, pno, typ, m.group(2).strip(), ctx["gol"])
                out.append(cur)
            elif cur is not None:
                cur["item_name"] = _join(cur["item_name"], t)
            elif cont and ctx.get("last") is not None:
                ctx["last"]["item_name"] = _join(ctx["last"]["item_name"], t)
            else:
                cur = _item(hospital, filename, pno, typ, t, ctx["gol"])
                out.append(cur)
            if cur is not None:
                ctx["last"] = cur
    return out


def _join(a: str, b: str) -> str:
    return a + b if a.endswith("-") and b[:1].islower() else f"{a} {b}"


def parse(doc, hospital: str, filename: str) -> list[dict]:
    items: list[dict] = []
    title = None
    kind = None
    ctx: dict = {}
    for pi in range(len(doc)):
        page = doc[pi]
        pno = pi + 1
        lines = _lines(page)
        titles = [l["t"] for l in lines if l["bold"] and _TITLE_RE.match(l["t"])]
        heads = [l for l in lines if _is_head(l["t"])]
        if titles:
            title = titles[0]
            if "ORTHOPEDI" in title:
                kind = "ortho"
            elif any(l["t"] in ("No.", "JENIS PENYAKIT") for l in lines):
                kind = "vasc"
            else:
                kind = "matrix"
            ctx = {"gol": ""}
        elif kind is None:
            continue
        else:
            # halaman lanjutan: harus mengulang kepala tabel yang sama
            cont = (kind == "matrix" and heads) or \
                   (kind == "vasc" and any(l["t"] == "No." for l in lines)) or \
                   (kind == "ortho" and any(l["t"] == "NAMA PENYAKIT - TINDAKAN" for l in lines))
            if not cont:
                title = kind = None
                continue
        if kind == "matrix":
            items += _matrix(page, pno, title, ctx, hospital, filename)
        elif kind == "vasc":
            items += _vascular(lines, pno, title, ctx, hospital, filename)
        else:
            items += _ortho(lines, pno, title, ctx, hospital, filename)
    return items
