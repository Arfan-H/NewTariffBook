"""
siloam_parserv27.py
===================
Parser Siloam berbasis common/tariff_engine.py untuk PDF hasil cetak Excel yang
tidak tertangani baik oleh v26 (halaman lanjutan tanpa header kolom, nama wrap
dengan harga di tengah, judul grup bold).
Diuji pada: Siloam Hospitals Bangka Belitung, Siloam Sriwijaya Palembang,
            Siloam Hospitals Banjarmasin, Siloam Hospitals Surabaya (2026).

Skema output sama dengan siloam_parserv26.py:
    hospital, file, page, section, sales_item_type, item_code, item_name,
    prices, raw_price_text, remarks

Keputusan:
  - hospital = nama file tanpa prefix tahun ("2026_Siloam Hospitals Bangka Belitung").
  - section  = judul grup berpola "X. NAMA" (Palembang: "O. SURGEON FEE"), selain itu "".
  - sales_item_type = judul grup terakhir (baris teks tebal / baris semua "-" bertulisan
    tebal) di dalam tabel, mis. "RADIOLOGY - USG - 3D & 4D", "G. 2.9 BRONCHIAL FLUID".
  - item_code = "" (PDF tidak memiliki kolom kode).
  - Kolom harga = label header PDF digabung (mis. "OPD EXECUTIVE", "BASIC (CLASS 3)").

Pemakaian:
    python siloam_parserv27.py <pdf|folder> -o out.json
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
import tariff_engine as te  # noqa: E402

CLASS_RE = re.compile(
    r"\b(ED|OPD|ODC|BASIC|STANDARD|DELUXE|SUPERIOR|VIP|VVIP|SUITE|EXECUTIVE|PRESIDEN\w*|"
    r"CLASS|KELAS|ICU|ICCU|NICU|PICU|HCU|IMC|TARIF\w*|PRICE|HARGA|SILOAM)\b|^FEES$", re.I)


def make_config(pdf_path: Path) -> te.Config:
    stem = pdf_path.stem
    cfg = te.Config(
        hospital=stem,
        class_re=CLASS_RE,
        mode="cluster",
        valign="center",
        tight=1.3,
        skip_line_res=[
            re.compile(r"^SILOAM\s+HOSPITALS?\b.*(\d{4})?$", re.I),
            re.compile(r"^\d{1,3}$"),
            re.compile(r"^(Page|Halaman)\s+\d+", re.I),
        ],
        stop_res=[re.compile(r"^(Catatan|Notes?|Keterangan|Ketentuan)\b\s*:?", re.I)],
        header_inherit=True,
        text_clip=False,   # teks melewati batas sel Excel tetap utuh
        split_glued_price=True,
        left_column_is_group=True,
        text_col_re=re.compile(r"^Sales Item Type$", re.I),
        type_col_re=re.compile(r"^Sales Item Type$", re.I),
    )
    cfg.skip_line_res.append(re.compile(r"^Effective\s+Date\b", re.I))
    # halaman ketentuan (deposit, CITO, dll.) bukan tabel tarif
    cfg.page_filter = lambda pno, lines: not any(
        re.match(r"^KETENTUAN\b", l.text.strip(), re.I) for l in lines[:4])

    def _post(rec):
        rec["item_name"] = re.sub(r"(\s+Manual Input)+$", "", rec["item_name"], flags=re.I).strip()
        # Palembang hal. 6: label "VVIP" tertimpa fragmen "KELAS" → kolom terbaca "KELAS"
        for d in (rec["prices"], rec["raw_price_text"]):
            if "KELAS" in d and "VVIP" not in d and "VIP" in d:
                d["VVIP"] = d.pop("KELAS")
        # tabel pertama (hal. 2) tanpa judul di Bangka Belitung; tabel yang sama di Siloam
        # lain (Banjarmasin hal. 2) berjudul "ADMINISTRATIVE AND BED RENTAL" (keputusan user)
        if rec["page"] <= 2 and not rec["section"] and not rec["sales_item_type"]:
            rec["sales_item_type"] = "ADMINISTRATIVE AND BED RENTAL"
            rec["remarks"] = "; ".join(x for x in (rec.get("remarks", ""),
                                       "kategori disamakan dgn Siloam lain (judul tabel tidak ada di PDF)") if x)
        return rec
    cfg.postprocess = _post
    low = stem.lower()
    if "palembang" in low:
        # judul tebal di atas header ("E. FACILITY FEES") = section;
        # label kolom nama ("EQUIPMENTS", "CONSULT") = sales_item_type bila tak ada grup
        cfg.title_is_section = True
        cfg.name_label_as_type = True
    return cfg


def parse_pdf(pdf_path) -> list[dict]:
    pdf_path = Path(pdf_path)
    return te.parse_pdf(pdf_path, make_config(pdf_path))


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    a = ap.parse_args()
    p = Path(a.input)
    files = sorted(p.glob("*.pdf")) if p.is_dir() else [p]
    allr = []
    for f in files:
        r = parse_pdf(f)
        print(f"{f.name}: {len(r)} item")
        allr.extend(r)
    if a.output:
        Path(a.output).write_text(json.dumps(allr, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved {len(allr)} item → {a.output}")
