r"""Hapus (revert) data yang sudah di-upload dengan upload_tarif.py / upload_golongan.py,
berdasarkan NAMA RS + TAHUN yang ada di file CSV/Excel. Semua shard dicek, jadi tidak
perlu tahu data RS itu ada di shard mana.

    cd "C:\Users\HTL\Desktop\db_buku_tarif_phase 5"     # folder script + .env + folder CSV
    # 1) cek dulu (tidak menghapus apa pun):
    python hapus_upload.py --tarif --golongan            # folder "db ready - tarif" & "db ready - penggolongan"
    # 2) hapus sungguhan (diminta mengetik HAPUS untuk konfirmasi):
    python hapus_upload.py --tarif --golongan --execute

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
    golongan_operasi: baris dengan rumah_sakit = RS di CSV DAN tahun = tahun di CSV.
    Baris RS itu di tahun lain tidak dihapus (jumlahnya ditampilkan di rencana).
    --tahun-kosong: baris RS itu yang tahunnya KOSONG (upload_golongan.py tidak mengirim
    tahun) ikut dihapus, tetapi hanya yang isinya (specialty, golongan, nama_layanan,
    service_code) ada di CSV; rencana menampilkan persentase cocok + contoh yang tidak cocok.
        python hapus_upload.py --golongan --tahun-kosong            # cek
        python hapus_upload.py --golongan --tahun-kosong --execute

Kredensial sama dengan upload_tarif.py / upload_golongan.py (.env di folder yang sama).
"""
import argparse
import difflib
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from postgrest.exceptions import APIError

from hapus_tarif import (GOLONGAN_DIR, PAGE, TARIF_DIR, count, delete_eq, delete_ids, execute_tarif,
                         expand_paths, fetch_all, norm, read_table, read_tarif_names)
from upload_tarif import fmt_int, load_env, shard_config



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
        print(f"  {Path(path).name}: {fmt_int(len(df))} baris, RS: {', '.join(sorted(df['rumah_sakit'].unique()))}")
    return dict(targets)


GOL_COLS = ("specialty", "golongan", "nama_layanan", "service_code")


def gol_key(r) -> tuple:
    """Kunci pembanding isi baris golongan (sama dengan cara upload_golongan.py menyimpan:
    awalan 'OPERASI ' pada golongan dibuang; service_code kosong = '')."""
    g = str(r.get("golongan") or "").strip()
    if g.upper().startswith("OPERASI "):
        g = g[len("OPERASI "):]
    return (norm(r.get("specialty")), norm(g), norm(r.get("nama_layanan")),
            norm(r.get("service_code")).lstrip("'"))


def read_golongan_keys(paths: list) -> dict:
    """{nama RS: set(kunci isi baris)} dari CSV golongan."""
    out = defaultdict(set)
    for path in expand_paths(paths):
        df = read_table(path)
        for r in df.to_dict("records"):
            r = {k: (None if isinstance(v, float) and v != v else v) for k, v in r.items()}
            out[str(r["rumah_sakit"]).strip()].add(gol_key(r))
    return dict(out)


def fetch_null_tahun(db, rs: str) -> list:
    """Baris golongan_operasi RS ini yang kolom tahunnya kosong (per 1000)."""
    out, start = [], 0
    cols = "id," + ",".join(GOL_COLS)
    while True:
        rows = (db.table("golongan_operasi").select(cols).eq("rumah_sakit", rs).is_("tahun", "null")
                .order("id").range(start, start + PAGE - 1).execute().data)
        out += rows
        if len(rows) < PAGE:
            return out
        start += PAGE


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


# ── GOLONGAN ─────────────────────────────────────────────────────────────────
def golongan_has_tahun(db) -> bool:
    try:
        db.table("golongan_operasi").select("tahun").limit(1).execute()
        return True
    except APIError:
        return False


def golongan_rs_names(db) -> list:
    """Nama RS yang ada di golongan_operasi (dari shard_stats; kalau gagal: daftar kosong)."""
    try:
        return [h["rumah_sakit"] for h in db.rpc("shard_stats").execute().data["hospitals"]]
    except (APIError, KeyError, TypeError):
        return []


