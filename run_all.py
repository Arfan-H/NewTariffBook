"""
run_all.py
==========
Menjalankan pipeline lengkap untuk semua PDF tarif yang ada di repo:

    PDF ──parser──> <RS>/output/<nama>.json
        ──converter (script convert_* milik RS tsb)──> <RS>/output/<nama>.xlsx   (format lebar)
        ──common/normalize_json.py──> <RS>/output/<nama>_normalized.xlsx           (format panjang)
        ──common/db_ready.py (pipeline_buku_tarif)──> <RS>/output/db ready/<nama>_normalized_notDuplicate.xlsx
    lalu alert.txt (flag mencurigakan & perubahan besar per RS) + solved.txt (keputusan user &
    hasil yang sudah diselesaikan) di root (common/build_alert.py), lalu semua file db ready
    disalin (copy) ke folder "db ready - ALL" di root

Mitra Keluarga (sumber Excel) dijalankan terpisah: "Mitra Keluarga/parser/run_mika.py".
Tidak dikerjakan (sesuai permintaan): "Siloam Hospitals/gambar",
dan PDF yang butuh OCR / ekstraksi gambar.

Pemakaian:
    python run_all.py                 # semua PDF
    python run_all.py siloam eka      # filter berdasarkan kata di path PDF
"""
from __future__ import annotations

import importlib.util
import tempfile
import json
import shutil
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "common"))
import normalize_json  # noqa: E402
import db_ready  # noqa: E402
import build_alert  # noqa: E402


def load_module(path: Path, argv: list[str] | None = None) -> types.ModuleType:
    """Import script .py (nama file boleh mengandung spasi) sebagai modul."""
    old_argv, old_cwd = sys.argv, os.getcwd()
    sys.argv = [str(path)] + (argv or [])
    sys.path.insert(0, str(path.parent))
    try:
        os.chdir(tempfile.mkdtemp(prefix="tariff_"))  # skrip lama membuat folder relatif saat import
        spec = importlib.util.spec_from_file_location(path.stem.replace(" ", "_"), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.argv = old_argv
        os.chdir(old_cwd)
        sys.path.pop(0)
    return mod


# (folder RS, glob PDF, parser script, converter script)
JOBS = [
    ("Primaya Hospital", "*.pdf", "parser/primaya_parserv30.py", "parser/convert_primaya_to_xlsx.py"),
    ("Siloam Hospitals", "*.pdf", "parser/siloam_parserv27.py", "parser/jsontoexcel.py"),
    ("Mayapada Hospital", "*.pdf", "parser/mayapada_parserv7.py", "parser/convert_mayapada_to_xlsx.py"),
    ("Eka Hospital", "*.pdf", "eka/eka_parser_v9.py", "eka/convert_eka_to_xlsx.py"),
    ("Premier", "*.pdf", "parser/premier_jatinegara_parserv1.py", "parser/convert_rspi_to_xlsx.py"),
]


def convert_wide(conv_path: Path, json_path: Path, xlsx_path: Path):
    """Jalankan converter milik RS dengan INPUT_JSON / OUTPUT_XLSX diarahkan ke file kita."""
    mod = load_module(conv_path, [str(json_path), str(xlsx_path)])
    mod.INPUT_JSON = json_path
    mod.OUTPUT_XLSX = xlsx_path
    old = os.getcwd()
    try:
        os.chdir(xlsx_path.parent)
        mod.main()
    finally:
        os.chdir(old)


def main(filters: list[str]):
    summary = []
    for folder, pattern, parser_rel, conv_rel in JOBS:
        hdir = ROOT / folder
        pdfs = sorted(hdir.glob(pattern))     # hanya PDF di level folder RS (bukan subfolder gambar/)
        pdfs = [p for p in pdfs if not filters or any(f.lower() in str(p).lower() for f in filters)]
        if not pdfs:
            continue
        parser = load_module(hdir / parser_rel)
        outdir = hdir / "output"
        outdir.mkdir(exist_ok=True)
        for pdf in pdfs:
            print(f"\n=== {pdf.relative_to(ROOT)}")
            items = parser.parse_pdf(pdf)
            js = outdir / f"{pdf.stem}.json"
            js.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"  JSON  : {len(items):,} item → {js.relative_to(ROOT)}")
            xl = outdir / f"{pdf.stem}.xlsx"
            convert_wide(hdir / conv_rel, js, xl)
            st = normalize_json.normalize_file(js, outdir / f"{pdf.stem}_normalized.xlsx")
            print(f"  NORM  : {st['rows']:,} baris ({st['no_tariff_rows']:,} [NO TARIFF])")
            dbs = db_ready.build(js)
            print(f"  DB    : {dbs['baris_hasil']:,} baris, {dbs['duplikat_dihapus']:,} duplikat dihapus, "
                  f"{dbs['baris_flag_nan']:,} flag NaN → {Path(dbs['output']).relative_to(ROOT)}")
            n_prices = sum(1 for it in items for v in (it.get("prices") or {}).values()
                           if isinstance(v, (int, float)))
            summary.append((str(pdf.relative_to(ROOT)), len(items), n_prices, st["rows"]))
    print("\n── Ringkasan ──")
    for f, n, p, r in summary:
        print(f"  {f}: {n:,} item, {p:,} harga, {r:,} baris normalized")
    print(f"\nAlert  : {build_alert.build().relative_to(ROOT)}, {build_alert.SOLVED_OUT.relative_to(ROOT)}")
    n = collect_db_ready()
    print(f"DB all : {n} file disalin ke {COLLECT_DIR.relative_to(ROOT)}/")


COLLECT_DIR = ROOT / "db ready - ALL"      # nama folder dari user (dulu "db ready")


def collect_db_ready() -> int:
    """Salin (bukan pindah) semua <RS>/output/db ready/*.xlsx ke folder 'db ready' di root
    (permintaan user). File asli di folder tiap RS tetap ada."""
    COLLECT_DIR.mkdir(exist_ok=True)
    n = 0
    for src in sorted(ROOT.glob(f"*/output/{db_ready.DB_DIRNAME}/*.xlsx")):
        shutil.copy2(src, COLLECT_DIR / src.name)
        n += 1
    return n


if __name__ == "__main__":
    main(sys.argv[1:])
