"""
build_alert.py
==============
Membuat ``alert.txt`` di root repo: daftar per rumah sakit berisi

  A. PERUBAHAN BESAR terhadap PDF — hal-hal yang sengaja dibuat berbeda dari tulisan PDF
     (nama hasil OCR, kategori yang diisi, nama yang dilengkapi, baris yang dibuang, dll.).
  B. FLAG MENCURIGAKAN — dibiarkan sesuai PDF, tetapi perlu diketahui:
       1. harga janggal dalam satu item (< 20% atau > 5× median kelas lain),
       2. konflik tarif di file db ready (kategori + nama + golongan + kelas sama, tarif beda),
       3. tindakan yang sama tercatat di >1 golongan dalam satu daftar penggolongan,
       4. kode item sama dipakai untuk nama berbeda di halaman yang sama,
       5. item tanpa tarif sama sekali ([NO TARIFF]),
       6. catatan hasil pengecekan manual.

Bagian otomatis dihitung ulang dari output (JSON + db ready) setiap kali dijalankan.

Pemakaian:  python common/build_alert.py        (dipanggil juga di akhir run_all.py)
"""
from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import db_ready  # noqa: E402
import pipeline_buku_tarif as pl  # noqa: E402
import tariff_rules as tr  # noqa: E402

OUT = ROOT / "alert.txt"
LOW, HIGH = 0.2, 5.0

# ── A. perubahan besar terhadap PDF (per stem file) ──────────────────────────
UMUM = [
    "Tarif berupa teks (persen, rentang, 'Sesuai kebutuhan', 'Manual Input', dst.) → nama_layanan = "
    "'nama (teks)', tarif 0, per kelas kamar (aturan db ready).",
    "Awalan penomoran (A. / I. / 1. / a. / II.2 ...) di kategori & nama dibuang (db ready).",
    "Penggolongan: tiap tindakan di halaman penggolongan operasi = 1 baris baru, kelas "
    "UMUM/NON-KELAS, tarif 0, kolom 'golongan' = label golongan apa adanya. Baris tarif "
    "golongan yang memang bertarif (mis. Sewa OK Gol Kecil, Operasi Gol 1) TIDAK diubah, "
    "kolom golongan-nya kosong.",
    "Konflik tarif (kategori + nama + golongan + kelas sama, tarif beda) diberi pembeda nama "
    "(arahan user): (1) penanda di PDF dulu (judul/pita sub-tabel, kolom KAMAR OPERASI); "
    "(2) bila tidak ada, kode item → 'nama - <kode>'; (3) tanpa kode → 'nama - duplikat 1', "
    "'nama - duplikat 2', ... (urutan PDF). Daftarnya ada di bagian A tiap RS.",
]

