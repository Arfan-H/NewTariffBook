"""
mika_excel_parser.py
====================
Parser buku tarif Mitra Keluarga (MIKA) format EXCEL (22 RS, "Buku Tarif Mitra Keluarga
<kota> 2027.xlsx", banyak sheet per file) → item JSON dengan skema yang sama dengan parser
PDF lain:

    hospital, file, page (= nomor urut sheet), sheet, section, sales_item_type, item_code,
    item_name, prices, raw_price_text, remarks  (+ golongan, specialty untuk penggolongan)

Keputusan user (MIKA Excel):
  - tahun 2027; nama rumah_sakit mengikuti nama di database (lihat RS_NAMES)
  - sheet TERSEMBUNYI dan sheet non-tarif (cover, daftar isi, ketentuan/aturan/peraturan,
    uang muka, perkiraan biaya, fasilitas kamar, surat, catatan, draf "coba"...) dilewati
  - label golongan ditulis apa adanya

Cara kerja (per sheet, berbasis PERAN KOLOM dari baris header):
  - Baris header = baris yang punya kolom NAMA (TINDAKAN / NAMA LAYANAN / KETERANGAN /
    PELAYANAN / DESKRIPSI / UNIT ...) + kolom lain (KODE / SERVICE / GOLONGAN / kelas).
    Baris tepat di bawahnya yang hanya berisi label (mis. "KELAS PERAWATAN" di atas, lalu
    SUITE | EXECUTIVE | ...) digabung sebagai sub-header. Satu sheet bisa punya beberapa tabel.
  - Kolom harga = kolom di kanan kolom nama yang berisi angka/teks tarif. Label kelas = teks
    header apa adanya (mapping kelas dikerjakan pipeline db ready).
  - Sel gabungan (merge) diisi ke semua sel yang ditutupinya (teks tarif selebar beberapa
    kelas berlaku untuk semua kelas itu; "Unit"/kode yang di-merge vertikal berlaku ke bawah).
  - Baris tanpa harga & tanpa golongan (kode berakhiran 000 / tebal / tanpa kode) = judul grup
    → sales_item_type. Judul sheet (di atas header, tanpa "MITRA KELUARGA ... PER ... TAHUN")
    → section.
  - Harga: angka (termasuk teks angka "5500000", "3.500.000", "Rp 150,000"); sel berformat
    persen (0.35) → teks "35%"; teks lain ("40 % DARI JASA DOKTER OPERATOR") → raw_price_text
    (aturan tarif teks: "nama (teks)", tarif 0).
  - Tabel bertarif yang punya kolom golongan (Kamar Operasi | Kecil | ...) tetap TARIF; nama
    diberi akhiran golongan ("Kamar Operasi - Kecil"). Baris golongan tanpa kode di blok
    berkode (Jasa Dokter Operator: Kecil, Sedang 1, ...) mewarisi kode di atasnya; teks
    keterangan di sel kode ("OPRD990001 (Jasa Dokter Operator)") jadi awalan nama.
  - Tabel TANPA kolom harga tetapi ada kolom golongan = daftar penggolongan operasi:
    tiap baris → item {golongan, specialty, prices: {}}. specialty = baris pita di dalam tabel
    (mis. "Bedah Anak") atau judul sheet tanpa kata "PENGGOLONGAN/GOLONGAN OPERASI".
"""
from __future__ import annotations

import json
import re
import sys
import warnings
from pathlib import Path

import openpyxl

warnings.filterwarnings("ignore")

YEAR = 2027

# nama file → nama rumah_sakit di database (arahan user: ikuti nama database)
RS_NAMES = {
    "Bekasi": "Mitra Keluarga Bekasi Barat",
    "Bekasi Timur": "Mitra Keluarga Bekasi Timur",
    "Bina Husada": "Mitra Keluarga Bina Husada",
    "Bintaro": "Mitra Keluarga Bintaro",
    "Cibubur": "Mitra Keluarga Cibubur",
    "Cikarang": "Mitra Keluarga Cikarang",
    "Deltamas": "Rs Mitra Keluarga Deltamas",
    "Depok": "Mitra Keluarga Depok",
    "Gading Serpong": "Mitra Keluarga Gading Serpong",
    "Grand Wisata": "Mitra Keluarga Grand Wisata",
    "Jati Asih": "Rs Mitra Keluarga Jatiasih",
    "Kalideres": "Mitra Keluarga Kalideres",
    "Kelapa Gading": "Mitra Keluarga Kelapa Gading",
    "Kemayoran": "Mitra Keluarga Kemayoran",
    "Kenjeran": "Mitra Keluarga Kenjeran",
    "Pamulang": "Mitra Keluarga Pamulang",
    "Pondok Tjandra": "Mitra Keluarga Pondok Tjandra",
    "Sidoarjo": "Mitra Keluarga Sidoarjo",
    "Slawi": "Mitra Keluarga Slawi",
    "Surabaya": "Mitra Keluarga Surabaya",
    "Tegal": "Mitra Keluarga Tegal",
    "Waru": "Mitra Keluarga Waru",
}

SKIP_SHEET_RE = re.compile(
    r"COVER|DAFTAR\s*ISI|DAFTAR LAMPIRAN|KETENTUAN|ATURAN|PERATURAN|KRITERIA|UANG MUKA|"
    r"PERKIRAAN|^SURAT|PENGANTAR|CATATAN|KENAIKAN|PERSEN|PROSENTASI|^COBA|^SHEET\d+$|"
    r"FASILITAS|NAMA OPERASI", re.I)
