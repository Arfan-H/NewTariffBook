"""
Eka Hospital Tariff Parser - v3
================================
Fix khusus tabel TRANSPOSED seperti "TARIF VISITE RAWAT INAP":

Struktur asli PDF:
┌──────────────────┬──────────────────┬────────────┬────────────┬─────────────┐
│   KODE ITEM      │ JENIS PEMERIKSAAN│ Visite     │ Visite     │ Visite Sub  │
│                  │                  │ Psikiatri  │ Dokter     │ Spesialis   │
│                  │                  │ < 30 mnt   │ Umum       │ Konsultan   │
├──────────────────┼──────────────────┼────────────┼────────────┼─────────────┤
│ VIS015/VIS021/   │ PRESIDENT SUITE  │ 396,000    │ 66,000     │ 457,000     │
│ VIS022/VIS024/   │ SUITE            │ 396,000    │ 66,000     │ 457,000     │

Masalah sebelumnya:
1. Kode item multi-baris (VIS015/\nVIS021/) tidak digabung
2. Header kolom multi-baris (3 baris) tidak digabung
3. Kelas kamar tercampur dengan kode karena Y-cluster salah

Solusi: parse berbasis ZONA X secara eksplisit, bukan heuristik text.
"""

import re
import fitz
import pandas as pd
from pathlib import Path
from dataclasses import dataclass, field

# ── Konfigurasi ────────────────────────────────────────────────────────────────
PDF_DIR    = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\pdf\raw\eka hospital")
OUTPUT_DIR = Path(r"C:\Users\HTL\Downloads\hospital-tariff-parser\output\eka6")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

Y_CLUSTER_TOL = 4    # toleransi grouping baris (pt)
COL_SNAP_TOL  = 55   # toleransi snap harga ke kolom (pt)

# ── Regex ──────────────────────────────────────────────────────────────────────

# Kode item Eka: huruf+angka, bisa diakhiri "/"
ITEM_CODE_RE = re.compile(r"^[A-Z]{1,5}\d{3,}[A-Z0-9]?/?$")
# Kode multi (VIS015/VIS021/) — satu sel berisi beberapa kode
MULTI_CODE_RE = re.compile(r"([A-Z]{1,5}\d{3,}[A-Z0-9]?)", re.IGNORECASE)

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
]

JUNK = {"-", "–", "—", "*", "Rp", "RP", "N/A", "n/a", "*E", ""}

# Atom-atom kelas kamar
KELAS_ATOMS_RE = re.compile(
    r"\b(PRESIDENT\s*SUITE|PRES\.?\s*SUITE|P\.?\s*SUITE|"
    r"RAWAT\s*JALAN|BASIC|ODC|STANDARD|DELUXE|"
    r"VIP\s*[AB]?|SUITE|NICU|PICU|HCU|ICU|IMC|"
    r"ICU\s*/\s*ICCU\s*/\s*PICU|HCU\s*/\s*IMC|"
    r"PERINATOLOGI|ISOLASI|KAMAR\s*BAYI|NURSERY|ODC\s*/\s*BASIC\s*/\s*STANDARD|"
    r"SUITE\s*/\s*P\.?\s*SUITE)\b",
    re.IGNORECASE
)

