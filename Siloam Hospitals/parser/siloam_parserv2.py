"""
Hospital Tariff Parser v8
=========================
Perbaikan dari v7:
1. cur_category carry over antar halaman (tidak reset per halaman)
2. PRESIDENT SUITE: merge baris header multi-baris sebelum deteksi kolom
3. BED RENTAL: deteksi kategori berbasis bold atau x0 < 50 (tanpa keyword)
4. Fix kode item numerik tidak dianggap kategori
5. Output format mengikuti Eka: section, sub_kategori, kode_item, nama_layanan, kelas_kamar, tarif
"""

import fitz
import re
from pathlib import Path
import pandas as pd

# ─── KONFIGURASI ───────────────────────────────────────────────────────────────
PDF_DIR    = Path("C:/Users/HTL/Downloads/hospital-tariff-parser/pdf/raw/siloam")
OUTPUT_DIR = Path("C:/Users/HTL/Downloads/hospital-tariff-parser/output/siloam_v8")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

Y_TOL           = 4
COL_SNAP        = 40
MIN_PRICE_RATIO = 0.08
HEADER_Y_MERGE  = 20

# ─── REGEX ─────────────────────────────────────────────────────────────────────

PRICE_COL_RE = re.compile(
    r"^(opd|igd|ugd|ed|odc|odp|"
    r"president(\s*(suite)?)?|presidential(\s*(suite)?)?"
    r"basic|standard|deluxe(\s*[ab2])?|"
    r"vip(\s*(new|a|b|c|\d+|deluxe|[ivx]+))?|vvip(\s*(new|a|b)?)?|vvvip|svip|"
    r"suite|junior\s*suite|president(\s*suite)?|presidential(\s*suite)?|"
    r"press\s*suite|pres\.?\s*suite|royal\s*suite|"
    r"executive(\s*suite)?|"
    r"superior|"
    r"kelas\s*(\d+|[ivxIVX]+|vip|deluxe|umum)|"
    r"class\s*(\d+|[ivx]+)|"
    r"icu|iccu|nicu|picu|hcu|hdu|imc|"
    r"isolasi|isolation|"
    r"perina|perinatologi|"
    r"rawat\s*jalan|rajal|"
    r"umum|reguler|general|"
    r"i{1,3}|iv|vi{0,3}|viii|ix|"
    r"int[\.\-]?med|int\s*med)$",
    re.IGNORECASE
)

DESCRIPTOR_RE = re.compile(
    r"\b(jenis|nama|pelayanan|tindakan|keterangan|deskripsi|satuan|"
    r"item|kategori|kode|code|no\.?|nomor|description|sales|type|"
    r"pemeriksaan|layanan|prosedur|dokter|examination)\b",
    re.IGNORECASE
)

PRICE_RE = re.compile(r"^\-?[\d]{1,3}([.,]\d{3})+([.,]\d{2})?$|^\d{4,9}$")

CODE_PATTERN = re.compile(
    r"^[A-Z]{1,6}\d{3,}[A-Z]?\s+|"
    r"^[A-Z]{2,}\d{2,}\s+|"
    r"^\d+\s+[A-Z]{2,}\d+\s+|"
    r"^[A-Z0-9]{4,15}\s+(?=[A-Z])"
)

JUNK_TOKENS = {"Rp", "rp", "RP", "-", "–", "—", "*", "N/A", "n/a",
               "variabel", "variable", "VARIABLE", "VARIABEL"}

# ─── UTILITAS ──────────────────────────────────────────────────────────────────

def parse_hospital_year(filepath: Path):
    fname = filepath.stem
    year_match = re.search(r"20\d{2}", fname)
    year = year_match.group() if year_match else "2026"
    name = fname
    name = re.sub(r"(?i)^(tarif\s+\d{4}\s*[-–]\s*|buku\s+tarif\s*[-–]?\s*|tarif\s*[-–]\s*)", "", name).strip()
    name = re.sub(r"(?i)\s*(tahun\s*)?\d{4}.*$", "", name).strip()
    name = re.sub(r"(?i)\s*(pass|password)\s*\S+", "", name).strip()
    name = re.sub(r"(?i)\.cleaned$", "", name).strip()
    name = re.sub(r"(?i)\s*(signed|final|rev\.?.*|updated.*|v\.\d+.*)$", "", name).strip()
    name = name.strip(" -–_")
    return name, year


def extract_password(filename: str):
    m = re.search(r"(?i)pass\s*([^\s._]+)", filename)
    return m.group(1) if m else None


