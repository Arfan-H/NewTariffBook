"""
convert_emc_to_xlsx.py
======================
Konversi output JSON dari emc_cibitung_parserv1.py → emc_cibitung_tariff.xlsx

Diadaptasi dari convert_permata_to_xlsx.py. Perbedaan:
  - PRICE_ORDER disesuaikan kolom harga RS EMC Cibitung (nama kolom = label header
    PDF apa adanya): TARIF, III / II / II / ODC / I / VIP / SVIP, KELAS III /
    KELAS II / KELAS I, Harga (tabel persentase), GOLONGAN (katalog operasi)
  - Kolom GOLONGAN: di JSON nilainya None dan labelnya ada di raw_price_text
    (konvensi Mika) → label ditulis sebagai teks, bukan "-"
  - Kolom "Harga" (tabel persentase, nilai 0, raw "130%" / "BASIC") dan tarif
    non-angka ("7%; Max 3,000,000") ditulis sebagai teks aslinya, bukan angka 0
  - Tidak ada kolom "Golongan" terpisah (golongan = kolom harga di JSON EMC)
  - Kolom "Remarks" hanya ditulis jika ada isinya
  - Warna tema merah marun (bukan teal Permata)

Pemakaian:
    python convert_emc_to_xlsx.py                              # pakai INPUT_JSON di bawah
    python convert_emc_to_xlsx.py emc_cibitung_tariff.json     # input dari argumen
    python convert_emc_to_xlsx.py in.json hasil.xlsx           # input + output
"""

import json
import math
import re
import sys
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

# ── Path ──────────────────────────────────────────────
INPUT_JSON = Path(r"rspi_bintaro_tariff.json")      # ← ganti sesuai path JSON output parser
if len(sys.argv) > 1:
    INPUT_JSON = Path(sys.argv[1])

if len(sys.argv) > 2:
    OUTPUT_XLSX = Path(sys.argv[2])
else:
    OUTPUT_XLSX = Path(r"output_excel") / INPUT_JSON.with_suffix(".xlsx").name
OUTPUT_XLSX.parent.mkdir(parents=True, exist_ok=True)

# ── Urutan kolom harga EMC Cibitung ───────────────────
# Nama kolom = teks header PDF apa adanya (tidak dinormalisasi).
# Kolom yang tidak ada di daftar ini ditambahkan otomatis di belakang.
PRICE_ORDER = [
    # tabel harga tunggal (administrasi, konsultasi, kamar, IGD, tindakan,
    # radiologi, lab, peralatan, ...)
    "TARIF",
    # persalinan (hal. 55-56) & tarif bedah per spesialis (hal. 59-64)
    "III",
    "II",
    "II / ODC",
    "I",
    "VIP",
    "SVIP",
    # tarif kamar operasi (hal. 58)
    "KELAS III",
    "KELAS II",
    "KELAS I",
    # tabel persentase jenjang tarif (hal. 15, 29, 38)
    "Harga",
    # katalog golongan operasi (hal. 65-81)
    "GOLONGAN",
]

# ── Style constants (tema merah marun EMC) ────────────
HDR_FILL   = PatternFill("solid", fgColor="8B1E2D")   # marun tua
HDR_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SECT_FILL  = PatternFill("solid", fgColor="F3D9DC")   # marun muda
SECT_FONT  = Font(name="Arial", bold=True, size=9, color="8B1E2D")
TYPE_FILL  = PatternFill("solid", fgColor="FAEEF0")   # marun sangat muda (sales_item_type)
TYPE_FONT  = Font(name="Arial", italic=True, size=9, color="6B1823")
DATA_FONT  = Font(name="Arial", size=9)
PRICE_FONT = Font(name="Arial", size=9)
TEXT_PRICE_FONT = Font(name="Arial", size=9, italic=True)   # harga berupa teks
LABEL_FONT = Font(name="Arial", size=9, bold=True)          # label GOLONGAN
ALT_FILL   = PatternFill("solid", fgColor="FDF6F7")   # stripe pucat
NO_FILL    = PatternFill("none")
BORDER     = Border(bottom=Side(style="thin", color="EBD3D6"))
HDR_BORDER = Border(bottom=Side(style="medium", color="8B1E2D"))

