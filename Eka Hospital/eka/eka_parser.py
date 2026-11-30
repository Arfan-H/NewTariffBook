"""
Eka Hospital Tariff Parser
==========================
Parser khusus untuk format PDF Eka Hospital.

Format yang dikenali:
1. Header section  : "TARIF XXXX" + tanggal terbit + halaman → nama kategori
2. Sub-kategori    : baris teks bold tanpa harga (misal HEMATOLOGI UMUM)
3. Single-tarif    : KODE ITEM | JENIS PELAYANAN | TARIF (1 kolom harga)
4. Multi-tarif     : KODE ITEM | JENIS PEMERIKSAAN | kelas1 | kelas2 | ...
5. Baris skip      : Catatan, footer, halaman daftar isi (titik-titik banyak)

Output: satu Excel per PDF, sheet per kategori_harga
"""

import re
import fitz
import pandas as pd
from pathlib import Path

# ── Konfigurasi ────────────────────────────────────────────────────────────────
PDF_DIR    = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\eka hospital")
OUTPUT_DIR = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

Y_TOL = 3   # toleransi grouping spans ke baris (px)

# ── Regex ──────────────────────────────────────────────────────────────────────

# Kode item Eka: huruf+angka, minimal 4 char, contoh ADM001, L010120, VIS002
ITEM_CODE_RE = re.compile(r"^[A-Z]{1,5}\d{3,}[A-Z]?$|^[A-Z]{2,}\d{2,}[A-Z]?$")

# Angka harga: 1.000 sampai 999.999.999 atau format tanpa titik minimal 4 digit
PRICE_RE = re.compile(r"^\-?[\d]{1,3}([.,]\d{3})+([.,]\d{2})?$|^\d{4,10}$")

# Baris header section: "TARIF XXXX" di awal, diikuti tanggal/halaman
SECTION_HEADER_RE = re.compile(r"^(TARIF\s+.{3,}|TINDAKAN\s+.{3,})$", re.IGNORECASE)

# Baris sub-kategori dalam tabel: teks singkat tanpa kode dan tanpa harga
# Biasanya ALL CAPS, panjang 3-60 char

# Baris yang harus di-skip
SKIP_PATTERNS = [
    re.compile(r"\.{5,}"),                          # daftar isi (titik-titik)
    re.compile(r"^(Catatan|Note)\s*:", re.I),        # catatan
    re.compile(r"^Ditetapkan\s+oleh", re.I),         # tanda tangan
    re.compile(r"^(dr\.|Direktur)", re.I),           # nama direktur
    re.compile(r"CONFIDENTIAL", re.I),               # watermark
    re.compile(r"^TANGGAL\s+TERBIT", re.I),          # header tabel admin
    re.compile(r"^NO\s+REVISI", re.I),
    re.compile(r"^HALAMAN$", re.I),
    re.compile(r"^\d+\s*[-–]\s*\d+$"),              # range halaman "5 - 14"
    re.compile(r"^CO$"),                             # footer terpotong
]

JUNK_TOKENS = {"-", "–", "—", "*", "Rp", "rp", "RP", "N/A", "n/a",
               "variabel", "VARIABLE", "VARIABEL", "*E"}


# ── Utilitas ───────────────────────────────────────────────────────────────────

def is_price(text: str) -> bool:
    t = text.strip().rstrip(".,")
    if not t or t in JUNK_TOKENS:
        return False
    # Jangan anggap tahun sebagai harga
    if re.match(r"^20[012]\d$", t):
        return False
    # Jangan anggap angka kecil (nomor urut) sebagai harga
    if re.match(r"^\d{1,3}$", t):
        return False
    if not PRICE_RE.match(t):
        return False
    digits = re.sub(r"[.,\-]", "", t)
    return 4 <= len(digits) <= 10


def clean_price(text: str) -> int | None:
    t = text.strip().rstrip(".,")
    t = re.sub(r"[Rp\s]", "", t)
    # Format 1.234.567
    if re.match(r"^\d{1,3}(\.\d{3})+$", t):
        val = t.replace(".", "")
    # Format 1,234,567
    elif re.match(r"^\d{1,3}(,\d{3})+$", t):
        val = t.replace(",", "")
    # Format 1.234.567,00
    elif re.match(r"^\d{1,3}(\.\d{3})+,\d{1,2}$", t):
        val = t.replace(".", "").split(",")[0]
    # Format mentah
    else:
        val = re.sub(r"[.,]", "", t)
    try:
        return int(val)
    except ValueError:
        return None


def is_item_code(text: str) -> bool:
    return bool(ITEM_CODE_RE.match(text.strip()))


