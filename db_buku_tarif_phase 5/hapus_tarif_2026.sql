-- Hapus tarif fase ini (9 RS, tahun 2026) + filter yang tidak dipakai lagi.
-- Jalankan di SQL Editor SHARD 1, lalu jalankan PERSIS SAMA di SHARD 2.
-- (RS yang tidak ada di shard itu otomatis 0 baris.)
--
-- Kenapa lewat SQL Editor: trigger tarif_v2_refresh_filters_delete menghitung ulang cache
-- filter setiap ada DELETE, sehingga hapus lewat API (script Python) kena statement timeout.
-- Di sini trigger dimatikan sementara, lalu refresh_filters() dijalankan SEKALI di akhir.
--
-- Perkiraan: shard 1 = 42.238 baris (Eka 12.251 + Primaya 29.987)
--            shard 2 = 161.061 baris (Premier 2026, Mayapada x2, Siloam x4)
-- Premier tahun 2025 TIDAK disentuh (filter tahun = 2026).

-- ── 1. CEK (aman, tidak mengubah apa pun) ────────────────────────────────────
SELECT r.nama, t.tahun, count(*) AS baris
FROM tarif_v2 t
JOIN rumah_sakit_ref r ON r.id = t.rumah_sakit_id
WHERE r.nama IN ('Eka Hospital Pluit', 'Mayapada Hospital Bandung', 'Mayapada Hospital Surabaya',
                 'Primaya Hospital Semarang', 'RS Premier Jatinegara', 'RS Siloam Bangka Belitung',
                 'RS Siloam Banjarmasin', 'RS Siloam Surabaya', 'RS Siloam Sriwijaya Palembang')
GROUP BY r.nama, t.tahun
ORDER BY r.nama, t.tahun;


-- ── 2. HAPUS (satu transaksi; kalau ada error semuanya batal) ─────────────────
BEGIN;
SET LOCAL statement_timeout = 0;

CREATE TEMP TABLE rs_del ON COMMIT DROP AS
SELECT id, nama FROM rumah_sakit_ref
WHERE nama IN ('Eka Hospital Pluit', 'Mayapada Hospital Bandung', 'Mayapada Hospital Surabaya',
               'Primaya Hospital Semarang', 'RS Premier Jatinegara', 'RS Siloam Bangka Belitung',
               'RS Siloam Banjarmasin', 'RS Siloam Surabaya', 'RS Siloam Sriwijaya Palembang');

-- baris yang dihapus + id filter yang dipakainya
CREATE TEMP TABLE tarif_del ON COMMIT DROP AS
SELECT id, kategori_id, kelas_kamar_id, layanan_id
FROM tarif_v2
WHERE rumah_sakit_id IN (SELECT id FROM rs_del) AND tahun = 2026;

-- a. hapus tarif (trigger refresh filter dimatikan sementara)
ALTER TABLE tarif_v2 DISABLE TRIGGER tarif_v2_refresh_filters_delete;
DELETE FROM tarif_v2 t USING tarif_del d WHERE t.id = d.id;
ALTER TABLE tarif_v2 ENABLE TRIGGER tarif_v2_refresh_filters_delete;

-- b. filter yang tadi dipakai dan sekarang tidak dipakai tarif_v2 lagi
DELETE FROM layanan_ref x
WHERE x.id IN (SELECT DISTINCT layanan_id FROM tarif_del)
  AND NOT EXISTS (SELECT 1 FROM tarif_v2 t WHERE t.layanan_id = x.id);

DELETE FROM kategori_ref x
WHERE x.id IN (SELECT DISTINCT kategori_id FROM tarif_del)
  AND NOT EXISTS (SELECT 1 FROM tarif_v2 t WHERE t.kategori_id = x.id);

DELETE FROM kelas_kamar_ref x
WHERE x.id IN (SELECT DISTINCT kelas_kamar_id FROM tarif_del)
  AND NOT EXISTS (SELECT 1 FROM tarif_v2 t WHERE t.kelas_kamar_id = x.id);

-- c. RS yang sudah tidak punya tarif sama sekali (Premier tetap ada: masih punya 2025)
DELETE FROM rumahsakit r
WHERE r.rumah_sakit IN (SELECT s.nama FROM rs_del s
                        WHERE NOT EXISTS (SELECT 1 FROM tarif_v2 t WHERE t.rumah_sakit_id = s.id));

DELETE FROM rumah_sakit_ref x
WHERE x.id IN (SELECT id FROM rs_del)
  AND NOT EXISTS (SELECT 1 FROM tarif_v2 t WHERE t.rumah_sakit_id = x.id);

-- d. ringkasan (dihapus harus = perkiraan di atas, sisa harus 0)
SELECT (SELECT count(*) FROM tarif_del) AS dihapus,
       (SELECT count(*) FROM tarif_v2
        WHERE rumah_sakit_id IN (SELECT id FROM rs_del) AND tahun = 2026) AS sisa;

COMMIT;


-- ── 3. HITUNG ULANG FILTER WEBSITE (sekali, setelah COMMIT) ───────────────────
SET statement_timeout = 0;
SELECT refresh_filters();
