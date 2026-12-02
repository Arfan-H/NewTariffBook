#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
pipeline_buku_tarif.py
======================
SATU pipeline untuk menggantikan:
  normalize_tarif.py  ->  normalisasi_kelas_kamar(_completed).py  ->  clean_titlecase.py
  (+ pengecekan kualitas ala cek_kualitas_data_classNormal.ipynb)

Struktur folder yang diharapkan (script ditaruh sejajar dengan folder grup):

    db_buku_tarif_phase 4_pict/
    ├── pipeline_buku_tarif.py
    ├── EMC/      EMC_Cikarang_v5_1 - Copy.xlsx, EMC_Sentul_v5_2 - Copy.xlsx
    ├── MIKA/     mika_tariff - Bina Husada.xlsx, mika_tariff - Bintaro.xlsx,
    │             mika_tariff2 - Pamulang.xlsx
    └── PRIMAYA/  primaya_tariff - Bekasi Barat.xlsx, primaya_tariff - Bekasi Utara.xlsx,
                  primaya_tariff - Rajawali - Tarif.xlsx
                  (kolom `Golongan` sudah dihapus manual dari file Primaya)

Output (1 file input -> 1 file output, TIDAK digabung). Nama file output
memakai nama file input; isi kolom rumah_sakit memakai nama yang sudah
dirapikan (lihat RUMAH_SAKIT_NAMES / rapikan_nama_rs):

    output_normalized/
    ├── EMC/      EMC_Cikarang_v5_1 - Copy_normalized_notDuplicate.xlsx, ...
    ├── MIKA/     mika_tariff - Bintaro_normalized_notDuplicate.xlsx, ...
    ├── PRIMAYA/  primaya_tariff - Bekasi Barat_normalized_notDuplicate.xlsx, ...
    └── _laporan_pipeline_<timestamp>.xlsx   (ringkasan & cek kualitas)

Kolom output (sama dengan RS Permata Keluarga ..._normalized_notDuplicate.xlsx)
+ service_code & golongan (permintaan user; kolom flag_nan dihapus atas permintaan user):

    service_code | kategori_harga | nama_layanan | golongan | kelas_kamar | tarif |
    group_non_group | nama_group | rumah_sakit | pct_increase | tahun

Langkah per file:
  1. WIDE -> LONG  : semua kolom di kanan `nama_layanan` = kelas harga.
                     Sel "-" / kosong di-skip. Kalau SEMUA kelas "-" -> 1 baris
                     "[NO TARIFF]" dengan tarif 0.
                     Sel tarif berisi TEKS (bukan angka) TIDAK dibuang: barisnya
                     tetap disimpan dengan tarif kosong + ditandai di flag_nan.
  2. KELAS KAMAR   : rapikan spasi, UPPERCASE, buang tanda catatan kaki (* / ,
                     di ujung), lalu mapping exact-match (MAPPING_EXACT).
  3. FORMAT TEKS   : semua teks dirapikan spasinya;
                     kategori_harga -> UPPERCASE, nama_layanan -> Title Case,
                     kelas_kamar -> UPPERCASE.
  4. KOLOM GROUP   : group_non_group="Group", nama_group=GROUP_NAMES[folder]
                     (tidak peka huruf besar/kecil), rumah_sakit=RUMAH_SAKIT_NAMES
                     atau nama file yang dirapikan, pct_increase kosong, tahun=TAHUN.
  5. DEDUP         : hapus baris duplikat (kategori_harga, nama_layanan,
                     kelas_kamar, tarif) -> sisakan yang pertama.
  6. FLAG NaN      : baris yang punya nilai kosong TIDAK dihapus; penandanya
                     (nama kolom yang kosong, lengkap = "OK") hanya dipakai untuk
                     laporan cek kualitas, tidak ditulis sebagai kolom output.
                     (pct_increase memang selalu kosong, jadi tidak dihitung.)

Cara pakai:
    python pipeline_buku_tarif.py
    python pipeline_buku_tarif.py "C:\\Users\\HTL\\Desktop\\db_buku_tarif_phase 3"
    python pipeline_buku_tarif.py "<root>" -o "<folder output>" --tahun 2026