def plan_golongan(db, targets: dict, csv_keys: dict = None) -> list:
    """Hanya baris golongan_operasi dengan nama RS DAN tahun yang sama dengan CSV.
    Baris RS itu di tahun lain TIDAK dihapus, hanya ditampilkan. Baris bertahun KOSONG ikut
    dihapus hanya bila csv_keys diberikan (--tahun-kosong) dan isinya ada di CSV."""
    has_tahun = golongan_has_tahun(db)
    names = golongan_rs_names(db)
    plan = []
    print("\nRencana GOLONGAN (golongan_operasi, nama RS + tahun sesuai CSV):")
    if not has_tahun:
        print("  (tabel tidak punya kolom tahun: semua baris RS ini dihapus)")
    for rs in sorted(targets):
        total = count(db, "golongan_operasi", rumah_sakit=rs)
        if not total:
            close = difflib.get_close_matches(rs, names, n=3, cutoff=0.8)
            print(f"         0 baris  {rs}  (tidak ditemukan)")
            print(f"      nama mirip di database: {', '.join(map(repr, close))}" if close
                  else "      belum pernah ter-upload (nama RS ini tidak ada di golongan_operasi)")
            continue
        if not has_tahun or not targets[rs]:
            print(f"  {fmt_int(total):>8} baris  {rs}")
            plan.append((rs, {"rumah_sakit": rs}, total))
            continue
        per = Counter(r.get("tahun") for r in fetch_all(db, "golongan_operasi", "id,tahun", rumah_sakit=rs))
        for tahun in sorted(targets[rs]):
            n = per.get(tahun, 0)
            print(f"  {fmt_int(n):>8} baris  {rs}  tahun {tahun}" + ("" if n else "  (tidak ditemukan)"))
            if n:
                plan.append((rs, {"rumah_sakit": rs, "tahun": tahun}, n))
        if csv_keys is not None and per.get(None):
            rows = fetch_null_tahun(db, rs)
            want = csv_keys.get(rs, set())
            match = [r for r in rows if gol_key(r) in want]
            miss = [r for r in rows if gol_key(r) not in want]
            pct = 100 * len(match) / len(rows) if rows else 0
            print(f"  {fmt_int(len(match)):>8} baris  {rs}  tahun KOSONG, isinya ada di CSV "
                  f"({pct:.0f}% dari {fmt_int(len(rows))} baris bertahun kosong)")
            if miss:
                print(f"      {fmt_int(len(miss))} baris bertahun kosong TIDAK cocok dengan CSV, tidak dihapus; contoh:")
                for r in miss[:3]:
                    print("        " + " | ".join(f"{c}={r.get(c)!r}" for c in GOL_COLS))
            if match:
                plan.append((rs, {"__ids__": [r["id"] for r in match]}, len(match)))
            per.pop(None)
        other = {t: c for t, c in per.items() if t not in targets[rs]}
        if other:
            print("      tidak disentuh: " + ", ".join(
                f"tahun {'kosong' if t is None else t}: {fmt_int(c)} baris" for t, c in sorted(other.items(), key=str)))
            if None in other and csv_keys is None:
                print("      (tambahkan --tahun-kosong untuk ikut menghapus baris bertahun kosong yang isinya ada di CSV)")
    return plan


def execute_golongan(db, plan: list) -> None:
    print("\ngolongan:")
    for rs, eq, n in plan:
        if "__ids__" in eq:                                   # baris bertahun kosong yang cocok
            failed = delete_ids(db, "golongan_operasi", eq["__ids__"])
            print(f"  {rs} (tahun kosong): {fmt_int(n - len(failed))} dihapus"
                  + (f", GAGAL {len(failed)}" if failed else ""))
            continue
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
    ap.add_argument("--tarif", nargs="*", help="CSV/Excel tarif (default folder 'db ready - tarif')")
    ap.add_argument("--golongan", nargs="*", help="CSV golongan (default folder 'db ready - penggolongan')")
    ap.add_argument("--tahun-kosong", action="store_true",
                    help="golongan: ikut hapus baris bertahun KOSONG milik RS di CSV, hanya yang isinya "
                         "(specialty, golongan, nama_layanan, service_code) ada di CSV")
    ap.add_argument("--execute", action="store_true", help="benar-benar menghapus (tanpa ini: cek saja)")
    args = ap.parse_args()
    if args.tarif is None and args.golongan is None:
        ap.error("isi --tarif dan/atau --golongan")
    if args.tarif == []:
        args.tarif = [str(TARIF_DIR)]
    if args.golongan == []:
        args.golongan = [str(GOLONGAN_DIR)]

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
            sys.exit("GOLONGAN_URL / GOLONGAN_SERVICE_KEY belum diisi di .env")
        gol_db = create_client(url, key)
        gol_plan = plan_golongan(gol_db, targets,
                                 read_golongan_keys(args.golongan) if args.tahun_kosong else None)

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
        execute_tarif(clients, tarif_plan, read_tarif_names(args.tarif))
    if gol_plan:
        execute_golongan(gol_db, gol_plan)
    print("\nSelesai.")


if __name__ == "__main__":
    main()
