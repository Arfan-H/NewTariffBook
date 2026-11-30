"""
siloam_to_excel.py
==================
Sheet 1 – "Tarif Wide Table"   : JSON halaman ≤18, kelas harga sebagai kolom
Sheet 2 – "Tarif Per Kelas"    : PDF halaman 19+, format SHKD (1 baris per kelas)
"""

import json
import re
from pathlib import Path

import fitz
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

JSON_PATH = Path("/mnt/user-data/uploads/siloamYogyakarta18b.json")
PDF_PATH  = Path("/mnt/user-data/uploads/Buku_Tarif_Siloam_Yogyakarta_2026_1.pdf")
OUT_PATH  = Path("/mnt/user-data/outputs/Siloam_Yogyakarta_2026.xlsx")
OUT_PATH.parent.mkdir(parents=True, exist_ok=True)

# ── styling ──────────────────────────────────────────────────────────────────
HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
HEADER_FONT = Font(name="Arial", bold=True, color="FFFFFF", size=9)
DATA_FONT   = Font(name="Arial", size=9)
ALT_FILL    = PatternFill("solid", fgColor="D6E4F0")
THIN        = Side(style="thin")
THIN_BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)
RIGHT  = Alignment(horizontal="right",  vertical="center")

def _style_header(ws, row, n):
    for c in range(1, n+1):
        cell = ws.cell(row=row, column=c)
        cell.font = HEADER_FONT; cell.fill = HEADER_FILL
        cell.alignment = CENTER; cell.border = THIN_BORDER

def _style_data(ws, row, n, alt=False):
    fill = ALT_FILL if alt else PatternFill()
    for c in range(1, n+1):
        cell = ws.cell(row=row, column=c)
        cell.font = DATA_FONT; cell.fill = fill; cell.border = THIN_BORDER
        cell.alignment = RIGHT if isinstance(cell.value, (int, float)) else LEFT

def _set_widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w

# ═══════════════════════════════════════════════════════════════
# SHEET 1 – Wide Table (dari JSON)
# ═══════════════════════════════════════════════════════════════
S1_COLS = [
    "Sales Item Type", "Sales Item Group", "Sales Item Tipe", "Code",
    "ED", "OPD", "BASIC", "STANDARD", "DELUXE",
    "VIP DELUXE", "VVIP", "SUITE", "PRESIDENTIAL SUITE",
]

def build_sheet1(wb, data):
    ws = wb.create_sheet("Tarif Wide Table")
    ws.freeze_panes = "E2"
    for ci, col in enumerate(S1_COLS, 1):
        ws.cell(row=1, column=ci, value=col)
    _style_header(ws, 1, len(S1_COLS))
    ws.row_dimensions[1].height = 30

    wide = [d for d in data if d.get("page", 99) <= 18]
    for ri, item in enumerate(wide, 2):
        p = item.get("prices", {})
        vals = [
            item.get("sales_item_type", ""),
            item.get("item_name", ""),
            item.get("section", ""),
            item.get("item_code", ""),
            p.get("ED"), p.get("OPD"), p.get("BASIC"), p.get("STANDARD"),
            p.get("DELUXE"), p.get("VIP DELUXE"), p.get("VVIP"),
            p.get("SUITE"), p.get("PRESIDENTIAL SUITE"),
        ]
        for ci, v in enumerate(vals, 1):
            ws.cell(row=ri, column=ci, value=v)
        _style_data(ws, ri, len(S1_COLS), alt=(ri % 2 == 0))

    _set_widths(ws, [28, 60, 22, 14] + [14]*9)
    print(f"  Sheet 1: {len(wide)} baris")

# ═══════════════════════════════════════════════════════════════
# SHEET 2 – Tarif Per Kelas (parse langsung dari PDF)
# ═══════════════════════════════════════════════════════════════
S2_COLS = [
    "Organization", "Sales Price", "Class", "Code",
    "Name", "Price", "Sales Item Group", "Sales Item Type",
]

_PRICE_RE = re.compile(
    r"^-?[\d]{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?$|^\d{4,10}$|^\d{1,3}[.,]\d{3}$"
)

def _is_price(txt):
    t = txt.strip().rstrip(".,").replace(" ","")
    return bool(t and _PRICE_RE.match(t))

def _parse_price(txt):
    t = txt.strip().rstrip(".,").replace(" ","").replace(".","").replace(",","")
    try: return int(t)
    except ValueError: return None

