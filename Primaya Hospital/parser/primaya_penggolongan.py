"""
primaya_penggolongan.py
=======================
Membaca halaman "PENGGOLONGAN OK" buku tarif Primaya (daftar tindakan operasi per
golongan, TANPA harga) menjadi item JSON dengan field tambahan ``golongan``.

Dua tata letak tabel:
  1. Per spesialis (KEBIDANAN & KANDUNGAN … PAIN INTERVENTION):
        | <golongan, sel merge vertikal> | <nama tindakan> |
     Golongan satu blok diberi warna latar yang sama (selang-seling antar blok), label
     golongan ada di tengah blok. Blok yang menyambung dari halaman sebelumnya tidak
     punya label → mewarisi golongan terakhir.
  2. ORTOPEDI:  | GOLONGAN | sub-spesialis | No | nama tindakan |
     Label golongan (tebal) ada di baris pertama bloknya; sub-spesialis (TRAUMA, SPINE,
     …) di tengah sel merge yang batasnya digambar sebagai garis horizontal.

Item: section "PENGGOLONGAN OK", sales_item_type = spesialis (Ortopedi:
"ORTOPEDI - <sub-spesialis>"), item_code kosong, prices {} dan golongan apa adanya
("Kecil", "Besar I", "KHUSUS II", …).
"""
from __future__ import annotations

import re

import fitz

SECTION = "PENGGOLONGAN OK"
_GOL_RE = re.compile(r"^(KECIL|SEDANG|BESAR|KHUSUS)(\s+I{1,3})?(?:\s+(.+))?$", re.I)


def _lines(page):
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            sp = l["spans"]
            t = "".join(s["text"] for s in sp).strip()
            if t:
                x0, y0, x1, y1 = l["bbox"]
                out.append(dict(x0=x0, x1=x1, y0=y0, y1=y1, yc=(y0 + y1) / 2, t=t,
                                bold=bool(sp[0]["flags"] & 16)))
    out.sort(key=lambda z: (z["yc"], z["x0"]))
    return out


def _fills(page):
    return [(it[1], tuple(round(v, 2) for v in dr["fill"])) for dr in page.get_drawings()
            if dr.get("fill") for it in dr["items"] if it[0] == "re" and it[1].height > 5]


def _color_at(fills, x, y):
    for r, c in reversed(fills):
        if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1:
            return c
    return None


def _hsegs(page, x0, x1, tol=3):
    """Posisi y garis/rect tipis horizontal yang membentang kira-kira dari x0 ke x1."""
    ys = set()
    for dr in page.get_drawings():
        for it in dr["items"]:
            if it[0] == "re" and it[1].height < 2.5:
                r = it[1]
                a, b, y = r.x0, r.x1, (r.y0 + r.y1) / 2
            elif it[0] == "l" and abs(it[1].y - it[2].y) < 1:
                a, b, y = min(it[1].x, it[2].x), max(it[1].x, it[2].x), it[1].y
            else:
                continue
            if a <= x0 + tol and b >= x1 - tol:
                ys.add(round(y, 1))
    return sorted(ys)


def _is_footer(ln, page_h):
    return ln["y0"] > page_h - 70


def _start_page(doc):
    for i, page in enumerate(doc):
        if any(ln["t"] == SECTION for ln in _lines(page)):
            return i
    return None


def _item(hospital, filename, page_no, typ, name, gol):
    return dict(hospital=hospital, file=filename, page=page_no, section=SECTION,
                sales_item_type=typ, item_code="", item_name=name, prices={},
                raw_price_text="", remarks="", golongan=gol)


def parse(doc, hospital: str, filename: str) -> list[dict]:
    start = _start_page(doc)
    if start is None:
        return []
    items: list[dict] = []
    spec = gol = ""
    prev_color = None
    ortho = False
    sub = ""
    for pi in range(start, len(doc)):
        page = doc[pi]
        pno = pi + 1
        H = page.rect.height
        lines = [ln for ln in _lines(page) if not _is_footer(ln, H)]
        if not ortho and any(ln["t"] == "GOLONGAN" and ln["bold"] for ln in lines) \
                and any(ln["t"] == "ORTOPEDI" for ln in lines):
            ortho, spec, gol, sub = True, "ORTOPEDI", "", ""
        if ortho:
            items += _parse_ortho_page(page, pno, lines, hospital, filename, ctx := {"gol": gol, "sub": sub})
            gol, sub = ctx["gol"], ctx["sub"]
            continue
        fills = _fills(page)
        # baris tindakan = sel kanan; baris terbungkus digabung per sel (rect isi kolom kanan)
        rows: list[dict] = []
        for ln in lines:
            if ln["t"] == SECTION:
                continue
            if ln["bold"]:
                spec = ln["t"].strip()
                prev_color = None
                continue
            if ln["x0"] < 120:
                continue
            # sel = rect isi kolom kanan tertinggi yang memuat baris (rect per-baris teks diabaikan)
            cand = [r for r, c in fills if r.x0 >= 110 and r.x0 <= ln["x0"] <= r.x1
                    and r.y0 - 1 <= ln["yc"] <= r.y1 + 1 and r.height < 80]
            cell = None
            if cand:
                r = max(cand, key=lambda z: z.height)
                cell = (round(r.y0), round(r.y1))
            if rows and cell and rows[-1]["cell"] == cell:
                rows[-1]["t"] += " " + ln["t"]
                continue
            rows.append(dict(t=ln["t"], yc=ln["yc"], cell=cell, spec=spec,
                             color=_color_at(fills, 90, ln["yc"])))
        labels = [ln for ln in lines if ln["x0"] < 120 and not ln["bold"] and _GOL_RE.match(ln["t"])]
        # blok = deretan baris dengan warna kolom golongan yang sama
        blocks: list[list[dict]] = []
        for r in rows:
            if blocks and blocks[-1][0]["color"] == r["color"] and blocks[-1][0]["spec"] == r["spec"]:
                blocks[-1].append(r)
            else:
                blocks.append([r])
        for bi, blk in enumerate(blocks):
            y0, y1 = blk[0]["yc"] - 9, blk[-1]["yc"] + 9
            labs = [l["t"] for l in labels if y0 <= l["yc"] <= y1]
            if labs:
                gol = labs[0]
            elif not (bi == 0 and blk[0]["color"] == prev_color):
                raise ValueError(f"Primaya penggolongan hal. {pno}: blok tanpa label golongan "
                                 f"({blk[0]['t']!r})")
            for r in blk:
                items.append(_item(hospital, filename, pno, r["spec"], r["t"], gol))
        if blocks:
            prev_color = blocks[-1][0]["color"]
    return items


