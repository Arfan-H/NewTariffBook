"""
Siloam Hospital Tariff Parser - Robust Version
Handles two PDF formats:
1. ASRI format: sections A/B/C..., sub-headers (SURGEON FEE, etc.), multi-col tables
2. Bekasi Timur format: dense table with No. column, section header in column header row
"""
import fitz
import re
import pandas as pd
from pathlib import Path

# ─── CONFIG ─────────────────────────────────────────────────────────────────
Y_TOL = 3  # tolerance for grouping spans into same row

# ─── PRICE PARSING ──────────────────────────────────────────────────────────

PRICE_PAT = re.compile(
    r'^[\-]?[\d]{1,3}([.,]\d{3})+([.,]\d{1,2})?$'  # e.g. 1.234.000 or 1,234,000.
    r'|^\d{4,12}$'  # plain integer like 55000
)

JUNK = {'-', '–', '*', 'N/A', 'n/a', 'Rp', 'rp', 'RP', '%', 'variabel', 'VARIABEL'}


def is_price(text: str) -> bool:
    t = text.strip().rstrip('.,')
    if not t or t in JUNK:
        return False
    # skip years and small numbers
    if re.match(r'^20[012]\d$', t):
        return False
    if re.match(r'^\d{1,3}$', t):
        return False
    return bool(PRICE_PAT.match(t))


def clean_price(text: str) -> int | None:
    """Convert price string to integer (IDR)."""
    t = text.strip().rstrip('.,')
    if not t or t in JUNK:
        return None
    # Remove Rp and spaces
    t = re.sub(r'[Rp\s]', '', t)
    # Detect separator: if dots appear every 3 digits, they are thousand seps
    # Indonesian format: 1.234.000 (dots) or 1,234,000 (commas)
    # Remove all non-digit chars
    digits = re.sub(r'[.,]', '', t)
    try:
        val = int(digits)
        # Sanity: must be >= 1000 for a tariff (Rp 1.000)
        # or handle special values like percentage marker
        return val if val >= 0 else None
    except:
        return None


def is_bold(span: dict) -> bool:
    flags = span.get('flags', 0)
    font = span.get('font', '')
    return bool(flags & 16) or 'Bold' in font or 'bold' in font


# ─── GROUP SPANS INTO ROWS ──────────────────────────────────────────────────

def group_spans_into_rows(spans: list) -> list[list]:
    """Group spans by Y coordinate (within Y_TOL) into rows, sorted by x."""
    if not spans:
        return []
    sorted_spans = sorted(spans, key=lambda s: (round(s['y0'] / Y_TOL), s['x0']))
    rows = []
    cur_row = [sorted_spans[0]]
    cur_y = sorted_spans[0]['y0']
    for sp in sorted_spans[1:]:
        if abs(sp['y0'] - cur_y) <= Y_TOL:
            cur_row.append(sp)
        else:
            rows.append(sorted(cur_row, key=lambda s: s['x0']))
            cur_row = [sp]
            cur_y = sp['y0']
    rows.append(sorted(cur_row, key=lambda s: s['x0']))
    return rows


def get_page_spans(page) -> list:
    """Extract all text spans from a page."""
    spans = []
    blocks = page.get_text('dict')['blocks']
    for block in blocks:
        if block.get('type') != 0:
            continue
        for line in block.get('lines', []):
            for span in line.get('spans', []):
                txt = span.get('text', '').strip()
                if not txt:
                    continue
                spans.append({
                    'text': txt,
                    'x0': round(span['bbox'][0], 1),
                    'y0': round(span['bbox'][1], 1),
                    'x1': round(span['bbox'][2], 1),
                    'bold': is_bold(span),
                    'size': round(span.get('size', 0), 1),
                })
    return spans


# ─── FORMAT DETECTION ───────────────────────────────────────────────────────

def detect_format(pdf) -> str:
    """
    Detect PDF format:
    - 'asri': description + rates (2-col layout), section letters A. B. C.
    - 'bekasi': table with No. column + section code in header row
    """
    # Check first 5 data pages
    for page_num in range(min(6, len(pdf))):
        page = pdf[page_num]
        text = page.get_text('text')
        # Bekasi format has "A. ADMINISTRATION FEE" in bold header rows
        # and data rows with No. number at far left (~x=77-92)
        spans = get_page_spans(page)
        for sp in spans:
            if sp['bold'] and re.match(r'^[A-Z]\.\s+[A-Z]', sp['text']):
                # Check if there's also a No. header
                has_no = any(s['text'] == 'No.' for s in spans)
                if has_no:
                    return 'bekasi'
                return 'asri'
    return 'asri'