def is_price(text: str) -> bool:
    t = text.strip().rstrip(".,")
    if t in JUNK_TOKENS:
        return False
    if re.match(r"^20[012]\d$", t):
        return False
    if re.match(r"^\d{1,3}$", t):
        return False
    if not PRICE_RE.match(t):
        return False
    digits_only = re.sub(r"[.,\-]", "", t)
    return 4 <= len(digits_only) <= 10


def clean_price(text: str) -> str:
    t = text.strip().rstrip(".,")
    t = re.sub(r"[Rp\s]", "", t)
    if re.match(r"^\d{1,3}(\.\d{3})+$", t):
        return t.replace(".", "")
    if re.match(r"^\d{1,3}(,\d{3})+$", t):
        return t.replace(",", "")
    if re.match(r"^\d{1,3}(\.\d{3})+,\d{1,2}$", t):
        return t.replace(".", "").replace(",", "")
    if re.match(r"^\d{1,3}(,\d{3})+\.\d{1,2}$", t):
        return t.replace(",", "").replace(".", "")
    return re.sub(r"[.,]", "", t)


def is_bold(span: dict) -> bool:
    font  = span.get("font", "")
    flags = span.get("flags", 0)
    return bool(flags & 16) or "Bold" in font or "bold" in font


def clean_code(text: str) -> str:
    # Pisahkan kode item dari nama layanan
    # Return (kode, nama)
    m = re.match(r"^(\d{6,}[A-Z]?)\s+(.+)$", text.strip())
    if m:
        return m.group(1), m.group(2).strip()

    m = re.match(r"^([A-Z]{1,6}\d{3,}[A-Z]?)\s+(.+)$", text.strip())
    if m:
        return m.group(1), m.group(2).strip()

    # Cek pola CODE_PATTERN
    cleaned = CODE_PATTERN.sub("", text).strip()
    cleaned = re.sub(r"^\d+[\.\)]\s+", "", cleaned).strip()

    # Coba ekstrak kode di depan
    m2 = re.match(r"^(\d{8,10})\s+(.+)$", text.strip())
    if m2:
        return m2.group(1), m2.group(2).strip()

    return "", cleaned if cleaned else text


def is_trigger_col(text: str) -> bool:
    t = text.strip()
    if not t or len(t) > 40:
        return False
    if DESCRIPTOR_RE.search(t):
        return False
    if is_price(t):
        return False
    return bool(PRICE_COL_RE.match(t))


# ─── BACA PDF ──────────────────────────────────────────────────────────────────

def read_pdf(pdf_path: Path) -> tuple:
    try:
        doc = fitz.open(pdf_path)
        if doc.is_encrypted:
            pw = extract_password(pdf_path.name)
            if not pw or doc.authenticate(pw) == 0:
                return [], "terenkripsi"
    except Exception as e:
        return [], f"error: {e}"

    pages = []
    for page_num, page in enumerate(doc, start=1):
        try:
            blocks = page.get_text("dict")["blocks"]
        except Exception:
            blocks = []

        spans = []
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = span.get("text", "").strip()
                    if not txt:
                        continue
                    spans.append({
                        "text":  txt,
                        "x0":   round(span["bbox"][0], 1),
                        "y0":   round(span["bbox"][1], 1),
                        "x1":   round(span["bbox"][2], 1),
                        "bold": is_bold(span),
                        "size": round(span.get("size", 0), 1),
                    })

        pages.append({
            "page":     page_num,
            "spans":    spans,
            "is_image": len(spans) == 0,
        })

    doc.close()
    return pages, "ok"


# ─── GROUP SPANS → BARIS ───────────────────────────────────────────────────────

def group_rows(spans: list) -> list:
    if not spans:
        return []
    s_sorted = sorted(spans, key=lambda s: (round(s["y0"] / Y_TOL), s["x0"]))
    rows, cur, cur_y = [], [s_sorted[0]], s_sorted[0]["y0"]
    for sp in s_sorted[1:]:
        if abs(sp["y0"] - cur_y) <= Y_TOL:
            cur.append(sp)
        else:
            rows.append(sorted(cur, key=lambda s: s["x0"]))
            cur, cur_y = [sp], sp["y0"]
    rows.append(sorted(cur, key=lambda s: s["x0"]))
    return rows


def merge_nearby_rows(rows: list, y_merge: float = HEADER_Y_MERGE) -> list:
    if not rows:
        return rows
    merged, group, group_y0 = [], list(rows[0]), rows[0][0]["y0"]
    for row in rows[1:]:
        row_y0 = row[0]["y0"]
        if row_y0 - group_y0 <= y_merge:
            group.extend(row)
        else:
            merged.append(sorted(group, key=lambda s: s["x0"]))
            group, group_y0 = list(row), row_y0
    merged.append(sorted(group, key=lambda s: s["x0"]))
    return merged