PRICE_FORMAT = '#,##0'
NULL_TEXT    = "-"

NUMERIC_RAW_RE = re.compile(r"^(Rp\s*)?[\d.,\s]+$")   # "Rp 500.000", "1,158,000", "0"
# karakter kontrol yang ditolak Excel (kecuali \t \n \r)
ILLEGAL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

# lebar kolom tetap (karakter)
FIXED_WIDTHS = {
    "No.": 6,
    "File": 36,
    "Page": 6,
    "Section": 38,
    "Sales Item Type": 30,
    "Item Code": 10,
    "Item Name": 55,
    "Golongan": 22,
    "Remarks": 30,
}


# ─────────────────────────────────────────────────────
def load_data():
    with open(INPUT_JSON, encoding="utf-8") as f:
        return json.load(f)


def is_empty_row(item: dict) -> bool:
    """Lewati baris yang tidak punya item_name dan item_code."""
    return not str(item.get("item_code", "")).strip() and not str(item.get("item_name", "")).strip()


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
    present = set()
    for item in items:
        present.update(item.get("prices", {}).keys())
    ordered = [c for c in PRICE_ORDER if c in present]
    extras  = sorted(present - set(PRICE_ORDER))
    return ordered + extras


def safe_sheet_name(name: str, used: set) -> str:
    """Excel sheet name: maks 31 karakter, tanpa karakter terlarang, unik."""
    forbidden = r'[]:*?/\\'
    clean = re.sub(f"[{re.escape(forbidden)}]", " ", name).strip()
    # Hapus prefix "RS" / "Rumah Sakit"
    for prefix in ["Rumah Sakit ", "RS "]:
        if clean.lower().startswith(prefix.lower()):
            clean = clean[len(prefix):]
            break
    if not clean.strip():
        clean = name
    base = clean.strip()[:31]
    final, n = base, 2
    while final.lower() in used:
        suffix = f" ({n})"
        final = base[:31 - len(suffix)] + suffix
        n += 1
    used.add(final.lower())
    return final


def row_height_for(text: str, width_chars: float, base: float = 15.0, line_h: float = 12.0) -> float:
    """Perkirakan tinggi baris untuk teks yang di-wrap pada kolom selebar width_chars."""
    if not text:
        return base
    lines = max(1, math.ceil(len(text) / max(1.0, width_chars * 1.05)))
    return max(base, lines * line_h + 3)


def as_code(value):
    """item_code dari PDF = nomor urut (string). Ubah ke angka bila murni digit."""
    s = str(value).strip()
    return int(s) if s.isdigit() else s


def safe_text(value):
    """Buang karakter kontrol ilegal & cegah teks diawali '=' dibaca sebagai formula."""
    if not isinstance(value, str):
        return value
    s = ILLEGAL_CHARS_RE.sub("", value)
    if s.startswith(("=", "+", "@")):
        s = "'" + s
    return s