# ─── ASRI FORMAT PARSER ─────────────────────────────────────────────────────

def parse_asri(pdf) -> list[dict]:
    """
    Parse ASRI-style PDF.
    Structure:
    - Page starts with section letter+name (bold, larger font): "A. ADMINISTRATION FEE"
    - Then header row with column names (DESCRIPTION, ED, OPD, OPD ODC DELUXE, BASIC, STANDARD, DELUXE, VIP, VIP DELUXE, VVIP, EXECUTIVE SUITE)
    - Sometimes sub-header (bold, centered): "SURGEON FEE" (this is irrelevant, skip)
    - Data rows: description at left, prices at various x positions
    - Some sections have sub-section bold labels (e.g. "KAMAR PERAWATAN INTENSIF" = Intensive Care sub-section)
    """
    records = []
    cur_section = ''
    cur_subsection = ''
    col_map = {}  # col_name -> center_x
    item_x_threshold = 100  # descriptions are typically x < ~120

    for page_num, page in enumerate(pdf):
        spans = get_page_spans(page)
        if not spans:
            continue
        rows = group_spans_into_rows(spans)

        for row in rows:
            row_text = ' '.join(s['text'] for s in row).strip()
            leftmost_x = min(s['x0'] for s in row)
            all_bold = all(s['bold'] for s in row)
            any_bold = any(s['bold'] for s in row)
            has_prices = any(is_price(s['text']) for s in row)

            # Detect section header: bold, large font, pattern like "A. SECTION NAME" or "A.\nSECTION NAME"
            first_span = row[0]
            if any_bold and not has_prices:
                # Check if it's a main section (letter + dot pattern)
                section_match = re.match(r'^([A-Z])\.\s*(.+)', row_text)
                if section_match:
                    cur_section = section_match.group(2).strip()
                    cur_subsection = ''
                    col_map = {}
                    continue

                # Check if it's a column header row
                row_texts = [s['text'].upper() for s in row]
                is_header = any(t in row_texts for t in ['DESCRIPTION', 'ED', 'OPD', 'BASIC', 'STANDARD', 'VVIP'])
                if is_header:
                    # Build column map from this row
                    new_col_map = {}
                    for sp in row:
                        t = sp['text'].strip().upper()
                        if t not in {'DESCRIPTION', 'NO.', ''}:
                            cx = (sp['x0'] + sp['x1']) / 2
                            # Merge multi-word col names that end up being header fragments
                            # Use normalized label
                            new_col_map[t] = cx
                    if len(new_col_map) >= 2:
                        col_map = new_col_map
                    continue

                # Sub-section header (bold, not section, not column header)
                # Must be centered or left-aligned with no data
                if leftmost_x > 80 and len(row) <= 3 and not re.match(r'^\d', row_text):
                    # It's a subsection label
                    cur_subsection = row_text
                    continue
                elif leftmost_x < 30 and len(row) <= 3 and not re.match(r'^\d', row_text):
                    # Could be subsection or section continuation
                    cur_subsection = row_text
                    continue

            # Data row with prices
            if has_prices and cur_section:
                # Separate description spans from price spans
                price_spans = [s for s in row if is_price(s['text'])]
                if not price_spans:
                    continue
                leftmost_price_x = min(s['x0'] for s in price_spans)

                # Description = spans to left of prices
                desc_spans = [s for s in row if not is_price(s['text'])
                               and s['text'] not in JUNK
                               and s['x0'] < leftmost_price_x - 5]
                if not desc_spans:
                    continue
                description = ' '.join(s['text'] for s in desc_spans).strip()
                # Clean description
                description = re.sub(r'^\d+[\.\)]\s*', '', description).strip()
                if not description or len(description) < 2:
                    continue

                # Snap prices to columns
                if col_map:
                    for ps in price_spans:
                        price_val = clean_price(ps['text'])
                        if price_val is None:
                            continue
                        cx = (ps['x0'] + ps['x1']) / 2
                        # Find nearest column
                        nearest_col = None
                        best_dist = 35  # max snap distance
                        for col_name, col_cx in col_map.items():
                            d = abs(cx - col_cx)
                            if d < best_dist:
                                best_dist = d
                                nearest_col = col_name
                        if nearest_col:
                            records.append({
                                'kategori': cur_section,
                                'sub_kategori': cur_subsection,
                                'nama_layanan': description,
                                'kelas': nearest_col,
                                'tarif': price_val,
                            })
                else:
                    # No column map yet, just record with positional label
                    for i, ps in enumerate(price_spans):
                        price_val = clean_price(ps['text'])
                        if price_val is None:
                            continue
                        records.append({
                            'kategori': cur_section,
                            'sub_kategori': cur_subsection,
                            'nama_layanan': description,
                            'kelas': f'COL_{i+1}',
                            'tarif': price_val,
                        })

    return records