# keputusan user: sheet "TARIF PBO ..." (judul dalam: PERKIRAAN BIAYA OPERASI) dibaca sebagai tarif;
# sheet Fasilitas Kamar dibaca hanya untuk RS yang tarif kamarnya tidak ada di sheet lain
PBO_SHEET_RE = re.compile(r"^(TARIF\s+)?PBO\b", re.I)
FASILITAS_RS = {"Bekasi Timur", "Jati Asih"}
SKIP_TITLE_RE = re.compile(r"PERKIRAAN BIAYA|^KETENTUAN|^PERATURAN|FASILITAS (KAMAR|RUANG)|DAFTAR ISI", re.I)
TITLE_NOISE_RE = re.compile(
    r"MITRA KELUARGA|^RS\b|^PER\s*\d|^PER\s+(JAN|1|01)|\bPER\s+\d{1,2}\s+\w+\s+20\d\d|^TAHUN\b|"
    r"^20\d\d$|=DISPIMG|^[A-Z]{3,5}\d{5,8}$|^\*|^#", re.I)

CODE_RE = re.compile(r"^([A-Z]{2,6}\d{4,8}[A-Z0-9]{0,3})\b\s*(.*)$", re.S)
NUM_RE = re.compile(r"^\d{1,3}(?:[.,]\d{3})+$|^\d+$")
DEC_RE = re.compile(r"^\d+[.,]\d{1,2}$")
DASHES = {"", "-", "–", "—", "--"}
GOL_LABEL_RE = re.compile(
    r"^(GOL(ONGAN)?\.?\s*)?(\d{1,2}\s+|[IVX]+\s*[AB]?\s*)?\(?\s*(KECIL|SEDANG|BESAR|KHUSUS|MINOR|MAYOR|MAJOR|"
    r"CANGGIH|SPESIAL|SPECIAL)\b|^GOL(ONGAN)?\.?\s*([IVX]+|\d+)\b|^[MK0-9]\s*\(", re.I)
PRICE_LABEL_RE = re.compile(
    r"KELAS|VIP|SUITE|TARIF|HARGA|\bRJ\b|ODC|EKSEKUTIF|EXECUTIVE|UTAMA|ICU|NICU|PICU|ISOLASI|"
    r"^I{1,3}\b|BIAYA|JUMLAH|RAWAT|UMUM|PRESIDEN|RUANG|PERINA|INT\b|IMC|NINT", re.I)
NOTE_RE = re.compile(r"^(KETERANGAN\s*:|KET\s*:|CATATAN|NOTE|\*|#)", re.I)


def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()


def role_of(text: str) -> str | None:
    t = norm(text).upper().rstrip(" :.*")
    if not t:
        return None
    if re.fullmatch(r"NO\.?|NOMOR|NO URUT", t):
        return "no"
    if re.search(r"\bHIS$", t):
        return "his"
    if re.fullmatch(r"KODE (PENGGOLONGAN|GOLONGAN)( OPERASI)?", t):
        return "golcode"
    if re.match(r"^(GOL(ONGAN)?\.?( OPERASI| TINDAKAN)?|GRADE.*|PENGGOLONGAN( OPERASI)?|JENIS GOLONGAN)$", t):
        return "gol"
    if re.fullmatch(r"KODE( SAP| SERVICE| LAYAN(AN)?| ITEM| BARANG)?|SERVICE CODE|KODE LAYANAN|SERVICE", t):
        return "code"
    if re.match(r"^(TINDAKAN|NAMA\b|KETERANGAN|PELAYANAN|URAIAN|DESKRIPSI|DESCRIPTION|SERVICE DESCRIPTION|"
                r"SHORT TEXT|JENIS\b|RUANG\s+PERAWATAN|KONSULTASI|OPERASI|PEMERIKSAAN|LAYANAN|UNIT|ITEM|"
                r"BARANG|ALAT|PROSEDUR|NAMA$)", t):
        return "name"
    return "label"


def parse_price(v, fmt: str):
    """(angka | None, teks mentah)."""
    if v is None:
        return None, ""
    if isinstance(v, bool):
        return None, str(v)
    if isinstance(v, (int, float)):
        if "%" in (fmt or ""):
            return None, f"{v * 100:g}%"
        if isinstance(v, float) and 0 < v < 1:
            return None, f"{v * 100:g}%"          # persen tanpa format persen (0.35)
        return (int(round(v)) if abs(v - round(v)) < 1e-6 else v), f"{v:g}" if isinstance(v, float) else str(v)
    s = norm(v)
    if s in DASHES:
        return None, s
    s2 = re.sub(r"(?i)^rp\.?\s*", "", s).strip().rstrip(",-").strip()
    if NUM_RE.match(s2):
        return int(re.sub(r"[.,]", "", s2)), s
    if DEC_RE.match(s2):
        return float(s2.replace(",", ".")), s
    return None, s


class Sheet:
    def __init__(self, ws):
        self.ws = ws
        self.merged = {}
        for rng in ws.merged_cells.ranges:
            top = ws.cell(rng.min_row, rng.min_col)
            for r in range(rng.min_row, rng.max_row + 1):
                for c in range(rng.min_col, rng.max_col + 1):
                    if (r, c) != (rng.min_row, rng.min_col):
                        self.merged[(r, c)] = top
        self.max_row, self.max_col = ws.max_row, min(ws.max_column, 40)

    def cell(self, r, c):
        return self.merged.get((r, c)) or self.ws.cell(r, c)

    def val(self, r, c):
        return self.cell(r, c).value

    def row_texts(self, r):
        return {c: self.val(r, c) for c in range(1, self.max_col + 1) if self.val(r, c) not in (None, "")}


GROUP_CODE_RE = re.compile(r"^[A-Z]{3,5}\d{0,3}0{4,}$")


