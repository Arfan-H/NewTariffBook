"""
convert_primaya_to_xlsx.py
==========================
Konversi primaya_tariffv8.json → primaya_tariff.xlsx

Penyesuaian dari script Siloam:
  - PRICE_ORDER disesuaikan dengan kolom harga Primaya
    (tahun "2026", kelas kamar "I"/"II"/"III", dll.)
  - safe_sheet_name menghapus prefix "Primaya Hospital", "Primaya Evasari", dst.
  - raw_price_text diabaikan (tidak ditampilkan)
  - Baris tanpa item_name dan item_code dilewati (baris kosong/junk)
"""

import json
import re
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── Path ──────────────────────────────────────────────
INPUT_JSON = Path(r"output\primaya_tariffv29.json")

OUTPUT_XLSX = Path(r"output_excel") / INPUT_JSON.with_suffix(".xlsx").name
OUTPUT_XLSX.parent.mkdir(parents=True, exist_ok=True)

# ── Urutan kolom harga Primaya ────────────────────────
# Kolom yang diketahui dari dataset:
#   "2026"  → tarif tunggal (satu harga per item)
#   "TARIF" → tarif tunggal (alternatif)
#   "RJ"    → Rawat Jalan
#   "I"/"II"/"III"   → kelas kamar
#   "DELUXE", "SUITE", "PRESIDENT SUITE"
#   "I,ICU,ICCU,HCU,NICU,PERINA,ISOLASI" → bundle kelas khusus
PRICE_ORDER = [
    "2026",
    "TARIF",
    "RJ",
    "III, ODC",
    "II",
    "I,ICU,ICCU,HCU,NICU,PICU,PERINA,ISOLASI",
    "I",
    "DELUXE",
    "SUITE",
    "PRESIDENT SUITE",
    
]

# ── Style constants ───────────────────────────────────
HDR_FILL   = PatternFill("solid", fgColor="7B2D8B")   # ungu Primaya
HDR_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SECT_FILL  = PatternFill("solid", fgColor="EDE0F0")
SECT_FONT  = Font(name="Arial", bold=True, size=9, color="7B2D8B")
DATA_FONT  = Font(name="Arial", size=9)
PRICE_FONT = Font(name="Arial", size=9)
ALT_FILL   = PatternFill("solid", fgColor="F8F3FB")
NO_FILL    = PatternFill("none")
BORDER     = Border(bottom=Side(style="thin", color="E0E0E0"))
HDR_BORDER = Border(bottom=Side(style="medium", color="7B2D8B"))

PRICE_FORMAT = '#,##0'
NULL_TEXT    = "-"

# ─────────────────────────────────────────────────────
def load_data():
    with open(INPUT_JSON, encoding="utf-8") as f:
        return json.load(f)

def is_empty_row(item: dict) -> bool:
    """Lewati baris yang tidak punya item_name dan item_code (baris junk/kosong)."""
    return not item.get("item_code", "").strip() and not item.get("item_name", "").strip()

def group_by_hospital(data):
    hospitals = {}
    for item in data:
        if is_empty_row(item):
            continue
        h = item["hospital"]
        hospitals.setdefault(h, []).append(item)
    return hospitals

def get_price_cols_for_hospital(items):
    present = set()
    for item in items:
        present.update(item.get("prices", {}).keys())
    ordered = [c for c in PRICE_ORDER if c in present]
    extras  = sorted(present - set(PRICE_ORDER))
    return ordered + extras

def safe_sheet_name(name: str) -> str:
    """Excel sheet name: maks 31 karakter, tanpa karakter terlarang."""
    forbidden = r'[]:*?/\\'
    clean = re.sub(f"[{re.escape(forbidden)}]", " ", name).strip()
    # Hapus berbagai prefix nama RS Primaya
    for prefix in [
        "Primaya Evasari Hospital",
        "Primaya Hospital ",
        "Primaya ",
        "UKRIDA ",
    ]:
        if clean.startswith(prefix):
            clean = clean[len(prefix):]
            break
    # Jika nama masih kosong setelah strip prefix, pakai nama asli (dipotong)
    if not clean.strip():
        clean = name
    return clean.strip()[:31]

def set_col_width(ws, col_idx, value_len, min_w=8, max_w=40):
    letter  = get_column_letter(col_idx)
    current = ws.column_dimensions[letter].width
    new_w   = min(max_w, max(min_w, value_len + 2))
    if new_w > current:
        ws.column_dimensions[letter].width = new_w

