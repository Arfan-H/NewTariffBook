"""
Eka Hospital PIK - PDF Tarif Parser
Handles all 37+ section types including:
- Tipe A: Single kolom tarif (Administrasi, Konsultasi, Bank Darah)
- Tipe B: Multi kolom per kelas (Lab, Visite, Radiology, dll)
- Tipe C: Kolom KAMAR OPERASI (Bedah: MINOR/MODERATE/MAJOR/SPECIAL)
- Gigi: GP/SP/OK tier
- Intensive: NICU/HCU kolom khusus
- Skip tarif non-angka (persentase, range)
"""

import re
import pdfplumber
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from pathlib import Path
import sys

# ─── Konfigurasi ──────────────────────────────────────────────────────────────

PDF_DIR    = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\eka hospital")
OUTPUT_FILE = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka2\eka_tarif_output.xlsx")
OUTPUT_DIR = Path(
    r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka2"
)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

OUTPUT_FILE = OUTPUT_DIR / "eka_tarif_output.xlsx"

# Kata-kata yang menandai baris adalah SECTION HEADER (bukan data)
SECTION_HEADER_PATTERNS = [
    r"^TARIF\s+",
    r"^DAFTAR\s+TARIF",
]

# Kata-kata yang menandai baris adalah META HEADER (skip)
META_PATTERNS = [
    r"TANGGAL TERBIT",
    r"NO[\.\s]+REVISI",
    r"HALAMAN",
    r"^\d{2}-[A-Za-z]{3}-\d{2,4}",   # tanggal: 12-Mar-26
    r"^[0-9]+\s*$",                    # halaman angka doang
    r"Eka Hospital",
    r"^KODE ITEM",
    r"^JENIS (PELAYANAN|PEMERIKSAAN|TINDAKAN)",
]

# Pola kode item
KODE_PATTERN = re.compile(r"^[A-Z]{1,5}\d{3,8}[A-Z0-9]*$")

# Kelas kamar yang dikenal (normalized)
KELAS_MAP = {
    "RAWAT JALAN": "RAWAT JALAN",
    "BASIC": "BASIC",
    "ODC": "ODC/STANDARD",
    "ODC/STANDARD": "ODC/STANDARD",
    "DDC/STANDARD": "ODC/STANDARD",   # typo di PDF
    "STANDARD": "ODC/STANDARD",
    "VIP": "VIP",
    "VIP B": "VIP",
    "VIP A": "VIP",
    "SUITE": "SUITE",
    "P.SUITE": "PRES. SUITE",
    "PRES. SUITE": "PRES. SUITE",
    "PRES.SUITE": "PRES. SUITE",
    "PRESIDENTIAL SUITE": "PRES. SUITE",
    "NICU": "NICU",
    "HCU": "HCU",
    "DELUXE": "DELUXE",
    "DELUXE/VIP B": "DELUXE/VIP B",
    "KAMAR OPERASI": "KAMAR OPERASI",   # Tipe C - level bedah
}

ALL_KELAS = ["RAWAT JALAN", "BASIC", "ODC/STANDARD", "VIP", "SUITE", "PRES. SUITE",
             "DELUXE/VIP B", "NICU", "HCU", "KAMAR OPERASI"]

# ─── Helpers ──────────────────────────────────────────────────────────────────

def is_section_header(text):
    t = text.strip().upper()
    return any(re.match(p, t) for p in SECTION_HEADER_PATTERNS)

def is_meta_line(text):
    t = text.strip()
    return any(re.search(p, t, re.IGNORECASE) for p in META_PATTERNS)

def is_kode(text):
    return bool(KODE_PATTERN.match(text.strip().upper()))

def clean_price(text, _ctx="", _file=""):
    """Kembalikan angka int atau None kalau bukan harga valid."""
    if not text:
        return None

    # Handle multi-baris: ambil baris pertama yang valid
    lines = str(text).strip().splitlines()
    if len(lines) > 1:
        for line in lines:
            result = clean_price(line.strip(), _ctx=_ctx, _file=_file)
            if result is not None:
                return result
        return None

    t = lines[0].strip() if lines else str(text).strip()
    if not t:
        return None
    if "%" in t:
        return None
    if re.search(r"dari|tagihan|total", t, re.IGNORECASE):
        return None
    cleaned = re.sub(r"[,\.](?=\d{3})", "", t)
    cleaned = re.sub(r"[^\d]", "", cleaned)
    if cleaned and cleaned.isdigit():
        val = int(cleaned)
        if val > 999_999_999:
            print(f"  ⚠️  [{_file}] SKIP nilai kegedean: raw='{t}' → {val:,}  [{_ctx}]")
            return None
        return val
    return None

