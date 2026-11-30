"""
siloam_hybrid_pipeline.py
==========================
Hybrid pipeline — rule-based v9 primary + post-processing fixes.

Post-processing yang dilakukan (tanpa LLM):
  FIX A  — Tarif salah 100x: format "5.013.500,00" dibaca jadi 501350000
            padahal harusnya 5013500. Deteksi dari raw_price_text berformat
            X.XXX.XXX,XX (titik=ribuan, koma=desimal) lalu re-parse dengan benar.

  FIX B  — Kode item nyatu di item_name: "KJ-9705000032 NAMA ITEM ..." 
            atau "TB9707070001 Cleanser Bright ..."
            Ekstrak kode dari awal item_name, pindahkan ke kolom item_code.

  FIX C  — item_name kosong tapi kode sama ada nama di baris lain (per file):
            propagate nama dari kode yang identik dalam file yang sama.

  FIX D  — item_name kosong, tidak ada kode, tapi section terlihat seperti
            nama prosedur (bukan kategori besar): pakai section sebagai nama.

  FIX E  — 3 baris Yogyakarta: raw_price_text berupa tanggal (1705060004 dst),
            bukan tarif → null-kan.

  FIX FLAG — Relax kriteria flag review:
            - Hapus flag "item_code kosong" (wajar untuk tarif Siloam)
            - Hapus flag "tarif null" (wajar untuk kolom kelas yang kosong)
            - Naikkan threshold "tarif terlalu besar" → 10 miliar
            - Hasil: review list turun dari 202.970 → hanya item yang benar bermasalah

Cara pakai:
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx
  python siloam_hybrid_pipeline.py satu_file.pdf -o output/result.xlsx

Pastikan siloam_parserv9.py ada di folder yang sama.

Install:
  pip install pymupdf pandas openpyxl python-dotenv
"""

import os
import re
import sys
import json
import traceback
import argparse
from pathlib import Path
from typing import Optional

import pandas as pd
from dotenv import load_dotenv

from siloam_parserv9 import parse_pdf as rule_parse_pdf

load_dotenv()


# ─────────────────────────────────────────────────────────────────────────────
# REGEX
# ─────────────────────────────────────────────────────────────────────────────

# Kode item Siloam — bisa diawali prefix huruf + dash atau tidak
# Contoh: KJ-9705000032, LV9705000062, TB9707070001, 4108000066, 1204000003
_CODE_PREFIX_RE = re.compile(
    r'^([A-Z]{1,4}-?\d{7,13}[A-Z]?)\s+(.+)$',
    re.DOTALL
)

# Format harga Indonesia dengan koma desimal: 5.013.500,00 atau 187.500,00
# Titik = pemisah ribuan, koma = desimal (,00 artinya sen)
_IDR_DECIMAL_RE = re.compile(r'^-?[\d]{1,3}(?:\.\d{3})*,\d{1,2}$')

# raw_price_text berupa angka panjang yang terlihat seperti tanggal/ID (Yogyakarta)
_DATE_LIKE_RE = re.compile(r'^170[0-9]{7,}$')

# Section yang terlihat seperti nama prosedur (bukan kategori besar)
# Ciri: diawali angka+titik, atau mengandung kata prosedur
_PROCEDURE_SECTION_RE = re.compile(
    r'^\d+\.\s+\S',      # "1. Discograph (1 level)"
)


# ─────────────────────────────────────────────────────────────────────────────
# FIX A — Re-parse tarif format IDR dengan koma desimal
# ─────────────────────────────────────────────────────────────────────────────

def reparse_idr_decimal(raw: str) -> Optional[int]:
    """
    '5.013.500,00' → 5013500
    '187.500,00'   → 187500
    '29.072.500,00'→ 29072500
    Buang koma+desimal, hapus titik ribuan, convert ke int.
    """
    raw = raw.strip()
    if not _IDR_DECIMAL_RE.match(raw):
        return None
    # Buang bagian desimal (,XX)
    integer_part = raw.rsplit(',', 1)[0]
    # Hapus titik pemisah ribuan
    clean = integer_part.replace('.', '')
    try:
        return int(clean)
    except ValueError:
        return None