def header_roles(sh: Sheet, r: int):
    """Peran kolom bila baris r adalah header tabel; None bila bukan."""
    # salinan sel gabungan selebar beberapa kolom hanya dipakai bila asalnya judul kolom
    # nama/golongan ("GOLONGAN OPERASI" di-merge 2 kolom); judul grup yang di-merge selebar
    # tabel ("Konvensional Head") bukan header
    cells = {}
    for c, v in sh.row_texts(r).items():
        top = sh.merged.get((r, c))
        if top is None or (top.row == r and role_of(top.value) in ("gol", "name")):
            cells[c] = v
    def _year(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and 2000 <= v <= 2035
    if any((not isinstance(v, str) and not _year(v)) or len(norm(v)) > 80 for v in cells.values()):
        return None
    cells = {c: (str(int(v)) if _year(v) else v) for c, v in cells.items()}
    def _big(v):
        n = parse_price(v, "")[0]
        return n is not None and n > 999 and not (2000 <= n <= 2035)     # tahun di header boleh
    if any(_big(v) for v in cells.values()):
        return None
    if len(cells) == 1:
        # header 2 baris: "KETERANGAN" (merge vertikal) + label kelas di baris bawahnya
        (c0, v0), = cells.items()
        nxt = {c: v for c, v in (sh.row_texts(r + 1) if r + 1 <= sh.max_row else {}).items()
               if (r + 1, c) not in sh.merged}
        if role_of(v0) == "name" and len(nxt) >= 2 and all(
                c > c0 and isinstance(v, str) and role_of(v) == "label" and parse_price(v, "")[0] is None
                for c, v in nxt.items()):
            return {c0: "name"}
        return None
    if len(cells) < 2:
        return None
    # header yang sekaligus baris grup berkode ("UMUB000000 | Barang Umum | TARIF (Rp)")
    roles = {c: ("code" if GROUP_CODE_RE.match(norm(v)) else role_of(v)) for c, v in cells.items()}
    if any(CODE_RE.match(norm(v)) and not GROUP_CODE_RE.match(norm(v)) for v in cells.values()):
        return None
    if any(GROUP_CODE_RE.match(norm(v)) for v in cells.values()) and (len(cells) < 3 or not any(
            role_of(v) == "label" and PRICE_LABEL_RE.search(norm(v)) for v in cells.values())):
        return None                                      # baris grup berkode, bukan header
    codes = sorted(c for c, ro in roles.items() if ro == "code")
    if "name" not in roles.values() and len(codes) >= 2:
        roles[codes[1]] = "name"                         # "KODE SERVICE | SERVICE"
    gols = sorted(c for c, ro in roles.items() if ro == "gol")
    if len(gols) >= 2:                                   # "GOLONGAN OPERASI" di-merge 2 kolom
        roles[gols[0]] = "golcode"
    if "name" not in roles.values() and "code" in roles.values():
        # kolom nama berjudul bebas ("SEWA ALAT EKSTERNAL"): kolom label pertama di kanan
        # kolom kode yang isinya teks (bukan angka) di beberapa baris berikutnya
        cc = min(c for c, ro in roles.items() if ro == "code")
        for c in sorted(c for c, ro in roles.items() if ro == "label" and c > cc):
            below = [sh.val(rr, c) for rr in range(r + 1, min(sh.max_row, r + 12) + 1)]
            below = [v for v in below if v not in (None, "")]
            if below and sum(1 for v in below if parse_price(v, "")[0] is None) * 2 > len(below):
                roles[c] = "name"
            break
    n_price = sum(1 for c, ro in roles.items() if ro == "label" and PRICE_LABEL_RE.search(norm(cells[c])))
    if "name" not in roles.values():
        # tanpa kolom nama: nama ada di kolom KODE (Bintaro "GOL. I ( KECIL )") atau di kolom
        # golongan (Kenjeran "Grade", Kalideres "GOLONGAN OPERASI"), dengan >=2 kolom kelas
        if n_price < 2 or not ({"code", "gol"} & set(roles.values())):
            return None
        roles["_noname"] = True
    if not ({"code", "gol", "label"} & set(roles.values())):
        return None
    return roles


def split_segments(roles: dict) -> list:
    """Tabel berdampingan dalam satu baris header (Waru "Homecare": NO|KODE|NAMA|TARIF ||
    NO|KODE|NAMA|TARIF; Deltamas "GIGI": ...|TARIF TINDAKAN || KODE SAP|KETERANGAN|TARIF SEWA ALAT)
    → daftar (roles, kolom_akhir). Dipecah di kolom NO/KODE yang muncul setelah kolom harga."""
    noname = roles.get("_noname")
    items = sorted((c, ro) for c, ro in roles.items() if c != "_noname")
    segs, cur, seen_label = [], {}, False
    for c, ro in items:
        if ro in ("no", "code") and seen_label and any(x == "name" for x in cur.values()):
            segs.append(cur)
            cur, seen_label = {}, False
        cur[c] = ro
        if ro == "label":
            seen_label = True
    segs.append(cur)
    out = []
    for i, seg in enumerate(segs):
        hi = min(segs[i + 1]) - 1 if i + 1 < len(segs) else 10 ** 6
        if noname:
            seg["_noname"] = True
        out.append((seg, hi))
    return out


def build_columns(sh: Sheet, r: int, roles: dict, hi: int = 10 ** 6):
    """Kolom per peran + label kolom harga (dengan sub-header di baris r+1); hanya kolom <= hi."""
    cols = {"code": None, "name": None, "gol": None, "golcode": None}
    labels = {}
    noname = roles.pop("_noname", False)
    for c, role in sorted(roles.items()):
        if role in cols and cols[role] is None:
            cols[role] = c
        elif role == "code" and cols["code"] is not None and cols["name"] is None:
            cols["name"] = c                                  # "KODE SERVICE | SERVICE"
        elif role == "label":
            labels[c] = norm(sh.val(r, c))
    if cols["name"] is None:
        if not noname:
            return None
        # nama di kolom kode / golongan; kolom harga mulai di kanannya
        cols["name"] = cols["gol"] or cols["code"]
    # sub-header (r+1): hanya label teks pendek di kolom kanan kolom nama
    sub = {c: v for c, v in (sh.row_texts(r + 1) if r + 1 <= sh.max_row else {}).items()
           if (r + 1, c) not in sh.merged and c <= hi}
    used_sub = False
    base_of = {c: (labels.get(c) or (norm(sh.merged[(r, c)].value) if (r, c) in sh.merged else ""))
               for c in sub}
    if sub and all(CODE_RE.match(norm(v)) for v in sub.values() if isinstance(v, str)) \
            and all(isinstance(v, str) for v in sub.values()) and all(c > cols["name"] for c in sub):
        used_sub = True          # baris kode komponen di bawah judul kolom (KMBF990001 ...) → dilewati
    elif len(sub) >= 2 and all(isinstance(v, str) and len(norm(v)) <= 60 and parse_price(v, "")[0] is None
                               for v in sub.values()) and all(c > cols["name"] for c in sub) \
            and not any(CODE_RE.match(norm(v)) for v in sub.values()):
        for c, v in sub.items():
            if roles.get(c) in (None, "label"):
                if role_of(v) == "code" and cols["code"] is None:
                    cols["code"] = c                 # "DOKTER UMUM" → KODE SAP | TARIF
                    labels.pop(c, None)
                    continue
                base = base_of.get(c, "")
                if base and re.match(r"^(TARIF|HARGA)\b", norm(v), re.I):
                    labels[c] = base                 # "DOKTER UMUM" + "TARIF" → "DOKTER UMUM"
                else:
                    labels[c] = norm(v) if not base or re.search(r"KELAS|TARIF|PERAWATAN", base, re.I) \
                        else f"{base} {norm(v)}"
        used_sub = True
    # label header yang menutup beberapa kolom (merge) → kolom di bawahnya
    for c in range(cols["name"] + 1, min(sh.max_col, hi) + 1):
        if c not in labels and roles.get(c) is None and c != cols["code"]:
            top = sh.merged.get((r, c))
            if top is not None and isinstance(top.value, str) and role_of(top.value) == "label":
                labels[c] = norm(top.value)
    labels = {c: l for c, l in labels.items() if cols["name"] < c <= hi and c != cols["code"]}
    # blok kolom harga harus bersambung dari kolom nama: >=2 kolom tanpa judul = akhir tabel
    # (di kanannya tabel pembanding RS lain / tahun lalu, mis. Bina Husada "DEPOK SUITE")
    keep, gap = {}, 0
    for c in range(cols["name"] + 1, min(sh.max_col, hi) + 1):
        if c in labels:
            keep[c], gap = labels[c], 0
        elif roles.get(c) in ("gol", "golcode", "code", "no", "his"):
            gap = 0
        else:
            gap += 1
            if gap >= 2 and keep:
                break
    labels = keep
    # label kelas kembar dalam satu tabel → beri penanda agar tidak saling menimpa
    seen = {}
    for c in sorted(labels):
        k = labels[c].upper()
        seen[k] = seen.get(k, 0) + 1
        if seen[k] > 1:
            labels[c] = f"{labels[c]} ({seen[k]})"
    # kolom label tanpa angka di tabelnya dan judulnya bukan kelas/tarif = kolom catatan
    # ("PERUBAHAN", "SATUAN", "KETERANGAN TAMBAHAN"), bukan kolom harga
    start = r + 2 if used_sub else r + 1
    for c in list(labels):
        if PRICE_LABEL_RE.search(labels[c]):
            continue
        has_num = False
        for rr in range(start, min(sh.max_row, start + 400) + 1):
            if rr > start and header_roles(sh, rr):
                break
            num = parse_price(sh.val(rr, c), sh.cell(rr, c).number_format)[0]
            if num is not None and num >= 1000:
                has_num = True
                break
        if not has_num:
            del labels[c]
    return cols, labels, start


def clean_title(t: str) -> str:
    lines = [norm(x) for x in str(t).split("\n") if norm(x)]
    # "TARIF KAMAR PERAWATAN MITRA KELUARGA BINA HUSADA" → judulnya tetap diambil
    lines = [re.sub(r"\s+(MITRA KELUARGA|RS MITRA)\b.*$", "", x, flags=re.I) for x in lines]
    lines = [re.sub(r"\s+(TAHUN\s+)?20\d\d$", "", x) for x in lines]        # "Poli Anak 2027"
    lines = [x for x in lines if not TITLE_NOISE_RE.search(x) and len(re.findall(r"[A-Za-z]", x)) >= 3
             and not re.fullmatch(r"(BUKU\s+|DAFTAR\s+)?(TARIF|HARGA)(\s+(RS|RUMAH SAKIT))?", x, re.I)]
    return " ".join(lines)


def specialty_of(text: str) -> str:
    t = norm(text).upper()
    t = re.sub(r"^(TARIF\s+)?(TINDAKAN\s+)?(PENGGOLONGAN|GOLONGAN|GOL\.?)\s+(OPERASI|OP\.?|PROSEDUR|PROS\.?)?\s*", "", t)
    t = re.sub(r"^(PROSEDUR|PROS\.?|PROC)\s+", "", t)
    t = re.sub(r"^OPERASI\s+(GRADE\s+\d+\s*(\([^)]*\))?|MINOR)\s*", "", t)
    t = re.sub(r"^(TARIF\s+)?TINDAKAN\s+", "", t)               # "TINDAKAN ESWL" → "ESWL"
    t = re.sub(r"\s+DI\s+RUANG\s+OPERASI$", "", t)   # Depok "Operasi Grade 1 (Kecil) Bedah Ortopedi"
    t = re.sub(r"\s*(MITRA KELUARGA.*|PER\s+\d.*|TAHUN.*|20\d\d)$", "", t)
    return t.strip(" -:") or norm(text).upper()


def parse_rincian(sh: Sheet, hr: int, ws_title, sheet_no, hospital, filename, section) -> list:
    """Sheet rincian paket ("RINCIAN TARIF PHACOEMULSIFIKASI | TARIF"): tiap paket (kode +
    nama paket, sel di-merge) terdiri dari beberapa komponen berkode dengan tarifnya →
    item "<paket> - <komponen>", kode = kode komponen."""
    hdr = sh.row_texts(hr)
    pc = max(c for c, v in hdr.items() if re.search(r"TARIF|HARGA", str(v), re.I))
    data = [r for r in range(hr + 1, sh.max_row + 1) if parse_price(sh.val(r, pc), "")[0] is not None]
    kinds = {}
    for c in range(1, pc):
        vals = [norm(sh.val(r, c)) for r in data if norm(sh.val(r, c))]
        if vals:
            kinds[c] = "code" if sum(1 for v in vals if CODE_RE.match(v)) * 2 > len(vals) else "text"
    codes = [c for c, k in sorted(kinds.items()) if k == "code"]
    texts = [c for c, k in sorted(kinds.items()) if k == "text"]
    if len(codes) < 2 or len(texts) < 2:
        return []
    lab = norm(hdr[pc])
    out = []
    for r in data:
        pkg, comp = norm(sh.val(r, texts[-1])), norm(sh.val(r, texts[0]))
        num, txt = parse_price(sh.val(r, pc), sh.cell(r, pc).number_format)
        out.append(dict(hospital=hospital, file=filename, page=sheet_no, sheet=ws_title, section=section,
                        sales_item_type=pkg, item_code=norm(sh.val(r, codes[1])),
                        item_name=f"{pkg} - {comp}" if pkg else comp, prices={lab: num},
                        raw_price_text={lab: txt}, remarks=f"paket {norm(sh.val(r, codes[0]))}"))
    return out


def _rowclass(sh: Sheet, b) -> None:
    """Kolom "KELAS" yang isinya nama kelas per baris (KONSULTASI DAN VISIT: KODE | NAMA | KELAS |
    HARGA, satu baris per kelas) → kolom rowclass, bukan kolom harga."""
    cols, labels, nxt = b
    if len(labels) < 2:
        return
    for c, lab in list(labels.items()):
        if not re.fullmatch(r"KELAS( KAMAR| PERAWATAN| RAWAT)?", norm(lab).upper()):
            continue
        below = [sh.val(rr, c) for rr in range(nxt, min(sh.max_row, nxt + 15) + 1)]
        below = [v for v in below if v not in (None, "")]
        if below and all(isinstance(v, str) and parse_price(v, "")[0] is None for v in below):
            cols["rowclass"] = c
            del labels[c]
            return


BAND_SKIP_RE = re.compile(r"PENGGOLONGAN|GOLONGAN|TARIF|TAHUN|MITRA KELUARGA|^PER\s+\d|^\*|BERLAKU", re.I)


def _band_above(sh: Sheet, r: int) -> str:
    """Judul spesialis tepat di atas header daftar penggolongan (Kenjeran: "OBSGYN" lalu
    "No. | Service | Short Text | Golongan")."""
    for rr in range(r - 1, max(0, r - 3), -1):
        txt = {c: v for c, v in sh.row_texts(rr).items() if (rr, c) not in sh.merged}
        if not txt:
            continue
        if len(txt) != 1:
            return ""
        v = norm(next(iter(txt.values())))
        if isinstance(next(iter(txt.values())), str) and re.search(r"[A-Za-z]", v) and len(v) <= 60 \
                and not BAND_SKIP_RE.search(v) and not CODE_RE.match(v):
            return v
        return ""
    return ""


def parse_sheet(sh: Sheet, ws_title: str, sheet_no: int, hospital: str, filename: str, log: list) -> list:
    items = []
    for rr in range(1, min(sh.max_row, 30) + 1):
        if any(isinstance(v, str) and re.match(r"RINCIAN TARIF", norm(v), re.I) for v in sh.row_texts(rr).values()):
            titles = [clean_title(v) for x in range(1, rr) for v in sh.row_texts(x).values() if isinstance(v, str)]
            titles = [t for t in titles if t]
            got = parse_rincian(sh, rr, ws_title, sheet_no, hospital, filename, titles[0] if titles else ws_title)
            if got:
                return got
    title_rows = []
    r = 1
    tables: list = []                 # [{cols, labels, group, band, last_code, ...}]
    section = ""
    while r <= sh.max_row:
        roles = header_roles(sh, r)
        if roles:
            built = []
            next_r = r + 1
            for seg, hi in split_segments(roles):
                b = build_columns(sh, r, dict(seg), hi)
                if b:
                    _rowclass(sh, b)
                    built.append(b)
                    next_r = max(next_r, b[2])
            if built:
                fresh = [b for b in built if b[1] or b[0]["gol"] or b[0]["golcode"]]
                if not fresh:
                    # header ulangan "KODE SAP | KETERANGAN" di tengah tabel → lanjutan tabel sebelumnya
                    if tables and tables[0]["labels"]:
                        tables[0]["cols"] = dict(tables[0]["cols"], code=built[0][0]["code"],
                                                 name=built[0][0]["name"])
                    r = next_r
                    continue
                if not section:
                    titles = [clean_title(v) for rr in title_rows for v in sh.row_texts(rr).values()
                              if isinstance(v, str)]
                    titles = [t for t in titles if t and not CODE_RE.match(t)]
                    while len(titles) > 1 and re.search(r"(\bDAN|&|,|-)$", titles[0], re.I):
                        titles[:2] = [f"{titles[0]} {titles[1]}"]   # judul terpotong 2 baris (Cibubur)
                    section = titles[0] if titles else re.sub(r"^[\dA-Z]{0,3}\.\s*|^\d+\s*", "", ws_title).strip()
                    if PBO_SHEET_RE.search(ws_title):
                        section = ws_title                  # kategori = nama sheet (lebih jelas)
                    elif SKIP_TITLE_RE.search(section):
                        log.append(f"{ws_title}: dilewati (judul '{section}')")
                        return []
                band0 = _band_above(sh, r)
                tables = [dict(cols=b[0], labels=b[1], group="", band="" if b[1] else band0,
                               last_code="", last_code_desc="",
                               last_gol="", notes=False, last_item=None) for b in fresh]
                r = next_r
                continue
        if not tables:
            if sh.row_texts(r):
                title_rows.append(r)
            r += 1
            continue
        for t in tables:
            _feed_row(sh, r, t, items, section, ws_title, sheet_no, hospital, filename, log)
        r += 1
    if not tables and any(isinstance(v, (int, float)) and v > 999
                          for rr in range(1, sh.max_row + 1) for v in sh.row_texts(rr).values()):
        log.append(f"{ws_title}: TIDAK TERBACA (tidak ada baris header tabel), sheet berisi angka")
    return items


def _feed_row(sh, r, t, items, section, ws_title, sheet_no, hospital, filename, log):
    """Satu baris data untuk satu tabel (t = status tabel: kolom, label, grup, kode terakhir ...)."""
    cols, labels = t["cols"], t["labels"]
    lo = min([c for c in cols.values() if c] + list(labels))
    hi = max([c for c in cols.values() if c] + list(labels))
    rowvals = {c: v for c, v in sh.row_texts(r).items() if lo <= c <= hi}
    if not rowvals:
        return
    top = sh.merged.get((r, cols["name"]))
    if top is not None and top.row == r and top.column < cols["name"] and isinstance(top.value, str) \
            and not CODE_RE.match(norm(top.value)) and not any(
                parse_price(sh.val(r, c), "")[0] for c in labels if (r, c) not in sh.merged):
        # judul grup di-merge dari kolom NO/KODE melewati kolom nama ("Tarif Honor", "TARIF KAMAR
        # BERSALIN" di A:I) → grup, bukan item
        if not NOTE_RE.match(norm(top.value)):
            if labels:
                t["group"], t["last_code"], t["last_code_desc"] = norm(top.value), "", ""
            else:                                        # daftar penggolongan: pita spesialis
                t["band"], t["last_gol"] = norm(top.value), ""
        return
    code_raw = norm(sh.val(r, cols["code"])) if cols["code"] else ""
    name = norm(sh.val(r, cols["name"]))
    gol = norm(sh.val(r, cols["gol"])) if cols["gol"] else ""
    name_is_gol = bool(cols["gol"]) and cols["name"] == cols["gol"]
    if name_is_gol:
        gol = ""                          # label golongan = nama baris (tabel tanpa kolom nama)
    if not gol and cols["golcode"] and not name_is_gol:
        gol = norm(sh.val(r, cols["golcode"]))
    m = CODE_RE.match(code_raw)
    code, code_desc = (m.group(1), norm(m.group(2)).strip("() ")) if m else ("", "")
    prices, raw = {}, {}
    first_price_col = min(labels) if labels else 0
    for c, lab in labels.items():
        top = sh.merged.get((r, c))
        if top is not None and top.column < first_price_col:
            continue                     # judul grup yang di-merge selebar tabel, bukan tarif
        cell = sh.cell(r, c)
        num, txt = parse_price(cell.value, cell.number_format)
        if num is not None and num < 1000:
            span = sum(1 for cc in labels if cc == cell.column or sh.merged.get((r, cc)) is cell)
            if span >= 3:
                continue                 # angka kecil di-merge selebar kolom kelas (jumlah fraksi
                                         # "10" di Paket Radioterapi), bukan tarif
        if num is not None or txt not in DASHES:
            prices[lab] = num
            raw[lab] = txt
        elif txt:
            prices[lab], raw[lab] = None, txt
    has_price = any(v is not None for v in prices.values()) or \
        any(x not in DASHES for x in raw.values())
    if prices and not any(v is not None for v in prices.values()) and all(
            not x or x in DASHES or norm(x).upper() == norm(k).upper() or
            (PRICE_LABEL_RE.search(x) and not re.search(r"\d", x)) for k, x in raw.items()) and \
            any(x and x not in DASHES for x in raw.values()):
        return                                           # header ulangan (sel harga = label kelas)
    kls = norm(sh.val(r, cols["rowclass"])) if cols.get("rowclass") and \
        (r, cols["rowclass"]) not in sh.merged else ""     # sel gabungan nama+kelas = bukan kelas
    if kls and has_price:
        one = len(prices) == 1
        prices = {(kls if one else f"{kls} - {k}"): v for k, v in prices.items()}
        raw = {(kls if one else f"{kls} - {k}"): v for k, v in raw.items()}
        def _cont(col):                                  # kosong / salinan merge vertikal dari atas
            if not col:
                return True
            tp = sh.merged.get((r, col))
            return sh.val(r, col) in (None, "") or (tp is not None and tp.row < r)
        if _cont(cols["name"]) and _cont(cols["code"]) and t.get("last_item") is not None:
            t["last_item"]["prices"].update(prices)          # baris kelas berikutnya dari item di atas
            t["last_item"]["raw_price_text"].update(raw)
            return
    first_text = name or (code_raw if not code else "")
    if not first_text and not code:
        # judul grup di kolom lain di kiri kolom harga ("SEWA KAMAR OPERASI" di kolom kode golongan)
        first_text = next((norm(v) for c, v in sorted(rowvals.items())
                           if c < (first_price_col or 10 ** 6) and isinstance(v, str) and norm(v)), "")
    if not first_text and not code and not has_price:
        return
    if NOTE_RE.match(first_text) or (not has_price and not code and len(first_text) > 150):
        t["notes"] = True
        return
    if t["notes"] and not has_price and not code:
        return
    t["notes"] = False
    if name and not code and not re.search(r"[A-Za-z]", name):
        return                                           # angka coretan di luar tabel
    if labels and not name and not code and not gol:
        nums = any(v is not None for v in prices.values())
        texts = {x for x in raw.values() if x and x not in DASHES}
        if not nums:
            if len(texts) == 1:
                tx = next(iter(texts))
                if not re.match(r"^[-*•(]", tx) and len(tx) <= 80 and not re.search(r"\d|%", tx):
                    t["group"] = tx                       # judul grup ditulis di kolom kelas pertama
                    t["last_code"], t["last_code_desc"] = "", ""
            elif not texts and first_text and len(first_text) <= 80:
                t["group"] = first_text                   # judul grup di kolom kode ("HONOR DOKTER OPERATOR")
                t["last_code"], t["last_code_desc"] = "", ""
            return                                       # catatan / sisa teks di kolom harga
    bold = bool(sh.cell(r, cols["name"]).font.b) or (cols["code"] and bool(sh.cell(r, cols["code"]).font.b))

    if labels:
        if not has_price:
            if gol and (name or code):
                pass                                     # item golongan bertarif kosong → di bawah
            elif not code or code.endswith("000") or bold or (code and not name):
                t["group"] = first_text if not code else (name or code_desc or t["group"])
                t["last_code"], t["last_code_desc"] = (code, code_desc) if code else ("", "")
                return
        if not code and t["last_code"] and GOL_LABEL_RE.match(name or gol or ""):
            code, code_desc = t["last_code"], t["last_code_desc"]   # blok golongan berkode di atasnya
        if code:
            t["last_code"], t["last_code_desc"] = code, code_desc
        nm = name or code_desc or (first_text if not code else "") or t["group"] or code
        if re.fullmatch(r"(SUB\s*)?TOTAL", nm, re.I) and t["group"]:
            nm = f"{t['group']} - {nm}"                    # baris TOTAL paket → "<paket> - Total"
        if code_desc and name and GOL_LABEL_RE.match(name) and code_desc.lower() not in name.lower():
            nm = f"{code_desc} - {name}"
        if gol:
            nm = f"{nm} - {gol}"
        items.append(dict(hospital=hospital, file=filename, page=sheet_no, sheet=ws_title,
                          section=section, sales_item_type=t["group"].strip(" :"), item_code=code, item_name=nm,
                          prices=prices, raw_price_text=raw, remarks=""))
        t["last_item"] = items[-1]
        return
    # daftar penggolongan (tanpa harga)
    if not gol and name and (not code_raw or code.endswith("0000") or (bold and not code)):
        t["band"] = name                                    # pita spesialis ("Bedah Anak")
        t["last_gol"] = ""
        return
    if not name and not gol and code_raw and not code and re.search(r"[a-z]", code_raw) and \
            len(code_raw) <= 60:
        t["band"], t["last_gol"] = code_raw, ""             # "Bedah Anak" di kolom kode (Surabaya)
        return
    if not name:
        return
    if not gol and t["last_gol"]:
        gol = t["last_gol"]                                 # label golongan hanya di baris pertama blok
    if not gol:
        log.append(f"{ws_title} baris {r}: '{name}' tanpa golongan, dilewati")
        return
    t["last_gol"] = gol
    spec = specialty_of(t["band"] or section or ws_title)
    items.append(dict(hospital=hospital, file=filename, page=sheet_no, sheet=ws_title,
                      section="PENGGOLONGAN OPERASI", sales_item_type=spec, specialty=spec,
                      item_code=code or (code_raw if re.fullmatch(r"[A-Z]{3,6}\d*", code_raw) else ""),
                      item_name=name, prices={}, raw_price_text={},
                      remarks="", golongan=gol))


def rs_key(path: Path) -> str:
    stem = re.sub(r"\s*20\d\d$", "", path.stem.replace("Buku Tarif Mitra Keluarga", "").strip())
    return stem.strip()


# kolom komponen biaya (bukan kelas kamar) → akhiran nama, kelas UMUM/NON-KELAS (keputusan user)
COMPONENT_RE = re.compile(
    r"^(JASA\s+)?(DOKTER|DR\.?)\b|KAMAR OPERASI|KAMAR BERSALIN|^SEWA\b|^RUANG VK$|^POLI$|^TOTAL$|"
    r"^TARIF\s+(TOTAL|TINDAKAN|SEWA ALAT|GIGI|GIGM)$|^OPT DAN ANESTESI|^PERINCIAN\b|^MAX\.? BIAYA", re.I)
MAIN_PRICE_RE = re.compile(r"^(TARIF|HARGA)(\s*\(RP\.?\))?$|^TARIF PAKET$", re.I)


def _comp_label(lab: str) -> str:
    x = re.sub(r"\s*\(RP\.?\)", "", norm(lab).strip(" *"), flags=re.I)
    x = re.sub(r"^TARIF\s+(?=TOTAL|TINDAKAN|SEWA ALAT)", "", x, flags=re.I)   # Deltamas GIGI
    return re.sub(r"^PERINCIAN\s+", "", x, flags=re.I).strip()


def split_components(it: dict) -> list[dict]:
    """Kolom DOKTER OBSGYN / SEWA VK / KAMAR OPERASI / TOTAL / ... → item '<nama> - <komponen>'
    bertarif tunggal; kolom kelas asli & kolom TARIF utama tetap di item asal."""
    labs = list(it["prices"])
    comps = [k for k in labs if COMPONENT_RE.search(norm(k).strip(" *"))]
    if not comps:
        return [it]
    out = []
    keep = {k: v for k, v in it["prices"].items() if k not in comps}
    if keep:
        base = dict(it, prices={("TARIF" if MAIN_PRICE_RE.match(norm(k)) else k): v for k, v in keep.items()},
                    raw_price_text={("TARIF" if MAIN_PRICE_RE.match(norm(k)) else k): v
                                    for k, v in it["raw_price_text"].items() if k in keep})
        out.append(base)
    for k in comps:
        if it["prices"].get(k) is None and it["raw_price_text"].get(k, "") in ("", *DASHES):
            continue
        lab = _comp_label(k)
        nm = it["item_name"]
        if not (len(lab.split()) >= 2 and lab.lower() in nm.lower()):   # "Sewa Alat Premedikasi"
            nm = f"{nm} - {lab}"
        out.append(dict(it, item_name=nm,
                        prices={"TARIF": it["prices"][k]},
                        raw_price_text={"TARIF": it["raw_price_text"].get(k, "")}))
    return out


def parse_fasilitas(sh: Sheet, ws_title: str, sheet_no: int, hospital: str, filename: str) -> list:
    """Sheet Fasilitas Kamar: KODE | JENIS KAMAR | TARIF | FASILITAS (daftar fasilitas dibuang)."""
    for hr in range(1, min(sh.max_row, 30) + 1):
        row = {c: norm(v).upper() for c, v in sh.row_texts(hr).items() if isinstance(v, str)
               and (hr, c) not in sh.merged}
        cn = next((c for c, v in row.items() if "JENIS KAMAR" in v), None)
        cp = next((c for c, v in row.items() if re.fullmatch(r"TARIF|HARGA", v)), None)
        if cn and cp:
            break
    else:
        return []
    cc = next((c for c, v in row.items() if v in ("KODE", "SERVICE", "KODE SERVICE", "KODE SAP")), None)
    titles = [clean_title(v) for r in range(1, hr) for v in sh.row_texts(r).values() if isinstance(v, str)]
    section = next((t for t in titles if t), ws_title)
    items, seen = [], set()
    for r in range(hr + 1, sh.max_row + 1):
        name = norm(sh.val(r, cn))
        num, txt = parse_price(sh.val(r, cp), sh.cell(r, cp).number_format)
        if not name or num is None:
            continue
        code = norm(sh.val(r, cc)) if cc else ""
        key = (code, name, num)
        if key in seen:
            continue                                     # sel gabungan vertikal / baris fasilitas
        seen.add(key)
        items.append(dict(hospital=hospital, file=filename, page=sheet_no, sheet=ws_title,
                          section=section, sales_item_type="", item_code=code if CODE_RE.match(code) else "",
                          item_name=name, prices={"TARIF": num}, raw_price_text={"TARIF": txt}, remarks=""))
    return items


def parse_workbook(path: Path) -> tuple[list[dict], list[str]]:
    key = rs_key(path)
    hospital = RS_NAMES.get(key, f"Mitra Keluarga {key}")
    wb = openpyxl.load_workbook(path, data_only=True)
    items, log = [], []
    for i, ws in enumerate(wb.worksheets, start=1):
        if ws.sheet_state != "visible":
            log.append(f"{ws.title}: dilewati (sheet tersembunyi)")
            continue
        if re.search(r"FASILITAS", ws.title, re.I) and key in FASILITAS_RS:
            got = parse_fasilitas(Sheet(ws), ws.title.strip(), i, hospital, path.name)
            log.append(f"{ws.title}: dibaca hanya tarif kamar ({len(got)} item; daftar fasilitas dibuang)")
            items += got
            continue
        if SKIP_SHEET_RE.search(ws.title.strip()):
            log.append(f"{ws.title}: dilewati (bukan tabel tarif)")
            continue
        got = parse_sheet(Sheet(ws), ws.title.strip(), i, hospital, path.name, log)
        if PBO_SHEET_RE.search(ws.title.strip()):
            for it in got:                              # "<sub header> - <item>", kategori = sheet
                grp, nm = it["sales_item_type"], it["item_name"]
                if grp and grp.lower() != nm.lower():
                    it["item_name"] = f"{grp} - {nm}"
                it["sales_item_type"] = ""
        got = [x for it in got for x in split_components(it)]
        if not got and not any(l.startswith(ws.title.strip()) for l in log):
            log.append(f"{ws.title}: 0 item")
        items += got
    return items, log


if __name__ == "__main__":
    for p in sys.argv[1:]:
        its, lg = parse_workbook(Path(p))
        print(p, len(its), "item")
        for l in lg:
            print("  ", l)
        if "--json" in sys.argv:
            print(json.dumps(its[:5], ensure_ascii=False, indent=1))
