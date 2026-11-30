"""
Eka Hospital Tariff Parser - FIXED VERSION v5
=============================================
Fix tambahan:
- Masalah A: Transposed table (kelas jadi baris, layanan jadi kolom)
- Masalah B: Kolom gabungan ODC/BASIC/STANDARD, SUITE/P.SUITE tidak terdeteksi
"""

import re
import fitz
import pandas as pd
from pathlib import Path

# ── Konfigurasi ────────────────────────────────────────────────────────────────
PDF_DIR    = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\eka hospital")
OUTPUT_DIR = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka4")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

Y_CLUSTER_TOL = 4
COL_SNAP_TOL  = 60

# ── Regex ──────────────────────────────────────────────────────────────────────

ITEM_CODE_RE = re.compile(r"^[A-Z]{1,5}\d{3,}[A-Z0-9]?$")

PRICE_RE = re.compile(
    r"^\d{1,3}([.,]\d{3})+([.,]\d{1,2})?$"
    r"|^\d{4,12}$"
)

SECTION_HEADER_RE = re.compile(
    r"^(TARIF|DAFTAR\s+TARIF)\s+.{2,}$", re.IGNORECASE
)

SKIP_RE = [
    re.compile(r"\.{4,}"),
    re.compile(r"^(Catatan|Note|Keterangan)\s*:", re.I),
    re.compile(r"^(Ditetapkan|Disetujui)\s+oleh", re.I),
    re.compile(r"^(dr\.|Direktur|Manager)", re.I),
    re.compile(r"CONFIDENTIAL", re.I),
    re.compile(r"^(TANGGAL\s+TERBIT|NO[\.\s]+REVISI|HALAMAN)$", re.I),
    re.compile(r"^\d{2}-[A-Za-z]{3}-\d{2,4}$"),
    re.compile(r"^\d+$"),
    re.compile(r"^Eka\s+Hospital", re.I),
    re.compile(r"^Care\s+for", re.I),
    re.compile(r"^KODE\s+ITEM$", re.I),
    re.compile(r"^JENIS\s+(PEMERIKSAAN|PELAYANAN|TINDAKAN|KONSULTASI)$", re.I),
    re.compile(r"^KELAS\s+PERAWATAN$", re.I),
    re.compile(r"^TARIF\s*\(Rp\)$", re.I),
    re.compile(r"^TARIF$", re.I),
]

JUNK = {"-", "–", "—", "*", "Rp", "RP", "N/A", "n/a", "*E"}

# ── KELAS KAMAR: atom-atom yang dikenal ───────────────────────────────────────
# Dipakai untuk deteksi INDIVIDUAL span maupun GABUNGAN (ODC/BASIC/STANDARD)

KELAS_ATOMS = [
    "RAWAT JALAN", "RAWAT\nJALAN",
    "BASIC",
    "ODC", "STANDARD",
    "ODC / BASIC / STANDARD", "ODC/BASIC/STANDARD",
    "ODC / BASIC", "ODC/BASIC",
    "DELUXE",
    "VIP A", "VIP B", "VIP",
    "SUITE", "P. SUITE", "P.SUITE", "PRES. SUITE", "PRES.SUITE",
    "PRESIDENTIAL SUITE",
    "SUITE / P. SUITE", "SUITE/P.SUITE", "SUITE / P.SUITE",
    "NICU", "PICU", "HCU", "ICU", "IMC",
    "HCU / IMC", "HCU/IMC",
    "ICU / ICCU / PICU", "ICU/ICCU/PICU",
    "ICU / NICU / PICU", "ICU/NICU/PICU",
    "PERINATOLOGI", "ISOLASI",
]

# Normalisasi: semua uppercase, squeeze whitespace
def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.strip().upper())

KELAS_SET = {norm(k) for k in KELAS_ATOMS}

# Regex untuk mendeteksi apakah teks mengandung atom kelas (untuk header row)
_KELAS_ATOM_RE = re.compile(
    r"\b(RAWAT\s*JALAN|BASIC|ODC|STANDARD|DELUXE|VIP\s*[AB]?|"
    r"P\.?\s*SUITE|SUITE|PRES\.?\s*SUITE|PRESIDENTIAL\s*SUITE|"
    r"NICU|PICU|HCU|ICU|IMC|PERINATOLOGI|ISOLASI)\b",
    re.IGNORECASE,
)

# ── Visite-type keywords (untuk transposed table) ─────────────────────────────
VISITE_KEYWORDS_RE = re.compile(
    r"\b(VISITE|VISIT|PSIKOLOG|DOKTER\s+UMUM|DOKTER\s+GIGI|"
    r"DOKTER\s+SPESIALIS|KONSULTAN|INTENSIVIST|SUB\s+SPESIALIS)\b",
    re.IGNORECASE
)