"""

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

# ============================================================================
# KONFIGURASI
# ============================================================================
INPUT_EXTENSIONS = {".xlsx", ".xlsm"}
OUTPUT_DIRNAME = "output_normalized"
OUTPUT_SUFFIX = "_normalized_notDuplicate"
HEADER_SEARCH_LIMIT = 30          # cari baris header di N baris pertama
DEFAULT_TAHUN = 2026

COL_KATEGORI = "kategori_harga"
COL_NAMA = "nama_layanan"
COL_KELAS = "kelas_kamar"
COL_TARIF = "tarif"
COL_FLAG = "flag_nan"
# Tambahan (permintaan user): golongan tindakan dari halaman penggolongan operasi
# (kosong untuk baris tarif biasa). Ikut kunci dedup & konflik.
COL_GOLONGAN = "golongan"
# Tambahan (permintaan user): kode item dari buku tarif, kolom paling kiri. Nomor urut
# (1-4 digit, romawi, huruf tunggal) bukan kode → kosong. Ikut kunci dedup.
COL_KODE = "service_code"

OUT_COLUMNS = [
    COL_KODE, "kategori_harga", "nama_layanan", COL_GOLONGAN, "kelas_kamar", "tarif",
    "group_non_group", "nama_group", "rumah_sakit", "pct_increase", "tahun",
]
DEDUP_KEYS = [COL_KODE, COL_KATEGORI, COL_NAMA, COL_GOLONGAN, COL_KELAS, COL_TARIF]
# Kolom yang dicek kosong/tidak. pct_increase sengaja TIDAK dicek (memang kosong).
NAN_CHECK_COLUMNS = [COL_KATEGORI, COL_NAMA, COL_KELAS, COL_TARIF, "rumah_sakit", "tahun"]
FLAG_OK = "OK"

NO_TARIFF_TAG = "[NO TARIFF]"
NO_TARIFF_CLASS = "Harga"          # nanti ikut dimapping -> UMUM/NON-KELAS

# Nama folder -> isi kolom nama_group. Dicocokkan TANPA peduli huruf besar/kecil
# (folder "PRIMAYA" -> "Primaya"). Folder yang tidak terdaftar tetap diproses,
# nama_group = nama foldernya apa adanya.
GROUP_NAMES = {
    "EMC": "EMC",
    "Mayapada": "Mayapada",
    "Siloam": "Siloam",
    "MIKA": "MIKA",
    "Primaya": "Primaya",
}
GROUP_NON_GROUP = "Group"

# Nama file (tanpa .xlsx) -> isi kolom rumah_sakit. Isi di sini kalau mau nama
# resmi. File yang tidak terdaftar dirapikan otomatis oleh rapikan_nama_rs():
#   "EMC_Cikarang_v5_1 - Copy"          -> "EMC Cikarang"
#   "mika_tariff - Bintaro"             -> "MIKA Bintaro"
#   "primaya_tariff - Rajawali - Tarif" -> "Primaya Rajawali"
RUMAH_SAKIT_NAMES = {
    # "mika_tariff - Bintaro": "RS Mitra Keluarga Bintaro",
}

# ----------------------------------------------------------------------------
# Mapping kelas_kamar (EXACT MATCH, dicek SETELAH di-UPPERCASE & dirapikan spasi).
# Value yang tidak ada di sini dibiarkan apa adanya.
# ----------------------------------------------------------------------------
MAPPING_EXACT = {
    # --- dari normalisasi_kelas_kamar.py (placeholder harga/tarif) ---
    "HARGA": "UMUM/NON-KELAS",
    "TARIF": "UMUM/NON-KELAS",
    "TARIF2": "UMUM/NON-KELAS",
    "TARIF/KELAS I/IMC/ISO/PERINA": "UMUM/KELAS I/IMC/ISO/PERINA",
    "STANDAR": "STANDARD",
    # --- placeholder baru di phase 3 ---
    "TARIFF": "UMUM/NON-KELAS",       # Mayapada
    "PRICE": "UMUM/NON-KELAS",        # Mayapada Tangerang
    "CHARGE": "UMUM/NON-KELAS",       # Mayapada Tangerang
    "TARIF UMUM": "UMUM/NON-KELAS",   # EMC Alam Sutera
    # --- placeholder baru di phase 4 (EMC Cikarang): kolom tarif tunggal per
    #     bagian buku tarif, tidak pernah muncul bersama kolom kelas lain ---
    "TARIF HOME CARE SERVICE": "UMUM/NON-KELAS",
    "TARIF HOT LINE SERVICE": "UMUM/NON-KELAS",
    "TARIF KAMAR ( KELAS )": "UMUM/NON-KELAS",
    "TARIF KONSULTASI DOKTER": "UMUM/NON-KELAS",
    "TARIF TINDAKAN OKUPASI": "UMUM/NON-KELAS",
    "TARIF TINDAKAN POLIKLINIK": "UMUM/NON-KELAS",
    "TARIF TINDAKAN POLIKLINIK GIGI": "UMUM/NON-KELAS",
    "TARIF UNIT GAWAT DARURAT": "UMUM/NON-KELAS",
    # --- beda penulisan untuk kelas yang sama ---
    "VIP /JR. SUITE": "VIP / JR. SUITE",      # Mayapada Tangerang
    "PRES. SUITE": "PRES SUITE",              # Mayapada Kuningan / Lebak Bulus
    "JR. SUITE": "JR SUITE",                  # Mayapada Kuningan
    "ODC/R.J/III": "ODC/RJ/III",              # MIKA Bintaro
}

# Kata yang tetap UPPERCASE saat nama_layanan di-Title Case.
# Kosongkan set ini kalau mau Title Case murni (seperti clean_titlecase.py).
ACRONYMS = {
    "ICU", "ICCU", "NICU", "PICU", "HCU", "IMC", "IGD", "OPD", "ODC", "MCU", "VK",
    "VIP", "VVIP", "GP", "ED", "ER", "OK",
    "MRI", "MRA", "CT", "USG", "EKG", "ECG", "EEG", "EMG", "CTG", "BMD", "OCT",
    "HIV", "HPV", "DNA", "RNA", "PCR", "CRP", "HBSAG", "TSH", "PSA", "CEA", "ANA",
    "IUD", "BHP", "TMJ", "ESWL", "ERCP", "TURP", "PTCA", "PCI", "CABG", "DSA",
    "IV", "IM", "SC", "THT", "KB", "BPJS", "ASI", "UGD", "PET", "SPECT",
}

WHITESPACE_RE = re.compile(r"\s+")
ALPHA_RUN_RE = re.compile(r"[A-Za-z]+")
ROMAN_RE = re.compile(r"^(I{1,3}|IV|VI{0,3}|IX|XI{0,3})$", re.IGNORECASE)
# Sel error Excel (#REF!, #N/A, =#ref!, dst). Kalau ditulis ulang apa adanya,
# openpyxl menganggapnya formula -> jadi #NAME?. Jadi dikosongkan & ditandai.
EXCEL_ERROR_RE = re.compile(r"^=?\s*#(REF!|N/A|VALUE!|DIV/0!|NAME\?|NUM!|NULL!)", re.IGNORECASE)


# ============================================================================
# Helper teks
# ============================================================================
def clean_text(value):
    """Ubah ke string, rapikan spasi berlebih / di awal-akhir. None -> ''."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return WHITESPACE_RE.sub(" ", str(value)).strip()


