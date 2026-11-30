"""
Eka Hospital Tariff Parser - FIXED VERSION
==========================================
Fix untuk 3 masalah utama:
1. Tidak ada garis tabel → pakai word-clustering bukan extract_tables
2. Nama layanan 2 baris → deteksi continuation row
3. Sub-kategori embedded (HORMON - TIROID) → deteksi lebih robust

Strategi per template:
- Image 2 (Kamar Perawatan): single tarif kolom
- Image 3 (Visite Rawat Inap): multi kolom BASIC/STANDARD/VIP/SUITE/PRES.SUITE/ICU-NICU
- Image 4 (Laboratorium): multi kolom RAWAT JALAN/BASIC/ODC/VIP/SUITE/PRES.SUITE
- Image 1 (Hormon-Tiroid): sub-kategori embedded dalam multi-kolom
"""

import re
import fitz
import pandas as pd
from pathlib import Path
from collections import defaultdict

# ── Konfigurasi ────────────────────────────────────────────────────────────────
PDF_DIR    = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\eka hospital")
OUTPUT_DIR = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka3")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Toleransi Y untuk grouping ke baris yang sama (dalam poin PDF)
Y_CLUSTER_TOL = 4

# Toleransi X untuk snap harga ke kolom header (dalam poin PDF)  
COL_SNAP_TOL = 60

# ── Regex ──────────────────────────────────────────────────────────────────────

ITEM_CODE_RE = re.compile(r"^[A-Z]{1,5}\d{3,}[A-Z0-9]?$")

# Harga: format 1.000.000 atau 1,000,000 atau angka ≥4 digit
PRICE_RE = re.compile(
    r"^\d{1,3}([.,]\d{3})+([.,]\d{1,2})?$"   # 1.234.567 atau 1,234,567
    r"|^\d{4,12}$"                              # 12345678 raw
)

SECTION_HEADER_RE = re.compile(
    r"^(TARIF|DAFTAR\s+TARIF)\s+.{2,}$", re.IGNORECASE
)

SKIP_RE = [
    re.compile(r"\.{4,}"),                         # daftar isi
    re.compile(r"^(Catatan|Note|Keterangan)\s*:", re.I),
    re.compile(r"^(Ditetapkan|Disetujui)\s+oleh", re.I),
    re.compile(r"^(dr\.|Direktur|Manager)", re.I),
    re.compile(r"CONFIDENTIAL", re.I),
    re.compile(r"^(TANGGAL\s+TERBIT|NO[\.\s]+REVISI|HALAMAN)$", re.I),
    re.compile(r"^\d{2}-[A-Za-z]{3}-\d{2,4}$"),    # tanggal 12-Mar-26
    re.compile(r"^\d+$"),                            # nomor halaman saja
    re.compile(r"^Eka\s+Hospital", re.I),
    re.compile(r"^Care\s+for", re.I),
    re.compile(r"^KODE\s+ITEM$", re.I),
    re.compile(r"^JENIS\s+(PEMERIKSAAN|PELAYANAN|TINDAKAN|KONSULTASI)$", re.I),
    re.compile(r"^KELAS\s+PERAWATAN$", re.I),
    re.compile(r"^TARIF\s*\(Rp\)$", re.I),
    re.compile(r"^TARIF$", re.I),                   # kolom header tunggal
]

# Kata kunci nama kelas kamar
KELAS_RE = re.compile(
    r"^(RAWAT\s*JALAN|BASIC|ODC|STANDARD|ODC\s*/\s*STANDARD|"
    r"VIP\s*[AB]?|DELUXE|SUITE|P\.?\s*SUITE|PRES\.?\s*SUITE|"
    r"PRESIDENTIAL\s*SUITE|NICU|PICU|HCU|ICU|HCU\s*/\s*NICU|"
    r"ICU\s*/\s*NICU\s*/\s*PICU)$",
    re.IGNORECASE
)

JUNK = {"-", "–", "—", "*", "Rp", "RP", "N/A", "n/a", "*E"}

