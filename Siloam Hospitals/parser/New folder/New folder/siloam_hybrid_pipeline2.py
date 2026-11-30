"""
siloam_hybrid_pipeline.py
==========================
Hybrid pipeline untuk ekstraksi tarif PDF Siloam.

Arsitektur:
  1. Rule-based parser v9 (primary) — cepat, gratis, akurat
  2. OpenAI LLM fallback (only jika page yield rendah / item_name banyak kosong)
  3. Excel review layer — flag baris yang perlu dicek manual

Cara pakai:
  python siloam_hybrid_pipeline.py input/ -o output/result.xlsx
  python siloam_hybrid_pipeline.py satu_file.pdf -o output/result.xlsx

Pastikan siloam_parserv9.py ada di folder yang sama.

Install:
  pip install openai pymupdf pandas openpyxl python-dotenv
"""

# ─────────────────────────────────────────────────────────────────────────────
# IMPORTS
# ─────────────────────────────────────────────────────────────────────────────
import os
import re
import sys
import json
import time
import tempfile
import argparse
import traceback
from pathlib import Path
from typing import Optional

import fitz                    # PyMuPDF
import pandas as pd
from dotenv import load_dotenv
from openai import OpenAI

# Rule-based parser v9 — harus ada di folder yang sama
from siloam_parserv9 import parse_pdf as rule_parse_pdf

load_dotenv()


# ─────────────────────────────────────────────────────────────────────────────
# CONFIG  (edit sesuai kebutuhan)
# ─────────────────────────────────────────────────────────────────────────────
OPENAI_MODEL        = "gpt-4o"          # ganti "gpt-4.1" / "gpt-4o-mini" bila perlu
PAGES_PER_CHUNK     = 8                 # halaman per request LLM
LLM_FALLBACK_RATIO  = 0.30             # trigger LLM jika yield < 30% halaman PDF
LLM_EMPTY_NAME_RATIO = 0.25            # trigger LLM jika >25% item_name kosong
MAX_RETRY           = 3                 # retry API bila gagal
SLEEP_BETWEEN_CHUNKS = 1.0             # detik antar chunk (rate limit safety)
CACHE_DIR           = Path(".llm_cache")  # simpan hasil LLM supaya tidak repeat
CACHE_DIR.mkdir(exist_ok=True)


# ─────────────────────────────────────────────────────────────────────────────
# OPENAI CLIENT
# ─────────────────────────────────────────────────────────────────────────────
_client: Optional[OpenAI] = None

def get_client() -> OpenAI:
    global _client
    if _client is None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise EnvironmentError(
                "OPENAI_API_KEY tidak ditemukan. "
                "Set di .env atau environment variable."
            )
        _client = OpenAI(api_key=api_key)
    return _client


# ─────────────────────────────────────────────────────────────────────────────
# LLM JSON SCHEMA
# ─────────────────────────────────────────────────────────────────────────────
LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "section":         {"type": "string"},
                    "item_code":       {"type": "string"},
                    "item_name":       {"type": "string"},
                    "room_class":      {"type": "string"},
                    "tarif":           {"type": ["integer", "null"]},
                    "raw_price_text":  {"type": "string"},
                },
                "required": [
                    "section", "item_code", "item_name",
                    "room_class", "tarif", "raw_price_text"
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}

