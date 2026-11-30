"""
convert_to_xlsx.py
==================
Konversi siloam_tariffv11.json → siloam_tariff.xlsx

Penyesuaian dari script asli:
  - Field 'file' dan 'page' ditambahkan sebagai kolom
  - 'raw_price_text' diabaikan (tidak ditampilkan)
  - safe_sheet_name disesuaikan untuk prefix "Buku Siloam" dll.
"""

import json
import re
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── Path ──────────────────────────────────────────────
INPUT_JSON  = Path(r"output\siloam_tariffv26.json")
OUTPUT_XLSX = Path(r"output\siloam_tariffv26.xlsx")
OUTPUT_XLSX.parent.mkdir(parents=True, exist_ok=True)

# ── Urutan kolom harga ────────────────────────────────
PRICE_ORDER = [
    "OPD", "OPD EXECUTIVE", "OPD ODC", "ED",
    "BASIC", "STANDARD", "DELUXE", "DELUXE A",
    "SUPERIOR", "VIP", "VIP NEW", "VIP DELUXE",
    "VVIP", "VVIP NEW",
    "EXECUTIVE", "EXECUTIVE SUITE",
    "SUITE", "SILOAM SUITE",
    "PRESIDEN SUITE", "PRESIDENTIAL SUITE",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "KELAS I", "KELAS II", "KELAS III",
    "ODC",
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC",
]

# ── Style constants ───────────────────────────────────
HDR_FILL   = PatternFill("solid", fgColor="1F4E79")
HDR_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SECT_FILL  = PatternFill("solid", fgColor="D6E4F0")
SECT_FONT  = Font(name="Arial", bold=True, size=9, color="1F4E79")
DATA_FONT  = Font(name="Arial", size=9)
PRICE_FONT = Font(name="Arial", size=9)
ALT_FILL   = PatternFill("solid", fgColor="F2F7FB")
NO_FILL    = PatternFill("none")
BORDER     = Border(bottom=Side(style="thin", color="E0E0E0"))
HDR_BORDER = Border(bottom=Side(style="medium", color="1F4E79"))

PRICE_FORMAT = '#,##0'
NULL_TEXT    = "-"

# ─────────────────────────────────────────────────────
def load_data():
    with open(INPUT_JSON, encoding="utf-8") as f:
        return json.load(f)

def group_by_hospital(data):
    hospitals = {}
    for item in data:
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
    """Excel sheet name: max 31 char, no forbidden chars."""
    forbidden = r'[]:*?/\\'
    clean = re.sub(f"[{re.escape(forbidden)}]", " ", name).strip()
    # Hapus berbagai prefix nama RS Siloam
    for prefix in [
        "Buku Siloam ", "Buku SILOAM ",
        "RS Siloam ", "RSU Siloam ", "RSU SILOAM ",
        "Siloam Hospital ", "Siloam Hospitals ",
        "Siloam ",
    ]:
        if clean.startswith(prefix):
            clean = clean[len(prefix):]
            break
    return clean[:31]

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

        # Meta values — sesuaikan dengan field JSON baru
        meta_values = [
            item_no,
            item.get("file", ""),
            item.get("page", ""),
            section,
            item.get("item_code", ""),
            item.get("item_name", ""),
            item.get("sales_item_type", ""),
        ]
        for ci, val in enumerate(meta_values, start=1):
            cell = ws.cell(row=row_num, column=ci, value=val)
            cell.font      = DATA_FONT
            cell.fill      = row_fill
            cell.border    = BORDER
            # Item Name (kolom 6) boleh wrap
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
    ws.column_dimensions["B"].width = 30   # File
    ws.column_dimensions["C"].width = 6    # Page
    ws.column_dimensions["D"].width = 25   # Section
    ws.column_dimensions["E"].width = 14   # Item Code
    ws.column_dimensions[get_column_letter(6)].width = 40  # Item Name

    print(f"  ✓ {sheet_name}: {item_no} item, {len(price_cols)} kolom harga")


def main():
    print("Memuat data JSON...")
    data = load_data()
    hospitals = set(d["hospital"] for d in data)
    print(f"Total {len(data):,} item dari {len(hospitals)} rumah sakit.\n")

    by_hospital = group_by_hospital(data)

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