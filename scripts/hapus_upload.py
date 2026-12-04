"""Hapus (revert) data yang sudah di-upload dengan upload_tarif.py / upload_golongan.py,
berdasarkan NAMA RS + TAHUN yang ada di file CSV/Excel. Semua shard dicek, jadi tidak
perlu tahu data RS itu ada di shard mana.

    cd scripts
    # 1) cek dulu (tidak menghapus apa pun):
    python hapus_upload.py --tarif "../csv/db ready - tarif" --golongan "../csv/db ready - penggolongan"
    # 2) hapus sungguhan (diminta mengetik HAPUS untuk konfirmasi):
    python hapus_upload.py --tarif "../csv/db ready - tarif" --golongan "../csv/db ready - penggolongan" --execute

--tarif / --golongan menerima file, folder, atau pola glob (boleh lebih dari satu).
CSV boleh dipisah ',' atau ';'.

Yang dihapus:
  TARIF (tiap shard di SHARDS):
    1. tarif_v2: baris dengan rumah_sakit_id = RS di CSV dan tahun = tahun di CSV.
       Data RS yang sama di tahun lain TIDAK disentuh.
    2. Filter yang hanya dipakai data yang dihapus: baris layanan_ref, kategori_ref,
       kelas_kamar_ref yang tadi dipakai dan sekarang tidak dipakai tarif_v2 lagi.
    3. RS yang sudah tidak punya baris tarif_v2 sama sekali: rumah_sakit_ref dan
       rumahsakit (master RS) dihapus.
    4. refresh_filters() dipanggil supaya dropdown filter website ikut bersih.
  GOLONGAN (project GOLONGAN_URL):
    golongan_operasi: baris dengan rumah_sakit = RS di CSV (+ tahun bila tabelnya
    punya kolom tahun).

Kredensial sama dengan upload_tarif.py / upload_golongan.py (scripts/.env).
"""
import argparse
import os
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
from postgrest.exceptions import APIError
from postgrest.types import ReturnMethod

from upload_tarif import Progress, expand_paths, fmt_int, load_env, read_table, shard_config

PAGE = 1000          # PostgREST mengembalikan paling banyak 1000 baris per request
ID_CHUNK = 200       # jumlah id per filter in.(...) supaya URL tidak terlalu panjang
REF_TABLES = {"kategori_ref": "kategori_id", "kelas_kamar_ref": "kelas_kamar_id",
              "layanan_ref": "layanan_id"}


# ── membaca CSV ──────────────────────────────────────────────────────────────
def read_targets(paths: list, need_tahun: bool) -> dict:
    """{nama RS: set(tahun)} dari semua file. Tahun kosong -> set() (= semua tahun)."""
    targets = defaultdict(set)
    for path in expand_paths(paths):
        df = read_table(path)
        if "rumah_sakit" not in df.columns:
            sys.exit(f"{path}: kolom rumah_sakit tidak ada")
        if need_tahun and "tahun" not in df.columns:
            sys.exit(f"{path}: kolom tahun tidak ada")
        df["rumah_sakit"] = df["rumah_sakit"].astype(str).str.strip()
        for rs, g in df.groupby("rumah_sakit"):
            if "tahun" in df.columns:
                targets[rs].update(int(t) for t in g["tahun"].dropna().unique())
            else:
                targets[rs]
        print(f"  {path}: {fmt_int(len(df))} baris, RS: {', '.join(sorted(df['rumah_sakit'].unique()))}")
    return dict(targets)


# ── helper query ─────────────────────────────────────────────────────────────
def count(db, table: str, **eq) -> int:
    q = db.table(table).select("*", count="exact", head=True)
    for k, v in eq.items():
        q = q.eq(k, v)
    return q.execute().count or 0


def fetch_all(db, table: str, columns: str, **eq) -> list:
    """Semua baris (per 1000) yang cocok dengan filter eq, urut id."""
    out, start = [], 0
    while True:
        q = db.table(table).select(columns)
        for k, v in eq.items():
            q = q.eq(k, v)
        rows = q.order("id").range(start, start + PAGE - 1).execute().data
        out += rows
        if len(rows) < PAGE:
            return out
        start += PAGE


def delete_eq(db, table: str, **eq) -> None:
    q = db.table(table).delete(returning=ReturnMethod.minimal)
    for k, v in eq.items():
        q = q.eq(k, v)
    q.execute()


def delete_ids(db, table: str, ids: list, bar=None) -> list:
    """Hapus per potongan id. Return id yang gagal (mis. masih dipakai tabel lain lewat FK)."""
    failed = []
    for i in range(0, len(ids), ID_CHUNK):
        chunk = ids[i:i + ID_CHUNK]
        try:
            db.table(table).delete(returning=ReturnMethod.minimal).in_("id", chunk).execute()
        except APIError:
            for one in chunk:                       # cari id yang bermasalah satu per satu
                try:
                    db.table(table).delete(returning=ReturnMethod.minimal).eq("id", one).execute()
                except APIError as e1:
                    failed.append((one, e1.message))
        if bar:
            bar.add(len(chunk))
    return failed


