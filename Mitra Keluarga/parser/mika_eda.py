"""
mika_eda.py
===========
Raw span dumper → JSON untuk PDF tarif MIKA (Mitra Keluarga).

Analog dengan eda.py Siloam, tapi dengan tambahan:
  - Analisis baris per halaman (row grouping preview)
  - Deteksi kandidat header kolom harga MIKA
  - Flagging baris yang mungkin section header / data / orphan
  - Ringkasan x0-cluster untuk bantu identifikasi posisi kolom

Struktur output JSON per file:
  {
    "file": "...",
    "total_pages": N,
    "scanned_pages": N,
    "pages": [
      {
        "page": 1,
        "width": ...,
        "height": ...,
        "blocks": [
          {
            "block_index": 0,
            "lines": [
              {
                "line_index": 0,
                "spans": [
                  {
                    "si": 0,
                    "text": "...",
                    "x0": ..., "cx": ..., "x1": ...,
                    "y0": ..., "y1": ...,
                    "bold": false,
                    "size": ...,
                    "font": "..."
                  }
                ],
                "_line_text": "span1 | span2 | ..."
              }
            ]
          }
        ],
        "_row_analysis": [
          {
            "y0": ...,
            "texts": ["...", "..."],
            "x0s": [...],
            "bold_flags": [...],
            "sizes": [...],
            "row_type_hint": "HEADER_CANDIDATE | DATA | SECTION | ORPHAN | OTHER"
          }
        ]
      }
    ],
    "font_inventory": [...],
    "x0_clusters": {
      "all_pages": [...],   // semua nilai x0 unik yang sering muncul
    },
    "price_col_candidates": [...]  // token yang terdeteksi sebagai header harga MIKA
  }

Jalankan:
    # Satu file PDF:
    python mika_eda.py tarif_mika.pdf

    # Folder berisi PDF:
    python mika_eda.py input/

    # Batasi halaman (misal 5 halaman pertama per PDF):
    python mika_eda.py input/ --pages 5

    # Output ke folder tertentu:
    python mika_eda.py input/ --out output/
"""

import re
import sys
import json
import argparse
from pathlib import Path
from collections import Counter

import fitz  # PyMuPDF


# ─────────────────────────────────────────────
# KONSTANTA (sama dengan mika_parser untuk konsistensi)
# ─────────────────────────────────────────────

MIKA_PRICE_COL_TOKENS = {
    "SUITE", "EKSEKUTIF", "EXECUTIVE",
    "KELAS 1", "KELAS 2", "KELAS 3",
    "KELAS 1 / ISOLASI", "KELAS 3 / ODC", "KELAS 3, ODC",
    "ICU", "ICCU", "NICU", "NINT", "INT", "PERINA", "IMC", "ISO",
    "RAWAT JALAN", "TARIF",
    "ODC", "ISOLASI",
}

_ITEM_CODE_RE  = re.compile(r"^[A-Z]{2,6}\d{5,9}[A-Z]?$", re.IGNORECASE)
_PRICE_RE      = re.compile(
    r"^\d{1,3}(?:\.\d{3})+$"
    r"|^\d{4,10}$"
    r"|^\d{1,3}\.\d{3}$"
)
_YEAR_RE       = re.compile(r"^20[012]\d$")
_SEQ_RE        = re.compile(r"^\d{1,3}\.?$")
_DOTS_RE       = re.compile(r"^\.{5,}$")
_PAGE_RE       = re.compile(r"^Page\s+\d+$", re.IGNORECASE)
_PERCENT_RE    = re.compile(r"^\d+%")


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def is_price_text(text: str) -> bool:
    t = text.strip()
    if not t or t == "-":
        return False
    if _YEAR_RE.match(t):
        return False
    if _SEQ_RE.match(t) and len(t) <= 3:
        return False
    if _PERCENT_RE.match(t):
        return False
    return bool(_PRICE_RE.match(t))


def is_item_code(text: str) -> bool:
    return bool(_ITEM_CODE_RE.match(text.strip()))