def fix_tarif_decimal(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX A: Koreksi tarif yang salah 100x akibat format koma desimal.
    Deteksi dari raw_price_text, re-parse, update kolom tarif.
    """
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text', '') or '')
        if not _IDR_DECIMAL_RE.match(raw.strip()):
            continue
        correct = reparse_idr_decimal(raw)
        if correct is not None:
            old_val = row.get('tarif')
            if old_val != correct:
                df.at[idx, 'tarif'] = correct
                fixed += 1
    print(f"  [FIX A] Koreksi tarif format koma desimal: {fixed} baris")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# FIX B — Pisahkan kode item dari item_name
# ─────────────────────────────────────────────────────────────────────────────

def fix_code_in_name(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX B: Jika item_name diawali kode item (prefix huruf + angka panjang),
    ekstrak kode ke kolom item_code dan sisanya jadi item_name bersih.
    
    Contoh:
      'KJ-9705000032 PEMERIKSAAN DILUAR RUMAH SAKIT' 
       → item_code='KJ-9705000032', item_name='PEMERIKSAAN DILUAR RUMAH SAKIT'
      
      'TB9707070001 Cleanser Bright COSMETIC CLINIC PROCEDURE Procedure and Therapy'
       → item_code='TB9707070001', item_name='Cleanser Bright ...'
    """
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        name = str(row.get('item_name', '') or '').strip()
        code = str(row.get('item_code', '') or '').strip()
        if not name:
            continue
        m = _CODE_PREFIX_RE.match(name)
        if m:
            extracted_code = m.group(1)
            rest_name      = m.group(2).strip()
            # Jika item_code sudah ada dan berbeda, jangan overwrite
            if code and code != 'nan' and code != extracted_code:
                continue
            df.at[idx, 'item_code']  = extracted_code
            df.at[idx, 'item_name']  = rest_name
            fixed += 1
    print(f"  [FIX B] Pisahkan kode dari item_name: {fixed} baris")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# FIX C — Propagate item_name dari kode yang sama dalam file yang sama
# ─────────────────────────────────────────────────────────────────────────────

def fix_propagate_name(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX C: Untuk kode item yang item_name-nya kosong, cari nama dari
    baris lain dalam file yang sama yang punya kode identik.
    """
    df = df.copy()

    empty_mask = (
        df['item_name'].isna()
        | (df['item_name'].astype(str).str.strip() == '')
        | (df['item_name'].astype(str).str.strip() == 'nan')
    )
    has_code_mask = (
        df['item_code'].notna()
        & (df['item_code'].astype(str).str.strip() != '')
        & (df['item_code'].astype(str).str.strip() != 'nan')
    )

    # Build lookup: (file, item_code) → item_name
    lookup: dict[tuple[str, str], str] = {}
    source_rows = df[~empty_mask & has_code_mask]
    for _, row in source_rows.iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key not in lookup:
            lookup[key] = str(row['item_name']).strip()

    fixed = 0
    for idx, row in df[empty_mask & has_code_mask].iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key in lookup:
            df.at[idx, 'item_name'] = lookup[key]
            fixed += 1

    print(f"  [FIX C] Propagate nama dari kode yang sama: {fixed} baris")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# FIX D — Gunakan section sebagai item_name jika terlihat seperti prosedur
# ─────────────────────────────────────────────────────────────────────────────

def fix_section_as_name(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX D: Untuk baris yang item_name kosong dan tidak ada kode,
    jika section terlihat seperti nama prosedur (diawali angka.),
    gunakan section sebagai item_name.
    
    Contoh section: "1. Discograph (1 level)" → item_name = "Discograph (1 level)"
    """
    df = df.copy()

    empty_mask = (
        df['item_name'].isna()
        | (df['item_name'].astype(str).str.strip() == '')
        | (df['item_name'].astype(str).str.strip() == 'nan')
    )
    no_code_mask = (
        df['item_code'].isna()
        | (df['item_code'].astype(str).str.strip() == '')
        | (df['item_code'].astype(str).str.strip() == 'nan')
    )

    fixed = 0
    for idx, row in df[empty_mask & no_code_mask].iterrows():
        section = str(row.get('section', '') or '').strip()
        if not section or section == 'nan':
            continue
        if _PROCEDURE_SECTION_RE.match(section):
            # Hapus prefix "1. " dari nama
            clean = re.sub(r'^\d+\.\s+', '', section).strip()
            if clean:
                df.at[idx, 'item_name'] = clean
                fixed += 1

    print(f"  [FIX D] Gunakan section sebagai item_name: {fixed} baris")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# FIX E — Null-kan tarif yang berupa tanggal/ID (Yogyakarta outlier)
# ─────────────────────────────────────────────────────────────────────────────

def fix_date_as_tarif(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX E: 3 baris Yogyakarta punya raw_price_text seperti '1705060004'
    yang merupakan timestamp/ID, bukan tarif. Null-kan.
    """
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text', '') or '').strip()
        if _DATE_LIKE_RE.match(raw):
            df.at[idx, 'tarif']          = None
            df.at[idx, 'raw_price_text'] = raw + ' [INVALID]'
            fixed += 1
    if fixed:
        print(f"  [FIX E] Null-kan tarif berupa ID/timestamp: {fixed} baris")
    return df


# ─────────────────────────────────────────────────────────────────────────────
# NORMALISE — konversi output rule-based ke format seragam
# ─────────────────────────────────────────────────────────────────────────────

def normalize_rule_items(raw_items: list[dict]) -> list[dict]:
    """
    Output rule-based v9:
      hospital, file, page, section, item_code, item_name,
      sales_item_type, prices {CLASS: int|None}, raw_price_text {CLASS: str}

    Output seragam:
      source, file, page, section, item_code, item_name,
      room_class, tarif, raw_price_text, sales_item_type
    """
    normalized = []
    for it in raw_items:
        prices     = it.get('prices') or {}
        raw_prices = it.get('raw_price_text') or {}
        if not prices:
            normalized.append({
                'source':          'rule',
                'file':            it.get('file', ''),
                'page':            it.get('page', 0),
                'section':         it.get('section', ''),
                'item_code':       it.get('item_code', ''),
                'item_name':       it.get('item_name', ''),
                'sales_item_type': it.get('sales_item_type', ''),
                'room_class':      'UMUM',
                'tarif':           None,
                'raw_price_text':  '',
            })
        else:
            for room_class, tarif_val in prices.items():
                normalized.append({
                    'source':          'rule',
                    'file':            it.get('file', ''),
                    'page':            it.get('page', 0),
                    'section':         it.get('section', ''),
                    'item_code':       it.get('item_code', ''),
                    'item_name':       it.get('item_name', ''),
                    'sales_item_type': it.get('sales_item_type', ''),
                    'room_class':      room_class,
                    'tarif':           tarif_val,
                    'raw_price_text':  raw_prices.get(room_class, ''),
                })
    return normalized


# ─────────────────────────────────────────────────────────────────────────────
# QUALITY CHECK
# ─────────────────────────────────────────────────────────────────────────────

def quality_check(items: list[dict], pdf_path: Path) -> dict:
    import fitz
    doc         = fitz.open(str(pdf_path))
    total_pages = len(doc)
    doc.close()

    total_items    = len(items)
    empty_names    = sum(1 for it in items if not str(it.get('item_name', '')).strip())
    items_per_page = total_items / max(total_pages, 1)
    name_ratio     = empty_names / max(total_items, 1)

    yield_ok = items_per_page >= 0.5 or total_items >= 5
    name_ok  = name_ratio < 0.25

    return {
        'ok':               yield_ok and name_ok,
        'total_pages':      total_pages,
        'total_items':      total_items,
        'items_per_page':   round(items_per_page, 2),
        'name_empty_ratio': round(name_ratio, 2),
    }


# ─────────────────────────────────────────────────────────────────────────────
# VALIDATE & FLAG — hanya flag yang benar-benar bermasalah
# ─────────────────────────────────────────────────────────────────────────────

def validate_items(df: pd.DataFrame) -> pd.DataFrame:
    """
    Flag baris yang benar-benar perlu dicek manual.
    Kriteria direlax: tidak flag item_code kosong atau tarif null
    karena keduanya wajar untuk data Siloam.
    """
    flags   = []
    reasons = []

    for _, row in df.iterrows():
        reason_list = []

        # 1. item_name kosong setelah semua fix
        name = str(row.get('item_name', '') or '').strip()
        if not name or name == 'nan':
            reason_list.append('item_name kosong')

        # 2. tarif aneh — terlalu kecil (bukan 0, tapi < 1000)
        tarif = row.get('tarif')
        if tarif is not None and not pd.isna(tarif):
            try:
                t = int(tarif)
                if 0 < t < 1000:
                    reason_list.append(f'tarif terlalu kecil ({t})')
                if t > 10_000_000_000:   # > 10 miliar → hampir pasti salah parse
                    reason_list.append(f'tarif terlalu besar ({t})')
            except (ValueError, TypeError):
                reason_list.append('tarif bukan integer')

        # 3. raw_price_text ada, tarif null, dan bukan '-'
        raw = str(row.get('raw_price_text', '') or '').strip()
        if raw and raw != '-' and raw != 'nan' and '[INVALID]' not in raw:
            if tarif is None or (isinstance(tarif, float) and pd.isna(tarif)):
                # Cek apakah raw itu memang bisa jadi angka
                test = raw.replace('.', '').replace(',', '').replace('-', '')
                if test.isdigit():
                    reason_list.append(f"raw ada tapi tarif null (raw='{raw}')")

        flags.append(bool(reason_list))
        reasons.append('; '.join(reason_list))

    df = df.copy()
    df['flag_review'] = flags
    df['flag_reason'] = reasons
    return df


# ─────────────────────────────────────────────────────────────────────────────
# SAVE EXCEL dengan dua sheet + highlight
# ─────────────────────────────────────────────────────────────────────────────

def save_review_excel(df: pd.DataFrame, output_path: Path) -> None:
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter

    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pd.ExcelWriter(str(output_path), engine='openpyxl')

    # ── Sheet ALL ──────────────────────────────────────────────────────────
    df.to_excel(writer, sheet_name='ALL', index=False)
    ws_all = writer.sheets['ALL']
    yellow = PatternFill('solid', fgColor='FFFF99')
    red_ft = Font(color='CC0000', bold=True)

    for cell in ws_all[1]:
        cell.font = Font(bold=True)

    flag_col_idx = df.columns.get_loc('flag_review') + 1
    for row_idx, is_flag in enumerate(df['flag_review'], start=2):
        if is_flag:
            for col_idx in range(1, len(df.columns) + 1):
                ws_all.cell(row=row_idx, column=col_idx).fill = yellow
            ws_all.cell(row=row_idx, column=flag_col_idx).font = red_ft

    for col_idx, col_name in enumerate(df.columns, start=1):
        max_len = max(
            len(str(col_name)),
            df[col_name].astype(str).str.len().max() if len(df) > 0 else 0,
        )
        ws_all.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    # ── Sheet REVIEW ───────────────────────────────────────────────────────
    df_review = df[df['flag_review']].copy()
    df_review.to_excel(writer, sheet_name='REVIEW', index=False)
    ws_rev = writer.sheets['REVIEW']
    for cell in ws_rev[1]:
        cell.font = Font(bold=True)
    for row in ws_rev.iter_rows(min_row=2):
        for cell in row:
            cell.fill = yellow
    for col_idx, col_name in enumerate(df_review.columns, start=1):
        max_len = max(
            len(str(col_name)),
            df_review[col_name].astype(str).str.len().max() if len(df_review) > 0 else 0,
        )
        ws_rev.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    writer.close()
    print(f"  Excel saved  → {output_path}")
    print(f"  Total baris  : {len(df):,}")
    print(f"  Perlu review : {df['flag_review'].sum():,}")


# ─────────────────────────────────────────────────────────────────────────────
# PROSES SATU PDF
# ─────────────────────────────────────────────────────────────────────────────

def process_pdf(pdf_path: Path) -> list[dict]:
    print(f"\n{'='*70}")
    print(f"  PDF: {pdf_path.name}")
    print(f"{'='*70}")

    print('  [1/2] Rule-based parser v9 ...')
    try:
        raw_rule  = rule_parse_pdf(pdf_path)
        norm_rule = normalize_rule_items(raw_rule)
        print(f'        → {len(norm_rule):,} item')
    except Exception as e:
        print(f'        ERROR: {e}')
        traceback.print_exc()
        norm_rule = []

    print('  [2/2] Quality check ...')
    qc = quality_check(norm_rule, pdf_path)
    print(
        f"        pages={qc['total_pages']}  "
        f"items={qc['total_items']:,}  "
        f"items/page={qc['items_per_page']}  "
        f"empty_name={qc['name_empty_ratio']:.0%}  "
        f"{'✓ OK' if qc['ok'] else '⚠ perlu dicek'}"
    )

    return norm_rule


# ─────────────────────────────────────────────────────────────────────────────
# PROSES FOLDER / MULTI-PDF
# ─────────────────────────────────────────────────────────────────────────────

def process_all(
    input_path:   Path,
    output_excel: Path,
    output_json:  Optional[Path] = None,
) -> pd.DataFrame:

    pdf_files = [input_path] if input_path.is_file() else sorted(input_path.rglob('*.pdf'))
    if not pdf_files:
        print(f'Tidak ada PDF ditemukan di {input_path}')
        return pd.DataFrame()

    print(f'Ditemukan {len(pdf_files)} PDF')

    all_items: list[dict] = []
    stats: dict[str, dict] = {}

    for pdf_path in pdf_files:
        try:
            items = process_pdf(pdf_path)
            all_items.extend(items)
            stats[pdf_path.name] = {'status': 'OK', 'items': len(items)}
        except Exception as e:
            print(f'  GAGAL: {pdf_path.name} — {e}')
            stats[pdf_path.name] = {'status': 'GAGAL', 'items': 0, 'error': str(e)}

    if not all_items:
        print('Tidak ada item berhasil diekstrak.')
        return pd.DataFrame()

    # ── Buat DataFrame ────────────────────────────────────────────────────
    df = pd.DataFrame(all_items)
    for col in ['source', 'file', 'page', 'section', 'item_code',
                'item_name', 'sales_item_type', 'room_class', 'tarif', 'raw_price_text']:
        if col not in df.columns:
            df[col] = ''

    df = df[['source', 'file', 'page', 'section', 'item_code', 'item_name',
             'sales_item_type', 'room_class', 'tarif', 'raw_price_text']]

    # ── Hapus duplikat ────────────────────────────────────────────────────
    before = len(df)
    df = df.drop_duplicates(subset=['file', 'section', 'item_code', 'item_name', 'room_class'])
    dupes = before - len(df)
    if dupes:
        print(f'\nDuplikat dihapus: {dupes:,}')

    # ── POST-PROCESSING FIXES ─────────────────────────────────────────────
    print('\n── Post-processing fixes ──')
    df = fix_tarif_decimal(df)   # FIX A: koreksi tarif 100x
    df = fix_code_in_name(df)    # FIX B: pisahkan kode dari nama
    df = fix_propagate_name(df)  # FIX C: propagate nama dari kode sama
    df = fix_section_as_name(df) # FIX D: section sebagai nama prosedur
    df = fix_date_as_tarif(df)   # FIX E: null-kan ID/timestamp

    # ── Validasi & flag ───────────────────────────────────────────────────
    df = validate_items(df)

    # ── Simpan Excel ──────────────────────────────────────────────────────
    print()
    save_review_excel(df, output_excel)

    # ── Simpan JSON ───────────────────────────────────────────────────────
    if output_json:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        records = df.where(pd.notna(df), None).to_dict(orient='records')
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f'  JSON saved   → {output_json}')

    # ── Ringkasan ─────────────────────────────────────────────────────────
    print(f"\n{'─'*70}")
    print('RINGKASAN PER FILE')
    print(f"{'─'*70}")
    for fname, stat in stats.items():
        if stat['status'] == 'OK':
            print(f"  {fname}: {stat['items']:,} item")
        else:
            print(f"  {fname}: GAGAL — {stat.get('error','')}")
    print(f"{'─'*70}")
    print(f"  Total   : {len(df):,} item dari {len(pdf_files)} PDF")
    print(f"  Review  : {df['flag_review'].sum():,} baris")
    print(f"{'─'*70}")

    return df


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(
        description='Siloam tarif PDF parser — rule-based v9 + post-processing fixes'
    )
    ap.add_argument('input',  help='Folder berisi PDF atau satu file PDF')
    ap.add_argument('-o', '--output', default='output/result.xlsx',
                    help='Path output Excel (default: output/result.xlsx)')
    ap.add_argument('--json', default=None, help='Path output JSON (opsional)')
    args = ap.parse_args()

    input_path  = Path(args.input)
    output_path = Path(args.output)
    json_path   = Path(args.json) if args.json else None

    if not input_path.exists():
        print(f'ERROR: {input_path} tidak ditemukan')
        sys.exit(1)

    process_all(
        input_path=input_path,
        output_excel=output_path,
        output_json=json_path,
    )


if __name__ == '__main__':
    main()