def normalize_kelas(text):
    t = text.strip().upper()
    if not t or len(t) < 2:
        return None
    # Skip kalau ini kemungkinan nama layanan atau angka
    if any(c.isdigit() for c in t):
        return None
    if len(t) > 40:
        return None
    return t  # kembalikan apa adanya

def extract_section_name(text):
    """Ambil nama section dari header, buang prefix TARIF jika ada."""
    t = text.strip().upper()
    t = re.sub(r"^TARIF\s+", "", t)
    return t.strip()

# ─── Parser utama ─────────────────────────────────────────────────────────────

def parse_pdf(pdf_path):
    records = []
    fname = pdf_path.name

    with pdfplumber.open(pdf_path) as pdf:
        current_section = "UNKNOWN"
        current_sub = None
        current_date = None
        current_kelas_cols = []
        is_bedah_type = False

        for page_num, page in enumerate(pdf.pages, 1):
            try:
                tables = page.extract_tables({
                    "vertical_strategy": "lines",
                    "horizontal_strategy": "text",  # ← ganti "lines" → "text"
                    "snap_tolerance": 5,
                })
            except Exception as e:
                print(f"  ⚠️  [{fname}] Halaman {page_num} skip (extract_tables error): {e}")
                try:
                    tables = _text_to_pseudo_table(page)
                except Exception as e2:
                    print(f"  ⚠️  [{fname}] Halaman {page_num} skip total (pseudo_table error): {e2}")
                    continue

            if not tables:
                try:
                    tables = _text_to_pseudo_table(page)
                except Exception as e:
                    print(f"  ⚠️  [{fname}] Halaman {page_num} skip (pseudo_table error): {e}")
                    continue

            for table in tables:
                if not table:
                    continue

                for row in table:
                    if not row:
                        continue

                    cells = [str(c).strip() if c else "" for c in row]
                    first = cells[0].upper() if cells else ""

                    if not any(cells):
                        continue

                    date_match = re.search(r"(\d{2}-[A-Za-z]{3}-\d{2,4})", " ".join(cells))
                    if date_match:
                        current_date = date_match.group(1)

                    full_row_text = " ".join(cells).strip().upper()
                    if is_section_header(full_row_text) or (len(cells) >= 2 and is_section_header(cells[0])):
                        header_text = next((c for c in cells if c.strip()), "")
                        current_section = extract_section_name(header_text)
                        current_sub = None
                        current_kelas_cols = []
                        is_bedah_type = False
                        continue

                    if is_meta_line(first) or is_meta_line(full_row_text):
                        continue

                    detected_kelas = _detect_header_row(cells)
                    if detected_kelas:
                        current_kelas_cols = detected_kelas
                        is_bedah_type = (len(current_kelas_cols) > 0 and
                                         current_kelas_cols[0][1] == "KAMAR OPERASI")
                        continue

                    if _is_sub_kategori(cells):
                        current_sub = cells[0].strip() if cells[0].strip() else current_sub
                        for c in cells:
                            if c.strip() and not is_kode(c) and clean_price(c) is None:
                                current_sub = c.strip()
                                break
                        continue

                    row_records = _parse_data_row(
                        cells, current_section, current_sub, current_date,
                        current_kelas_cols, is_bedah_type,
                        _file=fname
                    )
                    records.extend(row_records)

    return records


def _text_to_pseudo_table(page):
    """Konversi teks bebas jadi pseudo-table (list of list of str)."""
    words = page.extract_words(x_tolerance=5, y_tolerance=3)
    if not words:
        return []

    # Kelompokkan per baris (y toleransi 5)
    lines = {}
    for w in words:
        y = round(w["top"] / 5) * 5
        lines.setdefault(y, []).append(w)

    table = []
    for y in sorted(lines):
        row_words = sorted(lines[y], key=lambda w: w["x0"])
        # Gabungkan kata yang berdekatan
        row = []
        buf = ""
        last_x1 = None
        for w in row_words:
            if last_x1 is not None and w["x0"] - last_x1 > 30:
                if buf:
                    row.append(buf.strip())
                buf = w["text"]
            else:
                buf = (buf + " " + w["text"]).strip() if buf else w["text"]
            last_x1 = w["x1"]
        if buf:
            row.append(buf.strip())
        table.append(row)

    return [table] if table else []


def _detect_header_row(cells):
    """
    Kembalikan list of (col_index, kelas_nama) kalau ini baris header kelas.
    Return None kalau bukan.
    """
    found = []
    for i, c in enumerate(cells):
        k = normalize_kelas(c)
        if k:
            found.append((i, k))
    # Minimal 2 kolom kelas untuk dianggap header
    if len(found) >= 2:
        return found
    return None


