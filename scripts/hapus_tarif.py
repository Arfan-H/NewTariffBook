"""Hapus data TARIF (tarif_v2) per rumah sakit + tahun, di shard mana pun datanya berada.

Dua cara memilih RS:

  A. Otomatis — hanya RS + tahun yang BERMASALAH (mis. ter-upload dari CSV yang
     datanya berisi koma sehingga kolomnya bergeser / barisnya hilang):
        python hapus_tarif.py --cek "../csv/db ready - tarif"             # bandingkan saja
        python hapus_tarif.py --cek "../csv/db ready - tarif" --execute   # hapus yang bermasalah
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
    python upload_tarif.py "../csv/db ready - tarif"
"""
import argparse
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

from postgrest.exceptions import APIError

from hapus_upload import ID_CHUNK, count, execute_tarif, fetch_all
from upload_tarif import expand_paths, fmt_int, load_env, read_table, shard_config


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
        print(f"  {path}: {fmt_int(len(df))} baris")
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
    print("\nHasil perbandingan database vs CSV:")
    for (rs, tahun), want in sorted(csv_rows.items()):
        n_csv = sum(want.values())
        if not where.get(rs):
            print(f"  TIDAK ADA   {rs}  tahun {tahun}  (CSV {fmt_int(n_csv)} baris)")
            continue
        for sid, rs_id, total in where[rs]:
            db = clients[sid]
            names = Names(db)
            got = db_rows(db, names, rs_id, tahun)
            n_db = sum(got.values())
            if not n_db:
                print(f"  TIDAK ADA   {rs}  tahun {tahun}  shard {sid}  (CSV {fmt_int(n_csv)} baris)")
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
    g.add_argument("--cek", nargs="+", metavar="CSV", help="CSV acuan: hapus RS + tahun yang beda dengan CSV")
    g.add_argument("--rs", nargs="+", metavar="NAMA", help="nama RS yang dihapus")
    ap.add_argument("--tahun", type=int, help="hanya tahun ini (untuk --rs; default semua tahun)")
    ap.add_argument("--execute", action="store_true", help="benar-benar menghapus (tanpa ini: cek saja)")
    args = ap.parse_args()

    load_env(Path(__file__).with_name(".env"))
    from supabase import create_client
    clients = {sid: create_client(url, key) for sid, (url, key) in shard_config().items()}

    if args.cek:
        print("CSV acuan:")
        plan = plan_cek(clients, read_csv_rows(args.cek))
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
        execute_tarif(clients, plan)
    except APIError as err:
        sys.exit(f"Gagal: {err.message}. Jalankan ulang script ini; baris yang sudah terhapus tidak dihapus dua kali.")
    print("\nSelesai. Upload ulang dengan:  python upload_tarif.py \"../csv/db ready - tarif\"")


if __name__ == "__main__":
    main()