def clean_cell(value, col_name, catatan):
    """clean_text + buang error Excel / teks diawali '=' (dicatat di `catatan`)."""
    text = clean_text(value)
    if EXCEL_ERROR_RE.match(text) or text.startswith("="):
        catatan.append(f"{col_name} berisi error Excel {text!r}")
        return ""
    return text


def to_title_case(text):
    """Title Case: huruf pertama tiap kata besar, sisanya kecil.
    Tetap UPPERCASE: akronim di ACRONYMS, angka romawi (I, II, III, IV, ...),
    dan huruf yang menempel di belakang angka (3D, 7CM).
    Huruf setelah apostrof tetap kecil (Dokter's)."""
    if not text:
        return text

    def repl(m):
        word = m.group(0)
        if word.upper() in ACRONYMS or ROMAN_RE.match(word):
            return word.upper()
        start = m.start()
        prev = text[start - 1] if start > 0 else ""
        if prev.isdigit():
            return word.upper()
        if prev in ("'", "’"):
            return word.lower()
        return word[:1].upper() + word[1:].lower()

    return ALPHA_RUN_RE.sub(repl, text)


def cari_nama_group(folder):
    """Nama folder -> nama_group (tidak peka huruf besar/kecil)."""
    lookup = {k.lower(): v for k, v in GROUP_NAMES.items()}
    return lookup.get(folder.lower(), folder)


