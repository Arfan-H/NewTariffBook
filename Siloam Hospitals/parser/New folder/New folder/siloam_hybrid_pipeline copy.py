"""
siloam_hybrid_pipeline.py  — v4
================================
Pipeline robust untuk semua kasus parser error Siloam PDF.

STRATEGI:
  1. Parser v9 jalan dulu (rule-based)
  2. Deteksi item "rusak" SEBELUM normalize (masih punya urutan kolom)
  3. LLM repair: kirim raw item rusak + urutan kolom → dapat item_name bersih,
     sales_item_type, tarif per kelas, dan llm_note (audit trail)
  4. Post-processing fixes (A–E) untuk masalah sisanya
  5. Validate & flag hanya yang benar-benar perlu review

KASUS YANG DITANGANI:
  - item_name mengandung angka harga (parser gagal pisah nama vs tarif)
  - sales_item_type nyatu di item_name (misal "Radiology" di akhir nama)
  - Nama duplikat/wrapper (ANESTHETIST ANESTHETIST FEE → ANESTHETIST FEE)
  - Tarif format koma desimal salah 100x (5.013.500,00 → 5013500)
  - Kode item nyatu di item_name
  - Propagate nama dari kode yang sama
  - Section sebagai nama prosedur
  - Timestamp/ID masuk sebagai tarif

CARA PAKAI:
  # Tanpa LLM (cepat, gratis):
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx

  # Dengan LLM repair (recommended, butuh OPENAI_API_KEY):
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx --llm-repair

  # Dengan LLM + simpan JSON:
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx --llm-repair --json output/result.json

INSTALL:
  pip install pymupdf pandas openpyxl python-dotenv openai
"""

import os, re, sys, json, time, traceback, argparse, hashlib
from pathlib import Path
from typing import Optional

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────
OPENAI_MODEL   = "gpt-4o-mini"
LLM_BATCH_SIZE = 20   # item per request (lebih kecil karena tiap item lebih kompleks)
LLM_MAX_RETRY  = 3
LLM_SLEEP      = 0.5
CACHE_DIR      = Path(".llm_cache")
CACHE_DIR.mkdir(exist_ok=True)

# ─────────────────────────────────────────────────────────────────────────────
# REGEX
# ─────────────────────────────────────────────────────────────────────────────
_CODE_PREFIX_RE   = re.compile(r'^([A-Z]{1,4}-?\d{7,13}[A-Z]?)\s+(.+)$', re.DOTALL)
_IDR_DECIMAL_RE   = re.compile(r'^-?[\d]{1,3}(?:\.\d{3})*,\d{1,2}$')
_DATE_LIKE_RE     = re.compile(r'^170[0-9]{7,}$')
_PROCEDURE_RE     = re.compile(r'^\d+\.\s+\S')
# Deteksi angka harga: pola ribuan dengan titik/koma
_PRICE_IN_NAME_RE = re.compile(r'\b\d{1,3}(?:[.,]\d{3})+\b')

# Known sales_item_type suffixes yang sering nyasar ke item_name
_KNOWN_SALES_TYPES = {
    "Radiology", "Laboratory", "Pharmacy", "Anesthetist", "Physiotherapy",
    "Nursing", "Medical", "Administrative", "Administrative Charge",
    "Surgical", "Consultation", "Others", "Rehabilitation",
    "Diagnostic", "Emergency", "Nutrition", "Blood Bank",
}
_SALES_TYPE_RE = re.compile(
    r'\s+(' + '|'.join(re.escape(t) for t in _KNOWN_SALES_TYPES) + r')$',
    re.IGNORECASE
)