# ── Deteksi transposed: HANYA kata yang muncul sebagai HEADER KOLOM ──────────
# Kata-kata ini khas sebagai NAMA KOLOM (layanan), bukan nama layanan dalam baris
# VISITE / VISIT = khas header kolom transposed
# MENIT / JAM = khas sub-header waktu (< 30 Menit, 30-60 Menit)
# BUKAN: KONSULTAN, SPESIALIS, PSIKOLOG — ini bisa muncul di nama layanan normal
TRANSPOSED_HEADER_STRONG_RE = re.compile(
    r"\b(VISITE|VISIT)\b",
    re.IGNORECASE
)
# Kata pendukung: muncul BERSAMA strong keyword di baris yang sama
TRANSPOSED_HEADER_SUPPORT_RE = re.compile(
    r"\b(PSIKIATRI|PSIKOLOG|INTENSIVIST|MENIT|JAM|"
    r"DOKTER\s+UMUM|DOKTER\s+GIGI|SUB\s+SPESIALIS)\b",
    re.IGNORECASE
)
# Tabel NORMAL: kelas kamar menjadi KOLOM header
NORMAL_COL_KELAS_RE = re.compile(
    r"\b(RAWAT\s*JALAN|BASIC|ODC|STANDARD|DELUXE|VIP|SUITE|"
    r"NICU|PICU|HCU|ICU)\b",
    re.IGNORECASE
)

# ── Data structures ────────────────────────────────────────────────────────────

@dataclass
class Span:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    bold: bool
    size: float
    page: int

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

# ── Utilitas ───────────────────────────────────────────────────────────────────

def is_price(t: str) -> bool:
    t = t.strip().rstrip(".,")
    if not t or t in JUNK:
        return False
    if re.match(r"^20[012]\d$", t):   # bukan tahun
        return False
    if re.match(r"^\d{1,3}$", t):     # bukan nomor kecil
        return False
    if ITEM_CODE_RE.match(t):
        return False
    if not PRICE_RE.match(t):
        return False
    return 4 <= len(re.sub(r"[.,]", "", t)) <= 12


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


def is_bold_span(span: dict) -> bool:
    return bool(span.get("flags", 0) & 16) or "Bold" in span.get("font", "")


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", t.strip().upper())


def normalize_section(t: str) -> str:
    t = re.sub(r"^(TARIF|DAFTAR\s+TARIF)\s+", "", t.strip(), flags=re.I)
    return norm(t)

# ── Baca PDF ───────────────────────────────────────────────────────────────────

def read_spans(pdf_path: Path) -> list[Span]:
    try:
        doc = fitz.open(pdf_path)
    except Exception as e:
        print(f"  ERROR: {e}")
        return []

    result = []
    for pnum, page in enumerate(doc, 1):
        try:
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]
        except Exception:
            continue
        for block in blocks:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for sp in line.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if not txt:
                        continue
                    b = sp["bbox"]
                    result.append(Span(
                        text=txt,
                        x0=b[0], y0=b[1], x1=b[2], y1=b[3],
                        bold=is_bold_span(sp),
                        size=sp.get("size", 10),
                        page=pnum,
                    ))
    doc.close()
    return result


def cluster_rows(spans: list[Span]) -> list[list[Span]]:
    """Cluster spans ke baris berdasarkan Y & page."""
    if not spans:
        return []
    s = sorted(spans, key=lambda sp: (sp.page, sp.y0, sp.x0))
    rows, cur = [], [s[0]]
    cur_page, cur_y = s[0].page, s[0].y0

    for sp in s[1:]:
        if sp.page != cur_page or abs(sp.y0 - cur_y) > Y_CLUSTER_TOL:
            rows.append(sorted(cur, key=lambda x: x.x0))
            cur, cur_page, cur_y = [sp], sp.page, sp.y0
        else:
            cur.append(sp)
            cur_y = sum(x.y0 for x in cur) / len(cur)

    rows.append(sorted(cur, key=lambda x: x.x0))
    return rows

# ── Deteksi tipe section ───────────────────────────────────────────────────────