def should_skip(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    for pat in SKIP_PATTERNS:
        if pat.search(t):
            return True
    return False


def is_bold(span: dict) -> bool:
    font  = span.get("font", "")
    flags = span.get("flags", 0)
    return bool(flags & 16) or "Bold" in font or "bold" in font


def normalize_category(text: str) -> str:
    """Bersihkan nama kategori dari sisa karakter aneh."""
    t = re.sub(r"\s+", " ", text).strip()
    t = t.strip(" -–_:")
    return t.upper()


# ── Baca PDF ───────────────────────────────────────────────────────────────────

def read_pdf_spans(pdf_path: Path):
    """
    Return list of pages. Setiap page = list of spans dengan x0, y0, text, bold, size.
    """
    try:
        doc = fitz.open(pdf_path)
        if doc.is_encrypted:
            pw = _extract_password(pdf_path.name)
            if not pw or doc.authenticate(pw) == 0:
                print(f"  ⚠ Terenkripsi, tidak bisa dibuka")
                return []
    except Exception as e:
        print(f"  ⚠ Error buka PDF: {e}")
        return []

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

        pages.append({"page": page_num, "spans": spans})

    doc.close()
    return pages


def _extract_password(filename: str):
    m = re.search(r"(?i)pass\s*([^\s._]+)", filename)
    return m.group(1) if m else None


# ── Group spans → baris ────────────────────────────────────────────────────────

def group_rows(spans: list) -> list:
    """Kelompokkan spans yang y0-nya berdekatan menjadi satu baris."""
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


# ── Deteksi kolom harga (multi-tarif) ─────────────────────────────────────────

# Nama kolom kelas kamar yang dikenal di Eka
KELAS_KEYWORDS = re.compile(
    r"\b(odc|basic|standard|deluxe|vip\s*[ab]?|suite|president|"
    r"rawat\s*jalan|intensive|icu|nicu|picu|hcu|imc|perinat|"
    r"isolasi|rajal|p\.?\s*suite)\b",
    re.IGNORECASE
)


def detect_column_headers(row: list) -> dict | None:
    """
    Cek apakah baris ini adalah baris header kolom harga.
    Return dict {nama_kolom: center_x} atau None.
    """
    texts = [s["text"].strip() for s in row]
    full_text = " ".join(texts)

    # Harus ada minimal 2 kata yang match kelas kamar
    matches = KELAS_KEYWORDS.findall(full_text)
    if len(matches) < 2:
        return None

    # Tidak boleh ada harga di baris ini
    if any(is_price(t) for t in texts):
        return None

    # Build col map: nama → center x
    col_map = {}
    for span in row:
        t = span["text"].strip()
        if not t or t in JUNK_TOKENS:
            continue
        if should_skip(t):
            continue
        cx = round((span["x0"] + span["x1"]) / 2, 1)
        # Gabungkan multi-span yang berdekatan sebagai satu nama kolom
        # (misal "ODC/" dan "BASIC/" dan "STANDARD" → satu kolom)
        col_map[t.upper()] = cx

    return col_map if len(col_map) >= 2 else None


def snap_price_to_col(price_cx: float, col_map: dict, tolerance: float = 50) -> str | None:
    """Snap posisi harga ke nama kolom terdekat."""
    best, best_dist = None, tolerance
    for name, cx in col_map.items():
        d = abs(price_cx - cx)
        if d < best_dist:
            best, best_dist = name, d
    return best


# ── Deteksi section header ─────────────────────────────────────────────────────

def detect_section_header(rows: list) -> str | None:
    """
    Di Eka, setiap section diawali blok:
      TARIF XXXX
      TANGGAL TERBIT   NO REVISI   HALAMAN
      12-Mar-26        0           N
    
    Cari baris yang match TARIF/TINDAKAN dan tidak ada harga.
    Return nama kategori atau None.
    """
    for row in rows:
        texts = [s["text"].strip() for s in row]
        full  = " ".join(texts)

        if should_skip(full):
            continue

        # Pattern: "TARIF XXXX" atau "TINDAKAN XXXX" di baris sendiri
        if SECTION_HEADER_RE.match(full.strip()):
            # Pastikan tidak ada harga
            if not any(is_price(t) for t in texts):
                return normalize_category(full)

        # Pattern: header dengan teks "TARIF" di salah satu span
        for sp in row:
            t = sp["text"].strip()
            if re.match(r"^TARIF\s+\S", t, re.I) and not is_price(t):
                return normalize_category(t)

    return None


# ── Parse satu section ─────────────────────────────────────────────────────────

def parse_section_rows(rows: list, kategori: str) -> list:
    """
    Parse baris-baris dalam satu section menjadi records.
    Otomatis detect apakah single-tarif atau multi-tarif.
    """
    records     = []
    sub_kat     = ""
    col_map     = None   # untuk multi-tarif
    in_catatan  = False  # flag skip setelah "Catatan:"

    for row in rows:
        texts    = [s["text"].strip() for s in row]
        full     = " ".join(t for t in texts if t).strip()
        has_bold = any(s["bold"] for s in row)

        # Skip baris kosong
        if not full:
            continue

        # Stop di "Catatan:"
        if re.match(r"^(Catatan|Note)\s*:", full, re.I):
            in_catatan = True
        if in_catatan:
            continue

        # Skip baris junk
        if should_skip(full):
            continue

        # Skip baris header tabel (KODE ITEM, JENIS PEMERIKSAAN, dll)
        if re.match(r"^(KODE\s+ITEM|JENIS\s+(PEMERIKSAAN|PELAYANAN|KONSULTASI))", full, re.I):
            continue

        # Skip baris KELAS PERAWATAN
        if re.match(r"^KELAS\s+PERAWATAN", full, re.I):
            continue

        prices = [s for s in row if is_price(s["text"])]

        # ── Deteksi header kolom (multi-tarif) ────────────────────────────────
        cm = detect_column_headers(row)
        if cm:
            col_map = cm
            continue

        # ── Baris tanpa harga ─────────────────────────────────────────────────
        if not prices:
            non_junk = [t for t in texts if t not in JUNK_TOKENS and not should_skip(t)]
            candidate = " ".join(non_junk).strip()

            if not candidate or len(candidate) <= 1:
                continue

            # Sub-kategori: bold atau ALL CAPS pendek tanpa kode item
            is_all_caps = candidate == candidate.upper() and re.search(r"[A-Z]{3,}", candidate)
            first_token = texts[0] if texts else ""
            has_code    = is_item_code(first_token)

            if (has_bold or is_all_caps) and not has_code and len(candidate) > 2:
                sub_kat = candidate
            continue

        # ── Baris dengan harga ────────────────────────────────────────────────
        # Ambil kode item (token pertama yang match kode)
        kode = ""
        for t in texts:
            if is_item_code(t):
                kode = t
                break

        # Ambil nama layanan: semua token yang bukan kode, bukan harga, bukan junk
        # dan posisinya di kiri harga pertama
        leftmost_price_x = min(s["x0"] for s in prices)
        nama_parts = []
        for s in row:
            t = s["text"].strip()
            if not t or t in JUNK_TOKENS:
                continue
            if is_price(t):
                continue
            if is_item_code(t):
                continue
            if s["x0"] >= leftmost_price_x - 5:
                continue
            nama_parts.append(t)

        nama = " ".join(nama_parts).strip()
        if not nama or len(nama) <= 1:
            continue

        # ── Single-tarif: satu harga saja dan tidak ada col_map ──────────────
        if len(prices) == 1 and col_map is None:
            val = clean_price(prices[0]["text"])
            if val is None:
                continue
            records.append({
                "kategori_harga": kategori,
                "sub_kategori":   sub_kat,
                "kode_item":      kode,
                "nama_layanan":   nama,
                "kelas_kamar":    "UMUM",
                "tarif":          val,
            })

        # ── Multi-tarif: snap setiap harga ke kolom ───────────────────────────
        elif col_map:
            for ps in prices:
                cx       = (ps["x0"] + ps["x1"]) / 2
                kelas    = snap_price_to_col(cx, col_map)
                if kelas is None:
                    continue
                val = clean_price(ps["text"])
                if val is None:
                    continue
                records.append({
                    "kategori_harga": kategori,
                    "sub_kategori":   sub_kat,
                    "kode_item":      kode,
                    "nama_layanan":   nama,
                    "kelas_kamar":    kelas,
                    "tarif":          val,
                })

        # ── Multi-tarif tapi col_map belum ketemu: simpan semua harga ─────────
        else:
            for ps in prices:
                val = clean_price(ps["text"])
                if val is None:
                    continue
                records.append({
                    "kategori_harga": kategori,
                    "sub_kategori":   sub_kat,
                    "kode_item":      kode,
                    "nama_layanan":   nama,
                    "kelas_kamar":    "UNKNOWN",
                    "tarif":          val,
                })

    return records


# ── Parse satu PDF ─────────────────────────────────────────────────────────────

def parse_eka_pdf(pdf_path: Path) -> list:
    """
    Parse PDF Eka Hospital. Return list of records.
    
    Strategi:
    1. Baca semua spans per halaman
    2. Deteksi section header ("TARIF XXXX") untuk set kategori aktif
    3. Dalam setiap section, parse baris per baris
    """
    pages = read_pdf_spans(pdf_path)
    if not pages:
        return []

    all_records  = []
    cur_category = "TIDAK DIKETAHUI"
    section_rows = []   # kumpul baris dalam section sebelum diparse

    def flush_section():
        """Parse section yang sedang dikumpulkan."""
        if section_rows and cur_category != "TIDAK DIKETAHUI":
            recs = parse_section_rows(section_rows, cur_category)
            all_records.extend(recs)
        section_rows.clear()

    for page in pages:
        rows = group_rows(page["spans"])

        for row in rows:
            texts = [s["text"].strip() for s in row]
            full  = " ".join(t for t in texts if t).strip()

            if not full:
                continue

            # Cek apakah ini section header baru
            # Di Eka: section header muncul sebagai satu span besar
            # "TARIF ADMINISTRASI" atau "TARIF LABORATORIUM" dll
            new_cat = None
            for sp in row:
                t = sp["text"].strip()
                if SECTION_HEADER_RE.match(t) and not is_price(t) and not should_skip(t):
                    new_cat = normalize_category(t)
                    break

            if new_cat:
                # Flush section sebelumnya
                flush_section()
                cur_category = new_cat
                continue

            # Tambahkan baris ke section aktif
            section_rows.append(row)

    # Flush section terakhir
    flush_section()

    return all_records


# ── Simpan ke Excel ────────────────────────────────────────────────────────────

def save_to_excel(records: list, out_path: Path) -> int:
    """
    Simpan records ke Excel.
    Sheet per kategori_harga.
    Sheet "SEMUA" berisi semua data.
    Return jumlah baris.
    """
    if not records:
        return 0

    df = pd.DataFrame(records)
    df["tarif"] = pd.to_numeric(df["tarif"], errors="coerce")
    df = df[df["tarif"].notna()]
    df = df[df["nama_layanan"].str.strip().str.len() > 1]
    df = df.drop_duplicates(subset=["kategori_harga", "kode_item", "nama_layanan", "kelas_kamar"])

    col_order = ["kategori_harga", "sub_kategori", "kode_item",
                 "nama_layanan", "kelas_kamar", "tarif"]
    df = df[[c for c in col_order if c in df.columns]]

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        # Sheet SEMUA
        df.to_excel(writer, sheet_name="SEMUA", index=False)

        # Sheet per kategori
        for cat, group in df.groupby("kategori_harga"):
            # Excel sheet name max 31 char, no special chars
            sheet_name = re.sub(r'[\\/*?:"<>|\[\]]', "", str(cat))[:31]
            group.to_excel(writer, sheet_name=sheet_name, index=False)

    return len(df)


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    # Cari semua PDF — bisa filter khusus Eka kalau mau
    pdf_files = sorted(PDF_DIR.rglob("*.pdf"))
    print(f"Ditemukan {len(pdf_files)} PDF\n")

    summary = []

    for i, pdf_path in enumerate(pdf_files, 1):
        print(f"[{i:3}/{len(pdf_files)}] {pdf_path.name[:70]}")

        try:
            records = parse_eka_pdf(pdf_path)

            if not records:
                print(f"       → 0 baris (skip atau scan)")
                summary.append({
                    "file": pdf_path.name,
                    "baris": 0,
                    "status": "kosong/scan"
                })
                continue

            # Nama output dari nama file
            safe = re.sub(r'[\\/*?:"<>|]', "", pdf_path.stem)[:80]
            out  = OUTPUT_DIR / f"{safe}.xlsx"
            n    = save_to_excel(records, out)

            cats = len(set(r["kategori_harga"] for r in records))
            print(f"       → {n:,} baris, {cats} kategori → {out.name}")
            summary.append({
                "file":      pdf_path.name,
                "baris":     n,
                "kategori":  cats,
                "output":    out.name,
                "status":    "ok"
            })

        except Exception as e:
            import traceback
            print(f"       → ERROR: {e}")
            traceback.print_exc()
            summary.append({
                "file": pdf_path.name,
                "baris": 0,
                "status": f"error: {e}"
            })

    # Summary
    df_sum = pd.DataFrame(summary)
    df_sum.to_excel(OUTPUT_DIR / "_summary.xlsx", index=False)

    print(f"\n{'='*60}")
    print(f"Total PDF    : {len(pdf_files)}")
    ok = df_sum[df_sum['status'] == 'ok']
    print(f"Berhasil     : {len(ok)}")
    print(f"Total baris  : {df_sum['baris'].sum():,}")
    print(f"Output       : {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
