"""
Raw span dumper → JSON untuk semua PDF RS Siloam

Struktur:
siloam/
├── input/
│   ├── *.pdf
└── output/
    ├── *_raw.json

Jalankan:
    python eda.py input/
    
Untuk membatasi halaman:
    python eda.py input/ 3
"""

import fitz
import sys
import json
from pathlib import Path


def dump_raw_json(pdf_path: str, max_pages: int = None):
    pdf_path = Path(pdf_path)

    doc = fitz.open(str(pdf_path))

    total_pages = len(doc)

    if max_pages is None:
        pages_to_scan = total_pages
    else:
        pages_to_scan = min(max_pages, total_pages)

    output = {
        "file": pdf_path.name,
        "total_pages": total_pages,
        "scanned_pages": pages_to_scan,
        "pages": [],
        "font_inventory": [],
    }

    # =========================================================
    # EXTRACT RAW SPANS
    # =========================================================

    for pnum in range(pages_to_scan):

        page = doc[pnum]

        page_data = {
            "page": pnum + 1,
            "blocks": []
        }

        blocks = page.get_text(
            "dict",
            flags=fitz.TEXT_PRESERVE_WHITESPACE
        )["blocks"]

        for bi, block in enumerate(blocks):

            if block.get("type") != 0:
                continue

            block_data = {
                "block_index": bi,
                "lines": []
            }

            for li, line in enumerate(block.get("lines", [])):

                spans = line.get("spans", [])

                line_data = {
                    "line_index": li,
                    "spans": []
                }

                for si, sp in enumerate(spans):

                    txt = sp.get("text", "").strip()

                    if not txt:
                        continue

                    bbox = sp["bbox"]

                    font = sp.get("font", "")
                    size = round(sp.get("size", 0), 2)

                    bold = (
                        bool(sp.get("flags", 0) & 16)
                        or "Bold" in font
                    )

                    cx = round(
                        (bbox[0] + bbox[2]) / 2,
                        1
                    )

                    line_data["spans"].append({
                        "si": si,
                        "text": txt,
                        "x0": round(bbox[0], 1),
                        "cx": cx,
                        "x1": round(bbox[2], 1),
                        "y0": round(bbox[1], 1),
                        "y1": round(bbox[3], 1),
                        "bold": bold,
                        "size": size,
                        "font": font,
                    })

                if line_data["spans"]:

                    line_data["_line_text"] = " | ".join(
                        s["text"]
                        for s in line_data["spans"]
                    )

                    block_data["lines"].append(
                        line_data
                    )

            if block_data["lines"]:
                page_data["blocks"].append(
                    block_data
                )

        output["pages"].append(page_data)

    doc.close()

    # =========================================================
    # FONT INVENTORY
    # =========================================================

    doc2 = fitz.open(str(pdf_path))

    fonts_seen = {}

    for page in doc2:

        for block in page.get_text("dict")["blocks"]:

            if block.get("type") != 0:
                continue

            for line in block.get("lines", []):

                for sp in line.get("spans", []):

                    f = sp.get("font", "")
                    s = round(
                        sp.get("size", 0),
                        1
                    )

                    bold = (
                        bool(sp.get("flags", 0) & 16)
                        or "Bold" in f
                    )

                    key = f"{f}||{s}||{bold}"

                    if key not in fonts_seen:

                        fonts_seen[key] = {
                            "font": f,
                            "size": s,
                            "bold": bold,
                            "example": sp.get(
                                "text",
                                ""
                            ).strip()[:50],
                        }

    doc2.close()

    output["font_inventory"] = sorted(
        fonts_seen.values(),
        key=lambda x: (-x["size"], x["font"])
    )

    return output


def process_folder(
    input_folder: str,
    output_folder: str,
    max_pages: int = None
):

    input_path = Path(input_folder)
    output_path = Path(output_folder)

    output_path.mkdir(
        parents=True,
        exist_ok=True
    )

    pdf_files = sorted(
        input_path.glob("*.pdf")
    )

    if not pdf_files:

        print(
            f"Tidak ditemukan PDF di: "
            f"{input_path.resolve()}"
        )

        return

    print("=" * 70)
    print("RAW SPAN DUMPER - SILOAM")
    print("=" * 70)

    print(
        f"Input  : {input_path.resolve()}"
    )

    print(
        f"Output : {output_path.resolve()}"
    )

    print(
        f"PDF ditemukan : {len(pdf_files)}"
    )

    if max_pages is None:
        print(
            "Mode halaman : SEMUA HALAMAN"
        )
    else:
        print(
            f"Mode halaman : {max_pages} halaman/PDF"
        )

    print("=" * 70)

    total_success = 0
    total_failed = 0

    for i, pdf_file in enumerate(
        pdf_files,
        start=1
    ):

        print()
        print(
            f"[{i}/{len(pdf_files)}] "
            f"{pdf_file.name}"
        )

        try:

            result = dump_raw_json(
                str(pdf_file),
                max_pages=max_pages
            )

            out_file = (
                output_path
                / f"{pdf_file.stem}_raw.json"
            )

            with open(
                out_file,
                "w",
                encoding="utf-8"
            ) as f:

                json.dump(
                    result,
                    f,
                    ensure_ascii=False,
                    indent=2
                )

            total_spans = sum(
                len(line["spans"])
                for page in result["pages"]
                for block in page["blocks"]
                for line in block["lines"]
            )

            print(
                f"  OK"
            )

            print(
                f"  Pages : "
                f"{result['scanned_pages']}/"
                f"{result['total_pages']}"
            )

            print(
                f"  Fonts : "
                f"{len(result['font_inventory'])}"
            )

            print(
                f"  Spans : "
                f"{total_spans}"
            )

            print(
                f"  Saved : "
                f"{out_file}"
            )

            total_success += 1

        except Exception as e:

            print(
                f"  ERROR: {e}"
            )

            total_failed += 1

    print()
    print("=" * 70)
    print("SELESAI")
    print("=" * 70)

    print(
        f"Berhasil : {total_success}"
    )

    print(
        f"Gagal    : {total_failed}"
    )

    print(
        f"Total PDF: {len(pdf_files)}"
    )

    print(
        f"Output   : {output_path.resolve()}"
    )

    print("=" * 70)


if __name__ == "__main__":

    if len(sys.argv) < 2:

        print(
            "Usage:"
        )

        print(
            "  python eda.py input/"
        )

        print(
            "  python eda.py input/ 3"
        )

        sys.exit(1)

    input_folder = sys.argv[1]

    # Optional:
    # python eda.py input/ 3
    max_pages = None

    if len(sys.argv) >= 3:

        max_pages = int(sys.argv[2])

    process_folder(
        input_folder=input_folder,
        output_folder="output",
        max_pages=max_pages
    )