LLM_SYSTEM_PROMPT = """
Anda adalah sistem ekstraksi data tarif rumah sakit Indonesia.

Tugas: baca tabel tarif dari halaman PDF dan ubah menjadi data terstruktur.

FIELD OUTPUT:
- section       : nama bagian/divisi (contoh: "LABORATORIUM", "RADIOLOGI")
- item_code     : kode layanan (contoh: "LAB001", "GB305") — kosongkan jika tidak ada
- item_name     : nama layanan, persis seperti di PDF
- room_class    : kelas kamar (contoh: "OPD", "VIP", "ICU", "KELAS 1", dst.)
                  Jika PDF tidak menyebutkan kelas, isi "UMUM"
- tarif         : nominal rupiah INTEGER tanpa titik/koma/Rp
                  Contoh: "Rp 8.250.000" → 8250000
                  Jika tidak terbaca dengan yakin → null
- raw_price_text: teks asli harga sebelum dibersihkan (contoh: "8.250.000")

ATURAN PENTING:
1. Heading/subkategori tebal di dalam tabel → jadikan 'section' untuk item di bawahnya
   sampai heading berikutnya ditemukan.
2. Jangan masukkan baris heading sebagai item.
3. Jangan masukkan nomor urut sebagai item_code.
4. Jika satu baris punya beberapa kelas (kolom-kolom tarif berbeda),
   buat SATU item per kelas per baris.
5. Jangan mengarang kode, nama, atau tarif.
6. Jika tarif berupa persentase ("25%") → tarif: null
7. Jangan menduplikasi item.
8. Pertahankan nama layanan sedekat mungkin dengan teks asli PDF.
"""


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: split PDF ke chunk kecil
# ─────────────────────────────────────────────────────────────────────────────
def split_pdf_to_chunks(
    pdf_path: Path,
    pages_per_chunk: int,
    tmp_dir: Path,
) -> list[dict]:
    """Potong PDF menjadi chunk kecil, simpan ke tmp_dir."""
    doc = fitz.open(str(pdf_path))
    total = len(doc)
    chunks = []
    for start in range(0, total, pages_per_chunk):
        end = min(start + pages_per_chunk, total)
        chunk_path = tmp_dir / f"{pdf_path.stem}_p{start+1}-{end}.pdf"
        if not chunk_path.exists():
            new_doc = fitz.open()
            new_doc.insert_pdf(doc, from_page=start, to_page=end - 1)
            new_doc.save(str(chunk_path))
            new_doc.close()
        chunks.append({
            "path": chunk_path,
            "start_page": start + 1,
            "end_page": end,
        })
    doc.close()
    return chunks


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: upload PDF ke OpenAI Files API
# ─────────────────────────────────────────────────────────────────────────────
def upload_pdf_to_openai(pdf_path: Path) -> str:
    client = get_client()
    with open(pdf_path, "rb") as f:
        uploaded = client.files.create(file=f, purpose="user_data")
    return uploaded.id