def rapikan_nama_rs(stem, nama_group):
    """Nama file -> isi rumah_sakit. Pakai RUMAH_SAKIT_NAMES kalau ada; kalau
    tidak, buang ' - Copy', versi (_v5_1), prefix 'xxx_tariff2 - ', suffix
    ' - Tarif', lalu tambahkan nama_group di depan kalau belum ada."""
    if stem in RUMAH_SAKIT_NAMES:
        return RUMAH_SAKIT_NAMES[stem]
    nama = re.sub(r"(?i)\s*-\s*copy(\s*\(\d+\))?$", "", stem)
    nama = re.sub(r"(?i)_v\d+(_\d+)*$", "", nama)
    nama = re.sub(r"(?i)^[a-z]+_tarif+\d*\s*-\s*", "", nama)
    nama = re.sub(r"(?i)\s*-\s*tarif+$", "", nama)
    nama = clean_text(nama.replace("_", " "))
    if nama_group.lower() not in nama.lower():
        nama = f"{nama_group} {nama}"
    return nama


def normalize_kelas(value):
    """Rapikan nama kelas kamar: spasi, UPPERCASE, buang * / , di ujung, mapping."""
    text = clean_text(value).upper()
    text = text.rstrip("*/, ").strip()
    return MAPPING_EXACT.get(text, text)


# ============================================================================
# Helper angka (dari normalize_tarif.py)
# ============================================================================
def is_dash(value):
    """True jika sel dianggap 'tidak ada tarif': None, NaN, kosong, '-'."""
    if value is None:
        return True
    if isinstance(value, float) and pd.isna(value):
        return True
    if isinstance(value, str):
        return value.strip() in ("", "-", "–", "—")
    return False


def parse_tarif(value):
    """Return (angka, None) kalau berhasil, atau (None, alasan) kalau gagal."""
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
        return None, clean_text(value)
    return (int(number) if number.is_integer() else number), None


def find_header(rows):
    """Cari baris header yang memuat 'kategori_harga' dan 'nama_layanan'."""
    for r_idx, row in enumerate(rows[:HEADER_SEARCH_LIMIT]):
        names = [clean_text(c).lower() for c in row]
        if COL_KATEGORI in names and COL_NAMA in names:
            return r_idx, names.index(COL_KATEGORI), names.index(COL_NAMA)
    return None