def write_hospital_sheet(wb, hospital_name, items):
    sheet_name = safe_sheet_name(hospital_name)
    ws = wb.create_sheet(title=sheet_name)

    price_cols = get_price_cols_for_hospital(items)

    # Kolom: No. | File | Page | Section | Item Code | Item Name | Sales Item Type | [harga…] | Remarks
    meta_cols = ["No.", "File", "Page", "Section", "Item Code", "Item Name", "Sales Item Type"]
    # kolom Golongan (halaman PENGGOLONGAN OK) hanya bila ada item ber-golongan
    has_gol = any(str(i.get("golongan", "")).strip() for i in items)
    if has_gol:
        meta_cols.append("Golongan")
    all_cols  = meta_cols + price_cols + ["Remarks"]
    n_cols    = len(all_cols)

    # ── Header ──
    ws.row_dimensions[1].height = 28
    for ci, col_name in enumerate(all_cols, start=1):
        cell = ws.cell(row=1, column=ci, value=col_name)
        cell.font      = HDR_FONT
        cell.fill      = HDR_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = HDR_BORDER
        set_col_width(ws, ci, len(col_name))

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(n_cols)}1"

    # ── Data rows ──
    prev_section = None
    row_num = 2
    item_no = 0

    for item in items:
        section = item.get("section", "")
        prices  = item.get("prices", {})

        # Section separator
        if section and section != prev_section:
            ws.row_dimensions[row_num].height = 16
            cell = ws.cell(row=row_num, column=1, value=section)
            cell.font      = SECT_FONT
            cell.fill      = SECT_FILL
            cell.alignment = Alignment(horizontal="left", vertical="center")
            ws.merge_cells(
                start_row=row_num, start_column=1,
                end_row=row_num,   end_column=n_cols
            )
            row_num += 1
            prev_section = section

        item_no += 1
        is_alt   = (item_no % 2 == 0)
        row_fill = ALT_FILL if is_alt else NO_FILL
        ws.row_dimensions[row_num].height = 15

        meta_values = [
            item_no,
            item.get("file", ""),
            item.get("page", ""),
            section,
            item.get("item_code", ""),
            item.get("item_name", ""),
            item.get("sales_item_type", ""),
        ] + ([item.get("golongan", "")] if has_gol else [])
        for ci, val in enumerate(meta_values, start=1):
            cell = ws.cell(row=row_num, column=ci, value=val)
            cell.font   = DATA_FONT
            cell.fill   = row_fill
            cell.border = BORDER
            wrap = (ci == 6)
            cell.alignment = Alignment(vertical="center", wrap_text=wrap)
            if ci == 3:   # Page → rata tengah
                cell.alignment = Alignment(horizontal="center", vertical="center")
            if ci == 6:
                set_col_width(ws, ci, min(len(str(val)), 45))
            else:
                set_col_width(ws, ci, len(str(val)))

        # Price columns
        price_start = len(meta_cols) + 1
        for pi, pcol in enumerate(price_cols, start=price_start):
            val = prices.get(pcol)
            if val is None:
                cell = ws.cell(row=row_num, column=pi, value=NULL_TEXT)
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell = ws.cell(row=row_num, column=pi, value=val)
                cell.number_format = PRICE_FORMAT
                cell.alignment     = Alignment(horizontal="right", vertical="center")
            cell.font   = PRICE_FONT
            cell.fill   = row_fill
            cell.border = BORDER
            set_col_width(ws, pi, len(pcol))

        # Remarks
        rem_ci  = len(meta_cols) + len(price_cols) + 1
        rem_val = item.get("remarks", "")
        cell = ws.cell(row=row_num, column=rem_ci, value=rem_val)
        cell.font      = DATA_FONT
        cell.fill      = row_fill
        cell.alignment = Alignment(vertical="center")
        cell.border    = BORDER
        set_col_width(ws, rem_ci, max(len(rem_val), 10))

        row_num += 1

    # Fixed widths
    ws.column_dimensions["A"].width = 6    # No.
    ws.column_dimensions["B"].width = 38   # File (nama file Primaya lebih panjang)
    ws.column_dimensions["C"].width = 6    # Page
    ws.column_dimensions["D"].width = 30   # Section
    ws.column_dimensions["E"].width = 12   # Item Code
    ws.column_dimensions[get_column_letter(6)].width = 45  # Item Name

    print(f"  ✓ {sheet_name}: {item_no} item, {len(price_cols)} kolom harga")


def main():
    print("Memuat data JSON...")
    data = load_data()

    # Hitung sebelum filter
    total_raw = len(data)
    hospitals_all = set(d["hospital"] for d in data)

    by_hospital = group_by_hospital(data)  # sudah memfilter baris kosong

    total_filtered = sum(len(v) for v in by_hospital.values())
    skipped = total_raw - total_filtered

    print(f"Total {total_raw:,} baris dari {len(hospitals_all)} rumah sakit.")
    if skipped:
        print(f"  → {skipped:,} baris kosong (tanpa item_code & item_name) dilewati.")
    print(f"  → {total_filtered:,} item akan ditulis.\n")

    wb = Workbook()
    wb.remove(wb.active)

    print("Membuat sheet per rumah sakit...")
    for hospital, items in sorted(by_hospital.items()):
        write_hospital_sheet(wb, hospital, items)

    print(f"\nMenyimpan ke {OUTPUT_XLSX} ...")
    wb.save(str(OUTPUT_XLSX))
    size_mb = OUTPUT_XLSX.stat().st_size / 1_048_576
    print(f"Selesai! File: {OUTPUT_XLSX} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
