"""
run_mika.py
===========
Pipeline buku tarif Mitra Keluarga (MIKA) — sumber Excel (banyak sheet), bukan PDF:

    Buku Tarif Batch */Buku Tarif Mitra Keluarga <kota> 2027.xlsx
      ──mika_excel_parser──> output/2027_<rumah_sakit>.json            (+ output/log/<stem>.json)
      ──common/normalize_json──> output/2027_<rumah_sakit>_normalized.xlsx
      ──common/db_ready──> output/db ready/2027_<rumah_sakit>_normalized_notDuplicate.xlsx
      ──common/split_tarif_golongan──> db ready - Tarif / db ready - Golongan (+ csv/...) di root
    lalu alert.txt + solved.txt (common/build_alert.py) dan salinan ke "db ready - ALL".

rumah_sakit = nama di database (mika_excel_parser.RS_NAMES), tahun = 2027 (awalan nama file).
Format lebar (.xlsx per RS seperti PDF) tidak dibuat: sumbernya sudah Excel.

Pemakaian (dari root repo atau folder mana pun):
    python "Mitra Keluarga/parser/run_mika.py"              # semua workbook
    python "Mitra Keluarga/parser/run_mika.py" bekasi waru  # filter kata di nama file
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIKA = HERE.parent
ROOT = MIKA.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "common"))
import mika_excel_parser as mp  # noqa: E402
import normalize_json  # noqa: E402
import db_ready  # noqa: E402
import split_tarif_golongan as sp  # noqa: E402
import build_alert  # noqa: E402

OUT = MIKA / "output"
LOG_DIR = OUT / "log"


def main(filters: list[str]):
    books = sorted(MIKA.glob("Buku Tarif Batch */*.xlsx"))
    books = [b for b in books if not b.name.startswith("~$")
             and (not filters or any(f.lower() in b.name.lower() for f in filters))]
    OUT.mkdir(exist_ok=True)
    LOG_DIR.mkdir(exist_ok=True)
    summary = []
    for book in books:
        print(f"\n=== {book.relative_to(ROOT)}")
        items, log = mp.parse_workbook(book)
        rs = mp.RS_NAMES.get(mp.rs_key(book), items[0]["hospital"] if items else book.stem)
        stem = f"{mp.YEAR}_{rs}"
        js = OUT / f"{stem}.json"
        js.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        (LOG_DIR / f"{stem}.json").write_text(
            json.dumps({"file": str(book.relative_to(ROOT)), "log": log}, ensure_ascii=False, indent=2),
            encoding="utf-8")
        print(f"  JSON  : {len(items):,} item → {js.relative_to(ROOT)}")
        st = normalize_json.normalize_file(js, OUT / f"{stem}_normalized.xlsx")
        print(f"  NORM  : {st['rows']:,} baris ({st['no_tariff_rows']:,} [NO TARIFF])")
        dbs = db_ready.build(js)
        print(f"  DB    : {dbs['baris_hasil']:,} baris, {dbs['duplikat_dihapus']:,} duplikat dihapus "
              f"→ {Path(dbs['output']).relative_to(ROOT)}")
        spl = sp.split_file(Path(dbs["output"]))
        print(f"  SPLIT : Tarif {spl['tarif']:,} baris, Golongan {spl['golongan']:,} baris, "
              f"{spl['kembar_dibuang']:,} kembar dibuang")
        summary.append((rs, len(items), dbs["baris_hasil"], spl["tarif"], spl["golongan"]))
    print("\n── Ringkasan ──")
    for rs, n, d, t, g in summary:
        print(f"  {rs:34} {n:7,} item  db {d:7,}  tarif {t:7,}  golongan {g:6,}")
    print(f"\nAlert  : {build_alert.build().relative_to(ROOT)}, {build_alert.SOLVED_OUT.relative_to(ROOT)}")
    dst = ROOT / "db ready - ALL"
    dst.mkdir(exist_ok=True)
    for src in sorted((OUT / db_ready.DB_DIRNAME).glob("*.xlsx")):
        shutil.copy2(src, dst / src.name)


if __name__ == "__main__":
    main(sys.argv[1:])