# ── Utilitas ───────────────────────────────────────────────────────────────────

def is_price_text(t: str) -> bool:
    t = t.strip().rstrip(".,")
    if not t or t in JUNK:
        return False
    if re.match(r"^20[012]\d$", t):
        return False
    if re.match(r"^\d{1,3}$", t):
        return False
    if ITEM_CODE_RE.match(t):
        return False
    if not PRICE_RE.match(t):
        return False
    digits = re.sub(r"[.,]", "", t)
    return 4 <= len(digits) <= 12


def parse_price(t: str) -> int | None:
    t = t.strip().rstrip(".,")
    if re.match(r"^\d{1,3}(\.\d{3})+$", t):
        return int(t.replace(".", ""))
    if re.match(r"^\d{1,3}(,\d{3})+$", t):
        return int(t.replace(",", ""))
    if re.match(r"^\d{1,3}(\.\d{3})+,\d{1,2}$", t):
        return int(t.replace(".", "").split(",")[0])
    if re.match(r"^\d{4,12}$", t):
        return int(t)
    return None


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

# ── Baca PDF ───────────────────────────────────────────────────────────────────

def read_spans(pdf_path: Path) -> list[dict]:
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"  ERROR: {e}")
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


def cluster_rows(spans: list[dict]) -> list[list[dict]]:
    if not spans:
        return []
    s = sorted(spans, key=lambda sp: (sp["page"], round(sp["y0"]), sp["x0"]))
    rows, cur = [], [s[0]]
    cur_page, cur_y = s[0]["page"], s[0]["y0"]
    for sp in s[1:]:
        if sp["page"] != cur_page or abs(sp["y0"] - cur_y) > Y_CLUSTER_TOL:
            rows.append(sorted(cur, key=lambda x: x["x0"]))
            cur, cur_page, cur_y = [sp], sp["page"], sp["y0"]
        else:
            cur.append(sp)
            cur_y = sum(x["y0"] for x in cur) / len(cur)
    rows.append(sorted(cur, key=lambda x: x["x0"]))
    return rows

# ── Deteksi kolom kelas kamar (NORMAL table) ──────────────────────────────────

def _merge_row_text_spans(row: list[dict]) -> list[dict]:
    """
    Gabungkan spans yang sangat berdekatan secara horizontal
    (gap < 8pt) sebagai satu token. Ini untuk handle "ODC /" + "BASIC /" + "STANDARD"
    yang muncul sebagai 3 span terpisah tapi satu kolom header.
    """
    if not row:
        return []
    merged = []
    buf    = dict(row[0])  # copy
    for sp in row[1:]:
        gap = sp["x0"] - buf["x1"]
        if gap < 8:
            buf["text"] = buf["text"].rstrip() + " " + sp["text"].lstrip()
            buf["x1"]   = sp["x1"]
            buf["bold"]  = buf["bold"] or sp["bold"]
        else:
            merged.append(buf)
            buf = dict(sp)
    merged.append(buf)
    return merged


def detect_col_headers_normal(row: list[dict]) -> dict | None:
    """
    Deteksi header kolom untuk tabel normal (kelas = kolom).
    Return {nama_kelas_normalized: center_x} atau None.
    
    Perbaikan v2:
    - Merge spans berdekatan sebelum cek (handle ODC/BASIC/STANDARD multi-span)
    - Normalisasi setelah merge (hapus spasi, slash variants)
    - Fallback: cek via atom count kalau merge tidak cukup
    """
    merged = _merge_row_text_spans(row)
    found  = {}

    for sp in merged:
        t  = norm(sp["text"])
        cx = (sp["x0"] + sp["x1"]) / 2

        # Cek exact match dulu
        if t in KELAS_SET:
            found[t] = cx
            continue

        # Cek partial: kalau token ini mengandung ≥2 atom kelas → simpan as-is
        atoms_in = _KELAS_ATOM_RE.findall(sp["text"])
        unique_atoms = {norm(a) for a in atoms_in}
        if len(unique_atoms) >= 2:
            # Nama kolom = teks gabungan, normalized
            col_name = t
            found[col_name] = cx
        elif len(unique_atoms) == 1:
            found[norm(atoms_in[0])] = cx

    # Minimal 2 kolom kelas
    if len(found) >= 2:
        return found
    return None