# ─── BEKASI FORMAT PARSER ───────────────────────────────────────────────────

def parse_bekasi(pdf) -> list[dict]:
    """
    Parse Bekasi Timur-style PDF.
    Structure:
    - Each page may have multiple section tables
    - Header row: "No. | SECTION_LETTER. SECTION_NAME | BASIC | STANDARD | ED | OPD EXECUTIVE | DELUXE | VIP | VVIP"
    - Data rows: number | description | col_values...
    - Numbers start from 1 within each section
    """
    records = []

    for page_num, page in enumerate(pdf):
        spans = get_page_spans(page)
        if not spans:
            continue
        rows = group_spans_into_rows(spans)

        cur_section = ''
        col_map = {}  # col_name -> center_x
        header_ys = set()  # y positions of header rows

        # Two-pass: first detect headers, then parse data
        for row in rows:
            row_texts = [s['text'].upper() for s in row]
            any_bold = any(s['bold'] for s in row)
            has_prices = any(is_price(s['text']) for s in row)

            if any_bold and not has_prices:
                # Check for section+column header row
                # Pattern: "No." + section name + column names
                row_full = ' '.join(s['text'] for s in row)

                # Look for section code pattern like "A. ADMINISTRATION FEE", "B. BED RENTAL"
                sec_match = re.search(r'([A-Z])\.\s+([A-Z][A-Z\s&/]+?)(?=\s*BASIC|\s*STANDARD|\s*ED\b|\s*VIP|\s*DELUXE|\s*VVIP|$)', row_full)
                if sec_match:
                    cur_section = sec_match.group(2).strip()

                # Build col map from this row
                price_col_keywords = {'BASIC', 'STANDARD', 'ED', 'OPD', 'EXECUTIVE', 'DELUXE', 'VIP', 'VVIP'}
                if any(t in price_col_keywords for t in row_texts):
                    new_col_map = {}
                    for sp in row:
                        t = sp['text'].strip().upper()
                        if t in price_col_keywords or t == 'OPD' or 'EXECUTIVE' in t:
                            cx = (sp['x0'] + sp['x1']) / 2
                            # Build a clean col label
                            if t not in new_col_map:
                                new_col_map[t] = cx
                            else:
                                # Handle duplicates (e.g. two "OPD" - combine)
                                new_col_map[f'{t}_2'] = cx
                    if len(new_col_map) >= 2:
                        col_map = new_col_map
                        # Mark this row's y as header
                        if row:
                            header_ys.add(round(row[0]['y0']))
                    continue

            if has_prices and cur_section and col_map:
                # Skip if this is a header-y row
                row_y = round(row[0]['y0'])
                if row_y in header_ys:
                    continue

                price_spans = [s for s in row if is_price(s['text'])]
                leftmost_price_x = min(s['x0'] for s in price_spans)

                desc_spans = [s for s in row if not is_price(s['text'])
                               and s['text'] not in JUNK
                               and s['x0'] < leftmost_price_x - 5]
                if not desc_spans:
                    continue

                # Remove leading number (row number column)
                desc_texts = []
                for sp in desc_spans:
                    t = sp['text'].strip()
                    # Skip standalone numbers (row numbers)
                    if re.match(r'^\d{1,3}$', t):
                        continue
                    desc_texts.append(t)
                description = ' '.join(desc_texts).strip()
                if not description or len(description) < 2:
                    continue

                for ps in price_spans:
                    price_val = clean_price(ps['text'])
                    if price_val is None:
                        continue
                    cx = (ps['x0'] + ps['x1']) / 2
                    nearest_col = None
                    best_dist = 25
                    for col_name, col_cx in col_map.items():
                        d = abs(cx - col_cx)
                        if d < best_dist:
                            best_dist = d
                            nearest_col = col_name
                    if nearest_col:
                        records.append({
                            'kategori': cur_section,
                            'sub_kategori': '',  # Bekasi doesn't have subsection
                            'nama_layanan': description,
                            'kelas': nearest_col,
                            'tarif': price_val,
                        })

    return records