# ============================================================================
# STEP 1: wide -> long
# ============================================================================
def wide_to_long(ws, stats, warnings, label):
    """Return list of dict (kategori_harga, nama_layanan, kelas_kamar, tarif, _catatan)."""
    rows = list(ws.iter_rows(values_only=True))
    found = find_header(rows)
    if not found:
        warnings.append(f"[{label}] header '{COL_KATEGORI}'/'{COL_NAMA}' tidak ditemukan, sheet di-skip.")
        return []

    h_idx, i_kat, i_nama = found
    header = rows[h_idx]
    class_cols = [(c, clean_text(header[c])) for c in range(i_nama + 1, len(header))
                  if clean_text(header[c])]
    if not class_cols:
        warnings.append(f"[{label}] tidak ada kolom kelas harga di kanan '{COL_NAMA}'.")
        return []
    stats["kolom_kelas"] = max(stats["kolom_kelas"], len(class_cols))

    out = []
    for excel_row, row in enumerate(rows[h_idx + 1:], start=h_idx + 2):
        row = tuple(row) + (None,) * (len(header) - len(row))
        catatan_baris = []
        kategori = clean_cell(row[i_kat], COL_KATEGORI, catatan_baris)
        nama = clean_cell(row[i_nama], COL_NAMA, catatan_baris)
        semua_kosong = all(is_dash(row[c]) for c, _ in class_cols)

        if not kategori and not nama and not catatan_baris and semua_kosong:
            stats["baris_kosong_total"] += 1
            continue
        stats["baris_sumber"] += 1
        for cat in catatan_baris:
            warnings.append(f"[{label}] baris {excel_row}: {cat} -> dikosongkan & ditandai")

        if semua_kosong:
            out.append({COL_KATEGORI: kategori, COL_NAMA: f"{nama} {NO_TARIFF_TAG}".strip(),
                        COL_KELAS: NO_TARIFF_CLASS, COL_TARIF: 0,
                        "_catatan": "; ".join(catatan_baris)})
            stats["baris_no_tariff"] += 1
            continue

        for c, class_name in class_cols:
            value = row[c]
            if is_dash(value):
                continue
            tarif, teks_asli = parse_tarif(value)
            catatan = list(catatan_baris)
            if teks_asli is not None:
                # JANGAN dibuang: simpan barisnya, tarif kosong, teks asli dicatat
                stats["sel_tarif_teks"] += 1
                if re.fullmatch(r"#+", teks_asli):
                    # sel '########' = angka terpotong saat disalin dari Excel/PDF
                    teks_asli = f"{teks_asli} (angka terpotong di sumber, cek PDF)"
                warnings.append(f"[{label}] baris {excel_row}, kolom '{class_name}': "
                                f"tarif berupa teks {teks_asli!r} -> tarif dikosongkan & ditandai")
                catatan.append(f"teks asli tarif: {teks_asli}")
            out.append({COL_KATEGORI: kategori, COL_NAMA: nama, COL_KELAS: class_name,
                        COL_TARIF: tarif, "_catatan": "; ".join(catatan)})
    return out


# ============================================================================
# STEP 2-6: normalisasi, format, kolom group, dedup, flag NaN
# ============================================================================
def build_flag(row):
    kosong = []
    for col in NAN_CHECK_COLUMNS:
        v = row[col]
        if v is None or (isinstance(v, float) and pd.isna(v)) or (isinstance(v, str) and v == ""):
            kosong.append(col)
    if not kosong:
        return FLAG_OK
    flag = "NaN: " + ", ".join(kosong)
    if row["_catatan"]:
        flag += f" ({row['_catatan']})"
    return flag