# ─── HALAMAN DATA ──────────────────────────────────────────────────────────────

def is_data_page(page: dict) -> bool:
    spans = page["spans"]
    if not spans:
        return False
    price_count = sum(1 for s in spans if is_price(s["text"]))
    return (price_count / len(spans)) >= MIN_PRICE_RATIO


# ─── DETEKSI HEADER KOLOM ──────────────────────────────────────────────────────

def extract_col_map_from_row(row: list) -> tuple:
    if any(is_price(s["text"]) for s in row):
        return None, None

    trigger_spans = [s for s in row if is_trigger_col(s["text"])]
    if len(trigger_spans) < 2:
        return None, None

    leftmost_x = min(s["x0"] for s in trigger_spans)
    item_x_max = leftmost_x - 20.0

    price_col_spans = [s for s in row if s["x0"] >= leftmost_x - 3]

    col_map = {}
    for s in price_col_spans:
        name = s["text"].strip().upper()
        if not name or len(name) > 60:
            continue
        base = name
        suffix = 1
        while name in col_map:
            name = f"{base}_{suffix}"
            suffix += 1
        col_map[name] = {
            "cx": round((s["x0"] + s["x1"]) / 2, 1),
            "x0": s["x0"],
            "x1": s["x1"],
        }

    if len(col_map) < 2:
        return None, None

    return col_map, item_x_max


def find_best_column_header(pages: list) -> tuple:
    best_col_map    = None
    best_count      = 0
    best_item_x_max = 300.0

    for page in pages:
        if page["is_image"]:
            continue
        rows        = group_rows(page["spans"])
        merged_rows = merge_nearby_rows(rows)

        for row in merged_rows:
            col_map, item_x_max = extract_col_map_from_row(row)
            if col_map and len(col_map) > best_count:
                best_count      = len(col_map)
                best_col_map    = col_map
                best_item_x_max = item_x_max

    return best_col_map, best_item_x_max


# ─── SNAP HARGA KE KOLOM ───────────────────────────────────────────────────────

def snap_to_column(price_cx: float, col_map: dict):
    best, best_dist = None, COL_SNAP
    for name, info in col_map.items():
        d = abs(price_cx - info["cx"])
        if d < best_dist:
            best, best_dist = name, d
    return best


# ─── PARSE MULTI-KOLOM ─────────────────────────────────────────────────────────

def parse_multicolumn(pages: list, col_map: dict, item_x_max: float,
                      hospital: str, year: str) -> list:
    records           = []
    cur_section       = ""   # kategori utama (BED RENTAL, ADMINISTRATIVE CHARGE, dll)
    cur_sub           = ""   # sub-kategori jika ada
    pending_item      = ""
    pending_kode      = ""
    active_col_map    = col_map
    active_item_x_max = item_x_max

    for page in pages:
        if page["is_image"]:
            continue

        rows = group_rows(page["spans"])

        # Update col_map jika ada header baru di halaman ini
        for row in rows:
            cm, ixm = extract_col_map_from_row(row)
            if cm and len(cm) >= 2:
                if len(cm) >= len(active_col_map):
                    active_col_map    = cm
                    active_item_x_max = ixm
                break

        # Halaman non-data: cari kategori dari baris bold
        if not is_data_page(page):
            for row in rows:
                if any(is_bold(s) for s in row):
                    row_text = " ".join(s["text"] for s in row).strip()
                    if (len(row_text) > 3
                            and not re.match(r"^\d+$", row_text)
                            and not any(is_price(s["text"]) for s in row)
                            and not any(is_trigger_col(s["text"]) for s in row)):
                        cur_section = row_text
                        cur_sub     = ""
            continue

        # Halaman data
        for row in rows:
            price_spans = [s for s in row if is_price(s["text"])]

            if not price_spans:
                non_price_text = " ".join(
                    s["text"] for s in row
                    if s["text"] not in JUNK_TOKENS and not is_price(s["text"])
                ).strip()
                if not non_price_text or len(non_price_text) <= 2:
                    continue

                leftmost_span   = min(row, key=lambda s: s["x0"])
                is_bold_row     = any(is_bold(s) for s in row)
                is_left_aligned = (
                    leftmost_span["x0"] < 50
                    and not re.match(r"^\d{6,}", leftmost_span["text"])
                    and not re.match(r"^\d+[\.\)]", leftmost_span["text"])
                )
                no_trigger = not any(is_trigger_col(s["text"]) for s in row)

                if (is_bold_row or is_left_aligned) and no_trigger:
                    # Bedakan section utama vs sub-kategori
                    # Bold + x0 sangat kiri = section utama
                    # Bold + x0 agak kanan = sub-kategori
                    if leftmost_span["x0"] < 30:
                        cur_section = non_price_text
                        cur_sub     = ""
                    else:
                        cur_sub = non_price_text
                    pending_item = ""
                    pending_kode = ""
                else:
                    pending_item = non_price_text
                continue

            # Baris dengan harga
            leftmost_price_x   = min(ps["x0"] for ps in price_spans)
            dynamic_item_x_max = min(leftmost_price_x - 5, active_item_x_max)

            # Pisahkan teks item dan kode
            non_price_spans = [
                s for s in row
                if not is_price(s["text"])
                and s["text"] not in JUNK_TOKENS
                and s["x0"] < leftmost_price_x - 5
                and not is_trigger_col(s["text"])
            ]

            raw_item = " ".join(s["text"] for s in non_price_spans).strip()
            kode, item_text = clean_code(raw_item)

            # Gunakan pending jika tidak ada item di baris ini
            if not item_text and pending_item:
                kode2, item_text = clean_code(pending_item)
                if not kode:
                    kode = kode2
            elif item_text:
                pending_item = raw_item
                if not kode and pending_kode:
                    kode = pending_kode
                    pending_kode = ""

            if not item_text or len(item_text) <= 1:
                continue

            for ps in price_spans:
                if ps["x0"] < dynamic_item_x_max:
                    continue
                cx       = (ps["x0"] + ps["x1"]) / 2
                col_name = snap_to_column(cx, active_col_map)
                if col_name is None:
                    continue

                records.append({
                    "rumah_sakit":    hospital,
                    "tahun":          year,
                    "section":        cur_section,
                    "sub_kategori":   cur_sub,
                    "kode_item":      kode,
                    "nama_layanan":   item_text,
                    "kelas_kamar":    col_name,
                    "tarif":          int(clean_price(ps["text"])) if clean_price(ps["text"]).isdigit() else clean_price(ps["text"]),
                })

    return records


