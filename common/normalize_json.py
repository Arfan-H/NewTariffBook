"""
normalize_json.py
=================
Normalisasi output JSON parser (format lebar: satu kolom per kelas kamar) menjadi
format panjang — aturan SAMA dengan normalize_tarifUpdate3.py:

    kategori_harga | nama_layanan | kelas_kamar | tarif

  1. Semua kolom harga (prices) dianggap kelas harga; nama kolom = label header PDF.
  2. Sel "-" / kosong di-skip.
  3. Sel teks/kode non-angka di-skip (dianggap tidak ada tarif).
  4. Jika SEMUA kelas harga satu item tidak punya tarif → 1 baris saja:
     kelas_kamar = "Harga", tarif = 0, nama_layanan + " [NO TARIFF]"
     (tidak ditambah bila nama sudah mengandung "NO TARIF"/"NO TARIFF").
  5. Angka 0 asli di sumber = tarif valid.

Bedanya: dibaca langsung dari JSON (bukan dari Excel lebar), sehingga baris
pemisah section di Excel tidak ikut menjadi baris [NO TARIFF] kosong.

kategori_harga = section; bila section kosong → sales_item_type.
Item tanpa kolom harga sama sekali (prices = {}, mis. daftar golongan tindakan
Mayapada) tidak dimasukkan (bukan baris tarif).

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
OUT_HEADERS = ["kategori_harga", "nama_layanan", "kelas_kamar", "tarif"]
ILLEGAL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(v) -> str:
    return ILLEGAL_CHARS_RE.sub("", str(v or "")).strip()


def normalize_items(items: list[dict]) -> tuple[list[list], dict]:
    stats = {"items": 0, "no_tariff_rows": 0, "rows": 0, "skipped_no_cols": 0}
    out: list[list] = []
    for it in items:
        prices = it.get("prices") or {}
        name = _clean(it.get("item_name"))
        if not name and not _clean(it.get("item_code")):
            continue
        if not prices:
            stats["skipped_no_cols"] += 1
            continue
        stats["items"] += 1
        kategori = _clean(it.get("section")) or _clean(it.get("sales_item_type"))
        vals = []
        for cls, v in prices.items():
            if isinstance(v, bool) or v is None:
                vals.append((cls, None))
            elif isinstance(v, (int, float)):
                vals.append((cls, int(v) if float(v).is_integer() else v))
            else:
                vals.append((cls, None))
        if all(t is None for _, t in vals):
            nm = name if NO_TARIFF_PATTERN.search(name) else f"{name} {NO_TARIFF_TAG}".strip()
            out.append([kategori, nm, NO_TARIFF_CLASS, 0])
            stats["no_tariff_rows"] += 1
            continue
        for cls, t in vals:
            if t is not None:
                out.append([kategori, name, _clean(cls), t])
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
        row[3].number_format = "#,##0"
    for i, w in enumerate([45, 60, 18, 14], start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:D{ws.max_row}"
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