# Threshold X untuk assign kolom (dari observasi page 19):
# Org ~20 | SalesPrice ~133 | Class ~186 | Code ~259 | Name ~311
# Price ~576-601 | SalesItemGroup ~627-656 | SalesItemType ~741-752
COL_THRESHOLDS = [
    (720, "Sales Item Type"),
    (615, "Sales Item Group"),
    (560, "Price"),
    (295, "Name"),
    (240, "Code"),
    (160, "Class"),
    (110, "Sales Price"),
    (  0, "Organization"),
]

def _assign_col(x):
    for threshold, name in COL_THRESHOLDS:
        if x >= threshold:
            return name
    return "Organization"

_HEADER_KEYWORDS = {"organization", "class", "code", "name"}

def _is_header_row(row_spans):
    texts = {txt.strip().lower() for txt, _ in row_spans}
    return bool(_HEADER_KEYWORDS & texts)

def _is_footer_or_title(row_spans, bounds_x=50):
    """Skip baris header ulang, footer, dll."""
    if not row_spans:
        return True
    # jika semua spans di kanan (title watermark)
    xs = [x for _, x in row_spans]
    if min(xs) > 300:
        return True
    return False

def parse_shkd(pdf_path):
    doc = fitz.open(str(pdf_path))
    rows = []
    SHKD_START = 18  # 0-indexed = page 19

    for pnum in range(SHKD_START, len(doc)):
        page = doc[pnum]
        try:
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
        except Exception:
            continue

        # Kumpulkan semua span dengan (y0, x0, text)
        all_spans = []
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for sp in line.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if txt:
                        all_spans.append((
                            round(sp["bbox"][1], 0),   # y0
                            round(sp["bbox"][0], 1),   # x0
                            txt
                        ))

        if not all_spans:
            continue

        # Group by Y (tolerance 3px)
        all_spans.sort()
        y_groups = {}
        for y, x, txt in all_spans:
            placed = False
            for ky in list(y_groups.keys()):
                if abs(y - ky) <= 3:
                    y_groups[ky].append((x, txt))
                    placed = True
                    break
            if not placed:
                y_groups[y] = [(x, txt)]

        for y in sorted(y_groups.keys()):
            row_spans = sorted(y_groups[y], key=lambda s: s[0])  # sort by x
            row_spans_xt = [(txt, x) for x, txt in row_spans]

            # skip header dan footer
            if _is_header_row(row_spans_xt):
                continue
            if _is_footer_or_title(row_spans_xt):
                continue

            # assign kolom
            row = {c: "" for c in S2_COLS}
            for txt, x in row_spans_xt:
                col = _assign_col(x)
                row[col] = (row[col] + " " + txt).strip() if row[col] else txt

            # filter baris kosong / garbage (harus punya minimal Code atau Name)
            if not row["Code"] and not row["Name"]:
                continue
            # skip baris yang cuma "BUKU TARIF" atau RS header
            if not row["Class"] and not row["Code"]:
                continue

            rows.append(row)

    doc.close()
    print(f"  Sheet 2: {len(rows)} baris dari PDF")
    return rows

def build_sheet2(wb, rows):
    ws = wb.create_sheet("Tarif Per Kelas")
    ws.freeze_panes = "A2"
    for ci, col in enumerate(S2_COLS, 1):
        ws.cell(row=1, column=ci, value=col)
    _style_header(ws, 1, len(S2_COLS))
    ws.row_dimensions[1].height = 30

    for ri, row in enumerate(rows, 2):
        for ci, col in enumerate(S2_COLS, 1):
            raw = row.get(col, "")
            if col == "Price" and raw:
                val = _parse_price(raw) if _is_price(raw) else raw
            else:
                val = raw
            ws.cell(row=ri, column=ci, value=val)
        _style_data(ws, ri, len(S2_COLS), alt=(ri % 2 == 0))

    _set_widths(ws, [28, 12, 20, 14, 50, 14, 28, 20])

# ═══════════════════════════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════════════════════════
def main():
    print("Membaca JSON …")
    with open(JSON_PATH, encoding="utf-8") as f:
        data = json.load(f)
    print(f"  Total: {len(data)} item")

    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    print("Sheet 1 …")
    build_sheet1(wb, data)

    print("Sheet 2 (parse PDF) …")
    shkd = parse_shkd(PDF_PATH)
    build_sheet2(wb, shkd)

    print(f"Menyimpan → {OUT_PATH} …")
    wb.save(OUT_PATH)
    print("Selesai!")

if __name__ == "__main__":
    main()
