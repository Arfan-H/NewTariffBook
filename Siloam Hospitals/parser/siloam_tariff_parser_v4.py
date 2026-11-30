"""
Siloam Hospital Tariff Parser - Robust Version v2
==================================================
Perbaikan dari v1:

BUG FIX 1 — Header kolom multi-baris
  "OPD EXECUTIVE", "VIP DELUXE", "EXECUTIVE SUITE" dll. muncul di dua baris
  PDF terpisah. Parser lama hanya melihat satu baris, sehingga kolom tersebut
  tidak terdeteksi. Solusi: sliding-window yang menggabungkan baris-baris header
  yang berdekatan secara Y, lalu cluster span berdasarkan posisi X.

BUG FIX 2 — Nama layanan multi-baris
  Item seperti "SURGEON FEE … ENT / OTORHINOLARYNGOLOGY" ada di baris pertama
  (tanpa harga), sedangkan "(SPECIALIST)" + harga ada di baris berikutnya.
  Parser lama hanya memakai teks dari baris harga, sehingga nama terpotong.
  Solusi: pending_desc yang menyimpan baris non-harga sebelumnya dan
  digabungkan saat baris harga muncul (selama jarak Y masih dekat).

FITUR BARU — Batch processing seluruh folder
  Sama seperti v8: scan semua *.pdf, output per-RS, combined, dan summary.

Tetap: cur_section carry-over antar halaman (tidak reset per halaman).
"""

import fitz
import re
import sys
import pandas as pd
from pathlib import Path

# ─── KONFIGURASI ─────────────────────────────────────────────────────────────
Y_TOL        = 3    # toleransi grouping span → baris (px)
HEADER_MERGE = 20   # jarak Y max untuk menggabungkan baris header multi-baris
COL_SNAP     = 40   # jarak max snap harga ke kolom
COL_CLUSTER  = 22   # radius cluster span ke kolom yang sama (px)
DESC_CONT_Y  = 25   # jarak Y max antara baris deskripsi dan baris harga lanjutannya

# ─── KEYWORD & KONSTANTA ─────────────────────────────────────────────────────
# Keyword yang dipakai untuk mengenali baris header kolom harga
COL_KEYWORDS: frozenset[str] = frozenset({
    'ED', 'OPD', 'IGD', 'UGD', 'ODC',
    'BASIC', 'STANDARD', 'DELUXE', 'SUPERIOR',
    'VIP', 'VVIP', 'VVVIP', 'SVIP',
    'EXECUTIVE', 'SUITE', 'JUNIOR', 'ROYAL',
    'PRESIDENT', 'PRESIDENTIAL',
    'ICU', 'ICCU', 'NICU', 'PICU', 'HCU', 'IMC',
    'ROOM',          # header tabel B. ROOM RATES
})

# Span yang TIDAK dihitung sebagai kolom harga meski ada keyword-nya
NON_PRICE_HEADERS: frozenset[str] = frozenset({
    'ROOM', 'DESCRIPTION', 'NO.', 'NO', 'NOMOR',
    'KETERANGAN', 'NAMA', 'LAYANAN', 'TINDAKAN', 'SATUAN',
})

JUNK: frozenset[str] = frozenset({
    '-', '–', '—', '*', 'N/A', 'n/a',
    'Rp', 'rp', 'RP', '%',
    'variabel', 'VARIABEL', 'variable', 'VARIABLE',
})

# ─── REGEX ───────────────────────────────────────────────────────────────────
PRICE_PAT  = re.compile(r'^-?[\d]{1,3}([.,]\d{3})+([.,]\d{1,2})?$|^\d{4,12}$')
YEAR_PAT   = re.compile(r'^20[012]\d$')
SMALL_NUM  = re.compile(r'^\d{1,3}$')
SECTION_RE = re.compile(r'^([A-Z])\.\s+(.+)')
LEAD_NUM   = re.compile(r'^\d+[\.\)]\s*')   # strip angka baris: "47. " atau "47) "


# ─── UTILITAS DASAR ──────────────────────────────────────────────────────────

def is_bold(span: dict) -> bool:
    return bool(span.get('flags', 0) & 16) or \
           'Bold' in span.get('font', '') or 'bold' in span.get('font', '')


def is_price(text: str) -> bool:
    t = text.strip().rstrip('.,')
    if not t or t in JUNK:
        return False
    if YEAR_PAT.match(t) or SMALL_NUM.match(t):
        return False
    return bool(PRICE_PAT.match(t))