def is_transposed_section(rows: list[list[Span]]) -> bool:
    """
    Tabel TRANSPOSED: kolom = jenis layanan (Visite Psikiatri, Visite Dokter, dll),
                      baris  = kelas kamar (PRESIDENT SUITE, SUITE, VIP, ...)

    Tabel NORMAL:     kolom = kelas kamar ATAU satu kolom TARIF,
                      baris  = nama layanan

    Kriteria TRANSPOSED (semua harus terpenuhi):
    1. Ada baris header yang mengandung kata kunci VISITE/VISIT (strong signal)
    2. Baris header tsb tidak mengandung harga
    3. Baris header tsb mengandung ≥2 span di zona kanan (bukan hanya teks kiri)
    4. Tidak ada header kolom kelas kamar normal (RAWAT JALAN, BASIC, VIP, dll)
       — kalau ada, itu tabel normal multi-kolom, bukan transposed

    Dengan kriteria ini:
    - TARIF VISITE RAWAT INAP → TRANSPOSED ✓ (ada "VISITE PSIKIATRI", "VISITE DOKTER")
    - TARIF KONSULTASI RAWAT JALAN → NORMAL ✓ (tidak ada "VISITE", kolom = TARIF tunggal)
    - TARIF LABORATORIUM → NORMAL ✓ (ada header RAWAT JALAN, BASIC, VIP, dll)
    """
    has_strong_visite_header = False
    has_normal_kelas_header  = False

    for row in rows[:20]:
        texts_full = " ".join(sp.text for sp in row)
        price_count = sum(1 for sp in row if is_price(sp.text))

        if price_count > 0:
            continue  # baris data, bukan header

        # Cek apakah ini baris header kolom kelas normal
        if NORMAL_COL_KELAS_RE.search(texts_full):
            kelas_count = len(NORMAL_COL_KELAS_RE.findall(texts_full))
            if kelas_count >= 2:
                has_normal_kelas_header = True

        # Cek strong signal transposed: kata "VISITE" atau "VISIT" muncul
        # DAN ada ≥2 span di baris ini (bukan hanya satu kata)
        if (TRANSPOSED_HEADER_STRONG_RE.search(texts_full)
                and len([sp for sp in row if sp.text.strip() not in JUNK]) >= 2):
            has_strong_visite_header = True

    # Transposed hanya kalau ada visite header DAN tidak ada normal kelas header
    return has_strong_visite_header and not has_normal_kelas_header

# ── ZONA X: deteksi batas kolom dari spans ────────────────────────────────────

def find_column_zones(price_rows: list[list[Span]]) -> list[float]:
    """
    Kumpulkan semua X-center harga dari baris data,
    cluster jadi zona kolom via simple 1D clustering.
    Return list of center_x per kolom, sorted kiri ke kanan.
    """
    all_cx = []
    for row in price_rows:
        for sp in row:
            if is_price(sp.text):
                all_cx.append(sp.cx)

    if not all_cx:
        return []

    all_cx.sort()
    zones = [all_cx[0]]
    for cx in all_cx[1:]:
        if cx - zones[-1] > 20:   # gap > 20pt → kolom baru
            zones.append(cx)
        else:
            # Update dengan rata-rata
            zones[-1] = (zones[-1] + cx) / 2

    return zones


def snap_cx_to_zone(cx: float, zones: list[float]) -> int | None:
    """Return index zona terdekat, atau None kalau di luar toleransi."""
    if not zones:
        return None
    best_i, best_d = None, COL_SNAP_TOL
    for i, z in enumerate(zones):
        d = abs(cx - z)
        if d < best_d:
            best_i, best_d = i, d
    return best_i

# ── Parser NORMAL (kelas = kolom, layanan = baris) ────────────────────────────

def _merge_nearby_spans_in_row(row: list[Span], gap_tol: float = 8.0) -> list[Span]:
    """Gabungkan spans berdekatan (gap < gap_tol) dalam satu baris."""
    if not row:
        return []
    merged = [Span(**{**vars(row[0])})]
    for sp in row[1:]:
        last = merged[-1]
        if sp.x0 - last.x1 < gap_tol:
            # Gabungkan
            merged[-1] = Span(
                text=(last.text.rstrip() + " " + sp.text.lstrip()).strip(),
                x0=last.x0, y0=min(last.y0, sp.y0),
                x1=sp.x1,   y1=max(last.y1, sp.y1),
                bold=last.bold or sp.bold,
                size=last.size, page=last.page,
            )
        else:
            merged.append(Span(**{**vars(sp)}))
    return merged