def snap_to_col(cx: float, col_map: dict) -> str | None:
    best, best_d = None, COL_SNAP_TOL
    for name, col_cx in col_map.items():
        d = abs(cx - col_cx)
        if d < best_d:
            best, best_d = name, d
    return best

# ── Deteksi & parse tabel TRANSPOSED (kelas = baris, layanan = kolom) ─────────

def detect_transposed_header(row: list[dict]) -> dict | None:
    """
    Deteksi baris header untuk tabel transposed.
    Tabel transposed: kolom = jenis layanan (Visite Dokter Umum, dll)
                      baris = kelas kamar (PRESIDENT SUITE, SUITE, VIP ...)
    
    Ciri header row transposed:
    - Mengandung ≥2 keyword visite/jenis layanan
    - Tidak ada harga
    - Ada banyak kolom (≥3 span non-junk)
    
    Return: {nama_layanan_normalized: center_x} atau None
    """
    texts = [sp["text"].strip() for sp in row]
    full  = " ".join(texts)

    # Harus ada visite keywords
    visite_matches = VISITE_KEYWORDS_RE.findall(full)
    if len(visite_matches) < 2:
        return None

    # Tidak boleh ada harga
    if any(is_price_text(t) for t in texts):
        return None

    # Tidak boleh ada kode item
    if any(ITEM_CODE_RE.match(t) for t in texts):
        return None

    # Bangun col_map: nama_layanan → center_x
    # Merge spans berdekatan (header bisa multi-baris → akan di-handle via
    # akumulasi baris header berturut-turut)
    merged = _merge_row_text_spans(row)
    col_map = {}
    for sp in merged:
        t = sp["text"].strip()
        if not t or t in JUNK or should_skip(t):
            continue
        # Skip "KODE ITEM" dan "JENIS PEMERIKSAAN"
        if re.match(r"^(KODE\s+ITEM|JENIS\s+)", t, re.I):
            continue
        cx = (sp["x0"] + sp["x1"]) / 2
        col_map[norm(t)] = cx

    return col_map if len(col_map) >= 2 else None


def is_kelas_row(row: list[dict]) -> str | None:
    """
    Dalam tabel transposed, deteksi apakah baris ini adalah baris kelas kamar.
    Return nama kelas (normalized) atau None.
    
    Ciri: token pertama non-price match ke KELAS_SET atau KELAS_ATOMS,
    atau seluruh row hanya berisi teks kelas + harga.
    Bisa juga kelas ada di kolom pertama ATAU kolom 'KODE ITEM' punya
    multi kode (misal VIS015/VIS021/).
    """
    non_price = [sp for sp in row if not is_price_text(sp["text"])]
    if not non_price:
        return None

    # Kolom pertama (paling kiri)
    first = norm(non_price[0]["text"])

    # Exact match
    if first in KELAS_SET:
        return first

    # Partial match (PRESIDENT SUITE, KAMAR BAYI/NURSERY, dll)
    if _KELAS_ATOM_RE.search(non_price[0]["text"]):
        # Pastikan tidak ada kode item di sana
        if not ITEM_CODE_RE.match(non_price[0]["text"]):
            return first

    return None