def _is_sub_kategori(cells):
    """Baris sub-kategori: teks di kolom pertama, tidak ada kode, tidak ada harga."""
    non_empty = [c for c in cells if c.strip()]
    if not non_empty:
        return False
    if len(non_empty) == 1:
        t = non_empty[0]
        return (not is_kode(t) and
                clean_price(t) is None and
                len(t) > 2 and
                not is_meta_line(t) and
                not is_section_header(t))
    return False


def _parse_data_row(cells, section, sub, date, kelas_cols, is_bedah, _file=""):
    records = []
    if not any(cells):
        return records

    kode = None
    nama = None
    kode_col = -1

    for i, c in enumerate(cells):
        if is_kode(c):
            kode = c.strip()
            kode_col = i
            break

    if kode_col >= 0 and kode_col + 1 < len(cells):
        nama = cells[kode_col + 1].strip()
    elif kode_col < 0:
        nama = cells[0].strip() if cells else ""
        if not nama or is_meta_line(nama) or is_section_header(nama):
            return records

    if not nama:
        return records

    # Tipe A - single tarif
    if not kelas_cols:
        tarif = None
        for c in cells[1:]:
            tarif = clean_price(c, _ctx=f"{section} | {nama} | raw='{c}'", _file=_file)
            if tarif is not None:
                break
        records.append({
            "section": section,
            "sub_kategori": sub or "",
            "kode_item": kode or "",
            "nama_layanan": nama,
            "kelas_kamar": "UMUM",
            "tarif": tarif,
            "level_operasi": "",
            "tanggal_terbit": date or "",
        })
        return records

    # Tipe B/C - multi kolom
    level_op = ""
    for col_idx, kelas in kelas_cols:
        if col_idx >= len(cells):
            continue
        val = cells[col_idx]
        if is_bedah and kelas == "KAMAR OPERASI":
            level_op = val.strip() if val.strip() else ""
            continue
        tarif = clean_price(val, _ctx=f"{section} | {nama} | {kelas} | raw='{val}'", _file=_file)
        if tarif is None:
            continue
        records.append({
            "section": section,
            "sub_kategori": sub or "",
            "kode_item": kode or "",
            "nama_layanan": nama,
            "kelas_kamar": kelas,
            "tarif": tarif,
            "level_operasi": level_op,
            "tanggal_terbit": date or "",
        })

    # Fallback
    if not records:
        tarif = None
        for c in cells[1:]:
            tarif = clean_price(c, _ctx=f"{section} | {nama} | fallback | raw='{c}'", _file=_file)
            if tarif is not None:
                break
        if tarif is not None:
            records.append({
                "section": section,
                "sub_kategori": sub or "",
                "kode_item": kode or "",
                "nama_layanan": nama,
                "kelas_kamar": "UMUM",
                "tarif": tarif,
                "level_operasi": "",
                "tanggal_terbit": date or "",
            })

    return records
# ─── Excel Writer ─────────────────────────────────────────────────────────────

HEADER_FILL   = PatternFill("solid", start_color="1F4E79")
SECTION_FILL  = PatternFill("solid", start_color="2E75B6")
SUB_FILL      = PatternFill("solid", start_color="BDD7EE")
ALT_FILL      = PatternFill("solid", start_color="EEF3F8")
WHITE_FILL    = PatternFill("solid", start_color="FFFFFF")

HEADER_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SECTION_FONT  = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SUB_FONT      = Font(name="Arial", bold=True, color="1F4E79", size=10)
BODY_FONT     = Font(name="Arial", size=10)
BOLD_FONT     = Font(name="Arial", bold=True, size=10)

THIN = Side(style="thin", color="B8CCE4")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
CENTER = Alignment(horizontal="center", vertical="center")
LEFT  = Alignment(horizontal="left",   vertical="center", wrap_text=True)
RIGHT = Alignment(horizontal="right",  vertical="center")


def write_excel(records, output_path):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    all_sheet = wb.create_sheet("SEMUA")
    _write_sheet(all_sheet, records, is_summary=True)

    wb.save(output_path)
    print(f"✅ Saved: {output_path}  ({len(records)} records)")