def is_mika_price_header(text: str) -> bool:
    u = re.sub(r"\s+", " ", text.strip().upper())
    if u in MIKA_PRICE_COL_TOKENS:
        return True
    if re.search(r"\bKELAS\s+\d\b", u):
        return True
    if "TARIF" in u:
        return True
    return False


def is_bold(sp: dict) -> bool:
    return bool(sp.get("flags", 0) & 16) or "Bold" in sp.get("font", "")


def classify_row_hint(spans: list[dict], page_width: float) -> str:
    """Tebak tipe baris berdasarkan konten span."""
    texts = [s["text"].strip() for s in spans]

    if not texts:
        return "EMPTY"

    # Dots / page marker
    if all(_DOTS_RE.match(t) or _PAGE_RE.match(t) for t in texts):
        return "SKIP"

    n_price_header = sum(1 for t in texts if is_mika_price_header(t))
    n_item_code    = sum(1 for t in texts if is_item_code(t))
    n_price        = sum(1 for t in texts if is_price_text(t))
    n_bold         = sum(1 for s in spans if s.get("bold", False))
    all_x0s        = [s["x0"] for s in spans]
    min_x0         = min(all_x0s) if all_x0s else 0
    max_x0         = max(all_x0s) if all_x0s else 0
    span_spread    = max_x0 - min_x0

    if n_price_header >= 1 and n_item_code == 0 and n_price <= n_price_header:
        return "HEADER_CANDIDATE"

    if n_price >= 1 or (n_item_code >= 1 and n_price >= 1):
        return "DATA"

    if n_item_code >= 1 and n_price == 0:
        return "DATA_NO_PRICE"  # item code tapi harga di baris berikutnya

    combined = " ".join(texts)
    if n_bold >= len(spans) * 0.6 and span_spread < page_width * 0.4:
        return "SECTION_CANDIDATE"

    if span_spread < 200 and min_x0 < 150:
        return "SECTION_CANDIDATE"

    return "OTHER"


# ─────────────────────────────────────────────
# CORE DUMP
# ─────────────────────────────────────────────

def dump_page(page: fitz.Page, page_num: int) -> dict:
    """Ekstrak semua span dari satu halaman + row analysis."""
    pw = page.rect.width
    ph = page.rect.height

    page_data = {
        "page": page_num,
        "width": round(pw, 1),
        "height": round(ph, 1),
        "blocks": [],
        "_row_analysis": [],
    }

    blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

    all_spans_flat: list[dict] = []  # untuk row grouping

    for bi, block in enumerate(blocks):
        if block.get("type") != 0:
            continue

        block_data = {"block_index": bi, "lines": []}

        for li, line in enumerate(block.get("lines", [])):
            line_data = {"line_index": li, "spans": []}

            for si, sp in enumerate(line.get("spans", [])):
                txt = sp.get("text", "").strip()
                if not txt:
                    continue

                bbox = sp["bbox"]
                font = sp.get("font", "")
                size = round(sp.get("size", 0), 2)
                bold = is_bold(sp)
                cx   = round((bbox[0] + bbox[2]) / 2, 1)

                span_dict = {
                    "si":   si,
                    "text": txt,
                    "x0":   round(bbox[0], 1),
                    "cx":   cx,
                    "x1":   round(bbox[2], 1),
                    "y0":   round(bbox[1], 1),
                    "y1":   round(bbox[3], 1),
                    "bold": bold,
                    "size": size,
                    "font": font,
                }
                line_data["spans"].append(span_dict)
                all_spans_flat.append(span_dict)

            if line_data["spans"]:
                line_data["_line_text"] = " | ".join(
                    s["text"] for s in line_data["spans"]
                )
                block_data["lines"].append(line_data)

        if block_data["lines"]:
            page_data["blocks"].append(block_data)

    # ── Row grouping + analysis ──────────────────────────────────────────────
    y_tol = 4.0
    if all_spans_flat:
        srt = sorted(all_spans_flat, key=lambda s: (round(s["y0"] / y_tol), s["x0"]))
        rows: list[list[dict]] = []
        cur = [srt[0]]
        cy  = srt[0]["y0"]
        for sp in srt[1:]:
            if abs(sp["y0"] - cy) <= y_tol:
                cur.append(sp)
            else:
                rows.append(sorted(cur, key=lambda s: s["x0"]))
                cur = [sp]
                cy  = sp["y0"]
        rows.append(sorted(cur, key=lambda s: s["x0"]))

        for row in rows:
            texts   = [s["text"] for s in row]
            x0s     = [s["x0"]  for s in row]
            x1s     = [s["x1"]  for s in row]
            bolds   = [s["bold"] for s in row]
            sizes   = [s["size"] for s in row]

            row_entry = {
                "y0":          round(row[0]["y0"], 1),
                "texts":       texts,
                "x0s":         x0s,
                "x1s":         x1s,
                "bold_flags":  bolds,
                "sizes":       sizes,
                "row_type_hint": classify_row_hint(row, pw),
            }
            # Tambah gap info antar span (berguna deteksi batas kolom)
            gaps = []
            for i in range(len(row) - 1):
                gap = round(row[i + 1]["x0"] - row[i]["x1"], 1)
                gaps.append(gap)
            row_entry["gaps_between_spans"] = gaps

            page_data["_row_analysis"].append(row_entry)

    return page_data


