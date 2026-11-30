"""
siloam_hybrid_pipeline.py  — v3
================================
Rule-based v9 primary + post-processing fixes + LLM cleaner (batch, hemat token).

POST-PROCESSING (tanpa LLM):
  FIX A  — Tarif salah 100x: "5.013.500,00" → 5013500
  FIX B  — Kode item nyatu di item_name: "KJ-9705000032 NAMA" → pisah
  FIX C  — Propagate item_name dari kode yang sama dalam file yang sama
  FIX D  — Section sebagai item_name untuk prosedur bernomor
  FIX E  — Null-kan raw_price_text berupa ID/timestamp (Yogyakarta)

LLM CLEANER (OpenAI, opsional, aktif dengan --llm-clean):
  - Hanya memproses UNIQUE item_name yang kotor (harga nyasar ke nama)
  - Batch 50 nama per request → ~67 calls untuk 3328 nama kotor
  - Hasil di-cache → aman untuk re-run
  - Apply hasil ke semua baris dengan nama identik

FLAG REVIEW (relax):
  - Tidak flag item_code kosong (wajar)
  - Tidak flag tarif null (wajar untuk kelas yang kosong)
  - Threshold tarif terlalu besar: 10 miliar

Cara pakai:
  # Tanpa LLM (cepat, gratis):
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx

  # Dengan LLM cleaner (bersihkan nama kotor):
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx --llm-clean

  # LLM + simpan JSON:
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx --llm-clean --json output/result.json

Install:
  pip install pymupdf pandas openpyxl python-dotenv openai
"""

import os, re, sys, json, time, traceback, argparse
from pathlib import Path
from typing import Optional

import pandas as pd
from dotenv import load_dotenv
from siloam_parserv9 import parse_pdf as rule_parse_pdf

load_dotenv()

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────
OPENAI_MODEL      = "gpt-4o-mini"   # hemat token, cukup untuk cleaning nama
LLM_BATCH_SIZE    = 50              # nama per request
LLM_MAX_RETRY     = 3
LLM_SLEEP         = 0.5            # detik antar batch
CACHE_DIR         = Path(".llm_cache")
CACHE_DIR.mkdir(exist_ok=True)

# ─────────────────────────────────────────────────────────────────────────────
# REGEX
# ─────────────────────────────────────────────────────────────────────────────
_CODE_PREFIX_RE   = re.compile(r'^([A-Z]{1,4}-?\d{7,13}[A-Z]?)\s+(.+)$', re.DOTALL)
_IDR_DECIMAL_RE   = re.compile(r'^-?[\d]{1,3}(?:\.\d{3})*,\d{1,2}$')
_DATE_LIKE_RE     = re.compile(r'^170[0-9]{7,}$')
_PROCEDURE_RE     = re.compile(r'^\d+\.\s+\S')
_PRICE_IN_NAME_RE = re.compile(r'\b\d{3}[.,]\d{3}\b')  # ada angka harga di nama

# ─────────────────────────────────────────────────────────────────────────────
# NORMALISE rule-based output → format seragam
# ─────────────────────────────────────────────────────────────────────────────
def normalize_rule_items(raw_items: list[dict]) -> list[dict]:
    normalized = []
    for it in raw_items:
        prices     = it.get('prices') or {}
        raw_prices = it.get('raw_price_text') or {}
        if not prices:
            normalized.append({
                'source': 'rule', 'file': it.get('file',''), 'page': it.get('page',0),
                'section': it.get('section',''), 'item_code': it.get('item_code',''),
                'item_name': it.get('item_name',''), 'sales_item_type': it.get('sales_item_type',''),
                'room_class': 'UMUM', 'tarif': None, 'raw_price_text': '',
            })
        else:
            for room_class, tarif_val in prices.items():
                normalized.append({
                    'source': 'rule', 'file': it.get('file',''), 'page': it.get('page',0),
                    'section': it.get('section',''), 'item_code': it.get('item_code',''),
                    'item_name': it.get('item_name',''), 'sales_item_type': it.get('sales_item_type',''),
                    'room_class': room_class, 'tarif': tarif_val,
                    'raw_price_text': raw_prices.get(room_class,''),
                })
    return normalized