# ── Utilitas harga ─────────────────────────────────────────────────────────────

def is_price_text(t: str) -> bool:
    t = t.strip().rstrip(".,")
    if not t or t in JUNK:
        return False
    # Jangan anggap tahun sebagai harga
    if re.match(r"^20[012]\d$", t):
        return False
    # Nomor urut kecil bukan harga
    if re.match(r"^\d{1,3}$", t):
        return False
    # Kode item bukan harga
    if ITEM_CODE_RE.match(t):
        return False
    if not PRICE_RE.match(t):
        return False
    digits = re.sub(r"[.,]", "", t)
    return 4 <= len(digits) <= 12


def parse_price(t: str) -> int | None:
    t = t.strip().rstrip(".,")
    # 1.234.567
    if re.match(r"^\d{1,3}(\.\d{3})+$", t):
        return int(t.replace(".", ""))
    # 1,234,567
    if re.match(r"^\d{1,3}(,\d{3})+$", t):
        return int(t.replace(",", ""))
    # 1.234.567,00
    if re.match(r"^\d{1,3}(\.\d{3})+,\d{1,2}$", t):
        return int(t.replace(".", "").split(",")[0])
    # raw digits
    if re.match(r"^\d{4,12}$", t):
        return int(t)
    return None

# ── Utilitas teks ──────────────────────────────────────────────────────────────

def should_skip(t: str) -> bool:
    t = t.strip()
    if not t:
        return True
    for pat in SKIP_RE:
        if pat.search(t):
            return True
    return False


def is_bold(span: dict) -> bool:
    flags = span.get("flags", 0)
    font  = span.get("font", "")
    return bool(flags & 16) or "Bold" in font or "bold" in font


def normalize_section(t: str) -> str:
    t = re.sub(r"^(TARIF|DAFTAR\s+TARIF)\s+", "", t.strip(), flags=re.I)
    return re.sub(r"\s+", " ", t).strip().upper()

# ── Baca PDF → spans ───────────────────────────────────────────────────────────

def read_spans(pdf_path: Path) -> list[dict]:
    """Return list of span dicts dari seluruh PDF."""
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"  ERROR buka: {e}")
        return []

    all_spans = []
    for pnum, page in enumerate(doc, 1):
        try:
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
        except Exception:
            continue
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for span in line.get("spans", []):
                    txt = span.get("text", "").strip()
                    if not txt:
                        continue
                    all_spans.append({
                        "text":  txt,
                        "x0":    span["bbox"][0],
                        "y0":    span["bbox"][1],
                        "x1":    span["bbox"][2],
                        "y1":    span["bbox"][3],
                        "bold":  is_bold(span),
                        "size":  span.get("size", 10),
                        "page":  pnum,
                    })
    doc.close()
    return all_spans

# ── Cluster spans → baris ──────────────────────────────────────────────────────

def cluster_rows(spans: list[dict]) -> list[list[dict]]:
    """
    Kelompokkan spans ke baris berdasarkan Y.
    Pakai pendekatan incremental: span baru masuk ke baris terakhir
    kalau |y0 - row_y| <= Y_CLUSTER_TOL, jika tidak buat baris baru.
    """
    if not spans:
        return []

    # Sort by page, y0, x0
    s = sorted(spans, key=lambda sp: (sp["page"], round(sp["y0"]), sp["x0"]))

    rows: list[list[dict]] = []
    cur_row   = [s[0]]
    cur_page  = s[0]["page"]
    cur_y     = s[0]["y0"]

    for sp in s[1:]:
        # Beda halaman → baris baru selalu
        if sp["page"] != cur_page or abs(sp["y0"] - cur_y) > Y_CLUSTER_TOL:
            rows.append(sorted(cur_row, key=lambda x: x["x0"]))
            cur_row  = [sp]
            cur_page = sp["page"]
            cur_y    = sp["y0"]
        else:
            cur_row.append(sp)
            # Update cur_y ke rata-rata (lebih stabil untuk baris tinggi)
            cur_y = sum(sp2["y0"] for sp2 in cur_row) / len(cur_row)

    rows.append(sorted(cur_row, key=lambda x: x["x0"]))
    return rows