def delete_openai_file(file_id: str) -> None:
    try:
        get_client().files.delete(file_id)
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: ekstrak satu chunk via LLM
# ─────────────────────────────────────────────────────────────────────────────
def llm_extract_chunk(
    chunk_path: Path,
    start_page: int,
    end_page:   int,
    pdf_name:   str,
) -> list[dict]:
    """
    Kirim chunk PDF ke OpenAI, kembalikan list item dict.
    Hasil di-cache ke CACHE_DIR supaya tidak repeat jika script dijalankan ulang.
    """
    cache_key  = f"{pdf_name}_p{start_page}-{end_page}.json"
    cache_file = CACHE_DIR / cache_key

    if cache_file.exists():
        print(f"      [cache] p{start_page}-{end_page}")
        with open(cache_file, encoding="utf-8") as f:
            return json.load(f)

    client  = get_client()
    file_id = None

    try:
        file_id = upload_pdf_to_openai(chunk_path)
        print(f"      [LLM]   p{start_page}-{end_page} → {file_id}")

        user_prompt = (
            f"Ekstrak SEMUA item tarif dari halaman {start_page}–{end_page} PDF ini.\n"
            "Jangan lewatkan satu baris pun. "
            "Jika satu item punya beberapa kelas kamar (kolom berbeda), "
            "buat satu baris per kelas."
        )

        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name":   "hospital_tariff",
                    "strict": True,
                    "schema": LLM_SCHEMA,
                },
            },
            messages=[
                {"role": "system", "content": LLM_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                f"File PDF: {pdf_name}\n"
                                f"Halaman: {start_page}–{end_page}\n\n"
                                + user_prompt
                            ),
                        },
                        # Kirim file sebagai attachment
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"file-id://{file_id}",
                                "detail": "high",
                            },
                        },
                    ],
                },
            ],
        )

        raw  = response.choices[0].message.content or "{}"
        data = json.loads(raw)
        items: list[dict] = data.get("items", [])

    except Exception as e:
        print(f"        ERROR LLM chunk p{start_page}-{end_page}: {e}")
        items = []

    finally:
        if file_id:
            delete_openai_file(file_id)

    # Simpan cache
    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)

    return items


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: jalankan LLM pada seluruh PDF (semua chunk)
# ─────────────────────────────────────────────────────────────────────────────
def llm_parse_pdf(pdf_path: Path) -> list[dict]:
    """Proses seluruh PDF via LLM, return list item (format seragam)."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        chunks  = split_pdf_to_chunks(pdf_path, PAGES_PER_CHUNK, tmp_dir)
        all_items: list[dict] = []
        for chunk in chunks:
            for attempt in range(MAX_RETRY):
                try:
                    items = llm_extract_chunk(
                        chunk["path"],
                        chunk["start_page"],
                        chunk["end_page"],
                        pdf_path.name,
                    )
                    all_items.extend(items)
                    break
                except Exception as e:
                    print(f"        retry {attempt+1}/{MAX_RETRY}: {e}")
                    if attempt == MAX_RETRY - 1:
                        raise
                    time.sleep(2 ** attempt)
            time.sleep(SLEEP_BETWEEN_CHUNKS)
    return all_items


# ─────────────────────────────────────────────────────────────────────────────
# NORMALISE: konversi format rule-based → format seragam
# ─────────────────────────────────────────────────────────────────────────────
def normalize_rule_items(raw_items: list[dict]) -> list[dict]:
    """
    Output rule-based v9:
      hospital, file, page, section, item_code, item_name,
      sales_item_type, prices {CLASS: int|None}, raw_price_text {CLASS: str}

    Output seragam (sama dengan LLM):
      source, file, page, section, item_code, item_name,
      room_class, tarif, raw_price_text, sales_item_type
    """
    normalized = []
    for it in raw_items:
        prices     = it.get("prices") or {}
        raw_prices = it.get("raw_price_text") or {}
        if not prices:
            # Tidak ada kelas → satu baris UMUM
            normalized.append({
                "source":          "rule",
                "file":            it.get("file", ""),
                "page":            it.get("page", 0),
                "section":         it.get("section", ""),
                "item_code":       it.get("item_code", ""),
                "item_name":       it.get("item_name", ""),
                "sales_item_type": it.get("sales_item_type", ""),
                "room_class":      "UMUM",
                "tarif":           None,
                "raw_price_text":  "",
            })
        else:
            for room_class, tarif_val in prices.items():
                normalized.append({
                    "source":          "rule",
                    "file":            it.get("file", ""),
                    "page":            it.get("page", 0),
                    "section":         it.get("section", ""),
                    "item_code":       it.get("item_code", ""),
                    "item_name":       it.get("item_name", ""),
                    "sales_item_type": it.get("sales_item_type", ""),
                    "room_class":      room_class,
                    "tarif":           tarif_val,
                    "raw_price_text":  raw_prices.get(room_class, ""),
                })
    return normalized


def normalize_llm_items(raw_items: list[dict], pdf_name: str) -> list[dict]:
    """Tambahkan field standar ke hasil LLM."""
    normalized = []
    for it in raw_items:
        normalized.append({
            "source":          "llm",
            "file":            pdf_name,
            "page":            0,           # LLM tidak tracking per halaman
            "section":         it.get("section", ""),
            "item_code":       it.get("item_code", ""),
            "item_name":       it.get("item_name", ""),
            "sales_item_type": "",
            "room_class":      it.get("room_class", "UMUM"),
            "tarif":           it.get("tarif"),
            "raw_price_text":  it.get("raw_price_text", ""),
        })
    return normalized


# ─────────────────────────────────────────────────────────────────────────────
# QUALITY CHECK: apakah rule-based cukup bagus?
# ─────────────────────────────────────────────────────────────────────────────
def quality_check(
    items:      list[dict],
    pdf_path:   Path,
    threshold_yield:      float = LLM_FALLBACK_RATIO,
    threshold_empty_name: float = LLM_EMPTY_NAME_RATIO,
) -> dict:
    """
    Return dict:
      ok:         bool    — True jika hasil rule-based dianggap cukup
      yield_ok:   bool    — yield (item/halaman) di atas threshold
      name_ok:    bool    — item_name kosong di bawah threshold
      total_pages: int
      total_items: int
      empty_names: int
    """
    doc          = fitz.open(str(pdf_path))
    total_pages  = len(doc)
    doc.close()

    total_items  = len(items)
    empty_names  = sum(1 for it in items if not str(it.get("item_name", "")).strip())

    # Yield: rata-rata item per halaman
    items_per_page = total_items / max(total_pages, 1)
    # Ekspektasi konservatif: minimal 0.5 item/halaman rata-rata
    yield_ok  = items_per_page >= 0.5 or total_items >= 5
    name_ratio = empty_names / max(total_items, 1)
    name_ok    = name_ratio < threshold_empty_name

    return {
        "ok":           yield_ok and name_ok,
        "yield_ok":     yield_ok,
        "name_ok":      name_ok,
        "total_pages":  total_pages,
        "total_items":  total_items,
        "empty_names":  empty_names,
        "items_per_page": round(items_per_page, 2),
        "name_empty_ratio": round(name_ratio, 2),
    }


# ─────────────────────────────────────────────────────────────────────────────
# VALIDATION FLAGS (untuk review layer)
# ─────────────────────────────────────────────────────────────────────────────
def validate_items(df: pd.DataFrame) -> pd.DataFrame:
    """
    Tambahkan kolom:
      flag_review  : True jika baris perlu dicek manual
      flag_reason  : alasan flag (string, bisa multi-alasan dipisah ';')
    """
    flags   = []
    reasons = []

    for _, row in df.iterrows():
        reason_list = []

        # 1. item_name kosong
        if not str(row.get("item_name", "")).strip():
            reason_list.append("item_name kosong")

        # 2. tarif null
        if pd.isna(row.get("tarif")):
            reason_list.append("tarif null")

        # 3. tarif terlalu kecil (< 1000 tapi bukan 0)
        tarif = row.get("tarif")
        if tarif is not None and not pd.isna(tarif):
            try:
                t = int(tarif)
                if 0 < t < 1000:
                    reason_list.append(f"tarif terlalu kecil ({t})")
                if t > 500_000_000:
                    reason_list.append(f"tarif terlalu besar ({t})")
            except (ValueError, TypeError):
                reason_list.append("tarif bukan integer")

        # 4. item_code kosong
        if not str(row.get("item_code", "")).strip():
            reason_list.append("item_code kosong")

        # 5. section kosong
        if not str(row.get("section", "")).strip():
            reason_list.append("section kosong")

        # 6. raw_price_text ada tapi tarif null (LLM gagal parse)
        raw = str(row.get("raw_price_text", "")).strip()
        if raw and raw != "-" and pd.isna(row.get("tarif")):
            reason_list.append(f"parse gagal (raw='{raw}')")

        flags.append(bool(reason_list))
        reasons.append("; ".join(reason_list))

    df = df.copy()
    df["flag_review"] = flags
    df["flag_reason"] = reasons
    return df


# ─────────────────────────────────────────────────────────────────────────────
# SAVE EXCEL dengan format review
# ─────────────────────────────────────────────────────────────────────────────
def save_review_excel(df: pd.DataFrame, output_path: Path) -> None:
    """
    Simpan Excel dengan dua sheet:
      'ALL'    — semua data
      'REVIEW' — hanya baris yang perlu dicek (flag_review=True)

    Baris yang perlu review di-highlight kuning.
    """
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter

    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = pd.ExcelWriter(str(output_path), engine="openpyxl")

    # ── Sheet ALL ──────────────────────────────────────────────────────────
    df.to_excel(writer, sheet_name="ALL", index=False)

    ws_all = writer.sheets["ALL"]
    yellow = PatternFill("solid", fgColor="FFFF99")
    red_ft = Font(color="CC0000", bold=True)

    # Header style
    for cell in ws_all[1]:
        cell.font = Font(bold=True)

    # Flag baris kuning
    flag_col_idx = df.columns.get_loc("flag_review") + 1  # 1-indexed
    for row_idx, is_flag in enumerate(df["flag_review"], start=2):
        if is_flag:
            for col_idx in range(1, len(df.columns) + 1):
                ws_all.cell(row=row_idx, column=col_idx).fill = yellow
            ws_all.cell(row=row_idx, column=flag_col_idx).font = red_ft

    # Auto-width kolom (maks 60)
    for col_idx, col_name in enumerate(df.columns, start=1):
        max_len = max(
            len(str(col_name)),
            df[col_name].astype(str).str.len().max() if len(df) > 0 else 0,
        )
        ws_all.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    # ── Sheet REVIEW ───────────────────────────────────────────────────────
    df_review = df[df["flag_review"]].copy()
    df_review.to_excel(writer, sheet_name="REVIEW", index=False)

    ws_rev = writer.sheets["REVIEW"]
    for cell in ws_rev[1]:
        cell.font = Font(bold=True)
    for row in ws_rev.iter_rows(min_row=2):
        for cell in row:
            cell.fill = yellow
    for col_idx, col_name in enumerate(df_review.columns, start=1):
        max_len = max(
            len(str(col_name)),
            df_review[col_name].astype(str).str.len().max() if len(df_review) > 0 else 0,
        )
        ws_rev.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    writer.close()
    print(f"  Excel saved → {output_path}")
    print(f"  Total baris : {len(df)}")
    print(f"  Perlu review: {df['flag_review'].sum()}")


# ─────────────────────────────────────────────────────────────────────────────
# PROSES SATU PDF
# ─────────────────────────────────────────────────────────────────────────────
def process_pdf(pdf_path: Path, use_llm_fallback: bool = True) -> list[dict]:
    """
    Proses satu PDF:
      1. Rule-based v9
      2. Quality check
      3. Jika gagal & use_llm_fallback → LLM
    """
    print(f"\n{'='*70}")
    print(f"  PDF: {pdf_path.name}")
    print(f"{'='*70}")

    # ── Step 1: Rule-based ────────────────────────────────────────────────
    print("  [1/3] Rule-based parser v9 ...")
    try:
        raw_rule = rule_parse_pdf(pdf_path)
        norm_rule = normalize_rule_items(raw_rule)
        print(f"        → {len(norm_rule)} item")
    except Exception as e:
        print(f"        ERROR rule-based: {e}")
        traceback.print_exc()
        norm_rule = []

    # ── Step 2: Quality check ─────────────────────────────────────────────
    print("  [2/3] Quality check ...")
    qc = quality_check(norm_rule, pdf_path)
    print(
        f"        total_pages={qc['total_pages']}  "
        f"total_items={qc['total_items']}  "
        f"items/page={qc['items_per_page']}  "
        f"empty_name={qc['name_empty_ratio']:.0%}"
    )

    if qc["ok"] or not use_llm_fallback:
        if qc["ok"]:
            print("        ✓ Rule-based OK, LLM fallback tidak diperlukan")
        else:
            print("        ! Rule-based kurang optimal, tapi LLM fallback dinonaktifkan")
        return norm_rule

    # ── Step 3: LLM fallback ──────────────────────────────────────────────
    reasons = []
    if not qc["yield_ok"]:
        reasons.append(f"yield rendah ({qc['items_per_page']} item/page)")
    if not qc["name_ok"]:
        reasons.append(f"item_name kosong {qc['name_empty_ratio']:.0%}")
    print(f"        ✗ Alasan fallback: {', '.join(reasons)}")
    print("  [3/3] LLM fallback (OpenAI) ...")

    try:
        raw_llm   = llm_parse_pdf(pdf_path)
        norm_llm  = normalize_llm_items(raw_llm, pdf_path.name)
        print(f"        → {len(norm_llm)} item dari LLM")

        # Gabungkan: rule jadi base, LLM jadi suplemen
        # Jika LLM jauh lebih banyak → pakai LLM
        if len(norm_llm) > len(norm_rule) * 1.5 or len(norm_rule) < 5:
            print("        → Menggunakan hasil LLM (lebih banyak)")
            return norm_llm
        else:
            print("        → Merge: rule-based + LLM supplement")
            # Tandai mana yang unik dari LLM (belum ada di rule)
            rule_keys = {
                (it["item_code"], it["item_name"], it["room_class"])
                for it in norm_rule
            }
            extras = [
                it for it in norm_llm
                if (it["item_code"], it["item_name"], it["room_class"]) not in rule_keys
            ]
            print(f"        → +{len(extras)} item unik dari LLM")
            return norm_rule + extras

    except Exception as e:
        print(f"        ERROR LLM: {e}")
        traceback.print_exc()
        print("        → Fallback ke hasil rule-based (meski tidak optimal)")
        return norm_rule


# ─────────────────────────────────────────────────────────────────────────────
# PROSES FOLDER / MULTI-PDF
# ─────────────────────────────────────────────────────────────────────────────
def process_folder_or_file(
    input_path:        Path,
    output_excel:      Path,
    output_json:       Optional[Path] = None,
    use_llm_fallback:  bool = True,
) -> pd.DataFrame:
    """Proses satu file atau seluruh folder."""
    if input_path.is_file():
        pdf_files = [input_path]
    else:
        pdf_files = sorted(input_path.rglob("*.pdf"))

    if not pdf_files:
        print(f"Tidak ada PDF ditemukan di {input_path}")
        return pd.DataFrame()

    print(f"Ditemukan {len(pdf_files)} PDF")

    all_items: list[dict] = []
    stats: dict[str, dict] = {}

    for pdf_path in pdf_files:
        try:
            items = process_pdf(pdf_path, use_llm_fallback=use_llm_fallback)
            all_items.extend(items)
            stats[pdf_path.name] = {"status": "OK", "items": len(items)}
        except Exception as e:
            print(f"  GAGAL: {pdf_path.name} — {e}")
            stats[pdf_path.name] = {"status": "GAGAL", "items": 0, "error": str(e)}

    if not all_items:
        print("Tidak ada item berhasil diekstrak.")
        return pd.DataFrame()

    # ── Buat DataFrame ────────────────────────────────────────────────────
    df = pd.DataFrame(all_items)

    # Pastikan kolom ada
    for col in ["source", "file", "page", "section", "item_code",
                "item_name", "sales_item_type", "room_class", "tarif", "raw_price_text"]:
        if col not in df.columns:
            df[col] = ""

    # Urutkan kolom
    df = df[[
        "source", "file", "page", "section",
        "item_code", "item_name", "sales_item_type",
        "room_class", "tarif", "raw_price_text",
    ]]

    # ── Hapus duplikat ────────────────────────────────────────────────────
    before = len(df)
    df = df.drop_duplicates(
        subset=["file", "section", "item_code", "item_name", "room_class"]
    )
    if before - len(df) > 0:
        print(f"\nDuplikat dihapus: {before - len(df)}")

    # ── Validasi & flag ───────────────────────────────────────────────────
    df = validate_items(df)

    # ── Simpan Excel ──────────────────────────────────────────────────────
    save_review_excel(df, output_excel)

    # ── Simpan JSON ───────────────────────────────────────────────────────
    if output_json:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        df_json = df.where(pd.notna(df), None)
        records = df_json.to_dict(orient="records")
        with open(output_json, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)
        print(f"  JSON saved  → {output_json}")

    # ── Ringkasan ─────────────────────────────────────────────────────────
    print(f"\n{'─'*70}")
    print("RINGKASAN")
    print(f"{'─'*70}")
    for fname, stat in stats.items():
        status = f"{stat['items']} item" if stat["status"] == "OK" else f"GAGAL — {stat.get('error', '')}"
        print(f"  {fname}: {status}")
    print(f"{'─'*70}")
    print(f"  Total: {len(df)} item dari {len(pdf_files)} PDF")
    print(f"  Perlu review: {df['flag_review'].sum()} baris")
    print(f"{'─'*70}")

    return df


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────
def main() -> None:
    global OPENAI_MODEL, PAGES_PER_CHUNK
    ap = argparse.ArgumentParser(
        description="Hybrid PDF tarif parser — rule-based v9 + OpenAI fallback"
    )
    ap.add_argument(
        "input",
        help="Path ke folder berisi PDF, atau satu file PDF"
    )
    ap.add_argument(
        "-o", "--output",
        default="output/result.xlsx",
        help="Path output Excel (default: output/result.xlsx)"
    )
    ap.add_argument(
        "--json",
        default=None,
        help="Path output JSON tambahan (opsional)"
    )
    ap.add_argument(
        "--no-llm",
        action="store_true",
        help="Nonaktifkan LLM fallback (hanya rule-based)"
    )
    ap.add_argument(
        "--pages-per-chunk",
        type=int,
        default=PAGES_PER_CHUNK,
        help=f"Halaman per chunk LLM (default: {PAGES_PER_CHUNK})"
    )
    ap.add_argument(
        "--model",
        default=OPENAI_MODEL,
        help=f"OpenAI model (default: {OPENAI_MODEL})"
    )
    args = ap.parse_args()

    OPENAI_MODEL    = args.model
    PAGES_PER_CHUNK = args.pages_per_chunk

    input_path  = Path(args.input)
    output_path = Path(args.output)
    json_path   = Path(args.json) if args.json else None

    if not input_path.exists():
        print(f"ERROR: {input_path} tidak ditemukan")
        sys.exit(1)

    process_folder_or_file(
        input_path=input_path,
        output_excel=output_path,
        output_json=json_path,
        use_llm_fallback=not args.no_llm,
    )


if __name__ == "__main__":
    main()
