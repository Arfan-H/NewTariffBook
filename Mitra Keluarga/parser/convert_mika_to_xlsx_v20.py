"""
convert_mika_to_xlsx.py
==========================
Konversi output JSON dari Mika_parserv20.py → xlsx

v20 (menyesuaikan format JSON parser v20):
  - Kolom baru "Item Name (HIS)" (item_name_his) dan "Golongan" (golongan,
    dipakai lampiran Penggolongan Operasi yang tidak punya harga Rupiah)
  - Urutan kolom harga = urutan kemunculan di PDF (bukan alfabet), supaya
    PRESIDENT → EKSEKUTIF → VIP → KELAS I → II → III tidak teracak
  - Key "PERSENTASE" (baris "34 % dari jasa operator") ditampilkan sbg
    persen, bukan angka bulat (22,5 tidak lagi tampil "23")
  - Nama sheet membuang prefix "TARIF MIKA "
  - Path JSON bisa dari argumen: python convert_mika_to_xlsx.py file.json

Perbedaan dari convert_primaya_to_xlsx.py:
  - PRICE_ORDER disesuaikan kolom harga MIKA
    (VIP, I,ICU,INT,..., II, III, RJ, dll.)
  - safe_sheet_name menghapus prefix "Mitra Keluarga"
  - Warna tema biru MIKA (bukan ungu Primaya)
  - Kolom "Remarks" tidak ada di output MIKA → dihilangkan
"""

import json
import re
import sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── Path ──────────────────────────────────────────────
INPUT_JSON = Path(r"output\mika_tariffv20.json")  

OUTPUT_XLSX = Path(r"output_excel") / INPUT_JSON.with_suffix(".xlsx").name
OUTPUT_XLSX.parent.mkdir(parents=True, exist_ok=True)

# ── Urutan kolom harga MIKA ───────────────────────────
# Kelas yang diketahui dari struktur tabel MIKA:
#   VIP  |  I,ICU,INT,NICU,PICU,PERINA,ISOLASI  |  II  |  III  |  RJ
# Kolom lain (VVIP, SUITE, TARIF, dll.) ditambahkan otomatis jika ada.
PRICE_ORDER = [
    "TARIF",                                        # tarif tunggal
]
PERCENT_KEY = "PERSENTASE"        # v20: nilai persen, bukan Rupiah
PERCENT_FORMAT = 'General"%"'     # 34 → 34%, 22.5 → 22.5%

# ── Style constants (tema biru MIKA) ──────────────────
HDR_FILL   = PatternFill("solid", fgColor="003F7D")   # biru tua MIKA
HDR_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SECT_FILL  = PatternFill("solid", fgColor="D6E4F0")   # biru muda
SECT_FONT  = Font(name="Arial", bold=True, size=9, color="003F7D")
TYPE_FILL  = PatternFill("solid", fgColor="EAF2FB")   # biru sangat muda (sales_item_type)
TYPE_FONT  = Font(name="Arial", italic=True, size=9, color="1A5276")
DATA_FONT  = Font(name="Arial", size=9)
PRICE_FONT = Font(name="Arial", size=9)
ALT_FILL   = PatternFill("solid", fgColor="F0F6FC")   # stripe biru pucat
NO_FILL    = PatternFill("none")
BORDER     = Border(bottom=Side(style="thin", color="D5E8F5"))
HDR_BORDER = Border(bottom=Side(style="medium", color="003F7D"))

PRICE_FORMAT = '#,##0'
NULL_TEXT    = "-"

# ─────────────────────────────────────────────────────
def load_data():
    with open(INPUT_JSON, encoding="utf-8") as f:
        return json.load(f)


def is_empty_row(item: dict) -> bool:
    """Lewati baris yang tidak punya item_name dan item_code."""
    return not item.get("item_code", "").strip() and not item.get("item_name", "").strip()


def group_by_hospital(data):
    hospitals = {}
    for item in data:
        if is_empty_row(item):
            continue
        h = item.get("hospital", "Unknown")
        hospitals.setdefault(h, []).append(item)
    return hospitals


def get_price_cols_for_hospital(items):
    """Kumpulkan semua kolom harga yang muncul, urutkan sesuai PRICE_ORDER."""
    # v20: urutan kemunculan (dict Python menjaga urutan sisip), bukan alfabet.
    seen = []
    for item in items:
        for k in item.get("prices", {}):
            if k not in seen:
                seen.append(k)
    present = set(seen)
    ordered = [c for c in PRICE_ORDER if c in present]
    extras  = [c for c in seen if c not in PRICE_ORDER and c != PERCENT_KEY]
    tail    = [PERCENT_KEY] if PERCENT_KEY in present else []
    return ordered + extras + tail


def safe_sheet_name(name: str) -> str:
    """Excel sheet name: maks 31 karakter, tanpa karakter terlarang."""
    forbidden = r'[]:*?/\\'
    clean = re.sub(f"[{re.escape(forbidden)}]", " ", name).strip()
    # Hapus prefix nama RS Mitra Keluarga
    for prefix in [
        "TARIF MIKA ",
        "Mitra Keluarga ",
        "RS Mitra Keluarga ",
        "RSMK ",
        "MIKA ",
    ]:
        if clean.lower().startswith(prefix.lower()):
            clean = clean[len(prefix):]
            break
    if not clean.strip():
        clean = name
    return clean.strip()[:31]