def write_hospital_sheet(wb, hospital_name, items, used_names):
    sheet_name = safe_sheet_name(hospital_name, used_names)
    ws = wb.create_sheet(title=sheet_name)

    price_cols = get_price_cols_for_hospital(items)

    has_remarks = any(str(i.get("remarks", "")).strip() for i in items)

    # Kolom: No. | File | Page | Section | Sales Item Type | Item Code | Item Name | [Remarks] | harga…
    meta_cols = ["No.", "File", "Page", "Section", "Sales Item Type", "Item Code", "Item Name"]
    # kolom Golongan (halaman PENGGOLONGAN …) hanya bila ada item ber-golongan
    if any(str(i.get("golongan", "")).strip() for i in items):
        meta_cols.append("Golongan")
    if has_remarks:
        meta_cols.append("Remarks")
    all_cols = meta_cols + price_cols
    n_cols   = len(all_cols)
    col_idx  = {name: i for i, name in enumerate(meta_cols, start=1)}
    name_w   = FIXED_WIDTHS["Item Name"]

    # ── Header row ──
    ws.row_dimensions[1].height = 42
    for ci, col_name in enumerate(all_cols, start=1):
        cell = ws.cell(row=1, column=ci, value=col_name)
        cell.font      = HDR_FONT
        cell.fill      = HDR_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border    = HDR_BORDER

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
        raw_prices = item.get("raw_price_text", {}) or {}

        # ── Section separator ──
        if section and section != prev_section:
            ws.row_dimensions[row_num].height = 16
            cell = ws.cell(row=row_num, column=1, value=safe_text(section))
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
            cell = ws.cell(row=row_num, column=1, value=safe_text(item_type))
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

        item_name = item.get("item_name", "")
        ws.row_dimensions[row_num].height = row_height_for(item_name, name_w)

        meta_values = {
            "No.": item_no,
            "File": item.get("file", ""),
            "Page": item.get("page", ""),
            "Section": section,
            "Sales Item Type": item_type,
            "Item Code": as_code(item.get("item_code", "")),
            "Item Name": item_name,
            "Remarks": item.get("remarks", ""),
            "Golongan": item.get("golongan", ""),
        }

        for cname in meta_cols:
            ci = col_idx[cname]
            cell = ws.cell(row=row_num, column=ci, value=safe_text(meta_values[cname]))
            cell.font   = DATA_FONT
            cell.fill   = row_fill
            cell.border = BORDER
            if cname in ("Page", "Item Code", "No."):
                cell.alignment = Alignment(horizontal="center", vertical="center")
            elif cname in ("Item Name", "Remarks"):
                cell.alignment = Alignment(vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(vertical="center")

        # ── Price columns ──
        price_start = len(meta_cols) + 1
        for pi, pcol in enumerate(price_cols, start=price_start):
            val = prices.get(pcol)
            raw = str(raw_prices.get(pcol, "")).strip()
            if val is None and raw:
                # label non-harga, mis. GOLONGAN "II A" (prices=None, label di raw)
                cell = ws.cell(row=row_num, column=pi, value=safe_text(raw))
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.font = LABEL_FONT
            elif val is None:
                cell = ws.cell(row=row_num, column=pi, value=NULL_TEXT)
                cell.alignment = Alignment(horizontal="center", vertical="center")
                cell.font = PRICE_FONT
            elif val == 0 and raw and not NUMERIC_RAW_RE.match(raw):
                # harga 0 dengan teks asli non-angka, mis. "130%", "BASIC", "7%; Max 3,000,000"
                cell = ws.cell(row=row_num, column=pi, value=safe_text(raw))
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.font = TEXT_PRICE_FONT
                ws.row_dimensions[row_num].height = max(ws.row_dimensions[row_num].height or 15, 26)
            else:
                cell = ws.cell(row=row_num, column=pi, value=val)
                cell.number_format = PRICE_FORMAT
                cell.alignment     = Alignment(horizontal="right", vertical="center")
                cell.font = PRICE_FONT
            cell.fill   = row_fill
            cell.border = BORDER

        row_num += 1

    # ── Column widths ──
    for cname in meta_cols:
        ws.column_dimensions[get_column_letter(col_idx[cname])].width = FIXED_WIDTHS[cname]
    for pi, pcol in enumerate(price_cols, start=len(meta_cols) + 1):
        ws.column_dimensions[get_column_letter(pi)].width = max(14, min(24, len(pcol) // 2 + 4))

    print(f"  ✓ {sheet_name}: {item_no} item, {len(price_cols)} kolom harga "
          f"({', '.join(price_cols)})")


def main():
    print(f"Memuat data JSON: {INPUT_JSON}")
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
    used_names: set = set()
    for hospital, items in sorted(by_hospital.items()):
        write_hospital_sheet(wb, hospital, items, used_names)

    print(f"\nMenyimpan ke {OUTPUT_XLSX} ...")
    wb.save(str(OUTPUT_XLSX))
    size_mb = OUTPUT_XLSX.stat().st_size / 1_048_576
    print(f"Selesai! File: {OUTPUT_XLSX} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()