def clean_price(text: str) -> int | None:
    t = text.strip().rstrip('.,')
    if not t or t in JUNK:
        return None
    t = re.sub(r'[Rp\s]', '', t)
    try:
        return int(re.sub(r'[.,]', '', t))
    except ValueError:
        return None


def get_page_spans(page) -> list[dict]:
    spans = []
    for block in page.get_text('dict')['blocks']:
        if block.get('type') != 0:
            continue
        for line in block.get('lines', []):
            for sp in line.get('spans', []):
                txt = sp.get('text', '').strip()
                if not txt:
                    continue
                spans.append({
                    'text': txt,
                    'x0':   round(sp['bbox'][0], 1),
                    'y0':   round(sp['bbox'][1], 1),
                    'x1':   round(sp['bbox'][2], 1),
                    'y1':   round(sp['bbox'][3], 1),
                    'bold': is_bold(sp),
                    'size': round(sp.get('size', 0), 1),
                })
    return spans


def group_into_rows(spans: list[dict]) -> list[list[dict]]:
    """Kelompokkan span ke baris berdasarkan koordinat Y (toleransi Y_TOL)."""
    if not spans:
        return []
    srt = sorted(spans, key=lambda s: (round(s['y0'] / Y_TOL), s['x0']))
    rows, cur, cy = [], [srt[0]], srt[0]['y0']
    for sp in srt[1:]:
        if abs(sp['y0'] - cy) <= Y_TOL:
            cur.append(sp)
        else:
            rows.append(sorted(cur, key=lambda s: s['x0']))
            cur, cy = [sp], sp['y0']
    rows.append(sorted(cur, key=lambda s: s['x0']))
    return rows


# ─── BUILD COLUMN MAP (FIX #1: MULTI-BARIS HEADER) ──────────────────────────

def _cluster_to_cols(spans: list[dict], leftmost_x: float) -> dict[str, float]:
    """
    Dari spans yang sudah digabung (multi-baris), cluster berdasarkan posisi X
    untuk membangun label kolom yang utuh.

    Contoh: span "OPD" (y=10, x=300) dan "EXECUTIVE" (y=22, x=298)
    → cluster yang sama → label "OPD EXECUTIVE"
    """
    col_area = [
        s for s in spans
        if s['x0'] >= leftmost_x - 5
        and s['text'].strip().upper() not in NON_PRICE_HEADERS
        and not is_price(s['text'])
    ]

    clusters: list[list[dict]] = []
    for sp in sorted(col_area, key=lambda s: (s['x0'] + s['x1']) / 2):
        cx = (sp['x0'] + sp['x1']) / 2
        placed = False
        for cl in clusters:
            cl_cx = sum((s['x0'] + s['x1']) / 2 for s in cl) / len(cl)
            if abs(cx - cl_cx) < COL_CLUSTER:
                cl.append(sp)
                placed = True
                break
        if not placed:
            clusters.append([sp])

    col_map: dict[str, float] = {}
    for cl in clusters:
        # Urut atas→bawah agar label terbentuk secara alami ("OPD" → "EXECUTIVE")
        cl_sorted = sorted(cl, key=lambda s: s['y0'])
        label = ' '.join(s['text'].strip().upper() for s in cl_sorted)
        label = re.sub(r'\s+', ' ', label).strip()
        if not label:
            continue
        cx = round(sum((s['x0'] + s['x1']) / 2 for s in cl) / len(cl), 1)
        if label in col_map:          # duplikat (sangat jarang)
            label += '_2'
        col_map[label] = cx

    return col_map