def set_col_width(ws, col_idx, value_len, min_w=8, max_w=40):
    letter  = get_column_letter(col_idx)
    current = ws.column_dimensions[letter].width or 0
    new_w   = min(max_w, max(min_w, value_len + 2))
    if new_w > current:
        ws.column_dimensions[letter].width = new_w


def write_hospital_sheet(wb, hospital_name, items):
    sheet_name = safe_sheet_name(hospital_name)
    ws = wb.create_sheet(title=sheet_name)

    price_cols = get_price_cols_for_hospital(items)

    # Kolom: No. | File | Page | Section | Sales Item Type | Item Code | Item Name | [harga…]
    meta_cols = [
        "No.",
        "File",
        "Page",
        "Section",
        "Sales Item Type",
        "Item Code",
        "Item Name",
        "Item Name (HIS)",
        "Golongan",
    ]
    all_cols = meta_cols + price_cols
    n_cols   = len(all_cols)

    # ── Header row ──
    ws.row_dimensions[1].height = 30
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
    prev_type    = None
    row_num  = 2
    item_no  = 0

    for item in items:
        section   = item.get("section", "")
        item_type = item.get("sales_item_type", "")
        prices    = item.get("prices", {})

        # ── Section separator ──
        if section and section != prev_section:
            ws.row_dimensions[row_num].height = 16
            cell = ws.cell(row=row_num, column=1, value=section)
            cell.font      = SECT_FONT
            cell.fill      = SECT_FILL
            cell.alignment = Alignment(horizontal="left", vertical="center")
            ws.merge_cells(
                start_row=row_num, start_column=1,
                end_row=row_num,   end_column=n_cols,
            )
            row_num     += 1
            prev_section = section
            prev_type    = None   # reset type tracker saat section baru

        # ── Sales item type sub-header ──
        if item_type and item_type != prev_type:
            ws.row_dimensions[row_num].height = 14
            cell = ws.cell(row=row_num, column=1, value=item_type)
            cell.font      = TYPE_FONT
            cell.fill      = TYPE_FILL
            cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            ws.merge_cells(
                start_row=row_num, start_column=1,
                end_row=row_num,   end_column=n_cols,
            )
            row_num   += 1
            prev_type  = item_type

        # ── Data row ──
        item_no += 1
        is_alt   = (item_no % 2 == 0)
        row_fill = ALT_FILL if is_alt else NO_FILL
        ws.row_dimensions[row_num].height = 15

        meta_values = [
            item_no,
            item.get("file", ""),
            item.get("page", ""),
            section,
            item_type,
            item.get("item_code", ""),
            item.get("item_name", ""),
            item.get("item_name_his", ""),
            item.get("golongan", ""),
        ]

        for ci, val in enumerate(meta_values, start=1):
            cell = ws.cell(row=row_num, column=ci, value=val)
            cell.font   = DATA_FONT
            cell.fill   = row_fill
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center")
            if ci == 3:   # Page → tengah
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif ci in (7, 8):  # Item Name / Item Name (HIS) → wrap
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                set_col_width(ws, ci, min(len(str(val)), 50))
            else:
                set_col_width(ws, ci, len(str(val)))

        # ── Price columns ──
        price_start = len(meta_cols) + 1
        for pi, pcol in enumerate(price_cols, start=price_start):
            val = prices.get(pcol)
            if val is None:
                cell = ws.cell(row=row_num, column=pi, value=NULL_TEXT)
                cell.alignment = Alignment(horizontal="center", vertical="center")
            else:
                cell = ws.cell(row=row_num, column=pi, value=val)
                cell.number_format = PERCENT_FORMAT if pcol == PERCENT_KEY else PRICE_FORMAT
                cell.alignment     = Alignment(horizontal="right", vertical="center")
            cell.font   = PRICE_FONT
            cell.fill   = row_fill
            cell.border = BORDER
            set_col_width(ws, pi, len(pcol))

        row_num += 1

    # ── Fixed column widths ──
    ws.column_dimensions["A"].width = 6    # No.
    ws.column_dimensions["B"].width = 40   # File
    ws.column_dimensions["C"].width = 6    # Page
    ws.column_dimensions["D"].width = 35   # Section
    ws.column_dimensions["E"].width = 28   # Sales Item Type
    ws.column_dimensions["F"].width = 14   # Item Code
    ws.column_dimensions[get_column_letter(7)].width = 45  # Item Name
    ws.column_dimensions[get_column_letter(8)].width = 40  # Item Name (HIS)
    ws.column_dimensions[get_column_letter(9)].width = 12  # Golongan

    print(f"  ✓ {sheet_name}: {item_no} item, {len(price_cols)} kolom harga")


def main():
    print("Memuat data JSON...")
    data = load_data()

    total_raw   = len(data)
    hospitals_all = set(d.get("hospital", "Unknown") for d in data)

    by_hospital   = group_by_hospital(data)
    total_filtered = sum(len(v) for v in by_hospital.values())
    skipped       = total_raw - total_filtered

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