# ─── PARSE SINGLE-TARIF ────────────────────────────────────────────────────────

def parse_single(pages: list, hospital: str, year: str) -> list:
    records     = []
    cur_section = ""
    cur_sub     = ""

    for page in pages:
        if page["is_image"]:
            continue

        rows = group_rows(page["spans"])

        if not is_data_page(page):
            for row in rows:
                if any(is_bold(s) for s in row):
                    row_text = " ".join(s["text"] for s in row).strip()
                    if len(row_text) > 3 and not re.match(r"^\d+$", row_text):
                        cur_section = row_text
                        cur_sub     = ""
            continue

        for row in rows:
            texts      = [s["text"].strip() for s in row]
            has_bold   = any(is_bold(s) for s in row)
            price_vals = [t for t in texts if is_price(t)]

            if not price_vals:
                row_text = " ".join(t for t in texts if not is_price(t)).strip()
                if has_bold and len(row_text) > 3 and not re.match(r"^\d+$", row_text):
                    leftmost_x = row[0]["x0"] if row else 999
                    if leftmost_x < 30:
                        cur_section = row_text
                        cur_sub     = ""
                    else:
                        cur_sub = row_text
                continue

            non_price = [
                t for t in texts
                if not is_price(t) and t not in JUNK_TOKENS
            ]
            raw_item = " ".join(non_price).strip()
            kode, item_text = clean_code(raw_item)

            if not item_text or len(item_text) <= 1:
                continue

            for p in price_vals:
                cp = clean_price(p)
                records.append({
                    "rumah_sakit":    hospital,
                    "tahun":          year,
                    "section":        cur_section,
                    "sub_kategori":   cur_sub,
                    "kode_item":      kode,
                    "nama_layanan":   item_text,
                    "kelas_kamar":    "UMUM/NON-KELAS",
                    "tarif":          int(cp) if cp.isdigit() else cp,
                })

    return records


# ─── SAVE PER PDF ──────────────────────────────────────────────────────────────