def detect_kelas_col_headers(row: list[Span]) -> dict | None:
    """
    Deteksi baris header kolom kelas (tabel normal).
    Return {nama_kelas: center_x} atau None.
    Perbaikan: merge spans berdekatan dulu, lalu cek atom.
    """
    merged = _merge_nearby_spans_in_row(row)
    found = {}
    for sp in merged:
        t = norm(sp.text)
        atoms = KELAS_ATOMS_RE.findall(sp.text)
        unique = {norm(a) for a in atoms}
        if len(unique) >= 1:
            found[t] = sp.cx
    if len(found) >= 2:
        return found
    return None


def parse_normal_section(rows: list[list[Span]], section: str) -> list[dict]:
    records  = []
    cur_sub  = ""
    col_map  = None   # {kelas: center_x}
    in_skip  = False
    prev_rec = None
    nama_x_min, nama_x_max = 80.0, 380.0

    for row in rows:
        texts = [sp.text.strip() for sp in row]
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
        cm = detect_kelas_col_headers(row)
        if cm:
            col_map = cm
            continue

        price_spans = [sp for sp in row if is_price(sp.text)]
        non_price   = [sp for sp in row if not is_price(sp.text)]

        kode = ""
        for sp in non_price:
            if ITEM_CODE_RE.match(sp.text.strip()):
                kode = sp.text.strip()
                break

        leftmost_price_x = min((sp.x0 for sp in price_spans), default=9999)
        nama_spans = [
            sp for sp in non_price
            if not ITEM_CODE_RE.match(sp.text.strip())
            and sp.x0 < leftmost_price_x - 5
            and not should_skip(sp.text)
            and sp.text not in JUNK
        ]
        nama = " ".join(sp.text.strip() for sp in nama_spans).strip()

        if kode and nama_spans:
            nama_x_min = min(nama_x_min, min(sp.x0 for sp in nama_spans))
            nama_x_max = max(nama_x_max, max(sp.x1 for sp in nama_spans))

        # Sub-kategori embedded (bold, tidak ada harga, tidak ada kode)
        if not price_spans:
            if (any(sp.bold for sp in row)
                    and not any(ITEM_CODE_RE.match(sp.text.strip()) for sp in row)
                    and nama and len(nama) > 2):
                cur_sub  = nama or full
                prev_rec = None
            elif prev_rec and nama and len(nama) > 1:
                # Continuation wrap
                first_x = row[0].x0 if row else 0
                if nama_x_min - 20 <= first_x <= nama_x_max + 20:
                    prev_rec["nama_layanan"] = (prev_rec["nama_layanan"] + " " + nama).strip()
            continue

        if not nama and not kode:
            continue
        if not nama:
            nama = kode

        prev_rec = None

        if not col_map:
            val = parse_price(price_spans[0].text)
            if val:
                rec = {"section": section, "sub_kategori": cur_sub,
                       "kode_item": kode, "nama_layanan": nama,
                       "kelas_kamar": "UMUM", "tarif": val}
                records.append(rec)
                prev_rec = rec
        else:
            first_rec = None
            for psp in price_spans:
                kelas = _snap_to_col(psp.cx, col_map)
                if kelas is None:
                    continue
                val = parse_price(psp.text)
                if val is None:
                    continue
                rec = {"section": section, "sub_kategori": cur_sub,
                       "kode_item": kode, "nama_layanan": nama,
                       "kelas_kamar": kelas, "tarif": val}
                records.append(rec)
                if first_rec is None:
                    first_rec = rec
            prev_rec = first_rec

    return records