# ── TARIF ────────────────────────────────────────────────────────────────────
def plan_tarif(clients: dict, targets: dict) -> list:
    """[(shard, rs, rs_id, tahun, n_hapus, n_total_rs)] untuk semua shard."""
    plan, found = [], set()
    for sid, db in clients.items():
        refs = db.table("rumah_sakit_ref").select("id,nama").in_("nama", list(targets)).execute().data
        for ref in refs:
            rs, rs_id = ref["nama"], ref["id"]
            total = count(db, "tarif_v2", rumah_sakit_id=rs_id)
            for tahun in sorted(targets[rs]):
                n = count(db, "tarif_v2", rumah_sakit_id=rs_id, tahun=tahun)
                plan.append((sid, rs, rs_id, tahun, n, total))
                if n:
                    found.add(rs)
    print("\nRencana TARIF (tarif_v2):")
    for sid, rs, rs_id, tahun, n, total in plan:
        sisa = total - sum(p[4] for p in plan if p[0] == sid and p[2] == rs_id)
        note = "  -> RS dihapus dari filter" if n and sisa == 0 else f"  (tersisa {fmt_int(sisa)} baris tahun lain)" if n else ""
        print(f"  shard {sid}  {fmt_int(n):>8} baris  {rs}  tahun {tahun}{note}")
    for rs in sorted(set(targets) - found):
        print(f"  -         0 baris  {rs}  (tidak ditemukan di shard mana pun untuk tahun "
              f"{', '.join(map(str, sorted(targets[rs]))) or '-'})")
    return [p for p in plan if p[4]]


def delete_tarif_rows(db, rs_id: int, tahun: int) -> dict:
    """Hapus baris satu RS + tahun; return id filter yang dipakai baris itu."""
    used = {col: set() for col in REF_TABLES.values()}
    for r in fetch_all(db, "tarif_v2", "id," + ",".join(used), rumah_sakit_id=rs_id, tahun=tahun):
        for col in used:
            if r[col] is not None:
                used[col].add(r[col])
    try:
        delete_eq(db, "tarif_v2", rumah_sakit_id=rs_id, tahun=tahun)           # satu statement
    except APIError as err:
        # terlalu besar untuk satu statement (timeout) -> per kategori
        print(f"    satu kali hapus gagal ({err.message}); dihapus per kategori...")
        for k in sorted(used["kategori_id"]):
            delete_eq(db, "tarif_v2", rumah_sakit_id=rs_id, tahun=tahun, kategori_id=k)
        if count(db, "tarif_v2", rumah_sakit_id=rs_id, tahun=tahun):          # kategori kosong (NULL)
            ids = [r["id"] for r in fetch_all(db, "tarif_v2", "id", rumah_sakit_id=rs_id, tahun=tahun)]
            delete_ids(db, "tarif_v2", ids)
    left = count(db, "tarif_v2", rumah_sakit_id=rs_id, tahun=tahun)
    if left:
        sys.exit(f"    masih tersisa {left} baris, berhenti. Jalankan ulang script ini.")
    return used


def orphan_ids(db, table: str, candidates: set) -> list:
    """Id di `table` yang sudah tidak dipakai tarif_v2 sama sekali."""
    out, cand = [], sorted(candidates)
    for i in range(0, len(cand), ID_CHUNK):
        chunk = cand[i:i + ID_CHUNK]
        rows = (db.table(table).select("id,tarif_v2(id)").in_("id", chunk)
                .limit(1, foreign_table="tarif_v2").execute().data)
        out += [r["id"] for r in rows if not r["tarif_v2"]]
    return out


def execute_tarif(clients: dict, plan: list) -> None:
    by_shard = defaultdict(list)
    for p in plan:
        by_shard[p[0]].append(p)
    for sid, items in by_shard.items():
        db = clients[sid]
        print(f"\nshard {sid}:")
        used = {col: set() for col in REF_TABLES.values()}
        for _, rs, rs_id, tahun, n, _ in items:
            print(f"  hapus {fmt_int(n)} baris  {rs}  tahun {tahun}")
            for col, ids in delete_tarif_rows(db, rs_id, tahun).items():
                used[col] |= ids

        print("  filter yang tidak dipakai lagi:")
        for table, col in REF_TABLES.items():
            try:
                orphans = orphan_ids(db, table, used[col])
            except APIError as err:
                print(f"    {table}: dilewati, tidak bisa dicek ({err.message})")
                continue
            failed = delete_ids(db, table, orphans)
            print(f"    {table}: {fmt_int(len(orphans) - len(failed))} dihapus "
                  f"(dari {fmt_int(len(used[col]))} yang dipakai RS ini)")
            for fid, msg in failed[:5]:
                print(f"      id {fid} tidak bisa dihapus (masih dipakai tabel lain?): {msg}")

        for rs_id, rs in sorted({(p[2], p[1]) for p in items}):
            if count(db, "tarif_v2", rumah_sakit_id=rs_id):
                continue                                   # masih ada data tahun lain
            for table, col, val in (("rumah_sakit_ref", "id", rs_id), ("rumahsakit", "rumah_sakit", rs)):
                try:
                    delete_eq(db, table, **{col: val})
                    print(f"  {table}: '{rs}' dihapus")
                except APIError as err:
                    print(f"  {table}: '{rs}' tidak bisa dihapus ({err.message})")

        try:
            db.rpc("refresh_filters").execute()
            print("  refresh_filters: ok")
        except APIError as err:
            print(f"  refresh_filters GAGAL ({err.message}); jalankan  select refresh_filters();  "
                  f"di SQL Editor shard {sid}.")


