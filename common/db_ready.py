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
  ATURAN TAMBAHAN (user):
     - tarif persen / rentang / keterangan ("Sesuai kurs", "Manual Input") → nama_layanan =
       "nama (teks harga)", tarif = 0 (per kelas kamar)
     - kategori_harga = section + " - " + sales_item_type, bagian berulang ditulis sekali
  1. WIDE → LONG (pipeline step 1, dibaca dari JSON):
       - tiap kolom harga = kelas_kamar; sel "-"/kosong di-skip
       - semua kelas kosong → 1 baris "[NO TARIFF]", kelas "Harga", tarif 0
       - sel tarif berupa TEKS tidak dibuang: lihat aturan tambahan di atas (tarif 0)
       - item daftar penggolongan tindakan (tanpa tarif) → 1 baris baru, kelas
         "UMUM/NON-KELAS", tarif 0, kolom golongan = label golongan (permintaan user)
  2-6. pipeline_buku_tarif.transform(): mapping kelas_kamar, UPPERCASE/Title Case,
       kolom group (group_non_group, nama_group, rumah_sakit, pct_increase, tahun),
       dedup (service_code, kategori_harga, nama_layanan, golongan, kelas_kamar, tarif); cek nilai
       kosong (flag NaN) hanya di laporan — kolom flag_nan tidak ditulis (permintaan user).
     service_code (kolom paling kiri) = kode item; nomor urut → kosong (lihat tariff_rules).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline_buku_tarif as pl  # noqa: E402
import tariff_rules as tr  # noqa: E402

TAHUN = 2026

# ── tambahan konfigurasi pipeline (disetujui user) ───────────────────────────
pl.MAPPING_EXACT.update({
    # kolom tarif tunggal di PDF baru → UMUM/NON-KELAS
    "TARIF (RP)": "UMUM/NON-KELAS",
    "TARIF (RP) PERHARI": "UMUM/NON-KELAS",
    "TARIF (RP) PER 1 X PERTEMUAN": "UMUM/NON-KELAS",
    "JUMLAH (RP)": "UMUM/NON-KELAS",
    "HARGA (RP)": "UMUM/NON-KELAS",
    "FEES": "UMUM/NON-KELAS",
    # MIKA: kolom tarif tunggal
    "TARIF (RP.)": "UMUM/NON-KELAS",
    "TARIF(RP)": "UMUM/NON-KELAS",
    "TARIF 2027": "UMUM/NON-KELAS",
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

# folder RS → nama_group bila stem tidak ada di RS_INFO (default: kata pertama nama folder)
GROUP_BY_FOLDER = {"Mitra Keluarga": "MIKA"}

DB_DIRNAME = "db ready"

# ── step 0-1: awalan nomor, kategori, tarif teks, wide → long (lihat tariff_rules.py) ──
strip_prefix = tr.strip_prefix
strip_prefix_segments = tr.strip_prefix_segments


def json_to_records(items: list[dict], stats: dict, warnings: list) -> list[dict]:
    out = []
    items, renamed = tr.disambiguate(items, pl.normalize_kelas)
    stats["nama_dibedakan"] = len(renamed)
    for it in items:
        name = pl.clean_text(it.get("item_name"))
        if not name and not pl.clean_text(it.get("item_code")):
            continue
        rows, status = tr.item_rows(it, strip=True)
        if status == "skip":
            stats["item_tanpa_kolom_harga"] += 1
            continue
        stats["baris_sumber"] += 1
        kategori = tr.kategori_harga(it.get("section"), it.get("sales_item_type"), strip=True)
        nama = tr.strip_prefix_segments(name)
        gol = pl.clean_text(it.get("golongan"))
        kode = tr.service_code(it)
        if status == "no_tariff":
            out.append({pl.COL_KODE: kode, pl.COL_KATEGORI: kategori,
                        pl.COL_NAMA: f"{nama} {pl.NO_TARIFF_TAG}".strip(),
                        pl.COL_GOLONGAN: gol, pl.COL_KELAS: pl.NO_TARIFF_CLASS, pl.COL_TARIF: 0,
                        "_catatan": ""})
            stats["baris_no_tariff"] += 1
            continue
        if status == "golongan":
            stats["baris_penggolongan"] += 1
        for cls, nm, tarif, cat in rows:
            if cat:
                stats["sel_tarif_teks"] += 1
            out.append({pl.COL_KODE: kode, pl.COL_KATEGORI: kategori, pl.COL_NAMA: nm, pl.COL_GOLONGAN: gol,
                        pl.COL_KELAS: cls, pl.COL_TARIF: tarif, "_catatan": ""})
    return out


def build(json_path: Path) -> dict:
    stem = json_path.stem
    folder = json_path.parents[1].name
    nama_group, rumah_sakit = RS_INFO.get(stem, (GROUP_BY_FOLDER.get(folder, folder.split()[0]),
                                                 re.sub(r"^\d{4}_", "", stem)))
    m = re.match(r"^(\d{4})_", stem)
    tahun = int(m.group(1)) if m else TAHUN          # tahun dari awalan nama file (MIKA: 2027_...)
    items = json.loads(json_path.read_text(encoding="utf-8"))
    stats = {"group": nama_group, "file": json_path.name, "rumah_sakit": rumah_sakit, "tahun": tahun,
             "baris_sumber": 0, "baris_no_tariff": 0, "sel_tarif_teks": 0,
             "item_tanpa_kolom_harga": 0, "baris_penggolongan": 0}
    warnings: list[str] = []
    records = json_to_records(items, stats, warnings)
    kelas_log: dict = {}
    df, konflik = pl.transform(records, nama_group, rumah_sakit, tahun, stats, kelas_log)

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