# ── Deteksi kolom kelas kamar ──────────────────────────────────────────────────

def detect_col_headers(row: list[dict]) -> dict | None:
    """
    Return {nama_kelas_upper: center_x} jika baris ini adalah header kolom.
    Minimal 2 kolom yang dikenal sebagai kelas kamar.
    """
    found = {}
    for sp in row:
        t = sp["text"].strip()
        if KELAS_RE.match(t):
            cx = (sp["x0"] + sp["x1"]) / 2
            found[t.upper()] = cx

    # Boleh juga deteksi via RAWAT JALAN / BASIC dll yang terpisah di multi-span
    # contoh: "ODC /" + "STANDARD" → gabung
    if len(found) >= 2:
        return found

    # Coba cek full row text untuk pola gabungan
    full = " ".join(sp["text"] for sp in row).upper()
    count_kelas = len(KELAS_RE.findall(full))  # tidak ideal tapi fallback
    # Jika ≥2 kata kelas tapi tidak ter-detect per span, return None
    # (akan di-handle di level row parsing dengan toleransi lebih)
    return None


def snap_to_col(cx: float, col_map: dict) -> str | None:
    """Snap center x ke kolom terdekat dalam toleransi COL_SNAP_TOL."""
    best, best_d = None, COL_SNAP_TOL
    for name, col_cx in col_map.items():
        d = abs(cx - col_cx)
        if d < best_d:
            best, best_d = name, d
    return best

# ── Deteksi sub-kategori embedded ─────────────────────────────────────────────

def is_sub_kategori(row: list[dict], nama_col_x_range: tuple) -> bool:
    """
    Sub-kategori embedded: baris bold, tidak ada kode item, tidak ada harga,
    teks ada di area kolom nama layanan.
    
    Contoh: "HEMATOLOGI UMUM", "HORMON - TIROID", "HEMOSTASIS"
    
    PENTING: tanda "-" di tengah (HORMON - TIROID) TIDAK dianggap harga.
    """
    texts = [sp["text"].strip() for sp in row]
    full  = " ".join(t for t in texts if t).strip()

    if not full or len(full) < 3:
        return False

    # Harus ada bold
    if not any(sp["bold"] for sp in row):
        return False

    # Tidak boleh ada kode item
    if any(ITEM_CODE_RE.match(t) for t in texts):
        return False

    # Tidak boleh ada harga valid (≥4 digit numerik)
    # Note: "-" saja bukan harga, "HORMON - TIROID" tidak ada harga
    if any(is_price_text(t) for t in texts):
        return False

    # Posisi teks harus di kiri (area nama layanan), bukan di kanan (area tarif)
    # nama_col_x_range = (x_min_nama, x_max_nama)
    if nama_col_x_range:
        x_min, x_max = nama_col_x_range
        first_x = row[0]["x0"] if row else 0
        if first_x > x_max + 50:  # terlalu jauh kanan
            return False

    return True

# ── Parser utama ───────────────────────────────────────────────────────────────

