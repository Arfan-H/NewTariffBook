"""
eka_parser_v9.py
================
Parser Eka Hospital (diuji pada "2026_Eka Hospital Pluit.pdf", 78 hal.) memakai
common/tariff_engine.py.

Perubahan dari v8:
  - v8 hanya menghasilkan ~950 tarif dari PDF Pluit (banyak tabel multi-kelas &
    halaman lanjutan terlewat). v9 membaca semua tabel (≈11.5 rb tarif).
  - Output memakai skema JSON yang sama dengan parser RS lain:
        hospital, file, page, section, sales_item_type, item_code, item_name,
        prices, raw_price_text, remarks
    lalu dikonversi ke Excel lebar (convert_eka_to_xlsx.py) dan format panjang
    (common/normalize_json.py: kategori_harga | nama_layanan | kelas_kamar | tarif).

Pemetaan field dari v8:
  section        = judul halaman ("TARIF LABORATORIUM", "TARIF KAMAR OPERASI", ...)
  sales_item_type= sub kategori (baris grup tebal: "PERAWATAN UMUM", "SEDIAAN LANGSUNG")
  item_code      = KODE ITEM (mis. "L060203E", "S330800129A")
  kolom harga    = label header kelas apa adanya ("RAWAT JALAN", "ODC / STANDARD",
                   "SUITE / PRES. SUITE", "TARIF", ...). Super-header "KELAS PERAWATAN" dibuang.
  Kolom teks "KAMAR OPERASI" (MAJOR/SPECIAL/...) → remarks + akhiran nama " - MAJOR".
  Teks di kolom harga (mis. "9.5% Dari Total Tagihan") → remarks.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
import tariff_engine as te  # noqa: E402

CLASS_RE = re.compile(r"\b(TARIF|RAWAT\s*JALAN|BASIC|ODC|STANDARD|DELUXE|VIP|SUITE|PRES\.?|"
                      r"ICU|PICU|HCU|NICU|ICCU|IMC|ISOLASI|PERINA\w*|NURSERY|KELAS|JALAN|"
                      r"RAWAT|INTENSIVIST|UMUM|SPESIALIS|HARGA|BIAYA)\b", re.I)


def _section_hook(page_no, lines, st):
    # judul halaman = baris "TARIF ..." di kotak judul atas (sebelum TANGGAL TERBIT)
    for ln in lines[:6]:
        t = te._norm(ln.text)
        if ln.cy < 140 and re.match(r"^TARIF\b", t, re.I) and ln.bold:
            return t
    return None


def make_config(pdf_path: Path) -> te.Config:
    return te.Config(
        hospital=pdf_path.stem.replace("2026_", ""),
        class_re=CLASS_RE,
        name_label_re=re.compile(r"^(JENIS\b.*|NAMA\b.*|PELAYANAN|TINDAKAN|DESKRIPSI)$", re.I),
        code_label_re=re.compile(r"^(KODE(\s+ITEM)?|KODE ITEM)$", re.I),
        text_col_re=re.compile(r"^(KAMAR|OPERASI|KAMAR\s+OPERASI|KETERANGAN|GOLONGAN)$", re.I),
        mode="code",
        code_re=re.compile(r"^(?P<code>[A-Z]{1,7}\d{3,}[A-Z0-9]{0,4}/?|[A-Z]{2,4}\d{2})(?=\s|$)"),
        valign="center",  # kode di tengah blok nama, harga di baris terakhir (hal. 51)
        tight=1.45,
        skip_line_res=[
            re.compile(r"^TANGGAL\s+TERBIT", re.I),
            re.compile(r"^\d{1,2}-[A-Za-z]{3}-\d{2,4}\b"),
            re.compile(r"^Ditetapkan oleh", re.I),
            re.compile(r"^dr\.\s", re.I),
            re.compile(r"^Direktur", re.I),
        ],
        stop_res=[re.compile(r"^Catatan\s*:?", re.I)],
        title_min_size=99,
        section_hook=_section_hook,
        drop_header_re=re.compile(r"^KELAS PERAWATAN$", re.I),
        group_needs_bold=True,
        price_rows_are_items=False,
        parent_prefix=False,
    )


def parse_pdf(pdf_path) -> list[dict]:
    pdf_path = Path(pdf_path)
    cfg = make_config(pdf_path)
    # halaman 1 = sampul + daftar isi (bukan tabel tarif)
    cfg.page_filter = lambda pno, lines: not any(
        re.match(r"^(DAFTAR ISI|BUKU TARIF)$", l.text.strip(), re.I) for l in lines[:12])
    items = te.parse_pdf(pdf_path, cfg)
    # kolom KAMAR OPERASI (MINOR/MODERATE/MAJOR/SPECIAL) → akhiran nama (arahan user):
    # "SKINTAG / SKINTAG BAYI" + MINOR → "SKINTAG / SKINTAG BAYI - MINOR". Tindakan yang sama
    # tertulis di 2 kelas kamar operasi (Appendiktomi Per MAJOR vs SPECIAL) jadi terbedakan.
    for it in items:
        m = re.match(r"^KAMAR OPERASI:\s*(.+?)\s*$", it.get("remarks") or "", re.I)
        if m and not it["item_name"].upper().endswith(" - " + m.group(1).upper()):
            it["item_name"] = f"{it['item_name'].rstrip()} - {m.group(1)}"
    return items


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    a = ap.parse_args()
    r = parse_pdf(Path(a.input))
    print(f"{len(r)} item")
    if a.output:
        Path(a.output).write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