def build_col_map(rows: list[list[dict]]) -> tuple[dict | None, float | None]:
    """
    Scan seluruh rows halaman untuk menemukan baris header kolom.
    Sliding-window: setiap row[i] digabung dengan row berikutnya
    selama jarak Y ≤ HEADER_MERGE, sehingga header multi-baris terdeteksi.

    Returns: (col_map {label → center_x}, item_x_max) atau (None, None)
    """
    best_map, best_score, best_item_x = None, 0, None

    for i, row in enumerate(rows):
        # Lewati baris yang sudah mengandung harga (bukan header)
        if any(is_price(s['text']) for s in row):
            continue

        # Buat group: mulai dari row[i], tambah row berikutnya jika Y berdekatan
        group: list[dict] = list(row)
        y0_grp = row[0]['y0'] if row else 0
        j = i + 1
        while j < len(rows):
            nxt = rows[j]
            if not nxt or nxt[0]['y0'] - y0_grp > HEADER_MERGE:
                break
            if any(is_price(s['text']) for s in nxt):
                break
            group.extend(nxt)
            j += 1

        # Cek apakah group cukup mengandung keyword kolom
        uppers = {s['text'].strip().upper() for s in group}
        kw_count = sum(1 for t in uppers if t in COL_KEYWORDS)
        if kw_count < 2:
            continue

        # Temukan x paling kiri dari kolom harga (kecualikan descriptor header)
        price_kw_spans = [
            s for s in group
            if s['text'].strip().upper() in COL_KEYWORDS
            and s['text'].strip().upper() not in NON_PRICE_HEADERS
        ]
        if not price_kw_spans:
            continue

        leftmost_x = min(s['x0'] for s in price_kw_spans)
        item_x_max = leftmost_x - 10

        col_map = _cluster_to_cols(group, leftmost_x)
        if len(col_map) < 2:
            continue

        # Score: lebih banyak kolom lebih baik; bonus untuk label multi-kata
        # (menandakan header multi-baris berhasil digabung)
        score = len(col_map) + sum(1 for k in col_map if ' ' in k)
        if score > best_score:
            best_score  = score
            best_map    = col_map
            best_item_x = item_x_max

    return best_map, best_item_x


def snap_to_col(cx: float, col_map: dict[str, float]) -> str | None:
    """Snap center-x harga ke kolom terdekat dalam col_map."""
    best, best_d = None, COL_SNAP
    for label, col_cx in col_map.items():
        d = abs(cx - col_cx)
        if d < best_d:
            best, best_d = label, d
    return best


# ─── DETEKSI FORMAT ──────────────────────────────────────────────────────────

def detect_format(pdf) -> str:
    """Deteksi format PDF: 'asri' atau 'bekasi'."""
    for pn in range(min(6, len(pdf))):
        spans = get_page_spans(pdf[pn])
        for sp in spans:
            if sp['bold'] and re.match(r'^[A-Z]\.\s+[A-Z]', sp['text']):
                return 'bekasi' if any(s['text'] == 'No.' for s in spans) else 'asri'
    return 'asri'


# ─── ASRI PARSER ─────────────────────────────────────────────────────────────