def transform(records, nama_group, rumah_sakit, tahun, stats, kelas_log):
    df = pd.DataFrame(records, columns=[COL_KODE, COL_KATEGORI, COL_NAMA, COL_GOLONGAN, COL_KELAS,
                                        COL_TARIF, "_catatan"])
    df[COL_GOLONGAN] = df[COL_GOLONGAN].map(clean_text)
    df[COL_KODE] = df[COL_KODE].map(clean_text)

    # --- kelas_kamar ---
    asli = df[COL_KELAS].copy()
    df[COL_KELAS] = asli.map(normalize_kelas)
    for a, b in zip(asli, df[COL_KELAS]):
        if a != b:
            kelas_log[(a, b)] = kelas_log.get((a, b), 0) + 1

    # --- format teks ---
    df[COL_KATEGORI] = df[COL_KATEGORI].map(clean_text).str.upper()
    df[COL_NAMA] = df[COL_NAMA].map(clean_text).map(to_title_case)

    # --- tarif numerik (teks yang gagal di-parse sudah jadi None -> NaN) ---
    df[COL_TARIF] = pd.to_numeric(df[COL_TARIF], errors="coerce")

    # --- kolom group / identitas ---
    df["group_non_group"] = GROUP_NON_GROUP
    df["nama_group"] = nama_group
    df["rumah_sakit"] = rumah_sakit
    df["pct_increase"] = pd.NA
    df["tahun"] = tahun

    # --- dedup ---
    n_before = len(df)
    df = df.drop_duplicates(subset=DEDUP_KEYS, keep="first").reset_index(drop=True)
    stats["duplikat_dihapus"] = n_before - len(df)

    # --- flag NaN (kosong -> ditandai, bukan dihapus) ---
    df[COL_FLAG] = df.apply(build_flag, axis=1)
    stats["baris_flag_nan"] = int((df[COL_FLAG] != FLAG_OK).sum())

    # --- konflik: kombinasi sama tapi tarif beda (TIDAK dihapus, cuma dilaporkan) ---
    key3 = [COL_KATEGORI, COL_NAMA, COL_GOLONGAN, COL_KELAS]
    # (baris kembar dengan service_code berbeda tetapi tarif SAMA bukan konflik)
    n_tarif = df.groupby(key3, dropna=False)[COL_TARIF].transform("nunique")
    konflik = df[n_tarif > 1].sort_values(key3)
    stats["baris_konflik_tarif"] = len(konflik)

    stats["baris_hasil"] = len(df)
    return df[OUT_COLUMNS + [COL_FLAG]], konflik[key3 + [COL_TARIF]]


# ============================================================================
# Tulis output
# ============================================================================
def write_output(dst, df):
    dst.parent.mkdir(parents=True, exist_ok=True)
    df[OUT_COLUMNS].to_excel(dst, sheet_name="normalized", index=False)

    wb = load_workbook(dst)
    ws = wb.active
    font = Font(name="Arial", size=10)
    bold = Font(name="Arial", size=10, bold=True)
    for cell in ws[1]:
        cell.font = bold
        cell.alignment = Alignment(horizontal="left")
    tarif_idx = OUT_COLUMNS.index(COL_TARIF)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = font
        row[tarif_idx].number_format = "#,##0"
    widths = [16, 45, 60, 24, 22, 14, 16, 14, 38, 13, 8]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(OUT_COLUMNS))}{ws.max_row}"
    wb.save(dst)


def autofit(path):
    wb = load_workbook(path)
    for ws in wb.worksheets:
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        for col_cells in ws.columns:
            length = max((len(str(c.value)) if c.value is not None else 0) for c in col_cells)
            ws.column_dimensions[get_column_letter(col_cells[0].column)].width = min(max(length + 2, 10), 70)
    wb.save(path)


# ============================================================================
# Proses satu file
# ============================================================================
def process_file(src, group_folder, out_dir, tahun, kelas_log):
    stats = {"group": group_folder, "file": src.name, "kolom_kelas": 0, "baris_sumber": 0,
             "baris_kosong_total": 0, "baris_no_tariff": 0, "sel_tarif_teks": 0}
    warnings = []

    wb = load_workbook(src, data_only=True, read_only=True)
    records = []
    try:
        for ws in wb.worksheets:
            records.extend(wide_to_long(ws, stats, warnings, f"{src.name}/{ws.title}"))
    finally:
        wb.close()

    if not records:
        print(f"  ! Tidak ada data dari {src.name}")
        for w in warnings:
            print("    -", w)
        return None, None, None, warnings

    nama_group = cari_nama_group(group_folder)
    rumah_sakit = rapikan_nama_rs(src.stem, nama_group)
    stats["rumah_sakit"] = rumah_sakit
    df, konflik = transform(records, nama_group, rumah_sakit, tahun, stats, kelas_log)

    dst = out_dir / group_folder / f"{src.stem}{OUTPUT_SUFFIX}.xlsx"
    write_output(dst, df)
    stats["output"] = str(dst)

    print(f"  Baris sumber        : {stats['baris_sumber']:,}")
    print(f"  Kolom kelas harga   : {stats['kolom_kelas']}")
    print(f"  Baris [NO TARIFF]   : {stats['baris_no_tariff']:,}")
    print(f"  Duplikat dihapus    : {stats['duplikat_dihapus']:,}")
    print(f"  Baris ditandai NaN  : {stats['baris_flag_nan']:,}")
    print(f"  Konflik tarif       : {stats['baris_konflik_tarif']:,} baris (dilaporkan, tidak dihapus)")
    print(f"  Baris hasil         : {stats['baris_hasil']:,}")
    print(f"  Output              : {dst}")
    for w in warnings[:10]:
        print("  ! ", w)
    if len(warnings) > 10:
        print(f"  ! ... dan {len(warnings) - 10} peringatan lain (lihat laporan)")

    if len(konflik):
        konflik.insert(0, "file", src.name)
    return stats, df, konflik, warnings


