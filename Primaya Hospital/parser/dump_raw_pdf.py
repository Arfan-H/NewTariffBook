"""
dump_raw_pdf.py
================
Tujuan: mengekstrak RAW spans (teks + posisi x0/x1/y0/y1 + info bold/font)
dari sebuah PDF (per halaman, per baris) ke JSON, TANPA logic parsing
sama sekali (tidak menebak kolom, tidak menggabung nama item, dll).

Kenapa ini berguna: kamu tidak bisa upload PDF langsung ke chat ini, tapi
JSON hasil dump ini berisi struktur mentah PDF-nya (posisi tiap teks),
jadi masalah kayak:
  1. kelas harga "III,ODC" / "II" tidak terdeteksi
  2. single tariff (kolom "TARIF (Rp)") salah masuk ke SUITE
  3. salah parse sales_item_type
...bisa didiagnosis dari JSON ini tanpa perlu file PDF itu sendiri.

Cara pakai:
    python dump_raw_pdf.py "Buku Tarif - Primaya Hospital Pasar Kemis.pdf" \
        --password PHPK2026 \
        --pages 1-10 \
        -o raw_dump.json

Kalau tidak tahu password, cukup jalankan tanpa --password: script akan
mencoba menebak (mirip logic _unlock_pdf di parser aslinya) dan
menampilkan error jelas kalau gagal.

Catatan: karena file JSON hasil dump bisa besar untuk PDF ratusan halaman,
gunakan --pages untuk membatasi rentang halaman (misal hanya halaman yang
bermasalah: kelas harga III,ODC dan II yang hilang, atau halaman TARIF (Rp)
yang salah masuk SUITE).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import fitz  # PyMuPDF


def _guess_passwords(pdf_path: Path, explicit: str | None) -> list[str]:
    candidates: list[str] = []
    if explicit:
        candidates.append(explicit)
    tokens = pdf_path.stem.replace("-", " ").split()
    if tokens:
        last = tokens[-1]
        for variant in (last, last.upper(), last.lower()):
            if variant not in candidates:
                candidates.append(variant)
    if len(tokens) >= 2:
        combo = "".join(tokens[-2:])
        for variant in (combo, combo.upper()):
            if variant not in candidates:
                candidates.append(variant)
    return candidates


def unlock(doc: fitz.Document, pdf_path: Path, password: str | None) -> None:
    if not doc.is_encrypted:
        return
    for pwd in _guess_passwords(pdf_path, password):
        if doc.authenticate(pwd):
            return
    doc.close()
    raise ValueError(
        f"PDF '{pdf_path.name}' terenkripsi dan password gagal. "
        f"Gunakan --password PASSWORD_ANDA."
    )


def parse_page_range(spec: str | None, n_pages: int) -> list[int]:
    """Parse '1-10,15,20-25' -> list index 0-based."""
    if not spec:
        return list(range(n_pages))
    result: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            a, b = int(a), int(b)
            result.update(range(a - 1, b))
        else:
            result.add(int(part) - 1)
    return sorted(i for i in result if 0 <= i < n_pages)


def dump_page(page: fitz.Page, page_num: int) -> dict:
    """
    Ambil raw text sebagai list of lines, tiap line berisi list of spans.
    Menggunakan "dict" text extraction (paling detail: font, bold, bbox).
    TIDAK ada logic penggabungan/pemecahan kolom sama sekali - murni raw.
    """
    raw = page.get_text("dict")
    lines_out = []
    for block in raw.get("blocks", []):
        if block.get("type") != 0:  # skip non-text (image) blocks
            continue
        for line in block.get("lines", []):
            spans_out = []
            for span in line.get("spans", []):
                text = span.get("text", "")
                if text.strip() == "":
                    continue
                font = span.get("font", "")
                is_bold = bool(re.search(r"bold", font, re.IGNORECASE))
                spans_out.append({
                    "text": text,
                    "x0": round(span["bbox"][0], 2),
                    "y0": round(span["bbox"][1], 2),
                    "x1": round(span["bbox"][2], 2),
                    "y1": round(span["bbox"][3], 2),
                    "font": font,
                    "size": round(span.get("size", 0), 2),
                    "bold": is_bold,
                })
            if spans_out:
                # urutkan span dalam baris berdasarkan x0 (kiri ke kanan)
                spans_out.sort(key=lambda s: s["x0"])
                lines_out.append({
                    "y0": round(line["bbox"][1], 2),
                    "y1": round(line["bbox"][3], 2),
                    "spans": spans_out,
                    # gabungan teks baris (hanya untuk memudahkan baca sekilas,
                    # BUKAN hasil parsing - span asli tetap ada di atas)
                    "line_text_preview": " ".join(s["text"] for s in spans_out),
                })
    # urutkan baris berdasarkan y0 (atas ke bawah)
    lines_out.sort(key=lambda l: l["y0"])
    return {
        "page_num": page_num,
        "width": page.rect.width,
        "height": page.rect.height,
        "lines": lines_out,
    }


def dump_pdf(pdf_path: str | Path, password: str | None = None,
             pages: str | None = None) -> list[dict]:
    pdf_path = Path(pdf_path)
    doc = fitz.open(str(pdf_path))
    unlock(doc, pdf_path, password)

    page_indices = parse_page_range(pages, len(doc))
    result = []
    for idx in page_indices:
        result.append(dump_page(doc[idx], idx + 1))
    doc.close()
    return result


def main():
    ap = argparse.ArgumentParser(description="Dump raw PDF spans ke JSON (untuk debugging parser)")
    ap.add_argument("pdf", help="Path ke file PDF")
    ap.add_argument("--password", default=None, help="Password PDF jika terenkripsi")
    ap.add_argument("--pages", default=None,
                     help="Rentang halaman, contoh: '1-10' atau '1-5,20,30-35'. "
                          "Default: semua halaman.")
    ap.add_argument("-o", "--output", default="raw_dump.json", help="Path output JSON")
    args = ap.parse_args()

    try:
        data = dump_pdf(args.pdf, password=args.password, pages=args.pages)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    n_lines = sum(len(p["lines"]) for p in data)
    print(f"OK: {len(data)} halaman, {n_lines} baris -> {out_path} "
          f"({out_path.stat().st_size / 1024:.1f} KB)")
    print("\nUpload file JSON ini ke chat (bukan PDF-nya) untuk didiagnosis.")


if __name__ == "__main__":
    main()
