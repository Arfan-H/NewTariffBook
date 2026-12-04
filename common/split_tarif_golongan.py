"""
split_tarif_golongan.py
=======================
Memecah satu file db ready (<RS>/output/db ready/<stem>_normalized_notDuplicate.xlsx) menjadi
format upload yang dipakai user (acuan contoh-tarif.csv / contoh-golongan.csv):

    db ready - Tarif/<stem>...xlsx      rumah_sakit, group_non_group, nama_group, kategori_harga,
                                        nama_layanan, kelas_kamar, tahun, tarif
    db ready - Golongan/<stem>...xlsx   rumah_sakit, tahun, specialty, golongan, service_code,
                                        nama_layanan
    csv/db ready - tarif/<stem>...csv   (idem, pemisah ';')
    csv/db ready - penggolongan/<stem>...csv

Aturan (keputusan user di fase 5):
  - Golongan = baris daftar penggolongan: kolom golongan terisi, kelas UMUM/NON-KELAS, tarif 0
    (bukan [NO TARIFF]). specialty = kategori_harga tanpa awalan judul bagian
    ("PENGGOLONGAN OPERASI - BEDAH UMUM" → "BEDAH UMUM"). Label golongan apa adanya.
  - Tarif = semua baris lain (termasuk tarif per golongan). Baris kembar persis (karena
    service_code tidak ikut di file Tarif) dibuang, sisakan satu.
  - CSV: UTF-8 (BOM), pemisah ';', tanpa tanda kutip: ';' di data → ',', '"' dibuang;
    koma di specialty / golongan → " / " (filter Supabase dipisah koma).

Hanya dipakai untuk RS baru (MIKA); file fase 5 di folder root sudah ditambal manual oleh user
dan tidak dibuat ulang.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline_buku_tarif as pl  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TARIF_DIR = ROOT / "db ready - Tarif"
GOLONGAN_DIR = ROOT / "db ready - Golongan"
CSV_TARIF_DIR = ROOT / "csv" / "db ready - tarif"
CSV_GOLONGAN_DIR = ROOT / "csv" / "db ready - penggolongan"

TARIF_COLS = ["rumah_sakit", "group_non_group", "nama_group", "kategori_harga", "nama_layanan",
              "kelas_kamar", "tahun", "tarif"]
GOLONGAN_COLS = ["rumah_sakit", "tahun", "specialty", "golongan", "service_code", "nama_layanan"]
GOLONGAN_CLASS = "UMUM/NON-KELAS"
WIDTH = {"rumah_sakit": 34, "group_non_group": 16, "nama_group": 14, "kategori_harga": 45,
         "nama_layanan": 60, "kelas_kamar": 22, "tahun": 8, "tarif": 14, "specialty": 40,
         "golongan": 24, "service_code": 16}
SECTION_PREFIX_RE = re.compile(r"^(DAFTAR\s+)?(PENGGOLONGAN|GOLONGAN)[^-]*?\s+-\s+", re.I)


def _specialty(kategori: str) -> str:
    k = str(kategori or "").strip()
    m = SECTION_PREFIX_RE.match(k)
    if m:
        return k[m.end():]
    return "" if re.match(r"^(DAFTAR\s+)?(PENGGOLONGAN|GOLONGAN)\b", k, re.I) else k


def split_frames(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    gol = df[pl.COL_GOLONGAN].fillna("").astype(str).str.strip()
    tarif = pd.to_numeric(df[pl.COL_TARIF], errors="coerce").fillna(0)
    is_gol = (gol != "") & (df[pl.COL_KELAS] == GOLONGAN_CLASS) & (tarif == 0) & \
        ~df[pl.COL_NAMA].astype(str).str.contains(re.escape(pl.NO_TARIFF_TAG))
    g = df[is_gol].copy()
    g["specialty"] = g[pl.COL_KATEGORI].map(_specialty)
    g = g[GOLONGAN_COLS].drop_duplicates()
    t = df[~is_gol][TARIF_COLS].drop_duplicates()
    return t, g


def _write_xlsx(df: pd.DataFrame, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    df.to_excel(dst, sheet_name="normalized", index=False)
    wb = load_workbook(dst)
    ws = wb["normalized"]
    font, bold = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    cols = list(df.columns)
    for c in ws[1]:
        c.font, c.alignment = bold, Alignment(horizontal="left")
    ti = cols.index("tarif") if "tarif" in cols else None
    si = cols.index("service_code") if "service_code" in cols else None
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = font
        if ti is not None:
            row[ti].number_format = "#,##0"
        if si is not None:
            row[si].number_format = "@"
    for i, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = WIDTH.get(c, 16)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{ws.max_row}"
    wb.save(dst)


def _cell(v, col: str) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).replace(";", ",").replace('"', "")
    if col in ("specialty", "golongan"):
        s = re.sub(r"\s*,\s*", " / ", s)
    return s


def _write_csv(df: pd.DataFrame, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    cols = list(df.columns)
    with open(dst, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";", quoting=csv.QUOTE_NONE, escapechar=None, quotechar=None,
                       lineterminator="\n")
        w.writerow(cols)
        for row in df.itertuples(index=False):
            w.writerow([_cell(v, c) for v, c in zip(row, cols)])


def split_file(db_xlsx: Path) -> dict:
    df = pd.read_excel(db_xlsx, sheet_name=0, dtype={pl.COL_KODE: str})
    t, g = split_frames(df)
    name = db_xlsx.name
    _write_xlsx(t, TARIF_DIR / name)
    _write_csv(t, CSV_TARIF_DIR / Path(name).with_suffix(".csv").name)
    if len(g):
        _write_xlsx(g, GOLONGAN_DIR / name)
        _write_csv(g, CSV_GOLONGAN_DIR / Path(name).with_suffix(".csv").name)
    return {"tarif": len(t), "golongan": len(g), "kembar_dibuang": len(df) - len(t) - len(g)}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(p, split_file(Path(p)))