# ============================================================================
# Cek kualitas akhir (ringkasan dari cek_kualitas_data_classNormal.ipynb)
# ============================================================================
def cek_whitespace(df_all):
    rows = []
    for col in [COL_KATEGORI, COL_NAMA, COL_KELAS, "rumah_sakit"]:
        s = df_all[col].dropna().astype(str)
        bad = s[(s != s.str.strip()) | s.str.contains(r" {2,}", regex=True)]
        for (file_name, nilai), n in df_all.loc[bad.index].groupby(["rumah_sakit", col]).size().items():
            rows.append({"rumah_sakit": file_name, "kolom": col, "nilai": f"«{nilai}»", "jumlah": n})
    return pd.DataFrame(rows, columns=["rumah_sakit", "kolom", "nilai", "jumlah"])


def cek_format(df_all):
    """Pastikan aturan UPPERCASE / Title Case benar-benar terpenuhi."""
    hasil = []
    for col, aturan in [(COL_KATEGORI, "UPPERCASE"), (COL_KELAS, "UPPERCASE")]:
        s = df_all[col].dropna().astype(str)
        hasil.append({"kolom": col, "aturan": aturan, "jumlah_melanggar": int((s != s.str.upper()).sum())})
    s = df_all[COL_NAMA].dropna().astype(str)
    hasil.append({"kolom": COL_NAMA, "aturan": "Title Case",
                  "jumlah_melanggar": int((s != s.map(to_title_case)).sum())})
    hasil.append({"kolom": "(semua)", "aturan": f"duplikat {DEDUP_KEYS}",
                  "jumlah_melanggar": int(df_all.duplicated(subset=["rumah_sakit"] + DEDUP_KEYS).sum())})
    return pd.DataFrame(hasil)


# ============================================================================
# Main
# ============================================================================
def find_input_files(root, out_dir):
    files = []
    for sub in sorted(p for p in root.iterdir() if p.is_dir()):
        if sub.resolve() == out_dir.resolve() or sub.name.startswith((".", "_")):
            continue
        for f in sorted(sub.iterdir()):
            if (f.is_file() and f.suffix.lower() in INPUT_EXTENSIONS
                    and not f.name.startswith("~$")
                    and OUTPUT_SUFFIX not in f.stem):
                files.append((sub.name, f))
    return files