# ─────────────────────────────────────────────────────────────────────────────
# DETEKSI ITEM RUSAK (sebelum normalize)
# ─────────────────────────────────────────────────────────────────────────────
def is_dirty_item(item: dict) -> bool:
    """
    Item dianggap rusak jika:
    1. item_name mengandung angka harga
    2. item_name mengandung sales_item_type yang dikenal
    3. Semua tarif null tapi item_name mengandung banyak angka
       (parser gagal assign harga ke kolom)
    """
    name = str(item.get('item_name', '') or '').strip()
    if not name:
        return False

    # Kasus 1: ada angka harga di nama
    if _PRICE_IN_NAME_RE.search(name):
        return True

    # Kasus 2: sales_item_type nyatu di item_name
    if _SALES_TYPE_RE.search(name):
        return True

    # Kasus 3: semua harga null tapi nama panjang dan mencurigakan
    prices = item.get('prices') or {}
    all_null = all(v is None for v in prices.values())
    raw_prices = item.get('raw_price_text') or {}
    all_raw_empty = all(not v for v in raw_prices.values())
    if all_null and all_raw_empty and len(name) > 60:
        # Nama terlalu panjang, mungkin ada teks harga yang tidak terdeteksi
        word_count = len(name.split())
        if word_count > 8:
            return True

    return False

# ─────────────────────────────────────────────────────────────────────────────
# LLM REPAIR — pre-normalize, per item dengan konteks kolom
# ─────────────────────────────────────────────────────────────────────────────

LLM_REPAIR_SYSTEM = """Anda adalah data repair engine untuk dataset tarif rumah sakit Indonesia.

Parser PDF gagal memisahkan data dengan benar. Tugas Anda: perbaiki setiap item.

MASALAH YANG MUNGKIN TERJADI:
1. Angka harga nyasar ke item_name
   Contoh: "ROOMING IN ONE DAY CARE 433,000 433,000 520,000"
   → item_name: "ROOMING IN ONE DAY CARE"
   → tarif sesuai urutan kolom

2. sales_item_type nyatu di item_name
   Contoh: "CT WHOLE BODY NON CONTRAST Radiology"
   → item_name: "CT WHOLE BODY NON CONTRAST"
   → sales_item_type: "Radiology"

3. Nama duplikat/wrapper
   Contoh: "ANESTHETIST ANESTHETIST FEE II_TABLE 1A_CARDIAC SURGERY"
   → item_name: "ANESTHETIST FEE II_TABLE 1A_CARDIAC SURGERY"

4. Nama OK tapi sales_item_type ada di suffix
   Contoh: "SURCHARGE IGD ADMINISTRATION Administrative Charge"
   → item_name: "SURCHARGE IGD ADMINISTRATION"
   → sales_item_type: "Administrative Charge"

5. Kombinasi masalah 1+2+3

ATURAN:
- Angka harga: format 100,000 / 1,500,000 / 100.000 dll → HAPUS dari nama
- Angka yang BAGIAN dari nama: KELAS 1, TYPE 2, <10 KM, TABLE 1A → PERTAHANKAN
- Duplikasi kata di awal nama → hapus yang duplikat
- sales_item_type: ambil dari suffix nama jika ada kata seperti Radiology, Laboratory,
  Anesthetist, Administrative Charge, Pharmacy, Physiotherapy, Nursing, Others, dll
  (biasanya Title Case atau Mixed Case di akhir nama)
- Tarif: assign angka-angka yang ada ke kolom sesuai urutan `room_classes`
  (urutan kiri ke kanan = urutan angka dalam string)
- Jika angka tidak cukup untuk semua kolom → kolom sisanya null
- Jika tidak ada angka harga sama sekali → tarif semua null, nama mungkin sudah benar
- llm_note: jelaskan singkat apa yang diperbaiki (untuk audit)

Input: JSON array of objects dengan field:
  - id: identifier unik
  - item_name: nama item (mungkin kotor)
  - item_code: kode item
  - sales_item_type: tipe item (mungkin kosong)
  - section: kategori besar
  - room_classes: list nama kolom harga, urutan kiri ke kanan
  - raw_name_with_prices: string mentah dari PDF (jika ada)

Output: JSON object dengan key = id, value = object:
  {
    "item_name": "nama bersih",
    "sales_item_type": "tipe item atau string kosong",
    "tarif": {"OPD": 420000, "BASIC": 320000, ...},  // null jika tidak ada
    "llm_note": "penjelasan singkat"
  }

PENTING:
- Output HANYA JSON, tidak ada teks lain
- Semua id dalam input harus ada di output
- tarif value harus integer atau null (bukan string)
- Jika item sudah bersih, kembalikan apa adanya dengan llm_note "OK"
"""