# ─── MAIN PROCESSING ────────────────────────────────────────────────────────

def parse_pdf(pdf_path: Path, hospital_name: str, year: str) -> pd.DataFrame:
    pdf = fitz.open(str(pdf_path))
    fmt = detect_format(pdf)
    print(f"  Format detected: {fmt}")

    if fmt == 'bekasi':
        records = parse_bekasi(pdf)
    else:
        records = parse_asri(pdf)

    pdf.close()
    print(f"  Raw records: {len(records):,}")

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    df['rumah_sakit'] = hospital_name
    df['tahun'] = year

    # Clean up
    df = df[df['nama_layanan'].str.strip().str.len() > 1]
    df = df[df['tarif'].notna()]
    df = df[df['tarif'] > 0]
    df = df.drop_duplicates(subset=['kategori', 'nama_layanan', 'kelas', 'tarif'])

    # Reorder
    cols = ['rumah_sakit', 'tahun', 'kategori', 'sub_kategori', 'nama_layanan', 'kelas', 'tarif']
    df = df[cols]
    df = df.sort_values(['kategori', 'sub_kategori', 'nama_layanan', 'kelas']).reset_index(drop=True)

    print(f"  After cleaning: {len(df):,} records, {df['kategori'].nunique()} categories")
    return df


def save_to_excel(df: pd.DataFrame, out_path: Path):
    with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
        # All data
        df.to_excel(writer, sheet_name='SEMUA', index=False)

        # Per category sheets
        for cat, grp in df.groupby('kategori'):
            if not cat:
                continue
            sheet_name = re.sub(r'[\\/*?:\[\]]', '', str(cat))[:31]
            grp.to_excel(writer, sheet_name=sheet_name, index=False)

        # Summary by class
        summary = df.groupby('kelas').agg(
            jumlah_item=('nama_layanan', 'count'),
            tarif_min=('tarif', 'min'),
            tarif_max=('tarif', 'max'),
            tarif_rata=('tarif', 'mean'),
        ).reset_index()
        summary['tarif_rata'] = summary['tarif_rata'].round(0).astype(int)
        summary.to_excel(writer, sheet_name='Ringkasan Kelas', index=False)


def main():
    pdfs = [
        (r'pdf\raw\siloam\Tarif 2026 - RS Siloam ASRI.pdf', 'RS Siloam ASRI', '2026'),
        (r'pdf\raw\siloam\Tarif 2026 - RS Siloam Hospital Bekasi Timur.pdf', 'RS Siloam Hospital Bekasi Timur', '2026'),
    ]

    all_dfs = []
    for pdf_path, hospital, year in pdfs:
        print(f"\n[{hospital}]")
        df = parse_pdf(Path(pdf_path), hospital, year)
        if not df.empty:
            out = Path(f'{hospital.replace(" ", "_")}.xlsx')
            save_to_excel(df, out)
            print(f"  Saved: {out.name}")
            all_dfs.append(df)

    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        out = Path('Siloam_Tarif_2026_Combined.xlsx')
        with pd.ExcelWriter(out, engine='openpyxl') as writer:
            combined.to_excel(writer, sheet_name='SEMUA', index=False)
            for rs, grp in combined.groupby('rumah_sakit'):
                sname = re.sub(r'[\\/*?:\[\]]', '', str(rs))[:31]
                grp.to_excel(writer, sheet_name=sname, index=False)
        print(f"\nCombined saved: {out.name} ({len(combined):,} records)")


if __name__ == '__main__':
    main()