def main():
    ap = argparse.ArgumentParser(description="Pipeline normalisasi buku tarif (wide->long, "
                                             "kelas kamar, title case, dedup, flag NaN).")
    ap.add_argument("root", nargs="?", default=str(Path(__file__).resolve().parent),
                    help="Folder root berisi subfolder grup (default: folder script ini)")
    ap.add_argument("-o", "--output", help=f"Folder output (default: <root>/{OUTPUT_DIRNAME})")
    ap.add_argument("--tahun", type=int, default=DEFAULT_TAHUN, help=f"Isi kolom tahun (default {DEFAULT_TAHUN})")
    args = ap.parse_args()

    root = Path(args.root).expanduser()
    if not root.is_dir():
        sys.exit(f"ERROR: folder root tidak ditemukan: {root}")
    out_dir = Path(args.output).expanduser() if args.output else root / OUTPUT_DIRNAME
    out_dir.mkdir(parents=True, exist_ok=True)

    files = find_input_files(root, out_dir)
    if not files:
        sys.exit(f"ERROR: tidak ada file Excel di subfolder {root}")

    print(f"Root   : {root}")
    print(f"Output : {out_dir}")
    print(f"Jumlah file: {len(files)}\n")

    kelas_log, all_stats, all_df, all_konflik, all_warn = {}, [], [], [], []
    for group, f in files:
        print(f"[{group}/{f.name}]")
        try:
            result = process_file(f, group, out_dir, args.tahun, kelas_log)
            if result[0] is not None:
                stats, df, konflik, warns = result
                all_stats.append(stats)
                all_df.append(df)
                if len(konflik):
                    all_konflik.append(konflik)
                all_warn += [{"file": f.name, "peringatan": w} for w in warns]
        except Exception as e:  # satu file gagal tidak menghentikan yang lain
            print(f"  ! GAGAL: {type(e).__name__}: {e}")
            all_warn.append({"file": f.name, "peringatan": f"GAGAL: {type(e).__name__}: {e}"})
        print()

    if not all_df:
        sys.exit("Tidak ada file yang berhasil diproses.")

    # ---------------- laporan gabungan ----------------
    df_all = pd.concat(all_df, ignore_index=True)
    df_stats = pd.DataFrame(all_stats)
    df_kelas = (df_all.groupby(["nama_group", COL_KELAS]).size()
                .reset_index(name="jumlah_baris").sort_values(["nama_group", "jumlah_baris"],
                                                              ascending=[True, False]))
    df_map = pd.DataFrame([{"kelas_asli": a, "kelas_baru": b, "jumlah_baris": n}
                           for (a, b), n in sorted(kelas_log.items(), key=lambda x: -x[1])])
    df_nan = df_all[df_all[COL_FLAG] != FLAG_OK]
    df_konflik = pd.concat(all_konflik, ignore_index=True) if all_konflik else pd.DataFrame()
    df_ws = cek_whitespace(df_all)
    df_fmt = cek_format(df_all)
    df_tipe = df_all.dtypes.astype(str).reset_index()
    df_tipe.columns = ["kolom", "dtype"]

    laporan = out_dir / f"_laporan_pipeline_{datetime.now():%Y%m%d_%H%M}.xlsx"
    with pd.ExcelWriter(laporan, engine="openpyxl") as w:
        df_stats.to_excel(w, sheet_name="Rekap_per_File", index=False)
        df_fmt.to_excel(w, sheet_name="Cek_Format", index=False)
        df_tipe.to_excel(w, sheet_name="Tipe_Data", index=False)
        df_kelas.to_excel(w, sheet_name="Unique_Kelas_Kamar", index=False)
        df_map.to_excel(w, sheet_name="Mapping_Kelas_Terpakai", index=False)
        df_nan.to_excel(w, sheet_name="Baris_Flag_NaN", index=False)
        df_ws.to_excel(w, sheet_name="Whitespace_Anomali", index=False)
        if len(df_konflik):
            df_konflik.to_excel(w, sheet_name="Konflik_Tarif", index=False)
        if all_warn:
            pd.DataFrame(all_warn).to_excel(w, sheet_name="Peringatan", index=False)
    autofit(laporan)

    print("=" * 70)
    print(f"Selesai: {len(all_stats)}/{len(files)} file berhasil diproses.")
    print(f"Total baris output     : {len(df_all):,}")
    print(f"Total duplikat dihapus : {int(df_stats['duplikat_dihapus'].sum()):,}")
    print(f"Total baris flag NaN   : {len(df_nan):,}")
    print(f"Unique kelas_kamar     : {df_all[COL_KELAS].nunique()}")
    print("Cek format:")
    for _, r in df_fmt.iterrows():
        status = "OK" if r["jumlah_melanggar"] == 0 else f"{r['jumlah_melanggar']} melanggar"
        print(f"  - {r['kolom']:<15} {r['aturan']:<55} {status}")
    print(f"Laporan                : {laporan}")
    sys.exit(0 if len(all_stats) == len(files) else 1)


if __name__ == "__main__":
    main()
