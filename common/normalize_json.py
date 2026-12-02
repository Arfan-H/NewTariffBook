"""
normalize_json.py
=================
Normalisasi output JSON parser (format lebar: satu kolom per kelas kamar) menjadi
format panjang — aturan SAMA dengan normalize_tarifUpdate3.py:

    service_code | kategori_harga | nama_layanan | golongan | kelas_kamar | tarif

  1. Semua kolom harga (prices) dianggap kelas harga; nama kolom = label header PDF.
  2. Sel "-" / kosong di-skip.
  3. Sel teks/kode non-angka di-skip (dianggap tidak ada tarif).
  4. Jika SEMUA kelas harga satu item tidak punya tarif → 1 baris saja:
     kelas_kamar = "Harga", tarif = 0, nama_layanan + " [NO TARIFF]"
     (tidak ditambah bila nama sudah mengandung "NO TARIF"/"NO TARIFF").
  5. Angka 0 asli di sumber = tarif valid.

Bedanya: dibaca langsung dari JSON (bukan dari Excel lebar), sehingga baris
pemisah section di Excel tidak ikut menjadi baris [NO TARIFF] kosong.

kategori_harga = section + " - " + sales_item_type (bagian berulang ditulis sekali).
Tarif persen / rentang / keterangan → "nama (teks)" dengan tarif 0 (lihat tariff_rules.py).
Kolom golongan (permintaan user): item dari halaman penggolongan operasi (daftar
tindakan per golongan, tanpa tarif) → 1 baris, kelas_kamar "UMUM/NON-KELAS", tarif 0,
golongan = label golongan apa adanya ("Kecil", "GOLONGAN II", "SPECIAL I", …). Baris tarif
yang tabelnya menyebut golongan (Premier Bedah Saraf / Digestif) tetap bertarif dan ikut
diisi golongannya. Baris tarif lain: golongan kosong.

Pemakaian:
    python normalize_json.py input.json [-o output.xlsx]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

NO_TARIFF_TAG = "[NO TARIFF]"
NO_TARIFF_CLASS = "Harga"
NO_TARIFF_PATTERN = re.compile(r"no\s*tarif", re.IGNORECASE)
OUT_HEADERS = ["service_code", "kategori_harga", "nama_layanan", "golongan", "kelas_kamar", "tarif"]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import tariff_rules as tr  # noqa: E402

ILLEGAL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(v) -> str:
    return ILLEGAL_CHARS_RE.sub("", str(v or "")).strip()


def normalize_items(items: list[dict]) -> tuple[list[list], dict]:
    stats = {"items": 0, "no_tariff_rows": 0, "rows": 0, "skipped_no_cols": 0, "text_tariff_rows": 0,
             "golongan_rows": 0}
    out: list[list] = []
    items, renamed = tr.disambiguate(items)
    stats["nama_dibedakan"] = len(renamed)
    for it in items:
        name = _clean(it.get("item_name"))
        if not name and not _clean(it.get("item_code")):
            continue
        rows, status = tr.item_rows(it)
        if status == "skip":
            stats["skipped_no_cols"] += 1
            continue
        stats["items"] += 1
        kategori = tr.kategori_harga(it.get("section"), it.get("sales_item_type"))
        gol = _clean(it.get("golongan"))
        kode = tr.service_code(it)
        if status == "no_tariff":
            nm = name if NO_TARIFF_PATTERN.search(name) else f"{name} {NO_TARIFF_TAG}".strip()
            out.append([kode, kategori, nm, gol, NO_TARIFF_CLASS, 0])
            stats["no_tariff_rows"] += 1
            continue
        if status == "golongan":
            stats["golongan_rows"] += 1
        for cls, nm, tarif, cat in rows:
            out.append([kode, kategori, _clean(nm), gol, _clean(cls), tarif])
            if cat:
                stats["text_tariff_rows"] += 1
    stats["rows"] = len(out)
    return out, stats


def write_xlsx(rows: list[list], dst: Path):
    wb = Workbook()
    ws = wb.active
    ws.title = "normalized"
    font = Font(name="Arial", size=10)
    bold = Font(name="Arial", size=10, bold=True)
    ws.append(OUT_HEADERS)
    for c in ws[1]:
        c.font = bold
        c.alignment = Alignment(horizontal="left")
    for r in rows:
        ws.append(r)
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = font
        row[5].number_format = "#,##0"
    for i, w in enumerate([16, 45, 60, 24, 18, 14], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{ws.max_row}"
    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)


def normalize_file(src: Path, dst: Path | None = None) -> dict:
    items = json.loads(Path(src).read_text(encoding="utf-8"))
    rows, stats = normalize_items(items)
    dst = dst or Path(src).with_name(Path(src).stem + "_normalized.xlsx")
    write_xlsx(rows, dst)
    stats["output"] = str(dst)
    return stats


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    a = ap.parse_args()
    print(normalize_file(Path(a.input), Path(a.output) if a.output else None))
