"""
db_ready.py
===========
Membuat file siap-database dari output parser (JSON) dengan aturan
pipeline_buku_tarif.py (salinan asli di folder ini, fungsinya dipakai langsung):

    <RS>/output/<nama>.json
        → <RS>/output/db ready/<nama>_normalized_notDuplicate.xlsx
        (+ laporan cek kualitas: <RS>/output/_laporan_db_ready.xlsx, DI LUAR folder db ready)

Langkah:
  0. CLEANING awalan penomoran (permintaan user): "A. ", "B. ", "I. ", "II.2 ", "II.2.2 ",
     "G. 1.2 ", "1. ", "a. " dihapus — HANYA awalannya, barisnya tetap.
       - kategori_harga : di depan teks ("A. SEWA KAMAR" → "SEWA KAMAR")
       - nama_layanan   : di depan teks dan di depan tiap bagian setelah " - "
                          ("Kranioplasti - a. Lama operasi" → "Kranioplasti - Lama operasi")
       - Pengecualian singkatan nama organisme: "H. PYLORI ..." tidak diubah.
  1. WIDE → LONG (pipeline step 1, dibaca dari JSON):
       - tiap kolom harga = kelas_kamar; sel "-"/kosong di-skip
       - semua kelas kosong → 1 baris "[NO TARIFF]", kelas "Harga", tarif 0
       - sel tarif berupa TEKS tidak dibuang: baris tetap ada, tarif kosong, teks asli
         dicatat di flag_nan (mis. Eka "PASIEN UMUM | 9.5% Dari Total Tagihan")
       - item tanpa kolom harga sama sekali (daftar golongan tindakan Mayapada) dilewati
       - kategori_harga = section; bila kosong → sales_item_type
  2-6. pipeline_buku_tarif.transform(): mapping kelas_kamar, UPPERCASE/Title Case,
       kolom group (group_non_group, nama_group, rumah_sakit, pct_increase, tahun),
       dedup (kategori_harga, nama_layanan, kelas_kamar, tarif), flag_nan.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline_buku_tarif as pl  # noqa: E402

TAHUN = 2026

# ── tambahan konfigurasi pipeline (disetujui user) ───────────────────────────
pl.MAPPING_EXACT.update({
    # kolom tarif tunggal di PDF baru → UMUM/NON-KELAS
    "TARIF (RP)": "UMUM/NON-KELAS",
    "TARIF (RP) PERHARI": "UMUM/NON-KELAS",
    "TARIF (RP) PER 1 X PERTEMUAN": "UMUM/NON-KELAS",
    "JUMLAH (RP)": "UMUM/NON-KELAS",
    "HARGA (RP)": "UMUM/NON-KELAS",
})
pl.GROUP_NAMES.update({"Eka": "Eka", "Premier": "Premier"})

# nama file PDF (stem) → (nama_group, rumah_sakit). Penamaan rumah_sakit mengikuti
# daftar master user; yang tidak ada di daftar mengikuti format sejenis.
RS_INFO = {
    "2026_Primaya Hospital Semarang": ("Primaya", "Primaya Hospital Semarang"),
    "2026_Siloam Hospitals Bangka Belitung": ("Siloam", "RS Siloam Bangka Belitung"),
    "2026_Siloam Hospitals Banjarmasin": ("Siloam", "RS Siloam Banjarmasin"),
    "2026_Siloam Hospitals Surabaya": ("Siloam", "RS Siloam Surabaya"),
    "2026_Siloam Sriwijaya Palembang": ("Siloam", "RS Siloam Sriwijaya Palembang"),
    "2026_Mayapada Hospital Bandung": ("Mayapada", "Mayapada Hospital Bandung"),
    "2026_Mayapada Hospital Surabaya": ("Mayapada", "Mayapada Hospital Surabaya"),
    "2026_Eka Hospital Pluit": ("Eka", "Eka Hospital Pluit"),
    "2026_RS Premier Jatinegara": ("Premier", "RS Premier Jatinegara"),
}

DB_DIRNAME = "db ready"

# ── step 0: hapus awalan penomoran ───────────────────────────────────────────
# huruf/romawi + titik (+ angka bertingkat, titik akhir opsional): "A. ", "II.2 ", "G. 1.2 "
# angka + titik WAJIB diakhiri titik: "1. ", "2.1. " (agar "1.5 Tesla" tidak terpotong)
PREFIX_RE = re.compile(
    r"^(?:(?:[A-Za-z]|[IVX]{1,5})\.(?:\s?\d{1,3}(?:\.\d{1,3})*)?\.?|\d{1,3}(?:\.\d{1,3})*\.)\s+(?=\S)")
KEEP_ABBR = {"PYLORI", "COLI", "AUREUS", "TUBERCULOSIS", "GONDII", "TRACHOMATIS",
             "PNEUMONIAE", "DIFFICILE", "TYPHI", "ALBICANS", "VAGINALIS", "PALLIDUM"}


def strip_prefix(text: str) -> str:
    if not text:
        return text
    m = PREFIX_RE.match(text)
    if not m:
        return text
    rest = text[m.end():]
    first = rest.split()[0].strip(",.()").upper() if rest.split() else ""
    if first in KEEP_ABBR:
        return text
    return rest.strip() or text


def strip_prefix_segments(name: str) -> str:
    """Hapus awalan di depan nama dan di depan tiap bagian setelah ' - '."""
    return " - ".join(strip_prefix(seg) for seg in name.split(" - "))


# ── step 1: JSON → long ──────────────────────────────────────────────────────
def json_to_records(items: list[dict], stats: dict, warnings: list) -> list[dict]:
    out = []
    for it in items:
        name = pl.clean_text(it.get("item_name"))
        prices = it.get("prices") or {}
        raw = it.get("raw_price_text") or {}
        if not name and not pl.clean_text(it.get("item_code")):
            continue
        kategori = pl.clean_text(it.get("section")) or pl.clean_text(it.get("sales_item_type"))
        kategori = strip_prefix(kategori)
        nama = strip_prefix_segments(name)
        remarks = pl.clean_text(it.get("remarks"))

        if not prices:
            if not remarks or str(it.get("section", "")).startswith("DAFTAR GOLONGAN"):
                stats["item_tanpa_kolom_harga"] += 1
                continue
            # tarif berupa teks (mis. "9.5% Dari Total Tagihan") → simpan, tarif kosong
            stats["sel_tarif_teks"] += 1
            warnings.append(f"hal.{it.get('page')} {nama!r}: tarif berupa teks {remarks!r}")
            out.append({pl.COL_KATEGORI: kategori, pl.COL_NAMA: nama, pl.COL_KELAS: pl.NO_TARIFF_CLASS,
                        pl.COL_TARIF: None, "_catatan": f"teks asli tarif: {remarks}"})
            continue

        stats["baris_sumber"] += 1
        rows = []
        for cls, v in prices.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                rows.append((cls, v, ""))
                continue
            rt = pl.clean_text(raw.get(cls))
            if pl.is_dash(rt):
                continue
            stats["sel_tarif_teks"] += 1
            warnings.append(f"hal.{it.get('page')} {nama!r}, kolom {cls!r}: tarif berupa teks {rt!r}")
            rows.append((cls, None, f"teks asli tarif: {rt}"))
        if not rows and remarks and not str(it.get("section", "")).startswith("DAFTAR GOLONGAN") \
                and "TIDAK TERBACA" not in remarks:
            # tarif berupa teks di kolom harga (mis. Primaya AD005 "7 % dari total biaya
            # perawatan") → baris tetap ada, tarif kosong, teks asli dicatat (pipeline step 1)
            stats["sel_tarif_teks"] += 1
            warnings.append(f"hal.{it.get('page')} {nama!r}: tarif berupa teks {remarks!r}")
            rows = [(next(iter(prices)), None, f"teks asli tarif: {remarks}")]
        if not rows:
            out.append({pl.COL_KATEGORI: kategori, pl.COL_NAMA: f"{nama} {pl.NO_TARIFF_TAG}".strip(),
                        pl.COL_KELAS: pl.NO_TARIFF_CLASS, pl.COL_TARIF: 0, "_catatan": ""})
            stats["baris_no_tariff"] += 1
            continue
        for cls, v, cat in rows:
            out.append({pl.COL_KATEGORI: kategori, pl.COL_NAMA: nama, pl.COL_KELAS: cls,
                        pl.COL_TARIF: v, "_catatan": cat})
    return out


def build(json_path: Path) -> dict:
    stem = json_path.stem
    nama_group, rumah_sakit = RS_INFO.get(stem, (json_path.parents[1].name.split()[0],
                                                 re.sub(r"^\d{4}_", "", stem)))
    items = json.loads(json_path.read_text(encoding="utf-8"))
    stats = {"group": nama_group, "file": json_path.name, "rumah_sakit": rumah_sakit,
             "baris_sumber": 0, "baris_no_tariff": 0, "sel_tarif_teks": 0,
             "item_tanpa_kolom_harga": 0}
    warnings: list[str] = []
    records = json_to_records(items, stats, warnings)
    kelas_log: dict = {}
    df, konflik = pl.transform(records, nama_group, rumah_sakit, TAHUN, stats, kelas_log)

    db_dir = json_path.parent / DB_DIRNAME
    dst = db_dir / f"{stem}{pl.OUTPUT_SUFFIX}.xlsx"
    pl.write_output(dst, df)
    stats["output"] = str(dst)

    # laporan cek kualitas (di luar folder db ready)
    lap = json_path.parent / f"_laporan_db_ready_{stem}.xlsx"
    df_map = pd.DataFrame([{"kelas_asli": a, "kelas_baru": b, "jumlah_baris": n}
                           for (a, b), n in sorted(kelas_log.items(), key=lambda x: -x[1])])
    with pd.ExcelWriter(lap, engine="openpyxl") as w:
        pd.DataFrame([stats]).to_excel(w, sheet_name="Rekap", index=False)
        pl.cek_format(df).to_excel(w, sheet_name="Cek_Format", index=False)
        (df.groupby(pl.COL_KELAS).size().reset_index(name="jumlah_baris")
         .sort_values("jumlah_baris", ascending=False)).to_excel(w, sheet_name="Unique_Kelas_Kamar", index=False)
        df_map.to_excel(w, sheet_name="Mapping_Kelas_Terpakai", index=False)
        df[df[pl.COL_FLAG] != pl.FLAG_OK].to_excel(w, sheet_name="Baris_Flag_NaN", index=False)
        pl.cek_whitespace(df).to_excel(w, sheet_name="Whitespace_Anomali", index=False)
        if len(konflik):
            konflik.to_excel(w, sheet_name="Konflik_Tarif", index=False)
        if warnings:
            pd.DataFrame({"peringatan": warnings}).to_excel(w, sheet_name="Peringatan", index=False)
    pl.autofit(lap)
    stats["laporan"] = str(lap)
    stats["cek_format"] = {r["kolom"]: int(r["jumlah_melanggar"]) for _, r in pl.cek_format(df).iterrows()}
    return stats


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(build(Path(p)))
