#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
normalize_tarif.py
==================
Menormalisasi buku tarif (Excel) dari format lebar (satu kolom per kelas
kamar) menjadi format panjang:

    kategori_harga | nama_layanan | kelas_kamar | tarif

Aturan:
  1. Semua kolom di sebelah kanan `nama_layanan` dianggap kelas harga
     (OPD, OPD EXECUTIVE, ED, BASIC, ..., SUITE, TARIF, KELAS 1, dst).
     Nama kolom dibaca dari header, jadi tiap file boleh punya kolom berbeda.
  2. Sel berisi "-" (atau "- ", atau kosong) di-skip.
  3. Sel berisi teks/kode yang bukan angka (mis. "XR001") juga di-skip
     (dianggap tidak ada tarif), tanpa peringatan.
  4. Jika SEMUA kelas harga di satu baris tidak punya tarif (semua "-",
     kosong, atau kode), maka baris itu dibuat 1 baris saja:
     kelas_kamar = "Harga", tarif = 0, dan nama_layanan diberi akhiran
     " [NO TARIFF]" -- kecuali nama_layanan sudah mengandung kata
     "NO TARIF"/"NO TARIFF" (mis. "... (NO TARIFF)"), maka tidak ditambah lagi.
  5. Angka 0 asli di sumber dianggap tarif valid (bukan NO TARIFF).
  6. Satu file input -> satu file output (.xlsx) di folder output.

Contoh pemakaian:
  python normalize_tarif.py "C:\\path\\input" -o "C:\\path\\output"
"""

import argparse
import re
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

# ----------------------------------------------------------------------------
# Konfigurasi
# ----------------------------------------------------------------------------
INPUT_EXTENSIONS = {".xlsx", ".xlsm"}
OUTPUT_SUFFIX = "_normalized"
NO_TARIFF_TAG = "[NO TARIFF]"
NO_TARIFF_CLASS = "Harga"
HEADER_SEARCH_LIMIT = 30  # cari baris header di N baris pertama

# Deteksi nama yang sudah bertanda no tarif: "NO TARIF", "NO TARIFF", "(NO TARIFF)", dst.
NO_TARIFF_PATTERN = re.compile(r"no\s*tarif", re.IGNORECASE)

COL_KATEGORI = "kategori_harga"
COL_NAMA = "nama_layanan"
# Nama header alternatif yang dianggap sama (huruf besar/kecil diabaikan)
KATEGORI_ALIASES = {"kategori_harga", "section"}
NAMA_ALIASES = {"nama_layanan", "item name"}
OUT_HEADERS = ["kategori_harga", "nama_layanan", "kelas_kamar", "tarif"]


# ----------------------------------------------------------------------------
# Helper
# ----------------------------------------------------------------------------
def clean_text(value):
    """Ubah ke string, rapikan spasi di awal/akhir."""
    if value is None:
        return ""
    return str(value).strip()


def is_dash(value):
    """True jika sel dianggap 'tidak ada tarif': None, kosong, '-', '- '."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() in ("", "-", "–", "—")
    return False


def parse_tarif(value):
    """
    Ubah nilai sel menjadi angka.
    Return (angka, None) jika berhasil, atau (None, alasan) jika gagal.
    Mendukung angka asli maupun teks seperti '21,000' atau 'Rp 21.000'.
    """
    if isinstance(value, bool):
        return None, "nilai boolean"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value.is_integer():
            return int(value), None
        return value, None

    text = str(value).strip()
    text = re.sub(r"(?i)^rp\.?\s*", "", text)
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", text):      # 21,000 / 1,234.50
        text = text.replace(",", "")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", text):    # 21.000 / 1.234,50
        text = text.replace(".", "").replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None, f"tidak bisa dibaca sebagai angka: {value!r}"
    return (int(number) if number.is_integer() else number), None


def has_no_tariff_tag(name):
    """True jika nama sudah mengandung kata 'NO TARIF' / 'NO TARIFF'."""
    return bool(NO_TARIFF_PATTERN.search(name))