def dump_raw_json(pdf_path: str | Path, max_pages: int | None = None) -> dict:
    pdf_path = Path(pdf_path)
    doc = fitz.open(str(pdf_path))
    total_pages  = len(doc)
    pages_to_scan = min(max_pages, total_pages) if max_pages else total_pages

    output = {
        "file":          pdf_path.name,
        "total_pages":   total_pages,
        "scanned_pages": pages_to_scan,
        "pages":         [],
        "font_inventory":      [],
        "x0_clusters":         {},
        "price_col_candidates": [],
    }

    all_x0s: list[float] = []
    price_header_found: list[dict] = []

    for pnum in range(pages_to_scan):
        page_data = dump_page(doc[pnum], pnum + 1)
        output["pages"].append(page_data)

        # Kumpulkan x0 semua span untuk cluster analysis
        for block in page_data["blocks"]:
            for line in block["lines"]:
                for sp in line["spans"]:
                    all_x0s.append(round(sp["x0"], 0))

        # Kumpulkan header harga yang ditemukan
        for row_info in page_data["_row_analysis"]:
            if row_info["row_type_hint"] == "HEADER_CANDIDATE":
                price_header_found.append({
                    "page": pnum + 1,
                    "y0":   row_info["y0"],
                    "texts": row_info["texts"],
                    "x0s":   row_info["x0s"],
                })

    doc.close()

    # ── Font inventory ───────────────────────────────────────────────────────
    doc2 = fitz.open(str(pdf_path))
    fonts_seen: dict[str, dict] = {}
    for page in doc2:
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                for sp in line.get("spans", []):
                    f    = sp.get("font", "")
                    s    = round(sp.get("size", 0), 1)
                    bold = is_bold(sp)
                    key  = f"{f}||{s}||{bold}"
                    if key not in fonts_seen:
                        fonts_seen[key] = {
                            "font":    f,
                            "size":    s,
                            "bold":    bold,
                            "example": sp.get("text", "").strip()[:60],
                        }
    doc2.close()
    output["font_inventory"] = sorted(
        fonts_seen.values(),
        key=lambda x: (-x["size"], x["font"])
    )

    # ── X0 cluster analysis ──────────────────────────────────────────────────
    # Temukan x0 yang sering muncul → kandidat batas kolom
    counter = Counter(all_x0s)
    # Ambil x0 yang muncul ≥3x, cluster dalam radius 5px
    frequent = sorted(
        [(x0, cnt) for x0, cnt in counter.items() if cnt >= 3],
        key=lambda x: x[0]
    )
    clusters: list[dict] = []
    used = set()
    for x0, cnt in frequent:
        if x0 in used:
            continue
        # Cluster: semua x0 dalam radius ±5
        cluster_members = [(x, c) for x, c in frequent if abs(x - x0) <= 5]
        for x, _ in cluster_members:
            used.add(x)
        rep_x   = round(sum(x for x, _ in cluster_members) / len(cluster_members), 1)
        tot_cnt = sum(c for _, c in cluster_members)
        clusters.append({"x0": rep_x, "count": tot_cnt})
    clusters.sort(key=lambda c: c["x0"])
    output["x0_clusters"] = {
        "description": "x0 positions appearing ≥3 times (clustered ±5px) — likely column boundaries",
        "clusters": clusters,
    }

    output["price_col_candidates"] = price_header_found

    return output


