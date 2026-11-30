"""
premier_jatinegara_parserv1.py
==============================
Parser untuk PDF "Buku Tarif RS Premier Jatinegara 2026" (191 hal., dokumen desain,
header tabel teks putih di pita gelap). Memakai common/tariff_engine.py.

Skema output sama dengan rspi_bintaro_parserv1.py / siloam_parserv26.py:
    hospital, file, page, section, item_code, item_name, sales_item_type,
    prices, raw_price_text, remarks

KEPUTUSAN DESAIN (mengikuti rspi_bintaro_parserv1.py)
-----------------------------------------------------
1. hospital = "RS Premier Jatinegara".
2. section  = bab induk dari halaman pembatas bab ("TARIF RAWAT JALAN", "TARIF IGD",
   "TARIF LABORATORIUM", ...), yaitu halaman berisi "R S  P R E M I E R  J A T I N E G A R A".
3. sales_item_type = baris grup bold terakhir di dalam tabel (mis. "CHEMISTRY (LANJUTAN)",
   "TINDAKAN DOKTER ANESTESI"); bila tidak ada → judul halaman/tabel
   (mis. "KLINIK SPESIALIS NEUROLOGI", "PEMERIKSAAN LABORATORIUM").
4. item_code = nomor urut kolom NO (PDF ini tidak punya kode item).
5. Kolom harga = label header PDF apa adanya ("TARIF (Rp)", "Premier / Suite",
   "Kelas II / ODC", "Rawat Jalan", ...).
6. Nama bertingkat (word-wrap di bawah nomor) disambung spasi (harga di baris pertama).
7. "Catatan:" di bawah tabel, blok "Ditetapkan oleh", footer "Buku Tarif ... Hal. x / 191"
   diabaikan. Halaman penggolongan (tanpa kolom harga) dilewati.
8. page = nomor halaman fisik PDF.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
import tariff_engine as te  # noqa: E402

CLASS_RE = re.compile(r"\b(TARIF|Premier|Suite|Kelas|Rawat\s*Jalan|ODC|RJ|VIP|ICU|HCU|NICU|UMUM|PERUSAHAAN|JUMLAH|Inap|"
                      r"PICU|Harga|Biaya)\b", re.I)

CHAPTER_MARK = re.compile(r"^R\s?S\s+P\s?R\s?E\s?M", re.I)


def _section_hook(page_no, lines, st):
    # halaman pembatas bab: "R S P R E M I E R ..." lalu nama bab
    for k, ln in enumerate(lines[:4]):
        if CHAPTER_MARK.match(ln.text.replace("  ", " ")):
            rest = [l.text.strip() for l in lines[k + 1:k + 4]
                    if not re.search(r"Buku Tarif|Hal\.", l.text)]
            if rest:
                st.table_title = ""
                st.group = ""
                return te._norm(" ".join(rest))
    return None


FRONT_MATTER = re.compile(r"^(Kata Sambutan|Cara Menggunakan|Panduan Cepat|Indeks Layanan|"
                          r"A\. Informasi Umum Tarif|Daftar Isi|Kontak Corporate)", re.I)


def _page_filter(page_no, lines):
    # halaman depan (sambutan, panduan, indeks, daftar isi) & kontak bukan tabel tarif
    return not any(FRONT_MATTER.match(l.text.strip()) for l in lines[:3])


def make_config(pdf_path: Path) -> te.Config:
    cfg = te.Config(
        hospital="RS Premier Jatinegara",
        class_re=CLASS_RE,
        name_label_re=re.compile(r"^(PELAYANAN|JENIS\b.*|NAMA\b.*|DESKRIPSI|TINDAKAN|"
                                 r"LAYANAN|ITEM|URAIAN|PEMERIKSAAN|NAMA PEMERIKSAAN)$", re.I),
        seq_label_re=re.compile(r"^(NO\.?|No\.?)$"),
        text_col_re=re.compile(r"^(KETERANGAN|SATUAN|Keterangan)$", re.I),
        mode="seq",
        seq_re=re.compile(r"^(\d{1,3}|[A-Z]|[IVX]{1,5})[.)]?$"),
        valign="top",
        tight=1.6,
        skip_line_res=[
            re.compile(r"Buku Tarif RS Premier Jatinegara", re.I),
            re.compile(r"^Hal\.\s*\d+\s*/\s*\d+$", re.I),
            re.compile(r"^Berlaku mulai tanggal", re.I),
        ],
        stop_res=[re.compile(r"^(Catatan|Keterangan\s*:|Ditetapkan oleh)", re.I)],
        title_min_size=99,
        section_hook=_section_hook,
        group_needs_bold=True,
        subheader_rows=True,
        header_color_strict=True,
        header_colors={0xFFFFFF},
        page_filter=_page_filter,
    )
    return cfg


_LEVEL_RE = re.compile(r"^(.*\S)\s+(?:-\s+)?([A-E])$")


def _fill_level_names(items: list[dict]) -> list[dict]:
    """Baris tingkat "B"/"C" tanpa nama (nama induk hanya tercetak di baris "A",
    mis. Klinik Orthopedi hal. 30) → "<nama induk> B", mengikuti format hal. 25-27."""
    base = None
    parent = None
    for it in items:
        nm = (it.get("item_name") or "").strip()
        # induk tanpa harga ("Angkat cerumen 1 telinga :") + sub-baris "- Ringan" (hal. 39)
        has_num = any(isinstance(v, (int, float)) for v in (it.get("prices") or {}).values())
        if nm.startswith("- ") and not it.get("item_code") and parent \
                and parent[0] == (it["page"], it["section"], it["sales_item_type"]):
            it["item_name"] = f"{parent[1]} {nm}"
        elif not nm.startswith("- "):
            parent = ((it["page"], it["section"], it["sales_item_type"]), nm.rstrip(" :;")) \
                if (not has_num and it.get("item_code") and nm) else None
        if re.fullmatch(r"[A-E]", nm) and base and base[0] == (it["page"], it["section"], it["sales_item_type"]):
            it["item_name"] = f"{base[1]} {nm}"
            continue
        m = _LEVEL_RE.match(nm)
        base = ((it["page"], it["section"], it["sales_item_type"]), m.group(1)) if m else None
    return items


def parse_pdf(pdf_path) -> list[dict]:
    pdf_path = Path(pdf_path)
    return _fill_level_names(te.parse_pdf(pdf_path, make_config(pdf_path)))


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