def parse_asri(pdf) -> list[dict]:
    """
    Parse format ASRI:
    - Section header bold: "A. ADMINISTRATION FEE"
    - Baris header kolom (bisa multi-baris): BASIC | STANDARD | ED | OPD EXECUTIVE | …
    - Baris data: deskripsi + harga per kolom
    - Deskripsi bisa wrap ke baris berikutnya (pending_desc menangani ini)
    """
    records     = []
    cur_section = ''
    cur_sub     = ''
    col_map: dict[str, float] = {}
    item_x_max  = 300.0

    # State untuk FIX #2: deskripsi multi-baris
    pend_desc = ''       # teks deskripsi dari baris non-harga sebelumnya
    pend_y1   = -999.0  # y1 baris tersebut

    for page in pdf:
        spans = get_page_spans(page)
        if not spans:
            continue
        rows = group_into_rows(spans)

        # ── Update col_map dari halaman ini (ambil jika lebih baik) ──────────
        pg_col, pg_x = build_col_map(rows)
        if pg_col and len(pg_col) >= 2 and len(pg_col) >= len(col_map):
            col_map    = pg_col
            item_x_max = pg_x
        # ─────────────────────────────────────────────────────────────────────

        for row in rows:
            any_bold  = any(s['bold'] for s in row)
            has_price = any(is_price(s['text']) for s in row)
            left_x    = min(s['x0'] for s in row)
            row_y0    = row[0]['y0']
            row_y1    = max(s['y1'] for s in row)
            row_text  = ' '.join(s['text'] for s in row).strip()

            # ── Baris TANPA harga ─────────────────────────────────────────────
            if not has_price:
                clean = row_text
                if not clean or len(clean) <= 1:
                    continue

                # Skip baris header kolom (sudah ditangani build_col_map)
                uppers = {s['text'].strip().upper() for s in row}
                if sum(1 for t in uppers if t in COL_KEYWORDS) >= 2:
                    pend_desc = ''
                    continue

                # Section header: "A. NAMA SECTION"
                sec_m = SECTION_RE.match(clean)
                if sec_m and any_bold:
                    cur_section = sec_m.group(2).strip()
                    cur_sub     = ''
                    pend_desc   = ''
                    continue

                # Bold row → section utama (x < 30) atau sub-kategori (x ≥ 30)
                if any_bold:
                    if left_x < 30:
                        cur_section = clean
                        cur_sub     = ''
                    else:
                        cur_sub = clean
                    pend_desc = ''
                    continue

                # Non-bold, non-header → kemungkinan deskripsi atau lanjutannya
                desc_text = LEAD_NUM.sub('', clean).strip()
                if not desc_text or len(desc_text) <= 1:
                    continue

                # FIX #2: akumulasi pending
                if pend_desc and row_y0 - pend_y1 <= DESC_CONT_Y:
                    pend_desc = (pend_desc + ' ' + desc_text).strip()
                else:
                    pend_desc = desc_text
                pend_y1 = row_y1
                continue

            # ── Baris DENGAN harga ────────────────────────────────────────────
            price_spans = [s for s in row if is_price(s['text'])]
            if not price_spans:
                continue

            leftmost_px = min(s['x0'] for s in price_spans)
            dyn_x_max   = min(leftmost_px - 5, item_x_max)

            # Span deskripsi = semua span di kiri area harga
            desc_spans = [
                s for s in row
                if not is_price(s['text'])
                and s['text'] not in JUNK
                and s['x0'] < leftmost_px - 5
            ]
            desc_this = LEAD_NUM.sub('', ' '.join(s['text'] for s in desc_spans)).strip()

            # FIX #2: gabungkan pending dengan desc dari baris ini
            if pend_desc and row_y0 - pend_y1 <= DESC_CONT_Y:
                # pending = bagian awal; desc_this = suffix (misal "(SPECIALIST)")
                description = (pend_desc + (' ' + desc_this if desc_this else '')).strip()
            else:
                description = desc_this

            description = re.sub(r'\s+', ' ', description).strip()
            pend_desc   = ''
            pend_y1     = -999.0

            if not description or len(description) < 2 or not cur_section:
                continue

            for ps in price_spans:
                if ps['x0'] < dyn_x_max:
                    continue
                pv = clean_price(ps['text'])
                if pv is None or pv <= 0:
                    continue

                if col_map:
                    cx  = (ps['x0'] + ps['x1']) / 2
                    col = snap_to_col(cx, col_map)
                    if not col:
                        continue
                else:
                    col = 'COL_UNKNOWN'

                records.append({
                    'kategori':     cur_section,
                    'sub_kategori': cur_sub,
                    'nama_layanan': description,
                    'kelas':        col,
                    'tarif':        pv,
                })

    return records


# ─── BEKASI PARSER ───────────────────────────────────────────────────────────

def parse_bekasi(pdf) -> list[dict]:
    """
    Parse format Bekasi Timur:
    - Header baris: "No. | A. SECTION NAME | BASIC | STANDARD | …"
    - Data: nomor | deskripsi | harga per kolom
    """
    records = []

    for page in pdf:
        spans = get_page_spans(page)
        if not spans:
            continue
        rows = group_into_rows(spans)

        cur_section              = ''
        col_map: dict[str, float] = {}
        item_x_max               = 300.0
        header_ys: set[int]      = set()

        pg_col, pg_x = build_col_map(rows)
        if pg_col and len(pg_col) >= 2:
            col_map    = pg_col
            item_x_max = pg_x

        for row in rows:
            row_texts = [s['text'].upper() for s in row]
            any_bold  = any(s['bold'] for s in row)
            has_price = any(is_price(s['text']) for s in row)

            if any_bold and not has_price:
                row_full = ' '.join(s['text'] for s in row)
                sec_m = re.search(
                    r'([A-Z])\.\s+([A-Z][A-Z\s&/]+?)'
                    r'(?=\s+BASIC|\s+STANDARD|\s+ED\b|\s+VIP|\s+DELUXE|\s+VVIP|$)',
                    row_full,
                )
                if sec_m:
                    cur_section = sec_m.group(2).strip()

                price_kws = {'BASIC', 'STANDARD', 'ED', 'OPD', 'EXECUTIVE', 'DELUXE', 'VIP', 'VVIP'}
                if any(t in price_kws for t in row_texts) and row:
                    header_ys.add(round(row[0]['y0']))
                continue

            if has_price and cur_section and col_map:
                if row and round(row[0]['y0']) in header_ys:
                    continue

                price_spans = [s for s in row if is_price(s['text'])]
                leftmost_px = min(s['x0'] for s in price_spans)

                desc_spans = [
                    s for s in row
                    if not is_price(s['text'])
                    and s['text'] not in JUNK
                    and s['x0'] < leftmost_px - 5
                ]
                # Hapus angka baris (kolom "No.")
                desc_texts = [
                    s['text'].strip() for s in desc_spans
                    if not re.match(r'^\d{1,3}$', s['text'].strip())
                ]
                description = ' '.join(desc_texts).strip()
                if not description or len(description) < 2:
                    continue

                for ps in price_spans:
                    pv = clean_price(ps['text'])
                    if pv is None or pv <= 0:
                        continue
                    cx  = (ps['x0'] + ps['x1']) / 2
                    col = snap_to_col(cx, col_map)
                    if col:
                        records.append({
                            'kategori':     cur_section,
                            'sub_kategori': '',
                            'nama_layanan': description,
                            'kelas':        col,
                            'tarif':        pv,
                        })

    return records