PERUBAHAN = {
    "2026_Primaya Hospital Semarang": [
        "Hal. 148-207 PENGGOLONGAN OK (tanpa tarif) kini dibaca: 1.709 tindakan per spesialis "
        "(golongan Kecil/Sedang/Besar I-II/Khusus I-III) + 499 tindakan ORTOPEDI "
        "(kategori 'PENGGOLONGAN OK - ORTOPEDI - <sub-spesialis>', golongan KECIL ... KHUSUS III). "
        "Sel golongan yang menyambung dari halaman sebelumnya mewarisi golongan terakhir.",
        "Ortopedi: sub-spesialis yang hanya berisi '-' (tidak ada tindakan) tidak dibuat barisnya.",
        "Hal. 82 OX001-OX005 kolom RJ tertulis '127.000,00' (desimal ,00) → dibaca 127.000 "
        "(sebelumnya salah terbaca 12.700.000).",
        "Hal. 5 AD013-AD020: sel tarif teks gabungan 'Sesuai kebutuhan' diberlakukan ke semua item "
        "di sel gabungan tsb.",
        "Teks tarif di kolom TARIF ('7 % dari total biaya perawatan', 'Sesuai kebutuhan') dipindah "
        "dari nama item ke remarks → jadi 'nama (teks)' tarif 0.",
    ],
    "2026_Siloam Hospitals Bangka Belitung": [
        "Hal. 2: 15 item tanpa judul tabel diberi kategori 'ADMINISTRATIVE AND BED RENTAL' "
        "(disamakan dengan Siloam lain, sesuai arahan user; remarks ditandai).",
    ],
    "2026_Siloam Hospitals Banjarmasin": [
        "Hal. 31-44 harga tertulis tanpa titik ribuan (mis. 150000) → dibaca sebagai angka biasa.",
    ],
    "2026_Siloam Hospitals Surabaya": [
        "Hal. 70 = halaman ketentuan (bukan tabel tarif) → dilewati.",
    ],
    "2026_Siloam Sriwijaya Palembang": [],
    "2026_Mayapada Hospital Bandung": [
        "23 nama item (hal. 62, 68, 70, 98, 100, 103) memakai font tanpa pemetaan Unicode → nama "
        "dibaca dari gambar halaman (OCR visual), remarks 'NAMA DARI OCR ...'. Mohon dicek ejaannya.",
        "Baris 'TOTAL' tanpa kode di blok paket (Cath Lab, Broncos-Endos, ESWL, OT ROOM) → "
        "'<nama blok> - TOTAL'; anggota blok yang namanya generik tapi harganya beda antar blok "
        "diberi awalan '<nama blok> - '.",
        "Daftar golongan: penanda '(lanjutan' dibuang dari label golongan, kurung yang terpotong "
        "ditutup ('SPECIAL IV ( SPECIALIST GYNECOLOGY ONCOLOGY' → 'SPECIAL IV (SPECIALIST "
        "GYNECOLOGY ONCOLOGY)').",
        "Baris yang namanya hanya tanda '-' (tanpa kode & harga) dibuang.",
        "OT hal. 86 PLASTIC SURGERY blok MINOR: 'PLASTIC SURGERY MINOR' tertulis 2x (5.040.000 & "
        "2.730.000); yang kedua → 'OT ROOM PLASTIC SURGERY MINOR' mengikuti pola blok MODERATE/MAJOR "
        "di bawahnya (arahan user).",
        "Daftar golongan dua kolom: hal. 67 & 85 (tanpa baris judul 'NO KODE') kini dibelah kiri/"
        "kanan seperti halaman sebelumnya, golongan tiap kolom melanjutkan kolomnya (hal. 85 kiri "
        "SPECIAL I, kanan JANTUNG II; hal. 67 kiri SPECIAL, kanan SPECIAL I). Sebelumnya 2 tindakan "
        "menyatu dalam 1 nama ('... OPEN 25 0402042081024 PEMASANGAN ...'). Hal. 58 'LUDWIG' yang "
        "meluber ke kolom kanan dikembalikan ke kiri (no. 41 PALATOPLASTY tidak lagi hilang). "
        "Label 'JANTUNG I/II' (hal. 84-85) & 'MAYOR' (hal. 91) kini dikenali.",
        "Daftar golongan hal. 77-79 (Neuro Surgery): nama 2 baris yang baris atasnya TERPOTONG/"
        "tersembunyi di PDF (sel rata-bawah yang meluber) kini dipasang ke item yang benar, mis. "
        "0402041741002 'ANTERIOR CERVICAL DECOMPRESSION STABILIZATION (ACDF ACCF) 1 LEVEL' "
        "(sebelumnya '1 LEVEL'), 0402041741010 'EDAMS (ENCEPHALODUROARTERIOMYOSYNANGIOSIS) "
        "PROCEDURES', 0402041761017 'POSTERIOR CERVICAL DECOMPRESSION + LATERAL MESH >1 LEVEL'. "
        "Teks yang tersembunyi itu tidak terlihat saat PDF dibuka — mohon dicek.",
    ],
    "2026_Mayapada Hospital Surabaya": [
        "Baris 'TOTAL' tanpa kode di blok paket → '<nama blok> - TOTAL' (lihat Bandung).",
        "Daftar golongan: label 'Major (lanjutan' → 'Major' (penanda lanjutan dibuang).",
    ],
    "2026_Eka Hospital Pluit": [
        "Kolom KAMAR OPERASI (MINOR/MODERATE/MAJOR/SPECIAL, 1.616 item) → akhiran nama "
        "(arahan user): 'SKINTAG / SKINTAG BAYI' → 'SKINTAG / SKINTAG BAYI - MINOR'. Appendiktomi Per "
        "hal. 47 (MAJOR) & hal. 54 (SPECIAL) kini terbedakan.",
    ],
    "2026_RS Premier Jatinegara": [
        "Halaman PENGGOLONGAN (hal. 137-138, 140-162; tanpa tarif) kini dibaca: matriks "
        "SEDERHANA | GOLONGAN I-III | GOLONGAN KHUSUS (Kebidanan, Mata, Tumor Mata, THT, Tumor, "
        "Umum, Urologi), daftar Vaskuler & Endovaskuler (SEDANG (TANPA PEMBIUSAN), BESAR 1, ..., "
        "KHUSUS III) dan Orthopedi & Traumatologi (GOLONGAN KECIL ... KHUSUS III, kategori + "
        "'- <jenis penyakit>'). Satu sel matriks = satu tindakan; baris terbungkus disambung spasi.",
        "Bedah Saraf hal. 116-118 & Bedah Digestif hal. 120-121 (bertarif): tarif & nama tetap, "
        "kolom golongan diisi (OPERASI BESAR KHUSUS / OPERASI BESAR / OPERASI SEDANG / TINDAKAN "
        "LAIN; OPERASI KHUSUS I-III). Baris judul 'D. TINDAKAN LAIN' (tanpa tarif) tidak lagi "
        "menjadi baris [NO TARIFF]. Kode 'XVIII' yang menempel ke nama dipisah.",
        "Endoskopi hal. 101-103 (disetujui user): item setelah 'Diagnostik' masuk '<GASTROSKOPI/"
        "KOLONOSKOPI/ERCP> - TERAPI'; 'CLIPS TERAPI' hanya 2 baris; Dilatasi Esofagus s/d "
        "Mukosektomie + Skleroterapi → 'GASTROSKOPI - TERAPI'; Rectosigmoidoskopi, ENDOSONOGRAPHIE "
        "dan item berbintang = tindakan sendiri; kata terpotong disambung ('ENDOSONOGR APHIE' → "
        "'ENDOSONOGRAPHIE', 'Rectosigmodei skopi' → 'Rectosigmodeiskopi').",
        "Baris tingkat B/C tanpa nama (mis. Klinik Orthopedi hal. 30) → '<nama induk> B' / "
        "'<nama induk> C'; sub-baris '- Ringan' dsb. di bawah induk tanpa harga → "
        "'<induk> - Ringan'.",
        "Hemodialisa hal. 105: sub-judul baris ('HD Standar', 'Dengan SLED') jadi awalan nama.",
        "Hal. 39 'Angkat cerumen 1 telinga :' / '2 telinga ;' (tarif '-') tidak lagi jadi baris "
        "[NO TARIFF]; tarifnya ada di sub-baris 'Angkat cerumen 1 telinga - Ringan/Sedang/Berat' "
        "(arahan user).",
        "Bedah Saraf hal. 116-117: pita sub-judul di tengah tabel ('1. NEOPLASMA BASIS KRANIUM', "
        "'2. AVM / ANEURISMA', '1. FUSI KORPUS VERTEBRA', '2. LAMINEKTOMI', '3. TUMOR SPINAL', "
        "'1. BEDAH MIKRO', '1. NEOPLASMA / PROSES DESAK RUANG') disisipkan ke nama baris a./b./c. "
        "di bawahnya (sebelumnya 'a. Lama operasi > 4 jam' muncul 2x dengan tarif beda).",
    ],
}

