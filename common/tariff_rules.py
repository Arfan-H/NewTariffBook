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
    if not r or re.search(r"TIDAK TERBACA|NAMA DARI OCR|DISAMAKAN DGN|NAMA MENGIKUTI|PEMBEDA", r.upper()):   # catatan parser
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


# ── service_code (kode item) ────────────────────────────────────────────────────────────
_SEQ_RE = re.compile(r"^(\d{1,4}|[IVXLC]+|[A-Za-z])\.?$")


def service_code(item: dict) -> str:
    """Kode item buku tarif untuk kolom service_code. Nomor urut (Premier '24', 'XII',
    nomor di daftar golongan Mayapada/Premier) bukan kode → kosong (arahan user)."""
    c = clean(item.get("item_code")).lstrip("'")
    return "" if not c or _SEQ_RE.match(c) else c


# ── pembeda nama untuk konflik tarif (arahan user) ───────────────────────────────────────
def disambiguate(items: list[dict], kelas_fn=None) -> tuple[list[dict], list[str]]:
    """Item berbeda yang di file db ready jatuh ke kunci yang sama (kategori + nama + golongan
    + kelas_kamar) dengan tarif berbeda → nama diberi pembeda (arahan user):
      - semua item di kelompok itu punya kode item unik (bukan nomor urut) → "nama - <kode>"
        (Primaya DS113 / DS626, Eka S430800201 / A / B);
      - tidak ada pembeda → "nama - duplikat 1", "nama - duplikat 2", ... (urutan PDF).
    Penanda yang terlihat di PDF (judul/pita sub-tabel, kolom KAMAR OPERASI) sudah dipakai
    parser sebelum langkah ini. Return (salinan item, log perubahan)."""
    if kelas_fn is None:
        import db_ready                                       # noqa: E402 (mapping kelas db ready)
        kelas_fn = db_ready.pl.normalize_kelas
    groups: dict = {}
    for i, it in enumerate(items):
        rows, status = item_rows(it, strip=True)
        if status not in ("ok", "golongan"):
            continue
        kat = kategori_harga(it.get("section"), it.get("sales_item_type"), strip=True).upper()
        gol = clean(it.get("golongan")).casefold()
        for cls, nm, tarif, _ in rows:
            k = (clean(kat), clean(nm).casefold(), gol, kelas_fn(cls))
            groups.setdefault(k, {}).setdefault(i, set()).add(tarif)
    bad: dict = {}                                            # (kat, nama, gol) → {idx}
    for (kat, nm, gol, _), per in groups.items():
        if len(per) > 1 and len({t for ts in per.values() for t in ts}) > 1:
            bad.setdefault((kat, nm, gol), set()).update(per)
    if not bad:
        return items, []
    # satu item bisa masuk >1 kelompok (nama tarif teks per kelas) → kelompok per item gabung
    out = list(items)
    log = []
    done: set = set()
    for key, idx in sorted(bad.items(), key=lambda kv: min(kv[1])):
        idx = sorted(i for i in idx if i not in done)
        if len(idx) < 2:
            continue
        codes = [service_code(items[i]) for i in idx]
        use_code = all(codes) and len(set(codes)) == len(codes)
        for n, i in enumerate(idx, start=1):
            it = dict(items[i])
            suf = codes[n - 1] if use_code else f"duplikat {n}"
            it["item_name"] = f"{clean(it.get('item_name'))} - {suf}"
            out[i] = it
            done.add(i)
            log.append(f"hal. {it.get('page')} {it['item_name']}")
    return out, log