def parse_transposed_section(rows: list[list[dict]], section: str, sub: str) -> list[dict]:
    """
    Parse section dengan tabel transposed.
    rows: baris-baris dalam section ini (setelah header section dibuang)
    
    Return list of records.
    """
    records = []
    col_map = None       # {nama_layanan_norm: center_x}
    # Buffer untuk header multi-baris (header visite kadang 2 baris)
    header_buffer: list[dict] = []

    for row in rows:
        texts = [sp["text"].strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        if not full or should_skip(full):
            continue

        # Cek apakah ini baris header kolom visite
        hdr = detect_transposed_header(row)
        if hdr:
            if col_map is None:
                col_map = hdr
            else:
                # Baris header ke-2: merge (untuk header multi-baris)
                # Snap setiap kolom baru ke kolom lama atau tambahkan
                for name, cx in hdr.items():
                    # Cari kolom terdekat
                    snapped = snap_to_col(cx, col_map)
                    if snapped:
                        # Gabungkan nama (ambil yang lebih panjang)
                        if len(name) > len(snapped):
                            # Update nama kolom
                            old_cx = col_map.pop(snapped)
                            col_map[name] = old_cx
                    else:
                        col_map[name] = cx
            continue

        # Setelah col_map terbentuk, parse baris data
        if col_map is None:
            continue

        # Skip header tabel teks (KODE ITEM, JENIS PEMERIKSAAN)
        if re.match(r"^(KODE\s+ITEM|JENIS\s+(PEMERIKSAAN|PELAYANAN))", full, re.I):
            continue

        # Sub-kategori (PERAWATAN UMUM, PERAWATAN KHUSUS, dll)
        if _is_sub_bold_no_price(row):
            sub = full
            continue

        # Ambil kelas kamar dari kolom pertama
        non_price = [sp for sp in row if not is_price_text(sp["text"])]
        price_spans = [sp for sp in row if is_price_text(sp["text"])]

        if not price_spans:
            continue

        # Kelas kamar: semua teks non-price di kiri dari harga pertama
        leftmost_price_x = min(sp["x0"] for sp in price_spans)
        kelas_spans = [sp for sp in non_price if sp["x0"] < leftmost_price_x - 5]
        kelas_text  = " ".join(sp["text"].strip() for sp in kelas_spans
                               if sp["text"].strip() not in JUNK
                               and not ITEM_CODE_RE.match(sp["text"].strip()))
        kelas_text  = norm(kelas_text)

        if not kelas_text:
            continue

        # Untuk setiap harga: snap ke kolom layanan
        for psp in price_spans:
            cx       = (psp["x0"] + psp["x1"]) / 2
            layanan  = snap_to_col(cx, col_map)
            if layanan is None:
                continue
            val = parse_price(psp["text"])
            if val is None:
                continue
            records.append({
                "section":      section,
                "sub_kategori": sub,
                "kode_item":    "",           # transposed: kode biasanya multi
                "nama_layanan": layanan,      # nama jenis visite
                "kelas_kamar":  kelas_text,   # kelas kamar dari baris
                "tarif":        val,
            })

    return records


def _is_sub_bold_no_price(row: list[dict]) -> bool:
    """Baris sub-kategori: bold, tidak ada harga, tidak ada kode."""
    texts = [sp["text"].strip() for sp in row]
    full  = " ".join(t for t in texts if t).strip()
    if not full or len(full) < 3:
        return False
    if not any(sp["bold"] for sp in row):
        return False
    if any(is_price_text(t) for t in texts):
        return False
    if any(ITEM_CODE_RE.match(t) for t in texts):
        return False
    return True

# ── Deteksi apakah section pakai tabel transposed ─────────────────────────────

def is_transposed_section(rows: list[list[dict]]) -> bool:
    """
    Scan beberapa baris awal untuk tentukan apakah section ini transposed.
    Heuristik: dalam 10 baris pertama ada baris yang mengandung ≥2 visite keywords
    tanpa ada kolom kelas kamar normal.
    """
    visite_rows = 0
    kelas_col_rows = 0
    for row in rows[:15]:
        texts = [sp["text"].strip() for sp in row]
        full  = " ".join(texts)
        if len(VISITE_KEYWORDS_RE.findall(full)) >= 2 and not any(is_price_text(t) for t in texts):
            visite_rows += 1
        if detect_col_headers_normal(row):
            kelas_col_rows += 1

    return visite_rows >= 1 and kelas_col_rows == 0

# ── Sub-kategori embedded (normal table) ──────────────────────────────────────

def is_sub_kategori_normal(row: list[dict], nama_x_min: float, nama_x_max: float) -> bool:
    texts = [sp["text"].strip() for sp in row]
    full  = " ".join(t for t in texts if t).strip()
    if not full or len(full) < 3:
        return False
    if not any(sp["bold"] for sp in row):
        return False
    if any(ITEM_CODE_RE.match(t) for t in texts):
        return False
    if any(is_price_text(t) for t in texts):
        return False
    first_x = row[0]["x0"] if row else 0
    if first_x > nama_x_max + 50:
        return False
    return True

# ── Parser utama ───────────────────────────────────────────────────────────────

def parse_pdf(pdf_path: Path) -> list[dict]:
    spans = read_spans(pdf_path)
    if not spans:
        return []

    rows = cluster_rows(spans)
    all_records = []

    # Split rows per section
    sections: list[tuple[str, list]] = []
    cur_section = "TIDAK DIKETAHUI"
    buf: list = []

    for row in rows:
        texts = [sp["text"].strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        # Deteksi section header
        is_sec = False
        for sp in row:
            t = sp["text"].strip()
            if SECTION_HEADER_RE.match(t) and not is_price_text(t):
                # Flush section sebelumnya
                if buf:
                    sections.append((cur_section, list(buf)))
                cur_section = normalize_section(t)
                buf = []
                is_sec = True
                break

        if not is_sec:
            buf.append(row)

    if buf:
        sections.append((cur_section, list(buf)))

    # Parse per section
    for section_name, section_rows in sections:
        if is_transposed_section(section_rows):
            recs = parse_transposed_section(section_rows, section_name, "")
        else:
            recs = parse_normal_section(section_rows, section_name)
        all_records.extend(recs)

    return all_records


def parse_normal_section(rows: list[list[dict]], section: str) -> list[dict]:
    """Parse section dengan tabel normal (kelas = kolom, layanan = baris)."""
    records  = []
    cur_sub  = ""
    col_map  = None
    in_skip  = False
    prev_rec = None
    nama_x_min, nama_x_max = 80.0, 350.0

    for row in rows:
        texts = [sp["text"].strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        if not full:
            continue

        if re.match(r"^(Catatan|Note|Keterangan)\s*:", full, re.I):
            in_skip = True
        if in_skip:
            continue

        if should_skip(full):
            continue

        if re.match(r"^(KODE\s+ITEM|JENIS\s+|KELAS\s+PERAWATAN)", full, re.I):
            continue

        # Deteksi header kolom kelas
        cm = detect_col_headers_normal(row)
        if cm:
            col_map = cm
            continue

        price_spans = [sp for sp in row if is_price_text(sp["text"])]
        non_price   = [sp for sp in row if not is_price_text(sp["text"])]

        kode = ""
        for sp in non_price:
            if ITEM_CODE_RE.match(sp["text"].strip()):
                kode = sp["text"].strip()
                break

        leftmost_price_x = min((sp["x0"] for sp in price_spans), default=9999)
        nama_spans = [
            sp for sp in non_price
            if not ITEM_CODE_RE.match(sp["text"].strip())
            and sp["x0"] < leftmost_price_x - 5
            and not should_skip(sp["text"])
            and sp["text"] not in JUNK
        ]
        nama = " ".join(sp["text"].strip() for sp in nama_spans).strip()

        if kode and nama_spans:
            nama_x_min = min(nama_x_min, min(sp["x0"] for sp in nama_spans))
            nama_x_max = max(nama_x_max, max(sp["x1"] for sp in nama_spans))

        # Sub-kategori embedded
        if not price_spans and is_sub_kategori_normal(row, nama_x_min, nama_x_max):
            sub_text = " ".join(
                sp["text"].strip() for sp in row
                if sp["text"].strip() not in JUNK
            ).strip()
            if sub_text:
                cur_sub  = sub_text
                prev_rec = None
            continue

        # Continuation row (wrap nama panjang)
        if not price_spans and not kode and nama and prev_rec is not None:
            first_x = row[0]["x0"] if row else 0
            if nama_x_min - 20 <= first_x <= nama_x_max + 20:
                if len(nama) > 1 and not re.match(r"^\d+$", nama):
                    prev_rec["nama_layanan"] = (prev_rec["nama_layanan"] + " " + nama).strip()
                    continue

        if not price_spans:
            prev_rec = None
            continue

        if not nama and not kode:
            continue
        if not nama:
            nama = kode

        prev_rec = None

        if not col_map:
            val = parse_price(price_spans[0]["text"])
            if val is not None:
                rec = {
                    "section": section, "sub_kategori": cur_sub,
                    "kode_item": kode, "nama_layanan": nama,
                    "kelas_kamar": "UMUM", "tarif": val,
                }
                records.append(rec)
                prev_rec = rec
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
                    "section": section, "sub_kategori": cur_sub,
                    "kode_item": kode, "nama_layanan": nama,
                    "kelas_kamar": kelas, "tarif": val,
                }
                records.append(rec)
                if first_rec is None:
                    first_rec = rec
            prev_rec = first_rec

    return records

# ── Export Excel ───────────────────────────────────────────────────────────────

def save_excel(records: list[dict], out_path: Path) -> int:
    if not records:
        return 0
    df = pd.DataFrame(records)
    df["tarif"] = pd.to_numeric(df["tarif"], errors="coerce")
    df = df[df["tarif"].notna() & (df["tarif"] > 0)]
    df = df[df["nama_layanan"].str.len() > 1]
    df = df.drop_duplicates(subset=["section", "kode_item", "nama_layanan", "kelas_kamar"])
    col_order = ["section", "sub_kategori", "kode_item", "nama_layanan", "kelas_kamar", "tarif"]
    df = df[col_order]
    safe = lambda s: re.sub(r'[\\/*?:"<>|\[\]]', "", str(s))[:31]
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="SEMUA", index=False)
        for cat, grp in df.groupby("section"):
            grp.to_excel(writer, sheet_name=safe(cat), index=False)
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
            out = OUTPUT_DIR / (pdf_path.stem[:80] + ".xlsx")
            n   = save_excel(recs, out)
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