# ─── NAMA RS & TAHUN ─────────────────────────────────────────────────────────

def parse_hospital_year(filepath: Path) -> tuple[str, str]:
    fname = filepath.stem
    yr_m  = re.search(r'20\d{2}', fname)
    year  = yr_m.group() if yr_m else '2026'
    name  = re.sub(
        r'(?i)^(tarif\s+\d{4}\s*[-–]\s*|buku\s+tarif\s*[-–]?\s*|tarif\s*[-–]\s*)',
        '', fname,
    ).strip()
    name = re.sub(r'(?i)\s*(tahun\s*)?\d{4}.*$', '', name).strip()
    name = re.sub(r'(?i)\.cleaned$', '', name).strip()
    return name.strip(' -–_'), year


# ─── PARSE SATU PDF ──────────────────────────────────────────────────────────

def parse_pdf(pdf_path: Path) -> tuple[pd.DataFrame, str, str]:
    hospital, year = parse_hospital_year(pdf_path)
    print(f'  RS    : {hospital} ({year})')

    try:
        pdf = fitz.open(str(pdf_path))
    except Exception as e:
        print(f'  ✗ Gagal buka PDF: {e}')
        return pd.DataFrame(), hospital, year

    fmt = detect_format(pdf)
    print(f'  Format: {fmt}')

    records = parse_bekasi(pdf) if fmt == 'bekasi' else parse_asri(pdf)
    pdf.close()
    print(f'  Raw records: {len(records):,}')

    if not records:
        return pd.DataFrame(), hospital, year

    df = pd.DataFrame(records)
    df['rumah_sakit'] = hospital
    df['tahun']       = year

    df = df[df['nama_layanan'].str.strip().str.len() > 1]
    df = df[df['tarif'].notna() & (df['tarif'] > 0)]
    df = df.drop_duplicates(subset=['kategori', 'nama_layanan', 'kelas', 'tarif'])

    cols = ['rumah_sakit', 'tahun', 'kategori', 'sub_kategori', 'nama_layanan', 'kelas', 'tarif']
    df   = df[cols].sort_values(
        ['kategori', 'sub_kategori', 'nama_layanan', 'kelas']
    ).reset_index(drop=True)

    cats  = df['kategori'].nunique()
    kelas = df['kelas'].nunique()
    print(f'  Bersih: {len(df):,} records | {cats} kategori | {kelas} kelas')
    return df, hospital, year


# ─── SAVE KE EXCEL ───────────────────────────────────────────────────────────

_safe_sheet = staticmethod(lambda s: re.sub(r'[\\/*?:\[\]]', '', str(s))[:31])


def save_to_excel(df: pd.DataFrame, out_path: Path) -> None:
    safe = lambda s: re.sub(r'[\\/*?:\[\]]', '', str(s))[:31]

    with pd.ExcelWriter(out_path, engine='openpyxl') as writer:
        # Sheet utama: semua data
        df.to_excel(writer, sheet_name='SEMUA', index=False)

        # Sheet per kategori
        for cat, grp in df.groupby('kategori'):
            if not cat:
                continue
            grp.to_excel(writer, sheet_name=safe(cat), index=False)

        # Sheet ringkasan per kelas
        summary = df.groupby('kelas').agg(
            jumlah_item=('nama_layanan', 'count'),
            tarif_min=('tarif', 'min'),
            tarif_max=('tarif', 'max'),
            tarif_rata=('tarif', 'mean'),
        ).reset_index()
        summary['tarif_rata'] = summary['tarif_rata'].round(0).astype(int)
        summary.to_excel(writer, sheet_name='Ringkasan Kelas', index=False)


