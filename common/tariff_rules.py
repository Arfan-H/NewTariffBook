"""
tariff_rules.py
===============
Aturan bersama untuk format panjang (normalized & db ready).

ATURAN 1 — tarif bukan angka → "nama item (teks harga)" dan tarif = 0, bila harga berupa:
  * persen                       : "9.5% Dari Total Tagihan", "OBSGYN FEE + 40%"
  * rentang (x sampai x)         : "575.000 s/d 975.000"
  * keterangan                   : "Sesuai kurs", "Sesuai kebutuhan", "Manual Input", ...
  Dikerjakan per kelas kamar: kelas yang berisi angka tetap memakai nama asli & angkanya,
  kelas yang berisi teks memakai "nama (teks)" dengan tarif 0.

ATURAN 2 — kategori_harga = section + " - " + sales_item_type bila keduanya berbeda;
  bagian yang berulang (sama persis, tanpa beda huruf besar/kecil) hanya ditulis sekali.
  Contoh: "OPERATING THEATRE (OT)" + "OPERATING THEATRE (OT) - UROLOGY SURGERY"
          → "OPERATING THEATRE (OT) - UROLOGY SURGERY".

Awalan penomoran ("A. ", "II.2 ", "1. ", "a. ") dihapus per bagian bila strip=True.
"""
from __future__ import annotations

import re

WS = re.compile(r"\s+")

# huruf/romawi + titik (+ angka bertingkat, titik akhir opsional): "A. ", "II.2 ", "G. 1.2 "
# angka + titik WAJIB diakhiri titik: "1. ", "2.1. " (agar "1.5 Tesla" tidak terpotong)
PREFIX_RE = re.compile(
    r"^(?:(?:[A-Za-z]|[IVX]{1,5})\.(?:\s?\d{1,3}(?:\.\d{1,3})*)?\.?"   # A.  II.2  G. 1.2
    r"|[A-Z]\d{1,2}(?:\.\d{1,2})*\."                                     # A1.  B10.  C2.1.
    r"|\d{1,3}(?:\.\d{1,3})*\.)\s+(?=\S)")                               # 1.  2.1.
# huruf penomoran di depan bagian kategori ("B. KIMIA" → B, "C1. HEPATITIS" → C)
OUTLINE_LETTER_RE = re.compile(r"^([A-Z])(?:\d{0,2})(?:\.\d{1,2})*\.\s")
KEEP_ABBR = {"PYLORI", "COLI", "AUREUS", "TUBERCULOSIS", "GONDII", "TRACHOMATIS",
             "PNEUMONIAE", "DIFFICILE", "TYPHI", "ALBICANS", "VAGINALIS", "PALLIDUM"}
NUMERIC_RE = re.compile(r"^(?:Rp\.?\s*)?[\d.,\s]+$", re.I)
DASHES = {"", "-", "–", "—"}


def clean(v) -> str:
    return WS.sub(" ", str(v or "")).strip()


def strip_prefix(text: str) -> str:
    if not text:
        return text
    m = PREFIX_RE.match(text)
    if not m:
        return text
    rest = text[m.end():]
    first = rest.split()[0].strip(",.()").upper() if rest.split() else ""
    if first in KEEP_ABBR:
        return text
    return rest.strip() or text


def strip_prefix_segments(name: str) -> str:
    """Hapus awalan di depan nama dan di depan tiap bagian setelah ' - '."""
    return " - ".join(strip_prefix(seg) for seg in name.split(" - "))


def _clean_kategori_seg(seg: str, strip: bool) -> str:
    seg = clean(seg).strip(" -–")
    if strip:
        seg = strip_prefix(seg)
        seg = re.sub(r"^\d{1,3}\s+(?=[A-Za-z])", "", seg)    # "2 MODERATE I" → "MODERATE I"
        seg = re.sub(r"^>\s*", "", seg).rstrip(" .")
    return clean(seg)


def kategori_harga(section: str, sales_item_type: str, strip: bool = False) -> str:
    sec, typ = clean(section), clean(sales_item_type)
    # section tertinggal: sub-bagian berhuruf beda dari section ("B. KIMIA" + "C1. HEPATITIS")
    ms, mt = OUTLINE_LETTER_RE.match(sec), OUTLINE_LETTER_RE.match(typ)
    if ms and mt and ms.group(1) != mt.group(1) and not re.match(r"^[IVX]+\.", typ):
        sec = ""
    parts: list[str] = []
    seen: set[str] = set()
    for whole in (sec, typ):
        if not whole:
            continue
        for seg in whole.split(" - "):
            seg = _clean_kategori_seg(seg, strip)
            key = seg.upper()
            if seg and key not in seen:
                seen.add(key)
                parts.append(seg)
    return " - ".join(parts)


def _with_text(name: str, text: str) -> str:
    text = clean(text)
    if not text or text.lower() in name.lower():
        return name
    return f"{name} ({text})"


def is_tariff_text(remarks: str) -> bool:
    """Remarks yang merupakan isi kolom harga (bukan catatan berlabel 'KOLOM: isi')."""
    r = clean(remarks)
    if not r or re.search(r"TIDAK TERBACA|NAMA DARI OCR|DISAMAKAN DGN", r.upper()):   # catatan parser
        return False
    if re.match(r"^[A-Z][A-Za-z ./]{1,30}:\s", r):     # "KAMAR OPERASI: MAJOR", "Keterangan: ..."
        return False
    return True


GOLONGAN_CLASS = "UMUM/NON-KELAS"


def item_rows(item: dict, strip: bool = False) -> tuple[list[tuple], str]:
    """Return ([(kelas, nama, tarif, catatan)], status) untuk satu item JSON.
    status: 'ok' | 'no_tariff' | 'golongan' (item daftar penggolongan tanpa tarif →
    satu baris tarif 0) | 'skip' (item tanpa kolom harga & bukan penggolongan)."""
    name = clean(item.get("item_name"))
    if strip:
        name = strip_prefix_segments(name)
    prices = item.get("prices") or {}
    raw = item.get("raw_price_text") or {}
    remarks = clean(item.get("remarks"))
    gol = clean(item.get("golongan"))
    if gol and not any(isinstance(v, (int, float)) and not isinstance(v, bool)
                       for v in prices.values()) and not any(clean(v) for v in raw.values()):
        # daftar penggolongan tindakan (tanpa tarif) → 1 baris baru tarif 0, kelas umum;
        # golongannya masuk kolom "golongan" (permintaan user)
        return [(GOLONGAN_CLASS, name, 0, "")], "golongan"
    if str(item.get("section", "")).startswith("DAFTAR GOLONGAN"):
        return [], "skip"
    rows = []
    for cls, v in prices.items():
        rt = clean(raw.get(cls))
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if v == 0 and rt and not NUMERIC_RE.match(rt) and rt not in DASHES:
                rows.append((cls, _with_text(name, rt), 0, f"tarif teks: {rt}"))   # rentang dll.
            else:
                rows.append((cls, name, int(v) if float(v).is_integer() else v, ""))
        elif rt and rt not in DASHES and not NUMERIC_RE.match(rt):
            rows.append((cls, _with_text(name, rt), 0, f"tarif teks: {rt}"))
    if not rows and is_tariff_text(remarks):
        # parser non-engine (Primaya) menaruh tarif teks di remarks
        cls = next(iter(prices), "Harga")
        rows.append((cls, _with_text(name, remarks), 0, f"tarif teks: {remarks}"))
    if not rows:
        if not prices:
            return [], "skip"
        return [], "no_tariff"
    return rows, "ok"