def _snap_to_col(cx: float, col_map: dict) -> str | None:
    best, best_d = None, COL_SNAP_TOL
    for name, col_cx in col_map.items():
        d = abs(cx - col_cx)
        if d < best_d:
            best, best_d = name, d
    return best

# ── Parser TRANSPOSED (layanan = kolom, kelas = baris) ────────────────────────
#
# Layout aktual (dari Image 1):
#
#  COL-A (x≈30-120)     COL-B (x≈120-230)     COL-C..N (harga)
#  ─────────────────     ─────────────────     ─────────────────
#  [kosong/kode]         JENIS PEMERIKSAAN     Visite Psikiatri    ← header row 1
#                                              < 30 Menit          ← header row 2
#                                              30-60 Menit         ← header row 3 (jika ada)
#  VIS015/VIS021/        PRESIDENT SUITE       396,000  66,000 ... ← data row
#  VIS022/VIS024/        SUITE                 396,000  66,000 ...
#
# Strategi:
#  1. Identifikasi X-boundary kolom kode (A), kolom nama/kelas (B), kolom harga (C+)
#  2. Scan baris header (tidak ada harga, ada visite keyword) → bangun col_map
#  3. Scan baris data: ambil kode dari zona A, kelas dari zona B, harga dari zona C+

def parse_transposed_section(rows: list[list[Span]], section: str) -> list[dict]:
    """
    Parse tabel transposed Eka Hospital (VISITE RAWAT INAP, dll).
    
    Pendekatan berbasis zona X:
    - Zona kode   : x0 < x_kode_max
    - Zona kelas  : x_kode_max <= x0 < x_harga_min
    - Zona harga  : x0 >= x_harga_min
    """
    if not rows:
        return []

    # ── Step 1: Tentukan x_harga_min dari posisi harga pertama ────────────────
    # Harga selalu di kanan, scan semua baris data untuk cari x minimum harga
    price_xs = [sp.x0 for row in rows for sp in row if is_price(sp.text)]
    if not price_xs:
        return []
    x_harga_min = min(price_xs) - 5   # sedikit margin kiri

    # ── Step 2: Tentukan x_kode_max (batas kolom kode item) ──────────────────
    # Kode item di kolom paling kiri. Cari x1 maksimum dari spans yang match kode
    kode_x1s = [sp.x1 for row in rows for sp in row
                if ITEM_CODE_RE.match(sp.text.strip())]
    if kode_x1s:
        x_kode_max = max(kode_x1s) + 5
    else:
        # Fallback: 20% lebar halaman dari kiri
        x_kode_max = x_harga_min * 0.25

    # ── Step 3: Cluster zona harga → list center_x per kolom ─────────────────
    price_rows = [r for r in rows if any(is_price(sp.text) for sp in r)]
    col_zones  = find_column_zones(price_rows)   # [cx0, cx1, cx2, ...]

    if not col_zones:
        return []

    # ── Step 4: Bangun col_names dari baris header ────────────────────────────
    # Header rows: tidak ada harga, spans ada di zona harga, ada visite keyword
    # Bisa multi-baris → akumulasi per kolom-zona
    col_name_parts: dict[int, list[str]] = {i: [] for i in range(len(col_zones))}

    # Cari juga header yang ada di zona kode/kelas (biasanya "KODE ITEM" / "JENIS PEMERIKSAAN")
    header_rows_done = False
    in_skip = False
    cur_sub  = ""

    # Pass pertama: kumpulkan nama kolom
    data_rows_buffer = []
    for row in rows:
        texts = [sp.text.strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        if not full or should_skip(full):
            continue
        if re.match(r"^(Catatan|Note)\s*:", full, re.I):
            in_skip = True
        if in_skip:
            continue

        has_price = any(is_price(sp.text) for sp in row)

        if not has_price:
            # Kandidat baris header kolom (di zona harga)
            # Pakai STRONG signal (VISITE/VISIT) ATAU support keywords
            header_spans = [sp for sp in row if sp.x0 >= x_harga_min - 10]
            is_visite_hdr = (
                header_spans and (
                    TRANSPOSED_HEADER_STRONG_RE.search(full)
                    or TRANSPOSED_HEADER_SUPPORT_RE.search(full)
                )
            )
            if is_visite_hdr:
                # Ini baris header visite → akumulasi nama kolom
                for sp in header_spans:
                    if sp.text in JUNK or should_skip(sp.text):
                        continue
                    zi = snap_cx_to_zone(sp.cx, col_zones)
                    if zi is not None:
                        col_name_parts[zi].append(sp.text.strip())
                continue
            # Baris lain tanpa harga → sub-kategori atau skip
            data_rows_buffer.append(("sub_or_skip", row))
        else:
            data_rows_buffer.append(("data", row))

    # Gabungkan nama kolom (multi-baris header)
    col_names: dict[int, str] = {}
    for i, parts in col_name_parts.items():
        if parts:
            col_names[i] = " ".join(parts)
        else:
            col_names[i] = f"KOLOM_{i+1}"

    # ── Step 5: Parse baris data ───────────────────────────────────────────────
    records  = []
    # Buffer kode item: kode sering muncul di baris terpisah sebelum baris kelas
    pending_kode: list[str] = []

    for kind, row in data_rows_buffer:
        texts = [sp.text.strip() for sp in row]
        full  = " ".join(t for t in texts if t).strip()

        if not full or should_skip(full):
            continue

        has_price = any(is_price(sp.text) for sp in row)
        price_sps = [sp for sp in row if is_price(sp.text)]

        # Pisahkan spans per zona
        kode_zone_spans  = [sp for sp in row if sp.x0 < x_kode_max and not is_price(sp.text)]
        kelas_zone_spans = [sp for sp in row
                            if x_kode_max <= sp.x0 < x_harga_min
                            and not is_price(sp.text)]

        # Kode item dari zona kode
        kode_texts = [sp.text.strip() for sp in kode_zone_spans
                      if sp.text.strip() not in JUNK
                      and not should_skip(sp.text)]

        # Kelas kamar dari zona kelas
        kelas_texts = [sp.text.strip() for sp in kelas_zone_spans
                       if sp.text.strip() not in JUNK
                       and not should_skip(sp.text)
                       and not re.match(r"^JENIS\s+", sp.text, re.I)
                       and not re.match(r"^KODE\s+", sp.text, re.I)]

        if not has_price:
            # Baris tanpa harga
            # Bisa berisi kode saja (baris kode di atas baris kelas)
            if kode_texts and not kelas_texts:
                # Akumulasi kode ke buffer
                pending_kode.extend(kode_texts)
            elif kelas_texts:
                # Sub-kategori (PERAWATAN UMUM, dll) — biasanya bold
                if any(sp.bold for sp in row):
                    cur_sub = full
                    pending_kode.clear()
            continue

        # Baris dengan harga
        # Gabungkan kode dari baris ini + pending buffer
        all_kode = pending_kode + kode_texts
        pending_kode = []   # reset buffer setelah dipakai

        # Kelas kamar
        kelas = " ".join(kelas_texts).strip()
        if not kelas:
            # Kadang kelas ada di zona kode (kalau tidak ada kode eksplisit)
            kelas = " ".join(kode_texts).strip()
            all_kode = []

        # Bersihkan kelas: buang kode item yang ikut masuk
        kelas = re.sub(r"\b[A-Z]{1,5}\d{3,}[A-Z0-9]?/?\b", "", kelas).strip(" /")
        kelas = re.sub(r"\s+", " ", kelas).strip()

        if not kelas:
            continue

        # Kode item: gabungkan semua kode yang ditemukan
        kode_gabung = " / ".join(
            c.rstrip("/") for c in all_kode
            if ITEM_CODE_RE.match(c.strip()) or MULTI_CODE_RE.match(c.strip())
        )

        # Parse harga dan snap ke kolom
        for psp in price_sps:
            zi  = snap_cx_to_zone(psp.cx, col_zones)
            if zi is None:
                continue
            val = parse_price(psp.text)
            if val is None:
                continue
            nama_layanan = col_names.get(zi, f"KOLOM_{zi+1}")
            records.append({
                "section":      section,
                "sub_kategori": cur_sub,
                "kode_item":    kode_gabung,
                "nama_layanan": nama_layanan,    # jenis visite
                "kelas_kamar":  kelas,           # kelas kamar
                "tarif":        val,
            })

    return records

# ── Parser utama ───────────────────────────────────────────────────────────────

def parse_pdf(pdf_path: Path) -> list[dict]:
    spans = read_spans(pdf_path)
    if not spans:
        return []

    rows = cluster_rows(spans)

    # Split ke sections
    sections: list[tuple[str, list]] = []
    cur_sec = "TIDAK DIKETAHUI"
    buf: list = []

    for row in rows:
        is_sec = False
        for sp in row:
            t = sp.text.strip()
            if SECTION_HEADER_RE.match(t) and not is_price(t):
                if buf:
                    sections.append((cur_sec, list(buf)))
                cur_sec = normalize_section(t)
                buf = []
                is_sec = True
                break
        if not is_sec:
            buf.append(row)

    if buf:
        sections.append((cur_sec, list(buf)))

    # Regex deteksi transposed dari nama section (safety net lapis ke-2)
    # Hanya section yang namanya mengandung "VISITE" yang bisa jadi transposed
    TRANSPOSED_NAME_RE = re.compile(r"\bVISITE\b", re.IGNORECASE)

    # Parse setiap section
    all_records = []
    for sec_name, sec_rows in sections:
        # Dual-gate: nama section harus mengandung VISITE
        # DAN konten rows harus lolos is_transposed_section()
        name_suggests_transposed = bool(TRANSPOSED_NAME_RE.search(sec_name))
        content_is_transposed    = is_transposed_section(sec_rows)

        if name_suggests_transposed and content_is_transposed:
            recs = parse_transposed_section(sec_rows, sec_name)
        else:
            recs = parse_normal_section(sec_rows, sec_name)
        all_records.extend(recs)

    return all_records

# ── Export Excel ───────────────────────────────────────────────────────────────

def save_excel(records: list[dict], out_path: Path) -> int:
    if not records:
        return 0
    df = pd.DataFrame(records)
    df["tarif"] = pd.to_numeric(df["tarif"], errors="coerce")
    df = df[df["tarif"].notna() & (df["tarif"] > 0)]
    df = df[df["nama_layanan"].str.strip().str.len() > 1]
    df = df.drop_duplicates(
        subset=["section", "kode_item", "nama_layanan", "kelas_kamar"]
    )
    col_order = ["section", "sub_kategori", "kode_item",
                 "nama_layanan", "kelas_kamar", "tarif"]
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
            out  = OUTPUT_DIR / (pdf_path.stem[:80] + ".xlsx")
            n    = save_excel(recs, out)
            cats = len(set(r["section"] for r in recs))
            print(f"{n:,} baris, {cats} section → {out.name}")
            summary.append({"file": pdf_path.name, "baris": n,
                            "section": cats, "status": "ok"})
        except Exception as e:
            import traceback
            print(f"ERROR: {e}")
            traceback.print_exc()
            summary.append({"file": pdf_path.name, "baris": 0,
                            "status": f"error: {e}"})

    pd.DataFrame(summary).to_excel(OUTPUT_DIR / "_summary.xlsx", index=False)
    total = sum(s.get("baris", 0) for s in summary)
    ok    = sum(1 for s in summary if s["status"] == "ok")
    print(f"\nSelesai: {ok}/{len(pdf_files)} berhasil, {total:,} total baris")
    print(f"Output: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