# ─── MAIN ────────────────────────────────────────────────────────────────────

def main() -> None:
    # Direktori PDF: argumen pertama atau default
    if len(sys.argv) > 1:
        PDF_DIR = Path(sys.argv[1])
    else:
        PDF_DIR = Path(r'C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\siloam')   # ← ubah sesuai lokasi PDF Anda

    OUTPUT_DIR = PDF_DIR.parent.parent / 'output' / 'siloam_v4'
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    pdf_files = sorted(PDF_DIR.rglob('*.pdf'))
    print(f'Ditemukan {len(pdf_files)} PDF di {PDF_DIR}\n')

    if not pdf_files:
        print('Tidak ada file PDF yang ditemukan.')
        return

    summary  = []
    all_dfs: list[pd.DataFrame] = []
    safe_fn  = lambda s: re.sub(r'[\\/*?:"<>|]', '', str(s)).strip()[:80]
    safe_sh  = lambda s: re.sub(r'[\\/*?:\[\]]', '', str(s))[:31]

    for i, pdf_path in enumerate(pdf_files, 1):
        print(f'\n[{i:3}/{len(pdf_files)}] {pdf_path.name}')
        try:
            df, hospital, year = parse_pdf(pdf_path)

            if not df.empty:
                out_path = OUTPUT_DIR / f'{safe_fn(hospital)}.xlsx'
                save_to_excel(df, out_path)
                print(f'  → Saved: {out_path.name}')
                summary.append({
                    'file_pdf':    pdf_path.name,
                    'rumah_sakit': hospital,
                    'tahun':       year,
                    'total_baris': len(df),
                    'kategori':    df['kategori'].nunique(),
                    'kelas':       df['kelas'].nunique(),
                    'kelas_list':  ', '.join(sorted(df['kelas'].unique())),
                    'file_excel':  out_path.name,
                    'status':      'ok',
                })
                all_dfs.append(df)
            else:
                summary.append({
                    'file_pdf': pdf_path.name, 'rumah_sakit': hospital,
                    'tahun': year, 'total_baris': 0, 'kategori': 0,
                    'kelas': 0, 'kelas_list': '', 'file_excel': '',
                    'status': 'kosong',
                })

        except Exception as exc:
            import traceback
            print(f'  ✗ ERROR: {exc}')
            traceback.print_exc()
            summary.append({
                'file_pdf': pdf_path.name, 'rumah_sakit': '', 'tahun': '',
                'total_baris': 0, 'kategori': 0, 'kelas': 0,
                'kelas_list': '', 'file_excel': '',
                'status': f'error: {exc}',
            })

    # ── Summary ──────────────────────────────────────────────────────────────
    df_sum   = pd.DataFrame(summary)
    sum_path = OUTPUT_DIR / '_summary.xlsx'
    df_sum.to_excel(sum_path, index=False)

    # ── Combined ─────────────────────────────────────────────────────────────
    if all_dfs:
        combined  = pd.concat(all_dfs, ignore_index=True)
        comb_path = OUTPUT_DIR / '_Siloam_Combined.xlsx'
        with pd.ExcelWriter(comb_path, engine='openpyxl') as writer:
            combined.to_excel(writer, sheet_name='SEMUA', index=False)
            for rs, grp in combined.groupby('rumah_sakit'):
                grp.to_excel(writer, sheet_name=safe_sh(rs), index=False)
        print(f'\nCombined → {comb_path.name} ({len(combined):,} records)')

    # ── Ringkasan terminal ────────────────────────────────────────────────────
    print(f'\n{"=" * 60}')
    print(f'Total PDF    : {len(pdf_files)}')
    ok = df_sum[df_sum['status'] == 'ok']
    print(f'Berhasil     : {len(ok)} / {len(pdf_files)}')
    if not ok.empty:
        print(f'Total baris  : {ok["total_baris"].sum():,}')
        print(f'Total kelas  : {df_sum["kelas"].max()} kolom (maks per file)')
    print(f'Output folder: {OUTPUT_DIR}')


if __name__ == '__main__':
    main()