def parse_pdf(pdf_path: Path) -> list[dict]:
    spans = read_spans(pdf_path)
    if not spans:
        return []

    rows = cluster_rows(spans)
    records = []

    # State
    cur_section = "TIDAK DIKETAHUI"
    cur_sub     = ""
    col_map     = None       # {kelas: center_x} untuk multi-kolom
    in_skip     = False      # True setelah "Catatan:"
    
    # Estimasi x-range kolom nama layanan (update saat ketemu kode item)
    nama_x_min  = 80.0
    nama_x_max  = 350.0

    # Buffer untuk handle wrapping nama layanan
    prev_record: dict | None = None   # record terakhir yang ditambahkan
    prev_row_has_code = False

    for row in rows:
        texts = [sp["text"].strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        if not full:
            continue

        # ── 1. Deteksi "Catatan:" → skip semua baris setelahnya ───────────────
        if re.match(r"^(Catatan|Note|Keterangan)\s*:", full, re.I):
            in_skip = True
        if in_skip:
            # Reset saat ganti section
            if SECTION_HEADER_RE.match(full) and not is_price_text(full):
                in_skip = False
            else:
                continue

        # ── 2. Skip baris junk ─────────────────────────────────────────────────
        if should_skip(full):
            continue

        # ── 3. Deteksi section header "TARIF XXXX" ────────────────────────────
        is_section = False
        for sp in row:
            t = sp["text"].strip()
            if SECTION_HEADER_RE.match(t) and not is_price_text(t):
                new_sec = normalize_section(t)
                if new_sec != cur_section:
                    cur_section = new_sec
                    cur_sub     = ""
                    col_map     = None
                    in_skip     = False
                    prev_record = None
                is_section = True
                break

        if is_section:
            continue

        # ── 4. Skip header tabel kolom (KODE ITEM, JENIS PEMERIKSAAN, dll) ────
        if re.match(r"^(KODE\s+ITEM|JENIS\s+|KELAS\s+PERAWATAN)", full, re.I):
            continue

        # ── 5. Deteksi header kolom kelas kamar ───────────────────────────────
        cm = detect_col_headers(row)
        if cm:
            col_map = cm
            continue

        # ── 6. Pisahkan spans ke: kode, nama-parts, harga-spans ───────────────
        price_spans = [sp for sp in row if is_price_text(sp["text"])]
        non_price   = [sp for sp in row if not is_price_text(sp["text"])]

        kode = ""
        kode_idx = -1
        for i, sp in enumerate(non_price):
            if ITEM_CODE_RE.match(sp["text"].strip()):
                kode = sp["text"].strip()
                kode_idx = i
                break

        # Nama = non-price spans yang bukan kode dan di sebelah kiri harga pertama
        leftmost_price_x = min((sp["x0"] for sp in price_spans), default=9999)
        nama_spans = [
            sp for sp in non_price
            if not ITEM_CODE_RE.match(sp["text"].strip())
            and sp["x0"] < leftmost_price_x - 5
            and not should_skip(sp["text"])
            and sp["text"] not in JUNK
        ]
        nama = " ".join(sp["text"].strip() for sp in nama_spans).strip()

        # Update estimasi x-range kolom nama
        if kode and nama_spans:
            nama_x_min = min(nama_x_min, min(sp["x0"] for sp in nama_spans))
            nama_x_max = max(nama_x_max, max(sp["x1"] for sp in nama_spans))

        # ── 7. Deteksi sub-kategori embedded ──────────────────────────────────
        if not price_spans and is_sub_kategori(row, (nama_x_min, nama_x_max)):
            # Ambil teks sub-kategori dari seluruh row
            sub_text = " ".join(
                sp["text"].strip() for sp in row
                if sp["text"].strip() not in JUNK
            ).strip()
            if sub_text:
                cur_sub = sub_text
                prev_record = None
            continue

        # ── 8. Handle continuation row (wrap nama 2 baris) ────────────────────
        # Ciri: tidak ada kode item, tidak ada harga, teks pendek di kolom nama
        if not price_spans and not kode and nama and prev_record is not None:
            # Cek posisi X: harus sejajar dengan kolom nama layanan
            first_x = row[0]["x0"] if row else 0
            if nama_x_min - 20 <= first_x <= nama_x_max + 20:
                # Ini kemungkinan lanjutan nama dari baris sebelumnya
                if len(nama) > 1 and not re.match(r"^\d+$", nama):
                    prev_record["nama_layanan"] = (
                        prev_record["nama_layanan"] + " " + nama
                    ).strip()
                    continue

        # ── 9. Baris tanpa harga dan tanpa kode → skip (bukan data) ──────────
        if not price_spans:
            prev_record = None
            continue

        # ── 10. Baris data valid (ada harga) ──────────────────────────────────
        if not nama and not kode:
            continue

        if not nama:
            nama = kode  # fallback

        prev_record = None  # reset buffer

        # ── Single tarif ───────────────────────────────────────────────────────
        if not col_map:
            val = parse_price(price_spans[0]["text"])
            if val is not None:
                rec = {
                    "section":      cur_section,
                    "sub_kategori": cur_sub,
                    "kode_item":    kode,
                    "nama_layanan": nama,
                    "kelas_kamar":  "UMUM",
                    "tarif":        val,
                }
                records.append(rec)
                prev_record = rec

        # ── Multi tarif: snap ke kolom ─────────────────────────────────────────
        else:
            first_rec = None
            for psp in price_spans:
                cx    = (psp["x0"] + psp["x1"]) / 2
                kelas = snap_to_col(cx, col_map)
                if kelas is None:
                    continue
                val = parse_price(psp["text"])
                if val is None:
                    continue
                rec = {
                    "section":      cur_section,
                    "sub_kategori": cur_sub,
                    "kode_item":    kode,
                    "nama_layanan": nama,
                    "kelas_kamar":  kelas,
                    "tarif":        val,
                }
                records.append(rec)
                if first_rec is None:
                    first_rec = rec
            prev_record = first_rec  # track untuk continuation

    return records

# ── Export Excel ───────────────────────────────────────────────────────────────

def save_excel(records: list[dict], out_path: Path) -> int:
    if not records:
        return 0

    df = pd.DataFrame(records)
    df["tarif"] = pd.to_numeric(df["tarif"], errors="coerce")
    df = df[df["tarif"].notna() & (df["tarif"] > 0)]
    df = df[df["nama_layanan"].str.len() > 1]
    df = df.drop_duplicates(
        subset=["section", "kode_item", "nama_layanan", "kelas_kamar"]
    )

    col_order = ["section", "sub_kategori", "kode_item",
                 "nama_layanan", "kelas_kamar", "tarif"]
    df = df[col_order]

    safe_name = lambda s: re.sub(r'[\\/*?:"<>|\[\]]', "", str(s))[:31]

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="SEMUA", index=False)
        for cat, grp in df.groupby("section"):
            grp.to_excel(writer, sheet_name=safe_name(cat), index=False)

    return len(df)

# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    import sys
    pdf_files = []

    if len(sys.argv) > 1:
        for arg in sys.argv[1:]:
            p = Path(arg)
            if p.suffix.lower() == ".pdf" and p.exists():
                pdf_files.append(p)
            elif p.is_dir():
                pdf_files.extend(sorted(p.glob("*.pdf")))
    else:
        pdf_files = sorted(PDF_DIR.rglob("*.pdf"))

    if not pdf_files:
        print("Tidak ada PDF ditemukan.")
        return

    print(f"Memproses {len(pdf_files)} PDF...")
    summary = []

    for i, pdf_path in enumerate(pdf_files, 1):
        print(f"[{i}/{len(pdf_files)}] {pdf_path.name[:60]}", end=" ... ", flush=True)
        try:
            recs = parse_pdf(pdf_path)
            if not recs:
                print("0 baris")
                summary.append({"file": pdf_path.name, "baris": 0, "status": "kosong"})
                continue

            out  = OUTPUT_DIR / (pdf_path.stem[:80] + ".xlsx")
            n    = save_excel(recs, out)
            cats = len(set(r["section"] for r in recs))
            print(f"{n:,} baris, {cats} section → {out.name}")
            summary.append({"file": pdf_path.name, "baris": n, "section": cats, "status": "ok"})

        except Exception as e:
            import traceback
            print(f"ERROR: {e}")
            traceback.print_exc()
            summary.append({"file": pdf_path.name, "baris": 0, "status": f"error: {e}"})

    pd.DataFrame(summary).to_excel(OUTPUT_DIR / "_summary.xlsx", index=False)
    total = sum(s.get("baris", 0) for s in summary)
    ok    = sum(1 for s in summary if s["status"] == "ok")
    print(f"\nSelesai: {ok}/{len(pdf_files)} berhasil, {total:,} total baris")
    print(f"Output: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()