def find_header(rows):
    """
    Cari baris header. Return (index_baris, idx_kategori, idx_nama, catatan).
    1) Cari baris yang memuat nama header standar/alias
       (kategori_harga|section, nama_layanan|item name).
    2) Jika tidak ada, fallback: baris pertama yang terisi, kolom A = kategori,
       kolom B = nama layanan (dengan catatan peringatan).
    """
    for r_idx, row in enumerate(rows[:HEADER_SEARCH_LIMIT]):
        names = [clean_text(c).lower() for c in row]
        i_kat = next((i for i, n in enumerate(names) if n in KATEGORI_ALIASES), None)
        i_nama = next((i for i, n in enumerate(names) if n in NAMA_ALIASES), None)
        if i_kat is not None and i_nama is not None:
            return r_idx, i_kat, i_nama, None

    for r_idx, row in enumerate(rows[:HEADER_SEARCH_LIMIT]):
        if sum(1 for c in row if clean_text(c)) >= 3:
            return r_idx, 0, 1, "header tidak standar, memakai kolom A = kategori & kolom B = nama layanan"
    return None


# ----------------------------------------------------------------------------
# Proses satu sheet
# ----------------------------------------------------------------------------
def normalize_sheet(ws, stats, warnings, label):
    """Kembalikan list baris hasil normalisasi dari satu worksheet."""
    rows = list(ws.iter_rows(values_only=True))
    found = find_header(rows)
    if not found:
        warnings.append(
            f"[{label}] header kategori/nama layanan tidak ditemukan, sheet di-skip."
        )
        return []

    h_idx, i_kat, i_nama, note = found
    if note:
        warnings.append(f"[{label}] {note} (header terbaca: {clean_text(rows[h_idx][i_kat])!r}, {clean_text(rows[h_idx][i_nama])!r})")
    header = rows[h_idx]

    # Kelas harga = semua kolom bernama di kanan nama_layanan
    class_cols = []
    for c in range(i_nama + 1, len(header)):
        name = clean_text(header[c])
        if name:
            class_cols.append((c, name))

    if not class_cols:
        warnings.append(f"[{label}] tidak ada kolom kelas harga di kanan '{COL_NAMA}'.")
        return []

    out = []
    for r_offset, row in enumerate(rows[h_idx + 1:], start=h_idx + 2):
        row = tuple(row) + (None,) * (len(header) - len(row))  # pad baris pendek
        kategori = clean_text(row[i_kat])
        nama = clean_text(row[i_nama])

        # baris kosong total -> skip
        if not kategori and not nama and all(is_dash(row[c]) for c, _ in class_cols):
            stats["blank_rows"] += 1
            continue

        stats["source_rows"] += 1

        # Peringatan data sumber yang janggal (baris tetap diproses apa adanya)
        if not nama:
            warnings.append(f"[{label}] baris {r_offset}: nama_layanan kosong")
        if not kategori:
            warnings.append(f"[{label}] baris {r_offset}: kategori_harga kosong")

        # Nilai efektif per kelas: angka jika ada tarif, None jika "-", kosong, atau kode/teks
        values = []
        for c, class_name in class_cols:
            value = row[c]
            if is_dash(value):
                stats["dash_cells_skipped"] += 1
                values.append((class_name, None))
                continue
            tarif, err = parse_tarif(value)
            if err:  # teks/kode non-angka (mis. "XR001") -> skip
                stats["code_cells_skipped"] += 1
                values.append((class_name, None))
                continue
            values.append((class_name, tarif))

        # --- CEK DULU: apakah semua kelas harga tidak punya tarif? ---
        if all(t is None for _, t in values):
            if has_no_tariff_tag(nama):
                nama_out = nama  # sudah ada tag, jangan dobel
                stats["no_tariff_already_tagged"] += 1
            else:
                nama_out = f"{nama} {NO_TARIFF_TAG}".strip()
            out.append([kategori, nama_out, NO_TARIFF_CLASS, 0])
            stats["no_tariff_rows"] += 1
            continue

        # --- Normalisasi per kelas, skip yang tidak punya tarif ---
        for class_name, tarif in values:
            if tarif is not None:
                out.append([kategori, nama, class_name, tarif])

    stats["class_columns"] = max(stats.get("class_columns", 0), len(class_cols))
    return out