# ── B6. catatan hasil pengecekan manual (dibiarkan sesuai PDF) ───────────────
MANUAL = {
    "2026_Primaya Hospital Semarang": [
        "Hal. 27 DX056 USG Fetomaternal + Foto: SUITE 5.965.000 jauh di atas P SUITE 1.396.000 "
        "(tertulis begitu di PDF, kemungkinan salah ketik).",
        "Penggolongan THT hal. 174-177: beberapa tindakan tertulis 2x dengan huruf besar/kecil "
        "berbeda (mis. 'Graft saraf kranial / perifer', 'Revisi operasi saraf kranial / perifer') "
        "→ di db ready jadi satu (dedup Title Case).",
        "Penggolongan THT hal. 175 'Kontrol Epistaksis dengan Ligasi Arteri etmoid /' dan hal. 174 "
        "'Eksisi lesi maxillary ... (excition lesion of maxillary sinus with other approach' memang "
        "terpotong di PDF.",
        "Penggolongan Ortopedi hal. 206 no. 48: satu sel berisi 2 tindakan ('Arthroscopy release "
        "lateral / medial epicondylitis' + 'Arthroscopic assisted for intraarticular fracture of "
        "elbow') → disimpan sebagai satu nama.",
        "Label golongan tidak seragam di PDF: per spesialis 'Kecil' / 'Besar I', Ortopedi 'KECIL' / "
        "'SEDANG I' — ditulis apa adanya.",
    ],
    "2026_Siloam Hospitals Surabaya": [
        "Hal. 36 MEDICAL EVACUATION NURSE: BASIC & STANDARD 25.000 sedangkan kelas lain 2.865.000 "
        "(sesuai PDF).",
    ],
    "2026_Eka Hospital Pluit": [
        "Hal. 40 S430100209 RE LAPARATOMI DENGAN PENYULIT: VIP (B) 1.320.000 (kelas lain ~10 juta, "
        "sesuai PDF).",
    ],
    "2026_RS Premier Jatinegara": [
        "Hal. 101-103 Endoskopi: kolom Sewa Alat & Operator berselang-seling memang begitu di PDF; "
        "hal. 103 RFA kolom Sewa Alat kosong di PDF.",
        "Hal. 102 item berbintang (*LIGASI HEMORRHOID, *PTBD, ...): Sewa Alat KELAS III 520.000 jauh "
        "di bawah kolom lain (sesuai PDF).",
        "Bedah Saraf hal. 118: kode XXI dipakai 2x ('Blok Saraf Perifer' dan 'Aspirasi Hematom') di PDF.",
        "Penggolongan Bedah Mata hal. 138 'Paracentesa Rekanalisasi Rupture' & Kebidanan hal. 137 "
        "'Insisi / Ekstirpasi Kista Bartholini - Tulisan Insisi Dibuang', 'Ekstirpasi Kista "
        "Bartholini - Dibuang': teks dalam satu sel ditulis apa adanya (termasuk catatan "
        "'Tulisan Insisi Dibuang').",
        "Penggolongan Orthopedi hal. 156 HAND: 'Nerve (Ekstremitas atas), Entrapment syndrome "
        "(others), decompression (unilateral)' tertulis 2x di PDF.",
    ],
}