def _write_sheet(ws, records, is_summary=False, section_name=""):
    cols = ["SECTION", "SUB KATEGORI", "KODE ITEM", "NAMA LAYANAN",
            "KELAS KAMAR", "TARIF (Rp)", "LEVEL OPERASI", "TANGGAL TERBIT"]
    if not is_summary:
        cols = [c for c in cols if c != "SECTION"]

    # Header
    for ci, col in enumerate(cols, 1):
        cell = ws.cell(row=1, column=ci, value=col)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = CENTER
        cell.border = BORDER
    ws.row_dimensions[1].height = 20

    # Data
    prev_section = None
    prev_sub = None
    row_num = 2

    for rec in records:
        # Section banner (hanya di sheet SEMUA)
        if is_summary and rec["section"] != prev_section:
            ws.merge_cells(start_row=row_num, start_column=1,
                           end_row=row_num, end_column=len(cols))
            cell = ws.cell(row=row_num, column=1, value=f"▶  TARIF {rec['section']}")
            cell.font = SECTION_FONT
            cell.fill = SECTION_FILL
            cell.alignment = LEFT
            cell.border = BORDER
            ws.row_dimensions[row_num].height = 18
            row_num += 1
            prev_section = rec["section"]
            prev_sub = None

        # Sub-kategori banner
        if rec["sub_kategori"] and rec["sub_kategori"] != prev_sub:
            col_count = len(cols)
            start_col = 2 if is_summary else 1
            ws.merge_cells(start_row=row_num, start_column=start_col,
                           end_row=row_num, end_column=col_count)
            cell = ws.cell(row=row_num, column=start_col,
                           value=f"  {rec['sub_kategori']}")
            cell.font = SUB_FONT
            cell.fill = SUB_FILL
            cell.alignment = LEFT
            cell.border = BORDER
            # Isi kolom pertama kalau summary
            if is_summary:
                ws.cell(row=row_num, column=1, value="").border = BORDER
            ws.row_dimensions[row_num].height = 16
            row_num += 1
            prev_sub = rec["sub_kategori"]

        # Baris data
        fill = ALT_FILL if row_num % 2 == 0 else WHITE_FILL
        values = []
        if is_summary:
            values.append(rec["section"])
        values += [
            rec["sub_kategori"],
            rec["kode_item"],
            rec["nama_layanan"],
            rec["kelas_kamar"],
            rec["tarif"],
            rec["level_operasi"],
            rec["tanggal_terbit"],
        ]
        for ci, val in enumerate(values, 1):
            cell = ws.cell(row=row_num, column=ci, value=val)
            cell.font = BODY_FONT
            cell.fill = fill
            cell.border = BORDER
            if ci == cols.index("TARIF (Rp)") + 1:  # selalu tepat di kolom TARIF
                cell.alignment = RIGHT
                if isinstance(val, int):
                    cell.number_format = '#,##0'
            else:
                cell.alignment = LEFT
        ws.row_dimensions[row_num].height = 15
        row_num += 1

    # Lebar kolom
    col_widths = {
        "SECTION": 28,
        "SUB KATEGORI": 28,
        "KODE ITEM": 14,
        "NAMA LAYANAN": 45,
        "KELAS KAMAR": 16,
        "TARIF (Rp)": 16,
        "LEVEL OPERASI": 16,
        "TANGGAL TERBIT": 14,
    }
    for ci, col in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(ci)].width = col_widths.get(col, 15)

    # Freeze header
    ws.freeze_panes = "A2"

    # Auto filter
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{row_num - 1}"

    # Section title (non-summary)
    if not is_summary and section_name:
        ws.sheet_properties.tabColor = "2E75B6"


def _safe_sheet_name(name):
    """Excel sheet name max 31 chars, no special chars."""
    name = re.sub(r"[\\/*?:\[\]]", " ", name)
    return name[:31].strip()

# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    pdf_files = []

    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            p = Path(arg)
            if p.suffix.lower() == ".pdf" and p.exists():
                pdf_files.append(p)
            elif p.is_dir():
                pdf_files.extend(sorted(p.glob("*.pdf")))
    else:
        pdf_files = sorted(PDF_DIR.glob("*.pdf"))

    if not pdf_files:
        print("❌ Tidak ada file PDF ditemukan.")
        sys.exit(1)

    print(f"📄 Memproses {len(pdf_files)} file PDF...")

    for pdf_path in pdf_files:
        print(f"\n{'='*60}")
        print(f"📄 Memproses: {pdf_path.name}")
        print(f"{'='*60}")
        try:
            recs = parse_pdf(pdf_path)
            for r in recs:
                r["sumber_file"] = pdf_path.name
            output_file = OUTPUT_DIR / (pdf_path.stem + ".xlsx")
            write_excel(recs, output_file)
        except Exception as e:
            print(f"ERROR: {e}")

if __name__ == "__main__":
    main()