# ----------------------------------------------------------------------------
# Proses satu file
# ----------------------------------------------------------------------------
def process_file(src, dst_dir):
    stats = {
        "source_rows": 0,
        "blank_rows": 0,
        "no_tariff_rows": 0,
        "dash_cells_skipped": 0,
        "code_cells_skipped": 0,
        "no_tariff_already_tagged": 0,
    }
    warnings = []

    wb = load_workbook(src, data_only=True, read_only=True)
    all_rows = []
    try:
        for ws in wb.worksheets:
            all_rows.extend(normalize_sheet(ws, stats, warnings, f"{src.name}/{ws.title}"))
    finally:
        wb.close()

    if not all_rows:
        print(f"  ! Tidak ada data yang dihasilkan dari {src.name}")
        for w in warnings:
            print("    -", w)
        return False

    dst = dst_dir / f"{src.stem}{OUTPUT_SUFFIX}.xlsx"
    write_output(dst, all_rows)

    print(f"  Baris sumber        : {stats['source_rows']:,}")
    print(f"  Kolom kelas harga   : {stats['class_columns']}")
    print(f"  Baris [NO TARIFF]   : {stats['no_tariff_rows']:,}")
    print(f"  Sel '-' di-skip     : {stats['dash_cells_skipped']:,}")
    if stats["no_tariff_already_tagged"]:
        print(f"    (sudah bertanda NO TARIF di sumber, tidak ditambah lagi: {stats['no_tariff_already_tagged']:,})")
    if stats["code_cells_skipped"]:
        print(f"  Sel kode/teks di-skip: {stats['code_cells_skipped']:,}")
    print(f"  Baris hasil         : {len(all_rows):,}")
    print(f"  Output              : {dst}")
    for w in warnings[:20]:
        print("  ! ", w)
    if len(warnings) > 20:
        print(f"  ! ... dan {len(warnings) - 20} peringatan lain")
    return True


def write_output(dst, rows):
    wb = Workbook(write_only=False)
    ws = wb.active
    ws.title = "normalized"

    font = Font(name="Arial", size=10)
    bold = Font(name="Arial", size=10, bold=True)

    ws.append(OUT_HEADERS)
    for cell in ws[1]:
        cell.font = bold
        cell.alignment = Alignment(horizontal="left")

    for r in rows:
        ws.append(r)

    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = font
        row[3].number_format = "#,##0"  # kolom tarif

    widths = [45, 60, 18, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:D{ws.max_row}"

    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(
        description="Normalisasi buku tarif Excel (kelas kamar -> baris).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='Contoh:\n  python normalize_tarif.py "C:\\data\\input" -o "C:\\data\\output"',
    )
    ap.add_argument("input", help="Folder berisi file Excel (.xlsx/.xlsm) sumber")
    ap.add_argument(
        "-o", "--output",
        help="Folder output (default: subfolder 'output' di dalam folder input)",
    )
    args = ap.parse_args()

    in_dir = Path(args.input).expanduser()
    if not in_dir.is_dir():
        sys.exit(f"ERROR: folder input tidak ditemukan: {in_dir}")
    out_dir = Path(args.output).expanduser() if args.output else in_dir / "output"

    files = sorted(
        p for p in in_dir.iterdir()
        if p.is_file()
        and p.suffix.lower() in INPUT_EXTENSIONS
        and not p.name.startswith("~$")             # file temp Excel
        and not p.stem.endswith(OUTPUT_SUFFIX)      # hindari memproses hasil sendiri
    )
    if not files:
        sys.exit(f"ERROR: tidak ada file .xlsx/.xlsm di {in_dir}")

    print(f"Input  : {in_dir}")
    print(f"Output : {out_dir}")
    print(f"Jumlah file: {len(files)}\n")

    ok = 0
    for f in files:
        print(f"[{f.name}]")
        try:
            if process_file(f, out_dir):
                ok += 1
        except Exception as e:  # satu file gagal tidak menghentikan yang lain
            print(f"  ! GAGAL: {type(e).__name__}: {e}")
        print()

    print(f"Selesai: {ok}/{len(files)} file berhasil diproses.")
    sys.exit(0 if ok == len(files) else 1)


if __name__ == "__main__":
    main()