def _make_repair_payload(items: list[dict]) -> list[dict]:
    """Buat payload untuk LLM dari list raw item (pre-normalize)."""
    payload = []
    for item in items:
        prices = item.get('prices') or {}
        room_classes = list(prices.keys())

        # Rekonstruksi raw string: nama + angka harga yang ada
        name = str(item.get('item_name', '') or '')
        raw_prices_str = ' '.join(
            str(v) for v in prices.values() if v is not None
        )

        payload.append({
            'id': item['_repair_id'],
            'item_name': name,
            'item_code': str(item.get('item_code', '') or ''),
            'sales_item_type': str(item.get('sales_item_type', '') or ''),
            'section': str(item.get('section', '') or ''),
            'room_classes': room_classes,
            'raw_name_with_prices': (name + ' ' + raw_prices_str).strip(),
        })
    return payload

def _llm_repair_batch(items: list[dict], client) -> dict[str, dict]:
    """Kirim batch ke LLM, return dict {repair_id: repaired_data}."""
    payload = _make_repair_payload(items)
    batch_str = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    cache_key = hashlib.md5(batch_str.encode()).hexdigest()
    cache_file = CACHE_DIR / f"repair_{cache_key}.json"

    if cache_file.exists():
        with open(cache_file, encoding='utf-8') as f:
            return json.load(f)

    user_msg = json.dumps(payload, ensure_ascii=False, indent=2)

    for attempt in range(LLM_MAX_RETRY):
        try:
            from openai import OpenAI
            # client sudah di-pass, tidak perlu import ulang
            resp = client.chat.completions.create(
                model=OPENAI_MODEL,
                messages=[
                    {"role": "system", "content": LLM_REPAIR_SYSTEM},
                    {"role": "user", "content": user_msg},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            raw = resp.choices[0].message.content or '{}'
            result = json.loads(raw)

            # Validasi dan normalisasi output
            clean: dict[str, dict] = {}
            for rid, data in result.items():
                if not isinstance(data, dict):
                    continue
                tarif = data.get('tarif') or {}
                # Pastikan semua value integer atau None
                tarif_clean = {}
                for k, v in tarif.items():
                    if v is None:
                        tarif_clean[k] = None
                    else:
                        try:
                            tarif_clean[k] = int(v)
                        except (ValueError, TypeError):
                            tarif_clean[k] = None
                clean[str(rid)] = {
                    'item_name': str(data.get('item_name', '')).strip(),
                    'sales_item_type': str(data.get('sales_item_type', '')).strip(),
                    'tarif': tarif_clean,
                    'llm_note': str(data.get('llm_note', '')).strip(),
                }

            with open(cache_file, 'w', encoding='utf-8') as f:
                json.dump(clean, f, ensure_ascii=False, indent=2)
            return clean

        except Exception as e:
            print(f"        LLM error attempt {attempt+1}/{LLM_MAX_RETRY}: {e}")
            if attempt < LLM_MAX_RETRY - 1:
                time.sleep(2 ** attempt)
    return {}

def llm_repair_raw_items(raw_items: list[dict]) -> list[dict]:
    """
    Repair item rusak SEBELUM normalize.
    Tambahkan _repair_id ke setiap item untuk tracking.
    Return list item yang sudah diperbaiki (item bersih tidak disentuh).
    """
    api_key = os.getenv('OPENAI_API_KEY')
    if not api_key:
        print("  [LLM REPAIR] OPENAI_API_KEY tidak ada, skip")
        return raw_items

    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    # Tag semua item dengan repair_id
    for i, item in enumerate(raw_items):
        item['_repair_id'] = str(i)

    # Filter yang rusak
    dirty = [item for item in raw_items if is_dirty_item(item)]
    clean = [item for item in raw_items if not is_dirty_item(item)]

    if not dirty:
        print("  [LLM REPAIR] Tidak ada item rusak, skip")
        # Bersihkan tag
        for item in raw_items:
            item.pop('_repair_id', None)
        return raw_items

    print(f"  [LLM REPAIR] {len(dirty):,} item rusak dari {len(raw_items):,} total "
          f"→ {(len(dirty)-1)//LLM_BATCH_SIZE + 1} batch")

    # Build lookup by repair_id
    repair_lookup: dict[str, dict] = {}
    for i in range(0, len(dirty), LLM_BATCH_SIZE):
        batch = dirty[i:i+LLM_BATCH_SIZE]
        batch_num = i // LLM_BATCH_SIZE + 1
        total_batches = (len(dirty)-1) // LLM_BATCH_SIZE + 1

        # Cek cache
        payload = _make_repair_payload(batch)
        batch_str = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        cache_key = hashlib.md5(batch_str.encode()).hexdigest()
        cache_file = CACHE_DIR / f"repair_{cache_key}.json"
        from_cache = cache_file.exists()

        print(f"        batch {batch_num}/{total_batches} ({len(batch)} item)...",
              end=' ', flush=True)
        result = _llm_repair_batch(batch, client)
        repair_lookup.update(result)
        print("cache" if from_cache else "ok")
        if not from_cache:
            time.sleep(LLM_SLEEP)

    # Apply repair ke item rusak
    applied = 0
    skipped = 0
    result_items = list(raw_items)  # copy

    for item in result_items:
        rid = item.get('_repair_id')
        if rid not in repair_lookup:
            item.pop('_repair_id', None)
            continue

        repair = repair_lookup[rid]
        note = repair.get('llm_note', '')

        if note == 'OK':
            # Item sudah bersih, tidak ada yang diubah
            item['llm_note'] = 'OK'
            item.pop('_repair_id', None)
            skipped += 1
            continue

        # Apply perbaikan
        old_name = item.get('item_name', '')
        item['item_name'] = repair.get('item_name', old_name)

        if repair.get('sales_item_type'):
            item['sales_item_type'] = repair['sales_item_type']

        # Apply tarif yang diperbaiki
        repaired_tarif = repair.get('tarif') or {}
        if repaired_tarif:
            # Update prices dict
            existing_prices = item.get('prices') or {}
            new_prices = {}
            new_raw = {}
            for cls in existing_prices:
                new_val = repaired_tarif.get(cls)
                new_prices[cls] = new_val
                new_raw[cls] = str(new_val) if new_val is not None else ''
            item['prices'] = new_prices
            item['raw_price_text'] = new_raw

        item['llm_note'] = note
        item.pop('_repair_id', None)
        applied += 1

    print(f"  [LLM REPAIR] Diperbaiki: {applied:,} | Sudah OK: {skipped:,}")
    return result_items

# ─────────────────────────────────────────────────────────────────────────────
# NORMALIZE rule-based output → format seragam
# ─────────────────────────────────────────────────────────────────────────────
def normalize_rule_items(raw_items: list[dict]) -> list[dict]:
    normalized = []
    for it in raw_items:
        prices     = it.get('prices') or {}
        raw_prices = it.get('raw_price_text') or {}
        llm_note   = it.get('llm_note', '')

        base = {
            'source': 'rule',
            'file': it.get('file', ''),
            'page': it.get('page', 0),
            'section': it.get('section', ''),
            'item_code': it.get('item_code', ''),
            'item_name': it.get('item_name', ''),
            'sales_item_type': it.get('sales_item_type', ''),
            'llm_note': llm_note,
        }

        if not prices:
            normalized.append({**base,
                'room_class': 'UMUM', 'tarif': None, 'raw_price_text': ''})
        else:
            for room_class, tarif_val in prices.items():
                normalized.append({**base,
                    'room_class': room_class,
                    'tarif': tarif_val,
                    'raw_price_text': raw_prices.get(room_class, ''),
                })
    return normalized

# ─────────────────────────────────────────────────────────────────────────────
# POST-PROCESSING FIXES (rule-based, untuk masalah yang tidak butuh LLM)
# ─────────────────────────────────────────────────────────────────────────────

def fix_tarif_decimal(df: pd.DataFrame) -> pd.DataFrame:
    """FIX A: Tarif salah 100x karena format koma desimal Indonesia."""
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text', '') or '').strip()
        if not _IDR_DECIMAL_RE.match(raw):
            continue
        integer_part = raw.rsplit(',', 1)[0]
        clean = integer_part.replace('.', '')
        try:
            correct = int(clean)
            if df.at[idx, 'tarif'] != correct:
                df.at[idx, 'tarif'] = correct
                fixed += 1
        except ValueError:
            pass
    print(f"  [FIX A] Koreksi tarif koma desimal          : {fixed:,} baris")
    return df

def fix_code_in_name(df: pd.DataFrame) -> pd.DataFrame:
    """FIX B: Pisahkan kode item yang nyatu di item_name."""
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        name = str(row.get('item_name', '') or '').strip()
        code = str(row.get('item_code', '') or '').strip()
        if not name:
            continue
        m = _CODE_PREFIX_RE.match(name)
        if m:
            extracted, rest = m.group(1), m.group(2).strip()
            if code and code not in ('nan', '') and code != extracted:
                continue
            df.at[idx, 'item_code'] = extracted
            df.at[idx, 'item_name'] = rest
            fixed += 1
    print(f"  [FIX B] Pisah kode dari item_name           : {fixed:,} baris")
    return df

def fix_propagate_name(df: pd.DataFrame) -> pd.DataFrame:
    """FIX C: Propagate item_name dari kode yang sama dalam file yang sama."""
    df = df.copy()
    empty = df['item_name'].isna() | (df['item_name'].astype(str).str.strip().isin(['', 'nan']))
    has_code = df['item_code'].notna() & ~(df['item_code'].astype(str).str.strip().isin(['', 'nan']))
    lookup: dict[tuple, str] = {}
    for _, row in df[~empty & has_code].iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key not in lookup:
            lookup[key] = str(row['item_name']).strip()
    fixed = 0
    for idx, row in df[empty & has_code].iterrows():
        key = (str(row['file']), str(row['item_code']).strip())
        if key in lookup:
            df.at[idx, 'item_name'] = lookup[key]
            fixed += 1
    print(f"  [FIX C] Propagate nama dari kode sama       : {fixed:,} baris")
    return df

def fix_section_as_name(df: pd.DataFrame) -> pd.DataFrame:
    """FIX D: Pakai section sebagai item_name untuk prosedur bernomor."""
    df = df.copy()
    empty = df['item_name'].isna() | (df['item_name'].astype(str).str.strip().isin(['', 'nan']))
    no_code = df['item_code'].isna() | (df['item_code'].astype(str).str.strip().isin(['', 'nan']))
    fixed = 0
    for idx, row in df[empty & no_code].iterrows():
        section = str(row.get('section', '') or '').strip()
        if section and section != 'nan' and _PROCEDURE_RE.match(section):
            clean = re.sub(r'^\d+\.\s+', '', section).strip()
            if clean:
                df.at[idx, 'item_name'] = clean
                fixed += 1
    print(f"  [FIX D] Section sebagai nama prosedur       : {fixed:,} baris")
    return df

def fix_date_as_tarif(df: pd.DataFrame) -> pd.DataFrame:
    """FIX E: Null-kan tarif yang sebenarnya ID/timestamp."""
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        raw = str(row.get('raw_price_text', '') or '').strip()
        if _DATE_LIKE_RE.match(raw):
            df.at[idx, 'tarif'] = None
            df.at[idx, 'raw_price_text'] = raw + ' [INVALID]'
            fixed += 1
    if fixed:
        print(f"  [FIX E] Null-kan ID/timestamp sebagai tarif : {fixed:,} baris")
    return df

def fix_sales_type_in_name(df: pd.DataFrame) -> pd.DataFrame:
    """
    FIX F: Pisahkan sales_item_type yang nyatu di item_name (rule-based).
    Contoh: "CT WHOLE BODY NON CONTRAST Radiology" → nama + type
    Ini sebagai fallback jika LLM tidak aktif.
    """
    df = df.copy()
    fixed = 0
    for idx, row in df.iterrows():
        name = str(row.get('item_name', '') or '').strip()
        if not name:
            continue
        m = _SALES_TYPE_RE.search(name)
        if m:
            sales_type = m.group(1).strip()
            clean_name = name[:m.start()].strip()
            if clean_name:
                existing_type = str(row.get('sales_item_type', '') or '').strip()
                if not existing_type or existing_type in ('nan', ''):
                    df.at[idx, 'item_name'] = clean_name
                    df.at[idx, 'sales_item_type'] = sales_type
                    fixed += 1
    print(f"  [FIX F] Pisah sales_item_type dari nama     : {fixed:,} baris")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# VALIDATE & FLAG
# ─────────────────────────────────────────────────────────────────────────────
def validate_items(df: pd.DataFrame) -> pd.DataFrame:
    flags, reasons = [], []
    for _, row in df.iterrows():
        r = []
        name = str(row.get('item_name', '') or '').strip()

        if not name or name == 'nan':
            r.append('item_name kosong')
        elif _PRICE_IN_NAME_RE.search(name):
            r.append('item_name masih kotor (ada angka harga)')
        elif _SALES_TYPE_RE.search(name):
            r.append('sales_item_type masih nyatu di nama')

        tarif = row.get('tarif')
        if tarif is not None and not (isinstance(tarif, float) and pd.isna(tarif)):
            try:
                t = int(tarif)
                if 0 < t < 1000:
                    r.append(f'tarif terlalu kecil ({t})')
                if t > 10_000_000_000:
                    r.append(f'tarif terlalu besar ({t})')
            except (ValueError, TypeError):
                r.append('tarif bukan integer')

        raw = str(row.get('raw_price_text', '') or '').strip()
        if raw and raw != '-' and raw != 'nan' and '[INVALID]' not in raw:
            if tarif is None or (isinstance(tarif, float) and pd.isna(tarif)):
                test = raw.replace('.', '').replace(',', '').replace('-', '')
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
    yellow   = PatternFill('solid', fgColor='FFFF99')
    orange   = PatternFill('solid', fgColor='FFD580')  # LLM-repaired
    bold     = Font(bold=True)
    red_bold = Font(color='CC0000', bold=True)

    for sheet_name, data in [('ALL', df), ('REVIEW', df[df['flag_review']])]:
        data.to_excel(writer, sheet_name=sheet_name, index=False)
        ws = writer.sheets[sheet_name]
        for cell in ws[1]:
            cell.font = bold

        flag_col = data.columns.get_loc('flag_review') + 1
        note_col = data.columns.get_loc('llm_note') + 1 if 'llm_note' in data.columns else None

        for r_idx, (_, row) in enumerate(data.iterrows(), start=2):
            is_flag = row.get('flag_review', False)
            is_llm  = bool(row.get('llm_note', '')) and row.get('llm_note') != 'OK'

            fill = yellow if is_flag else (orange if is_llm else None)
            if fill:
                for c_idx in range(1, len(data.columns)+1):
                    ws.cell(row=r_idx, column=c_idx).fill = fill
            if is_flag:
                ws.cell(row=r_idx, column=flag_col).font = red_bold

        for c_idx, col in enumerate(data.columns, start=1):
            max_len = data[col].astype(str).str.len().max() if len(data) else 0
            w = max(len(str(col)), max_len)
            ws.column_dimensions[get_column_letter(c_idx)].width = min(w + 4, 80)

    writer.close()
    llm_count = (df.get('llm_note', pd.Series()) != '').sum() if 'llm_note' in df.columns else 0
    print(f"  Excel saved  → {output_path}")
    print(f"  Total baris  : {len(df):,}")
    print(f"  LLM-repaired : {llm_count:,} baris (orange)")
    print(f"  Perlu review : {df['flag_review'].sum():,} baris (kuning)")

# ─────────────────────────────────────────────────────────────────────────────
# QUALITY CHECK
# ─────────────────────────────────────────────────────────────────────────────
def quality_check(items: list[dict], pdf_path: Path) -> dict:
    import fitz
    doc = fitz.open(str(pdf_path))
    pages = len(doc)
    doc.close()
    total = len(items)
    empty = sum(1 for it in items if not str(it.get('item_name', '')).strip())
    ipp = total / max(pages, 1)
    nr  = empty / max(total, 1)
    return {
        'ok': (ipp >= 0.5 or total >= 5) and nr < 0.25,
        'total_pages': pages, 'total_items': total,
        'items_per_page': round(ipp, 2),
        'name_empty_ratio': round(nr, 2),
    }

# ─────────────────────────────────────────────────────────────────────────────
# PROSES SATU PDF
# ─────────────────────────────────────────────────────────────────────────────
def process_pdf(pdf_path: Path, use_llm: bool = False) -> list[dict]:
    from siloam_parserv9 import parse_pdf as rule_parse_pdf

    print(f"\n{'='*70}\n  PDF: {pdf_path.name}\n{'='*70}")
    try:
        raw = rule_parse_pdf(pdf_path)

        if use_llm and raw:
            print(f"  Analisis {len(raw):,} item untuk LLM repair...")
            dirty_count = sum(1 for it in raw if is_dirty_item(it))
            print(f"  → {dirty_count:,} item rusak terdeteksi")
            if dirty_count > 0:
                raw = llm_repair_raw_items(raw)

        norm = normalize_rule_items(raw)
        qc   = quality_check(norm, pdf_path)
        print(f"  rule-based → {len(norm):,} baris | "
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

    pdf_files = ([input_path] if input_path.is_file()
                 else sorted(input_path.rglob('*.pdf')))
    if not pdf_files:
        print(f'Tidak ada PDF di {input_path}')
        return pd.DataFrame()
    print(f'Ditemukan {len(pdf_files)} PDF')

    all_items: list[dict] = []
    stats: dict[str, dict] = {}

    for pdf_path in pdf_files:
        try:
            items = process_pdf(pdf_path, use_llm=use_llm)
            all_items.extend(items)
            stats[pdf_path.name] = {'status': 'OK', 'items': len(items)}
        except Exception as e:
            stats[pdf_path.name] = {'status': 'GAGAL', 'items': 0, 'error': str(e)}

    if not all_items:
        print('Tidak ada item.')
        return pd.DataFrame()

    df = pd.DataFrame(all_items)

    # Pastikan semua kolom ada
    for col in ['source', 'file', 'page', 'section', 'item_code', 'item_name',
                'sales_item_type', 'room_class', 'tarif', 'raw_price_text', 'llm_note']:
        if col not in df.columns:
            df[col] = ''

    col_order = ['source', 'file', 'page', 'section', 'item_code', 'item_name',
                 'sales_item_type', 'room_class', 'tarif', 'raw_price_text', 'llm_note']
    df = df[col_order]

    before = len(df)
    df = df.drop_duplicates(
        subset=['file', 'section', 'item_code', 'item_name', 'room_class']
    )
    if before - len(df):
        print(f'\nDuplikat dihapus: {before-len(df):,}')

    print('\n── Post-processing fixes ──')
    df = fix_tarif_decimal(df)
    df = fix_code_in_name(df)
    df = fix_propagate_name(df)
    df = fix_section_as_name(df)
    df = fix_date_as_tarif(df)
    df = fix_sales_type_in_name(df)  # fallback jika LLM tidak aktif

    df = validate_items(df)

    print()
    save_review_excel(df, output_excel)

    if output_json:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        records = df.where(pd.notna(df), None).to_dict(orient='records')
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f'  JSON saved   → {output_json}')

    print(f"\n{'─'*70}\nRINGKASAN\n{'─'*70}")
    for fname, stat in stats.items():
        if stat['status'] == 'OK':
            print(f"  {fname}: {stat['items']:,} baris")
        else:
            print(f"  {fname}: GAGAL — {stat.get('error', '')}")
    print(f"{'─'*70}")
    total_flag = df['flag_review'].sum()
    total_llm  = (df['llm_note'] != '').sum() if 'llm_note' in df.columns else 0
    print(f"  Total   : {len(df):,} baris")
    print(f"  LLM fix : {total_llm:,} baris")
    print(f"  Review  : {total_flag:,} baris")
    print(f"{'─'*70}")
    return df

# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────
def main():
    global OPENAI_MODEL
    ap = argparse.ArgumentParser(description='Siloam tarif pipeline v4')
    ap.add_argument('input', help='Folder PDF atau satu file PDF')
    ap.add_argument('-o', '--output', default='output/result.xlsx')
    ap.add_argument('--json', default=None, help='Simpan juga ke JSON')
    ap.add_argument('--llm-repair', action='store_true',
                    help='Aktifkan LLM repair untuk item rusak (butuh OPENAI_API_KEY)')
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
        use_llm=args.llm_repair,
    )

if __name__ == '__main__':
    main()