def _rs_name(stem: str) -> str:
    return db_ready.RS_INFO.get(stem, ("", stem))[1]


def _outliers(items):
    out = []
    for it in items:
        v = {k: x for k, x in (it.get("prices") or {}).items()
             if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0}
        if len(v) < 3:
            continue
        med = statistics.median(v.values())
        for k, x in v.items():
            if x < med * LOW or x > med * HIGH:
                out.append(f"hal. {it['page']} {it.get('item_code') or '-'} {it['item_name'][:60]} | "
                           f"{k} = {x:,.0f} (median kelas lain {med:,.0f})".replace(",", "."))
    return out


def _konflik(db_path: Path):
    if not db_path.exists():
        return []
    df = pd.read_excel(db_path).fillna({pl.COL_GOLONGAN: ""})
    key = [pl.COL_KATEGORI, pl.COL_NAMA, pl.COL_GOLONGAN, pl.COL_KELAS]
    out = []
    for k, g in df[df.duplicated(subset=key, keep=False)].groupby(key, sort=False):
        tar = ", ".join(f"{t:,.0f}".replace(",", ".") for t in g[pl.COL_TARIF])
        gol = f" [golongan {k[2]}]" if k[2] else ""
        out.append(f"{k[0]} | {k[1]}{gol} | {k[3]}: {tar}")
    return out


