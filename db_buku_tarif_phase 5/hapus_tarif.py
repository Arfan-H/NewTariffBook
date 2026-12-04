r"""Hapus data TARIF (tarif_v2) per rumah sakit + tahun, di shard mana pun datanya berada.

Dua cara memilih RS:

  A. Otomatis — hanya RS + tahun yang BERMASALAH (mis. ter-upload dari CSV yang
     datanya berisi koma sehingga kolomnya bergeser / barisnya hilang):
        python hapus_tarif.py --cek                # bandingkan dengan folder "db ready - tarif"
        python hapus_tarif.py --cek --execute      # hapus yang bermasalah
        (--cek boleh diberi file/folder lain: --cek "db ready - tarif\2026_Eka ... .csv")
     Isi tarif_v2 tiap RS + tahun dibandingkan dengan CSV acuan (yang sudah benar):
       OK          jumlah baris sama dan semua baris (kategori, layanan, kelas, tarif) ada di CSV
       BERMASALAH  jumlah baris beda, atau ada baris di database yang tidak ada di CSV
       TIDAK ADA   RS + tahun itu belum ada di database (tidak perlu dihapus)
     Hanya yang BERMASALAH yang dihapus.

  B. Manual — sebut nama RS (persis seperti di kolom rumah_sakit):
        python hapus_tarif.py --rs "Mayapada Hospital Bandung" "RS Siloam Surabaya" --tahun 2026
        python hapus_tarif.py --rs "Mayapada Hospital Bandung" --tahun 2026 --execute
     Tanpa --tahun: semua tahun RS itu dihapus.

Tanpa --execute tidak ada yang dihapus. Dengan --execute diminta mengetik HAPUS.
Yang dihapus per shard (sama dengan hapus_upload.py): baris tarif_v2 RS + tahun itu,
filter layanan/kategori/kelas yang tidak dipakai lagi, RS di rumah_sakit_ref & rumahsakit
bila sudah tanpa data, lalu refresh_filters(). Setelah itu upload ulang dengan
    python upload_tarif.py
Folder kerja: tempat script ini, .env, dan folder "db ready - tarif" berada.
"""
import argparse
import difflib
import re
import glob
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from postgrest.exceptions import APIError
from postgrest.types import ReturnMethod

# hanya fungsi yang juga ada di upload_tarif.py versi lama, supaya script ini tetap jalan
# walaupun upload_tarif.py di folder ini belum diganti
from upload_tarif import Progress, fmt_int, load_env, shard_config

HERE = Path(__file__).resolve().parent
TARIF_DIR = HERE / "db ready - tarif"              # folder CSV di sebelah script ini
GOLONGAN_DIR = HERE / "db ready - penggolongan"


def expand_paths(paths: list) -> list:
    """File, folder (semua *.csv/*.xlsx di dalamnya) atau pola glob -> daftar file.
    Path relatif yang tidak ada di folder kerja dicari juga di folder script ini."""
    out = []
    for p in map(str, paths):
        if not Path(p).exists() and not Path(p).is_absolute() and (HERE / p).exists():
            p = str(HERE / p)
        if Path(p).is_dir():
            out += sorted(str(x) for x in Path(p).iterdir() if x.suffix.lower() in (".csv", ".xlsx", ".xls"))
        elif any(ch in p for ch in "*?["):
            out += sorted(glob.glob(p))
        else:
            out.append(p)
    if not out:
        sys.exit(f"Tidak ada file untuk: {', '.join(map(str, paths))}")
    return out


def read_table(path) -> pd.DataFrame:
    """CSV (pemisah ';' atau ',', dilihat dari header) atau Excel (sheet pertama)."""
    if Path(path).suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path, dtype={"service_code": str})
    with open(path, encoding="utf-8-sig") as f:
        head = f.readline()
    sep = ";" if head.count(";") > head.count(",") else ","
    return pd.read_csv(path, sep=sep, encoding="utf-8-sig", dtype={"service_code": str})

PAGE = 1000          # PostgREST mengembalikan paling banyak 1000 baris per request
ID_CHUNK = 200       # jumlah id per filter in.(...) supaya URL tidak terlalu panjang
REF_TABLES = {"kategori_ref": "kategori_id", "kelas_kamar_ref": "kelas_kamar_id",
              "layanan_ref": "layanan_id"}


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


MIN_CHUNK = 200      # potongan hapus terkecil
MAX_TIMEOUTS = 10    # berhenti setelah sekian timeout berturut-turut


def is_timeout(err: APIError) -> bool:
    return str(getattr(err, "code", "")) == "57014" or "timeout" in str(getattr(err, "message", "")).lower()