def _parse_ortho_page(page, pno, lines, hospital, filename, ctx):
    # kolom: golongan x<105 | sub-spesialis 105–213 | No 213–237 | nama ≥237
    # Batas baris diambil dari garis kolom No. Nomor urut mulai lagi dari 1 di tiap
    # sub-spesialis (sub-spesialis tanpa tindakan ditulis "-"), jadi blok sub-spesialis
    # = deretan baris yang diawali nomor 1 / "-"; labelnya = teks sub-spesialis di dalam
    # rentang blok. Blok di awal halaman tanpa nomor 1 = lanjutan halaman sebelumnya.
    row_ys = _hsegs(page, 213, 237)

    def _span(y):
        lo = max([v for v in row_ys if v <= y + 0.5], default=None)
        hi = min([v for v in row_ys if v > y + 0.5], default=None)
        return lo, hi

    rows: dict = {}
    subs: list = []
    gols: list = []
    for ln in lines:
        if ln["t"] in ("GOLONGAN", "ORTOPEDI") or ln["yc"] < 50:
            continue
        if ln["x0"] < 105:
            m = _GOL_RE.match(ln["t"])
            if m:
                gols.append((ln["yc"], (m.group(1) + (m.group(2) or "")).upper()))
                if m.group(3):
                    subs.append([ln["yc"], ln["yc"], m.group(3).strip()])
            continue
        if ln["x0"] < 213:
            if subs and subs[-1][2].endswith(" AND") and ln["yc"] - subs[-1][1] < 16:
                subs[-1][1] = ln["yc"]
                subs[-1][2] += " " + ln["t"]
            else:
                subs.append([ln["yc"], ln["yc"], ln["t"]])
            continue
        key = _span(ln["yc"])
        r = rows.setdefault(key, dict(span=key, yc=ln["yc"], no="", name=[]))
        t = ln["t"]
        if ln["x0"] < 237:
            m = re.match(r"^(\d{1,3})(?:\s+(.*))?$", t)
            if m:
                r["no"] = m.group(1)
                t = m.group(2) or ""
            if not t:
                continue
        r["name"].append(t)
    rows_l = sorted(rows.values(), key=lambda r: r["yc"])
    for r in rows_l:
        r["name"] = " ".join(r["name"]).strip()
    # blok sub-spesialis
    blocks: list[list[dict]] = []
    for r in rows_l:
        if not blocks or r["no"] == "1" or r["name"] == "-" or blocks[-1][-1]["name"] == "-":
            blocks.append([r])
        else:
            blocks[-1].append(r)
    out = []
    for bi, blk in enumerate(blocks):
        top = blk[0]["span"][0] if blk[0]["span"][0] is not None else blk[0]["yc"] - 8
        bot = blk[-1]["span"][1] if blk[-1]["span"][1] is not None else blk[-1]["yc"] + 8
        labs = [s for s in subs if top - 1 <= (s[0] + s[1]) / 2 <= bot + 1]
        if labs:
            ctx["sub"] = labs[0][2]
            if len(labs) > 1:
                raise ValueError(f"Primaya ortopedi hal. {pno}: >1 label sub-spesialis {labs}")
        elif not (bi == 0 and blk[0]["no"] != "1"):
            raise ValueError(f"Primaya ortopedi hal. {pno}: blok tanpa label ({blk[0]})")
        for r in blk:
            for yc, g in gols:
                if yc <= r["yc"] + 8:
                    ctx["gol"] = g
            if not r["name"] or r["name"] == "-":
                continue
            out.append(_item(hospital, filename, pno, f"ORTOPEDI - {ctx['sub']}", r["name"], ctx["gol"]))
    return out