def _multi_golongan(items):
    by = collections.defaultdict(set)
    pages = collections.defaultdict(set)
    for it in items:
        g = (it.get("golongan") or "").strip()
        if not g or (it.get("prices") and any(isinstance(v, (int, float)) for v in it["prices"].values())):
            continue
        k = (it.get("sales_item_type") or "", " ".join(it["item_name"].lower().split()))
        by[k].add(g)
        pages[k].add(it["page"])
    return [f"{t} | {n} → {', '.join(sorted(gs))} (hal. {', '.join(map(str, sorted(pages[(t, n)])))})"
            for (t, n), gs in by.items() if len(gs) > 1]


def _dup_codes(items):
    by = collections.defaultdict(set)
    for it in items:
        c = str(it.get("item_code") or "").strip()
        if c and not c.isdigit() and len(c) > 1:
            by[(it["page"], it.get("sales_item_type"), c)].add(it["item_name"].strip())
    return [f"hal. {p} kode {c}: " + " / ".join(sorted(ns)) for (p, t, c), ns in by.items() if len(ns) > 1]


def _no_tariff(items):
    import tariff_rules as tr
    out = []
    for it in items:
        if not (it.get("item_name") or it.get("item_code")):
            continue
        _, st = tr.item_rows(it)
        if st == "no_tariff":
            out.append(f"hal. {it['page']} {it.get('item_code') or '-'} {it['item_name'][:70]}")
    return out


def _block(title, lines, limit=None):
    if not lines:
        return [f"  {title}: -"]
    shown = lines if limit is None else lines[:limit]
    out = [f"  {title} ({len(lines)}):"] + [f"    - {x}" for x in shown]
    if limit is not None and len(lines) > limit:
        out.append(f"    ... (+{len(lines) - limit} lagi)")
    return out


def build() -> Path:
    jsons = sorted(p for p in ROOT.glob("*/output/*.json"))
    L = ["ALERT — flag mencurigakan & perubahan besar terhadap PDF",
         "=" * 72,
         "File ini dibuat otomatis oleh common/build_alert.py (dijalankan di akhir run_all.py).",
         "Harga yang tampak janggal DIBIARKAN SESUAI PDF; daftar di bawah untuk dicek manusia.",
         "",
         "Berlaku untuk semua RS:"] + [f"  * {x}" for x in UMUM] + [""]
    for js in jsons:
        stem = js.stem
        items = json.loads(js.read_text(encoding="utf-8"))
        db = js.parent / db_ready.DB_DIRNAME / f"{stem}{pl.OUTPUT_SUFFIX}.xlsx"
        L += ["#" * 72, f"# {_rs_name(stem)}  ({js.relative_to(ROOT)})", "#" * 72,
              "A. PERUBAHAN BESAR TERHADAP PDF"]
        _, renamed = tr.disambiguate(items, pl.normalize_kelas)
        chg = list(PERUBAHAN.get(stem, []))
        if renamed:
            chg.append(f"Nama dibedakan karena konflik tarif ({len(renamed)} item): " + "; ".join(renamed))
        L += [f"  - {x}" for x in chg] or ["  -"]
        L += ["B. FLAG MENCURIGAKAN (dibiarkan sesuai PDF)"]
        L += _block("1. Harga janggal dalam satu item (<20% / >5x median kelas lain)", _outliers(items))
        L += _block("2. Konflik tarif di db ready (nama+kategori+golongan+kelas sama, tarif beda)",
                    _konflik(db))
        L += _block("3. Tindakan sama di >1 golongan dalam satu daftar penggolongan", _multi_golongan(items))
        L += _block("4. Kode item sama untuk nama berbeda (halaman sama)", _dup_codes(items))
        L += _block("5. Item tanpa tarif sama sekali ([NO TARIFF])", _no_tariff(items), limit=40)
        L += _block("6. Catatan pengecekan manual", MANUAL.get(stem, []))
        L.append("")
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    return OUT


if __name__ == "__main__":
    print(build())