# ── GOLONGAN ─────────────────────────────────────────────────────────────────
def golongan_has_tahun(db) -> bool:
    try:
        db.table("golongan_operasi").select("tahun").limit(1).execute()
        return True
    except APIError:
        return False


def plan_golongan(db, targets: dict) -> list:
    has_tahun = golongan_has_tahun(db)
    plan = []
    print("\nRencana GOLONGAN (golongan_operasi):")
    if not has_tahun:
        print("  (tabel tidak punya kolom tahun: semua baris RS ini dihapus)")
    for rs in sorted(targets):
        years = sorted(targets[rs]) if has_tahun and targets[rs] else [None]
        for tahun in years:
            eq = {"rumah_sakit": rs} if tahun is None else {"rumah_sakit": rs, "tahun": tahun}
            n = count(db, "golongan_operasi", **eq)
            print(f"  {fmt_int(n):>8} baris  {rs}" + (f"  tahun {tahun}" if tahun else "")
                  + ("" if n else "  (tidak ditemukan)"))
            if n:
                plan.append((rs, eq, n))
    return plan


def execute_golongan(db, plan: list) -> None:
    print("\ngolongan:")
    for rs, eq, n in plan:
        try:
            delete_eq(db, "golongan_operasi", **eq)
        except APIError as err:
            print(f"  satu kali hapus gagal ({err.message}); dihapus per id...")
            delete_ids(db, "golongan_operasi", [r["id"] for r in fetch_all(db, "golongan_operasi", "id", **eq)])
        left = count(db, "golongan_operasi", **eq)
        print(f"  {rs}: {fmt_int(n - left)} dihapus" + (f", TERSISA {left}" if left else ""))
    try:
        db.rpc("refresh_filters").execute()
        print("  refresh_filters: ok")
    except APIError:
        pass                                    # project golongan mungkin tidak punya fungsi ini


# ── main ─────────────────────────────────────────────────────────────────────
def main() -> None:
    ap = argparse.ArgumentParser(description="Hapus data upload sesuai RS + tahun di CSV")
    ap.add_argument("--tarif", nargs="*", default=[], help="CSV/Excel tarif (file, folder, glob)")
    ap.add_argument("--golongan", nargs="*", default=[], help="CSV golongan (file, folder, glob)")
    ap.add_argument("--execute", action="store_true", help="benar-benar menghapus (tanpa ini: cek saja)")
    args = ap.parse_args()
    if not args.tarif and not args.golongan:
        ap.error("isi --tarif dan/atau --golongan")

    load_env(Path(__file__).with_name(".env"))
    from supabase import create_client

    tarif_plan, gol_plan, gol_db, clients = [], [], None, {}
    if args.tarif:
        print("CSV tarif:")
        targets = read_targets(args.tarif, need_tahun=True)
        clients = {sid: create_client(url, key) for sid, (url, key) in shard_config().items()}
        tarif_plan = plan_tarif(clients, targets)
    if args.golongan:
        print("\nCSV golongan:")
        targets = read_targets(args.golongan, need_tahun=False)
        url, key = os.environ.get("GOLONGAN_URL"), os.environ.get("GOLONGAN_SERVICE_KEY")
        if not url or not key:
            sys.exit("GOLONGAN_URL / GOLONGAN_SERVICE_KEY belum diisi di scripts/.env")
        gol_db = create_client(url, key)
        gol_plan = plan_golongan(gol_db, targets)

    total = sum(p[4] for p in tarif_plan) + sum(p[2] for p in gol_plan)
    print(f"\nTotal yang akan dihapus: {fmt_int(total)} baris")
    if not total:
        print("Tidak ada yang perlu dihapus.")
        return
    if not args.execute:
        print("Cek saja: tidak ada yang dihapus. Tambahkan --execute untuk menghapus.")
        return
    if input("Ketik HAPUS untuk melanjutkan: ").strip() != "HAPUS":
        sys.exit("Dibatalkan, tidak ada yang dihapus.")

    if tarif_plan:
        execute_tarif(clients, tarif_plan)
    if gol_plan:
        execute_golongan(gol_db, gol_plan)
    print("\nSelesai.")


if __name__ == "__main__":
    main()