# ─────────────────────────────────────────────────────────────────────────────
# FIX A — Tarif salah 100x (format koma desimal Indonesia)
# ─────────────────────────────────────────────────────────────────────────────
def fix_tarif_decimal(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text','') or '').strip()
        if not _IDR_DECIMAL_RE.match(raw):
            continue
        integer_part = raw.rsplit(',',1)[0]
        clean = integer_part.replace('.','')
        try:
            correct = int(clean)
            if df.at[idx,'tarif'] != correct:
                df.at[idx,'tarif'] = correct
                fixed += 1
        except ValueError:
            pass
    print(f"  [FIX A] Koreksi tarif format koma desimal : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# FIX B — Pisahkan kode dari item_name
# ─────────────────────────────────────────────────────────────────────────────
def fix_code_in_name(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        name = str(row.get('item_name','') or '').strip()
        code = str(row.get('item_code','') or '').strip()
        if not name:
            continue
        m = _CODE_PREFIX_RE.match(name)
        if m:
            extracted, rest = m.group(1), m.group(2).strip()
            if code and code not in ('nan','') and code != extracted:
                continue
            df.at[idx,'item_code'] = extracted
            df.at[idx,'item_name'] = rest
            fixed += 1
    print(f"  [FIX B] Pisah kode dari item_name          : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# FIX C — Propagate item_name dari kode yang sama dalam file yang sama
# ─────────────────────────────────────────────────────────────────────────────
def fix_propagate_name(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    empty = df['item_name'].isna() | (df['item_name'].astype(str).str.strip().isin(['','nan']))
    has_code = df['item_code'].notna() & ~(df['item_code'].astype(str).str.strip().isin(['','nan']))
    lookup: dict[tuple,str] = {}
    for _, row in df[~empty & has_code].iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key not in lookup:
            lookup[key] = str(row['item_name']).strip()
    fixed = 0
    for idx, row in df[empty & has_code].iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key in lookup:
            df.at[idx,'item_name'] = lookup[key]
            fixed += 1
    print(f"  [FIX C] Propagate nama dari kode sama       : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# FIX D — Section sebagai item_name untuk baris prosedur bernomor
# ─────────────────────────────────────────────────────────────────────────────
def fix_section_as_name(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    empty = df['item_name'].isna() | (df['item_name'].astype(str).str.strip().isin(['','nan']))
    no_code = df['item_code'].isna() | (df['item_code'].astype(str).str.strip().isin(['','nan']))
    fixed = 0
    for idx, row in df[empty & no_code].iterrows():
        section = str(row.get('section','') or '').strip()
        if section and section != 'nan' and _PROCEDURE_RE.match(section):
            clean = re.sub(r'^\d+\.\s+','', section).strip()
            if clean:
                df.at[idx,'item_name'] = clean
                fixed += 1
    print(f"  [FIX D] Section sebagai nama prosedur       : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# FIX E — Null-kan tarif berupa ID/timestamp
# ─────────────────────────────────────────────────────────────────────────────
def fix_date_as_tarif(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text','') or '').strip()
        if _DATE_LIKE_RE.match(raw):
            df.at[idx,'tarif'] = None
            df.at[idx,'raw_price_text'] = raw + ' [INVALID]'
            fixed += 1
    if fixed:
        print(f"  [FIX E] Null-kan ID/timestamp sebagai tarif : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# LLM CLEANER — bersihkan item_name kotor, batch per unique name
# ─────────────────────────────────────────────────────────────────────────────

LLM_SYSTEM = """Anda adalah data cleaner untuk dataset tarif rumah sakit Indonesia.

Tugas: bersihkan kolom item_name yang kotor.

Item_name kotor terjadi karena parser PDF gagal memisahkan teks — nama item, 
angka harga, dan teks lain nyatu jadi satu string.

Contoh kotor → bersih:
  "ROOMING IN ONE DAY CARE 433,000          433,000"
  → "ROOMING IN ONE DAY CARE"

  "ANESTHETIST ANESTHETIST FEE I_TABLE 1A_CARDIAC SURGERY 420,000 320,000 SPECIALIST ANESTHETIST FEE"
  → "ANESTHETIST FEE I_TABLE 1A_CARDIAC SURGERY"

  "VEIN VIEWER 240,000 200,000 260,000 200,000 240,000"
  → "VEIN VIEWER"

  "CONSULTATION PSYCHOLOG _ I 150,000 150,000 150,000"
  → "CONSULTATION PSYCHOLOG I"

  "Visit SPECIALIST OPD CONSULTANT) Consultation and CONSULTATION OPD CONSULTATION II_2 (SUB SPECIALIST / -  190,000  235,000"
  → "CONSULTATION OPD CONSULTATION II_2 (SUB SPECIALIST / SPECIALIST OPD CONSULTANT)"

  "HOMECARE BASIC HOMECARE SERVICE FEE <10 KM"
  → "HOMECARE SERVICE FEE <10 KM"   (hapus duplikasi kata di awal)

ATURAN:
1. Hapus semua angka harga (format: 100,000 / 1,500,000 / 200.000 dll)
2. Hapus spasi berlebih
3. Hapus duplikasi kata yang nyata (bukan singkatan)
4. Pertahankan kode/singkatan medis (ICU, OPD, CT-SCAN, I_TABLE 1A, dll)
5. Pertahankan angka yang BAGIAN dari nama (contoh: "KELAS 1", "TYPE 2", "<10 KM")
6. Jika nama sudah bersih (tidak ada angka harga), kembalikan apa adanya
7. Output HANYA JSON, tidak ada teks lain sama sekali

Format output (JSON object, key=nama_kotor, value=nama_bersih):
{
  "nama kotor 1": "nama bersih 1",
  "nama kotor 2": "nama bersih 2"
}"""

def _llm_clean_batch(dirty_names: list[str], client) -> dict[str,str]:
    """Kirim satu batch ke LLM, return dict {kotor: bersih}."""
    import hashlib
    batch_str = json.dumps(dirty_names, ensure_ascii=False, sort_keys=True)
    cache_key = hashlib.md5(batch_str.encode()).hexdigest()
    cache_file = CACHE_DIR / f"clean_{cache_key}.json"

    if cache_file.exists():
        with open(cache_file, encoding='utf-8') as f:
            return json.load(f)

    user_msg = "Bersihkan nama-nama berikut:\n" + json.dumps(
        dirty_names, ensure_ascii=False, indent=2
    )

    for attempt in range(LLM_MAX_RETRY):
        try:
            resp = client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": LLM_SYSTEM},
                    {"role": "user",   "content": user_msg},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or '{}'
            result = json.loads(raw)
            clean_result = {
                str(k): str(v) for k,v in result.items()
                if isinstance(k,str) and isinstance(v,str)
            }
            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(clean_result, f, ensure_ascii=False, indent=2)
            return clean_result
        except Exception as e:
            print(f"        LLM error attempt {attempt+1}/{LLM_MAX_RETRY}: {e}")
            if attempt < LLM_MAX_RETRY - 1:
                time.sleep(2 ** attempt)
    return {}

def fix_llm_clean_names(df: pd.DataFrame) -> pd.DataFrame:
    """
    LLM FIX: Bersihkan item_name kotor (ada angka harga nyasar).
    Strategi hemat token:
      1. Kumpulkan semua UNIQUE item_name yang kotor
      2. Batch 50 per LLM call
      3. Build lookup {kotor: bersih}
      4. Apply ke semua baris sekaligus (O(n) bukan O(n*call))
    """
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key:
        print("  [LLM]  OPENAI_API_KEY tidak ada, skip LLM cleaning")
        return df

    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    dirty_mask = df['item_name'].astype(str).str.contains(_PRICE_IN_NAME_RE)
    dirty_unique = df.loc[dirty_mask, 'item_name'].astype(str).unique().tolist()

    if not dirty_unique:
        print("  [LLM]  Tidak ada item_name kotor, skip")
        return df

    print(f"  [LLM]  {len(dirty_unique):,} unique nama kotor → "
          f"{(len(dirty_unique)-1)//LLM_BATCH_SIZE + 1} batch "
          f"(model={OPENAI_MODEL}, batch={LLM_BATCH_SIZE})")

    lookup: dict[str,str] = {}
    for i in range(0, len(dirty_unique), LLM_BATCH_SIZE):
        batch = dirty_unique[i:i+LLM_BATCH_SIZE]
        batch_num = i//LLM_BATCH_SIZE + 1
        total_batches = (len(dirty_unique)-1)//LLM_BATCH_SIZE + 1
        print(f"        batch {batch_num}/{total_batches} ({len(batch)} nama)...", end=' ', flush=True)
        result = _llm_clean_batch(batch, client)
        lookup.update(result)
        cached = all(
            (CACHE_DIR / f"clean_{__import__('hashlib').md5(json.dumps(batch, ensure_ascii=False, sort_keys=True).encode()).hexdigest()}.json").exists()
            for batch in [batch]
        )
        print("cache" if cached else "ok")
        time.sleep(LLM_SLEEP)

    df = df.copy()
    applied = 0
    for idx, row in df[dirty_mask].iterrows():
        old_name = str(row['item_name'])
        if old_name in lookup and lookup[old_name] != old_name:
            df.at[idx,'item_name'] = lookup[old_name]
            applied += 1

    print(f"  [LLM]  Applied ke {applied:,} baris (dari {dirty_mask.sum():,} kotor)")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# VALIDATE & FLAG
# ─────────────────────────────────────────────────────────────────────────────
def validate_items(df: pd.DataFrame) -> pd.DataFrame:
    flags, reasons = [], []
    for _, row in df.iterrows():
        r = []
        name = str(row.get('item_name','') or '').strip()
        if not name or name == 'nan':
            r.append('item_name kosong')
        elif _PRICE_IN_NAME_RE.search(name):
            r.append('item_name masih kotor')
        tarif = row.get('tarif')
        if tarif is not None and not pd.isna(tarif):
            try:
                t = int(tarif)
                if 0 < t < 1000:
                    r.append(f'tarif terlalu kecil ({t})')
                if t > 10_000_000_000:
                    r.append(f'tarif terlalu besar ({t})')
            except (ValueError, TypeError):
                r.append('tarif bukan integer')
        raw = str(row.get('raw_price_text','') or '').strip()
        if raw and raw != '-' and raw != 'nan' and '[INVALID]' not in raw:
            if tarif is None or (isinstance(tarif,float) and pd.isna(tarif)):
                test = raw.replace('.','').replace(',','').replace('-','')
                if test.isdigit():
                    r.append(f"raw ada tapi tarif null (raw='{raw}')")
        flags.append(bool(r))
        reasons.append('; '.join(r))
    df = df.copy()
    df['flag_review'] = flags
    df['flag_reason'] = reasons
    return df

# ─────────────────────────────────────────────────────────────────────────────
# SAVE EXCEL
# ─────────────────────────────────────────────────────────────────────────────
def save_review_excel(df: pd.DataFrame, output_path: Path) -> None:
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter

    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pd.ExcelWriter(str(output_path), engine='openpyxl')
    yellow = PatternFill('solid', fgColor='FFFF99')
    bold   = Font(bold=True)
    red_bold = Font(color='CC0000', bold=True)

    for sheet_name, data in [('ALL', df), ('REVIEW', df[df['flag_review']])]:
        data.to_excel(writer, sheet_name=sheet_name, index=False)
        ws = writer.sheets[sheet_name]
        for cell in ws[1]:
            cell.font = bold
        flag_col = data.columns.get_loc('flag_review') + 1
        for r_idx, is_flag in enumerate(data['flag_review'], start=2):
            if is_flag:
                for c_idx in range(1, len(data.columns)+1):
                    ws.cell(row=r_idx, column=c_idx).fill = yellow
                ws.cell(row=r_idx, column=flag_col).font = red_bold
        for c_idx, col in enumerate(data.columns, start=1):
            w = max(len(str(col)), data[col].astype(str).str.len().max() if len(data) else 0)
            ws.column_dimensions[get_column_letter(c_idx)].width = min(w+4, 60)

    writer.close()
    print(f"  Excel saved  → {output_path}")
    print(f"  Total baris  : {len(df):,}")
    print(f"  Perlu review : {df['flag_review'].sum():,}")

# ─────────────────────────────────────────────────────────────────────────────
# QUALITY CHECK
# ─────────────────────────────────────────────────────────────────────────────
def quality_check(items: list[dict], pdf_path: Path) -> dict:
    import fitz
    doc = fitz.open(str(pdf_path))
    pages = len(doc)
    doc.close()
    total = len(items)
    empty = sum(1 for it in items if not str(it.get('item_name','')).strip())
    ipp   = total / max(pages,1)
    nr    = empty / max(total,1)
    return {
        'ok': (ipp>=0.5 or total>=5) and nr<0.25,
        'total_pages': pages, 'total_items': total,
        'items_per_page': round(ipp,2), 'name_empty_ratio': round(nr,2),
    }

# ─────────────────────────────────────────────────────────────────────────────
# PROSES SATU PDF
# ─────────────────────────────────────────────────────────────────────────────
def process_pdf(pdf_path: Path) -> list[dict]:
    print(f"\n{'='*70}\n  PDF: {pdf_path.name}\n{'='*70}")
    try:
        raw  = rule_parse_pdf(pdf_path)
        norm = normalize_rule_items(raw)
        qc   = quality_check(norm, pdf_path)
        print(f"  rule-based → {len(norm):,} item | "
              f"pages={qc['total_pages']} | "
              f"items/page={qc['items_per_page']} | "
              f"empty_name={qc['name_empty_ratio']:.0%} | "
              f"{'✓' if qc['ok'] else '⚠'}")
        return norm
    except Exception as e:
        print(f"  ERROR: {e}")
        traceback.print_exc()
        return []

# ─────────────────────────────────────────────────────────────────────────────
# MAIN PIPELINE
# ─────────────────────────────────────────────────────────────────────────────
def process_all(
    input_path:   Path,
    output_excel: Path,
    output_json:  Optional[Path] = None,
    use_llm:      bool = False,
) -> pd.DataFrame:

    pdf_files = [input_path] if input_path.is_file() else sorted(input_path.rglob('*.pdf'))
    if not pdf_files:
        print(f'Tidak ada PDF di {input_path}')
        return pd.DataFrame()
    print(f'Ditemukan {len(pdf_files)} PDF')

    all_items: list[dict] = []
    stats: dict[str,dict] = {}
    for pdf_path in pdf_files:
        try:
            items = process_pdf(pdf_path)
            all_items.extend(items)
            stats[pdf_path.name] = {'status':'OK','items':len(items)}
        except Exception as e:
            stats[pdf_path.name] = {'status':'GAGAL','items':0,'error':str(e)}

    if not all_items:
        print('Tidak ada item.')
        return pd.DataFrame()

    df = pd.DataFrame(all_items)
    for col in ['source','file','page','section','item_code','item_name',
                'sales_item_type','room_class','tarif','raw_price_text']:
        if col not in df.columns:
            df[col] = ''
    df = df[['source','file','page','section','item_code','item_name',
             'sales_item_type','room_class','tarif','raw_price_text']]

    before = len(df)
    df = df.drop_duplicates(subset=['file','section','item_code','item_name','room_class'])
    if before - len(df):
        print(f'\nDuplikat dihapus: {before-len(df):,}')

    print('\n── Post-processing fixes ──')
    df = fix_tarif_decimal(df)
    df = fix_code_in_name(df)
    df = fix_propagate_name(df)
    df = fix_section_as_name(df)
    df = fix_date_as_tarif(df)

    if use_llm:
        print('\n── LLM name cleaner ──')
        df = fix_llm_clean_names(df)

    df = validate_items(df)

    print()
    save_review_excel(df, output_excel)

    if output_json:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        records = df.where(pd.notna(df), None).to_dict(orient='records')
        with open(output_json,'w',encoding='utf-8') as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f'  JSON saved   → {output_json}')

    print(f"\n{'─'*70}\nRINGKASAN\n{'─'*70}")
    for fname, stat in stats.items():
        if stat['status'] == 'OK':
            print(f"  {fname}: {stat['items']:,} item")
        else:
            print(f"  {fname}: GAGAL — {stat.get('error','')}")
    print(f"{'─'*70}")
    print(f"  Total   : {len(df):,} item | Review: {df['flag_review'].sum():,} baris")
    print(f"{'─'*70}")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────
def main():
    global OPENAI_MODEL
    ap = argparse.ArgumentParser(description='Siloam tarif parser v3')
    ap.add_argument('input')
    ap.add_argument('-o','--output', default='output/result.xlsx')
    ap.add_argument('--json', default=None)
    ap.add_argument('--llm-clean', action='store_true',
                    help='Aktifkan LLM untuk bersihkan item_name kotor (butuh OPENAI_API_KEY)')
    ap.add_argument('--model', default=OPENAI_MODEL,
                    help=f'OpenAI model (default: {OPENAI_MODEL})')
    args = ap.parse_args()

    OPENAI_MODEL = args.model

    input_path = Path(args.input)
    if not input_path.exists():
        print(f'ERROR: {input_path} tidak ditemukan')
        sys.exit(1)

    process_all(
        input_path=input_path,
        output_excel=Path(args.output),
        output_json=Path(args.json) if args.json else None,
        use_llm=args.llm_clean,
    )

if __name__ == '__main__':
    main()