def delete_in_chunks(db, rs_id: int, tahun: int, ids: list, label: str) -> None:
    """Hapus baris RS + tahun per potongan rentang id. Setiap DELETE memicu trigger
    tarif_v2_refresh_filters_delete (hitung ulang filter) yang waktunya dekat batas statement
    timeout API, jadi kadang timeout walau potongannya kecil. Saat timeout: tunggu (5 s, naik
    sampai 60 s) lalu coba lagi dengan potongan lebih kecil (minimal MIN_CHUNK). Berhenti
    setelah MAX_TIMEOUTS kali timeout berturut-turut; menjalankan ulang script melanjutkan sisa.
    Filter RS + tahun tetap dipakai, jadi rentang id tidak pernah mengenai RS / tahun lain."""
    ids = sorted(ids)
    size, i, streak, total_to = 2000, 0, 0, 0
    bar = Progress(label, len(ids))
    while i < len(ids):
        chunk = ids[i:i + size]
        try:
            (db.table("tarif_v2").delete(returning=ReturnMethod.minimal)
             .eq("rumah_sakit_id", rs_id).eq("tahun", tahun)
             .gte("id", chunk[0]).lte("id", chunk[-1]).execute())
        except APIError as err:
            if not is_timeout(err):
                raise
            streak += 1
            total_to += 1
            if streak > MAX_TIMEOUTS:
                print()
                sys.exit(f"\n    {MAX_TIMEOUTS} kali timeout berturut-turut (database sedang sibuk).\n"
                         "    Sudah terhapus: " + fmt_int(i) + " baris. Jalankan ulang perintah yang sama "
                         "beberapa menit lagi;\n    script melanjutkan sisanya.")
            size = max(MIN_CHUNK, size // 2)
            time.sleep(min(60, 5 * 2 ** (streak - 1)))
            continue
        streak = 0
        i += len(chunk)
        bar.add(len(chunk))
        size = min(5000, int(size * 1.25) + 1)
    bar.finish()
    if total_to:
        print(f"    ({total_to} kali timeout, dicoba ulang otomatis)")


def delete_tarif_rows(db, rs_id: int, tahun: int) -> dict:
    """Hapus baris satu RS + tahun; return id filter yang dipakai baris itu."""
    used = {col: set() for col in REF_TABLES.values()}
    rows = fetch_all(db, "tarif_v2", "id," + ",".join(used), rumah_sakit_id=rs_id, tahun=tahun)
    for r in rows:
        for col in used:
            if r[col] is not None:
                used[col].add(r[col])
    delete_in_chunks(db, rs_id, tahun, [r["id"] for r in rows], "Menghapus baris")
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


def read_tarif_names(paths: list) -> dict:
    """Nama kategori / kelas / layanan di CSV tarif (persis seperti yang di-upload).
    Dipakai sebagai kandidat filter yang dibersihkan, supaya filter dari baris yang sudah
    terhapus di percobaan sebelumnya (script terputus) tetap ikut dibersihkan."""
    out = {"kategori_ref": set(), "kelas_kamar_ref": set(), "layanan_ref": set()}
    cols = {"kategori_ref": "kategori_harga", "kelas_kamar_ref": "kelas_kamar", "layanan_ref": "nama_layanan"}
    for path in expand_paths(paths):
        df = read_table(path)
        for table, col in cols.items():
            if col in df.columns:
                out[table] |= {str(v) for v in df[col].dropna()}
    return out


def ref_ids_by_name(db, table: str, names: set) -> set:
    """id baris `table` yang namanya ada di `names` (dibaca seluruh tabel per 1000, dicocokkan
    di sini; lebih aman daripada filter nama lewat URL)."""
    return {r["id"] for r in fetch_all(db, table, "id,nama") if r["nama"] in names}


def execute_tarif(clients: dict, plan: list, csv_names: dict = None) -> None:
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
        if csv_names:
            print("  mencocokkan filter dengan nama di CSV...")
            for table, col in REF_TABLES.items():
                used[col] |= ref_ids_by_name(db, table, csv_names.get(table, set()))

        print("  filter yang tidak dipakai lagi:")
        for table, col in REF_TABLES.items():
            try:
                orphans = orphan_ids(db, table, used[col])
            except APIError as err:
                print(f"    {table}: dilewati, tidak bisa dicek ({err.message})")
                continue
            failed = delete_ids(db, table, orphans)
            print(f"    {table}: {fmt_int(len(orphans) - len(failed))} dihapus "
                  f"(dari {fmt_int(len(used[col]))} kandidat)")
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
            # refresh lewat trigger: DELETE 0 baris tetap memicu trigger FOR EACH STATEMENT
            try:
                db.table("tarif_v2").delete(returning=ReturnMethod.minimal).eq("id", -1).execute()
                print("  refresh filter: ok (lewat trigger)")
            except APIError:
                print(f"  refresh filter belum jalan ({err.message}). Data sudah terhapus; daftar filter "
                      "website ikut diperbarui otomatis saat upload_tarif.py berikutnya.")




def norm(v) -> str:
    """Bandingkan teks tanpa terpengaruh perubahan CSV ';' (';'→',', kutip dibuang),
    spasi ganda, dan huruf besar/kecil."""
    if v is None:
        return ""
    s = str(v).replace(";", ",").replace('"', "")
    return " ".join(s.split()).casefold()


def row_key(kategori, layanan, kelas, tarif) -> tuple:
    try:
        t = int(float(tarif)) if tarif is not None and str(tarif).strip() != "" else None
    except ValueError:
        t = str(tarif)
    return norm(kategori), norm(layanan), norm(kelas), t


# ── CSV acuan ────────────────────────────────────────────────────────────────
def read_csv_rows(paths: list) -> dict:
    """{(rs, tahun): Counter(row_key)}"""
    out = defaultdict(Counter)
    for path in expand_paths(paths):
        df = read_table(path)
        need = ["rumah_sakit", "kategori_harga", "nama_layanan", "kelas_kamar", "tahun", "tarif"]
        miss = [c for c in need if c not in df.columns]
        if miss:
            sys.exit(f"{path}: kolom tidak ada: {', '.join(miss)}")
        for r in df[need].itertuples(index=False):
            out[(str(r.rumah_sakit).strip(), int(r.tahun))][
                row_key(r.kategori_harga, r.nama_layanan, r.kelas_kamar, r.tarif)] += 1
        print(f"  {Path(path).name}: {fmt_int(len(df))} baris")
    return dict(out)


# ── database ─────────────────────────────────────────────────────────────────
class Names:
    """id -> nama untuk tabel ref, diambil per potongan id dan disimpan."""

    def __init__(self, db):
        self.db, self.cache = db, defaultdict(dict)

    def load(self, table: str, ids: set) -> None:
        todo = sorted(i for i in ids if i is not None and i not in self.cache[table])
        for i in range(0, len(todo), ID_CHUNK):
            for r in self.db.table(table).select("id,nama").in_("id", todo[i:i + ID_CHUNK]).execute().data:
                self.cache[table][r["id"]] = r["nama"]

    def get(self, table: str, i):
        return self.cache[table].get(i)


def db_rows(db, names: Names, rs_id: int, tahun: int) -> Counter:
    rows = fetch_all(db, "tarif_v2", "id,kategori_id,kelas_kamar_id,layanan_id,tarif",
                     rumah_sakit_id=rs_id, tahun=tahun)
    for table, col in (("kategori_ref", "kategori_id"), ("layanan_ref", "layanan_id"),
                       ("kelas_kamar_ref", "kelas_kamar_id")):
        names.load(table, {r[col] for r in rows})
    return Counter(row_key(names.get("kategori_ref", r["kategori_id"]),
                           names.get("layanan_ref", r["layanan_id"]),
                           names.get("kelas_kamar_ref", r["kelas_kamar_id"]), r["tarif"]) for r in rows)


def find_rs(clients: dict, rs_names: list) -> list:
    """[(shard, rs, rs_id, total_baris)] — RS bisa ada di lebih dari satu shard."""
    found = []
    for sid, db in clients.items():
        for ref in db.table("rumah_sakit_ref").select("id,nama").in_("nama", rs_names).execute().data:
            found.append((sid, ref["nama"], ref["id"], count(db, "tarif_v2", rumah_sakit_id=ref["id"])))
    return found


def years_in_db(db, rs_id: int) -> list:
    return sorted({r["tahun"] for r in fetch_all(db, "tarif_v2", "id,tahun", rumah_sakit_id=rs_id)})


# ── mode A: cek otomatis ─────────────────────────────────────────────────────
def plan_cek(clients: dict, csv_rows: dict) -> list:
    rs_names = sorted({rs for rs, _ in csv_rows})
    found = find_rs(clients, rs_names)
    where = defaultdict(list)
    for sid, rs, rs_id, total in found:
        where[rs].append((sid, rs_id, total))
    plan = []
    all_names = sorted({r["nama"] for db in clients.values()
                        for r in fetch_all(db, "rumah_sakit_ref", "id,nama")})
    print("\nHasil perbandingan database vs CSV:")
    for (rs, tahun), want in sorted(csv_rows.items()):
        n_csv = sum(want.values())
        if not where.get(rs):
            print(f"  TIDAK ADA   {rs}  tahun {tahun}  (CSV {fmt_int(n_csv)} baris)")
            close = difflib.get_close_matches(rs, all_names, n=3, cutoff=0.8)
            print(f"      nama mirip di database: {', '.join(map(repr, close))}" if close
                  else "      belum pernah ter-upload (nama RS ini tidak ada di shard mana pun)")
            continue
        for sid, rs_id, total in where[rs]:
            db = clients[sid]
            names = Names(db)
            got = db_rows(db, names, rs_id, tahun)
            n_db = sum(got.values())
            if not n_db:
                print(f"  TIDAK ADA   {rs}  tahun {tahun}  shard {sid}  (CSV {fmt_int(n_csv)} baris)")
                other = years_in_db(db, rs_id)
                if other:
                    print(f"      RS ini ada di shard {sid} untuk tahun {', '.join(map(str, other))}")
                continue
            extra = got - want                      # ada di database, tidak ada di CSV
            missing = want - got                    # ada di CSV, tidak ada di database
            if not extra and not missing:
                print(f"  OK          {rs}  tahun {tahun}  shard {sid}  ({fmt_int(n_db)} baris)")
                continue
            print(f"  BERMASALAH  {rs}  tahun {tahun}  shard {sid}  database {fmt_int(n_db)} / "
                  f"CSV {fmt_int(n_csv)} baris; {fmt_int(sum(extra.values()))} baris tidak ada di CSV, "
                  f"{fmt_int(sum(missing.values()))} baris CSV belum ada")
            for k in list(extra)[:3]:
                print(f"      contoh di database: kategori={k[0]!r} layanan={k[1]!r} kelas={k[2]!r} tarif={k[3]}")
            plan.append((sid, rs, rs_id, tahun, n_db, total))
    # tahun di database yang tidak ada di CSV: hanya dilaporkan
    for sid, rs, rs_id, total in found:
        other = [t for t in years_in_db(clients[sid], rs_id) if (rs, t) not in csv_rows]
        if other:
            print(f"  (info) {rs} shard {sid} juga punya tahun {', '.join(map(str, other))} "
                  f"yang tidak ada di CSV: tidak disentuh")
    return plan


# ── mode B: manual ───────────────────────────────────────────────────────────
def plan_manual(clients: dict, rs_names: list, tahun) -> list:
    found = find_rs(clients, rs_names)
    plan = []
    print("\nRencana:")
    for sid, rs, rs_id, total in found:
        years = [tahun] if tahun else years_in_db(clients[sid], rs_id)
        for t in years:
            n = count(clients[sid], "tarif_v2", rumah_sakit_id=rs_id, tahun=t)
            print(f"  shard {sid}  {fmt_int(n):>8} baris  {rs}  tahun {t}")
            if n:
                plan.append((sid, rs, rs_id, t, n, total))
    for rs in sorted(set(rs_names) - {f[1] for f in found}):
        print(f"  -         0 baris  {rs}  (nama tidak ditemukan di shard mana pun; cek ejaannya)")
    return plan


def main() -> None:
    ap = argparse.ArgumentParser(description="Hapus tarif per RS + tahun di semua shard")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--cek", nargs="*", metavar="CSV",
                   help="CSV acuan (default: folder 'db ready - tarif'): hapus RS + tahun yang beda dengan CSV")
    g.add_argument("--rs", nargs="+", metavar="NAMA", help="nama RS yang dihapus")
    ap.add_argument("--tahun", type=int, help="hanya tahun ini (untuk --rs; default semua tahun)")
    ap.add_argument("--execute", action="store_true", help="benar-benar menghapus (tanpa ini: cek saja)")
    args = ap.parse_args()

    load_env(Path(__file__).with_name(".env"))
    from supabase import create_client
    clients = {sid: create_client(url, key) for sid, (url, key) in shard_config().items()}

    if args.cek is not None:
        print("CSV acuan:")
        plan = plan_cek(clients, read_csv_rows(args.cek or [str(TARIF_DIR)]))
    else:
        plan = plan_manual(clients, [re.sub(r"\s+", " ", n).strip() for n in args.rs], args.tahun)

    total = sum(p[4] for p in plan)
    print(f"\nAkan dihapus: {fmt_int(total)} baris dari {len(plan)} RS/tahun")
    if not plan:
        print("Tidak ada yang perlu dihapus.")
        return
    if not args.execute:
        print("Cek saja: tidak ada yang dihapus. Tambahkan --execute untuk menghapus.")
        return
    if input("Ketik HAPUS untuk melanjutkan: ").strip() != "HAPUS":
        sys.exit("Dibatalkan, tidak ada yang dihapus.")
    try:
        execute_tarif(clients, plan, read_tarif_names(args.cek or [str(TARIF_DIR)]) if args.cek is not None else None)
    except APIError as err:
        sys.exit(f"Gagal: {err.message}. Jalankan ulang script ini; baris yang sudah terhapus tidak dihapus dua kali.")
    print("\nSelesai. Upload ulang dengan:  python upload_tarif.py --dry-run  lalu  python upload_tarif.py")


if __name__ == "__main__":
    main()