def save_per_pdf(records: list, hospital: str, year: str):
    if not records:
        return None

    df = pd.DataFrame(records)
    df["tarif"] = pd.to_numeric(df["tarif"], errors="coerce")
    df = df[df["nama_layanan"].str.strip().str.len() > 1]
    df = df[df["tarif"].notna()]
    df = df.drop_duplicates(subset=["section", "kode_item", "nama_layanan", "kelas_kamar", "tarif"])

    safe_name = re.sub(r'[\\/*?:"<>|]', "", hospital).strip()[:80]
    out_path  = OUTPUT_DIR / f"{safe_name}.xlsx"

    col_order = ["rumah_sakit", "tahun", "section", "sub_kategori",
                 "kode_item", "nama_layanan", "kelas_kamar", "tarif"]
    df = df[col_order]

    safe_sheet = lambda s: re.sub(r'[\\/*?:\[\]]', "", str(s))[:31]

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        # Sheet SEMUA
        df.to_excel(writer, sheet_name="SEMUA", index=False)

        # Sheet per section
        for sec, grp in df.groupby("section"):
            if not sec:
                continue
            grp.to_excel(writer, sheet_name=safe_sheet(sec), index=False)

        # Sheet ringkasan kelas kamar
        df_kelas = df.groupby("kelas_kamar").agg(
            jumlah_item=("nama_layanan", "count"),
            tarif_min=("tarif", "min"),
            tarif_max=("tarif", "max"),
            tarif_rata=("tarif", "mean"),
        ).reset_index()
        df_kelas["tarif_rata"] = df_kelas["tarif_rata"].round(0)
        df_kelas.to_excel(writer, sheet_name="Kelas Kamar", index=False)

    return out_path, len(df)


# ─── PROCESS 1 PDF ─────────────────────────────────────────────────────────────

def process_pdf(pdf_path: Path) -> tuple:
    hospital, year = parse_hospital_year(pdf_path)
    pages, status  = read_pdf(pdf_path)

    if status != "ok" or not pages:
        print(f"  ⚠ {status}")
        return [], hospital, year

    text_pages = [p for p in pages if not p["is_image"]]
    if not text_pages:
        print(f"  ⚠ Semua halaman image (scan)")
        return [], hospital, year

    col_map, item_x_max = find_best_column_header(pages)

    if col_map and len(col_map) >= 2:
        col_names_preview = list(col_map.keys())[:6]
        suffix = "..." if len(col_map) > 6 else ""
        print(f"  ✓ multi-kolom ({len(col_map)} kelas): {col_names_preview}{suffix}")
        records = parse_multicolumn(pages, col_map, item_x_max, hospital, year)
    else:
        print(f"  ✓ single-tarif")
        records = parse_single(pages, hospital, year)

    print(f"    → {len(records):,} baris")
    return records, hospital, year


# ─── MAIN ──────────────────────────────────────────────────────────────────────

def main():
    pdf_files = sorted(PDF_DIR.rglob("*.pdf"))
    print(f"Ditemukan {len(pdf_files)} PDF\n")

    summary = []

    for i, pdf_path in enumerate(pdf_files, 1):
        print(f"[{i:3}/{len(pdf_files)}] {pdf_path.name[:60]}")
        try:
            records, hospital, year = process_pdf(pdf_path)

            if records:
                result = save_per_pdf(records, hospital, year)
                if result:
                    out_path, total_rows = result
                    sections = len(set(r["section"] for r in records))
                    print(f"    → Excel: {out_path.name} "
                          f"({total_rows:,} baris, {sections} section)")
                    summary.append({
                        "file_pdf":    pdf_path.name,
                        "rumah_sakit": hospital,
                        "tahun":       year,
                        "total_baris": total_rows,
                        "file_excel":  out_path.name,
                        "status":      "ok",
                    })
                else:
                    summary.append({
                        "file_pdf": pdf_path.name, "rumah_sakit": hospital,
                        "tahun": year, "total_baris": 0,
                        "file_excel": "", "status": "ok - 0 baris setelah cleaning",
                    })
            else:
                summary.append({
                    "file_pdf": pdf_path.name, "rumah_sakit": hospital,
                    "tahun": year, "total_baris": 0,
                    "file_excel": "", "status": "tidak ada data",
                })

        except Exception as e:
            import traceback
            print(f"  ✗ ERROR: {e}")
            traceback.print_exc()
            summary.append({
                "file_pdf": pdf_path.name, "rumah_sakit": "", "tahun": "",
                "total_baris": 0, "file_excel": "",
                "status": f"error: {e}",
            })

    df_sum   = pd.DataFrame(summary)
    sum_path = OUTPUT_DIR / "_summary_v8.xlsx"
    df_sum.to_excel(sum_path, index=False)

    print(f"\n{'='*60}")
    print(f"Total PDF      : {len(pdf_files)}")
    ok = df_sum[df_sum["status"] == "ok"]
    print(f"Berhasil       : {len(ok)}")
    print(f"Gagal/kosong   : {len(df_sum) - len(ok)}")
    print(f"Total baris    : {df_sum['total_baris'].sum():,}")
    print(f"\nOutput folder  : {OUTPUT_DIR}")


if __name__ == "__main__":
    main()