# ─────────────────────────────────────────────
# BATCH PROCESSING
# ─────────────────────────────────────────────

def process_one(
    pdf_path: Path,
    output_dir: Path,
    max_pages: int | None,
    verbose: bool,
) -> bool:
    try:
        result  = dump_raw_json(pdf_path, max_pages=max_pages)
        out_file = output_dir / f"{pdf_path.stem}_raw.json"

        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)

        if verbose:
            total_spans = sum(
                len(line["spans"])
                for page in result["pages"]
                for block in page["blocks"]
                for line in block["lines"]
            )
            n_headers = len(result["price_col_candidates"])
            print(f"  OK | pages={result['scanned_pages']}/{result['total_pages']}"
                  f" | spans={total_spans}"
                  f" | price_header_rows={n_headers}"
                  f" | x0_clusters={len(result['x0_clusters']['clusters'])}")
            print(f"  → {out_file}")
            if n_headers > 0:
                print("  HEADER KANDIDAT:")
                for h in result["price_col_candidates"][:3]:
                    print(f"    hal.{h['page']} y={h['y0']}: {h['texts']}")
        return True

    except Exception as e:
        if verbose:
            print(f"  ERROR: {e}")
        return False


def process_folder(
    input_folder: Path,
    output_dir: Path,
    max_pages: int | None,
    verbose: bool,
):
    pdf_files = sorted(input_folder.glob("*.pdf"))
    if not pdf_files:
        print(f"Tidak ada PDF di: {input_folder.resolve()}")
        return

    output_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 70)
    print("MIKA EDA - RAW SPAN DUMPER")
    print("=" * 70)
    print(f"Input  : {input_folder.resolve()}")
    print(f"Output : {output_dir.resolve()}")
    print(f"PDF    : {len(pdf_files)}")
    print(f"Pages  : {'SEMUA' if max_pages is None else max_pages}")
    print("=" * 70)

    ok = fail = 0
    for i, pdf in enumerate(pdf_files, 1):
        print(f"\n[{i}/{len(pdf_files)}] {pdf.name}")
        if process_one(pdf, output_dir, max_pages, verbose):
            ok += 1
        else:
            fail += 1

    print("\n" + "=" * 70)
    print(f"Berhasil : {ok} | Gagal : {fail} | Total : {len(pdf_files)}")
    print("=" * 70)


# ─────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────

if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="MIKA EDA – raw span dumper & kolom-analisis untuk PDF tarif MIKA"
    )
    ap.add_argument("input",
                    help="Path ke satu PDF atau folder berisi PDF")
    ap.add_argument("-o", "--out", default=None,
                    help="Folder output (default: ./mika_eda_output/ atau samping input)")
    ap.add_argument("-p", "--pages", type=int, default=None,
                    help="Maks halaman per PDF (default: semua)")
    ap.add_argument("-q", "--quiet", action="store_true",
                    help="Minimal output ke terminal")
    args = ap.parse_args()

    input_path = Path(args.input)

    if input_path.is_dir():
        out_dir = Path(args.out) if args.out else input_path.parent / "mika_eda_output"
        process_folder(input_path, out_dir, args.pages, not args.quiet)

    elif input_path.is_file() and input_path.suffix.lower() == ".pdf":
        out_dir = Path(args.out) if args.out else input_path.parent / "mika_eda_output"
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"EDA: {input_path.name}")
        ok = process_one(input_path, out_dir, args.pages, not args.quiet)
        if not ok:
            sys.exit(1)

    else:
        print(f"ERROR: {input_path} bukan file PDF atau folder yang valid.")
        sys.exit(1)
