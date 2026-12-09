"""
Suite pengujian otomatis untuk Backend REST API Bursa Battery POS.
Menggunakan FastAPI TestClient.
"""

import os
import sys
import unittest
from fastapi.testclient import TestClient

# Pastikan root workspace ada di sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.main import app
from database.setup_db import main as reset_db


class TestBackendAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reset DB ke kondisi data awal yang bersih (termasuk akun default admin & kasir1)
        reset_db()
        cls.client = TestClient(app)

        # Login sebagai ADMIN untuk menjalankan suite pengujian utama
        res_login = cls.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert res_login.status_code == 200, f"Login admin gagal: {res_login.text}"
        cls.admin_token = res_login.json()["token"]
        cls.client.headers.update({"Authorization": f"Bearer {cls.admin_token}"})

    def test_01_health_check(self):
        """Uji endpoint kesehatan sistem dan koneksi DB."""
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "online")
        self.assertEqual(data["database"], "connected")
        print("\n[OK] Test 1: Health check normal & DB terhubung.")

    def test_02_get_products_and_search(self):
        """Uji daftar katalog produk dan pencarian kata kunci."""
        # 1. Ambil semua produk
        res = self.client.get("/api/products")
        self.assertEqual(res.status_code, 200)
        products = res.json()
        self.assertGreaterEqual(len(products), 12)

        # 2. Cari dengan keyword 'Yuasa'
        res_search = self.client.get("/api/products?search=Yuasa")
        self.assertEqual(res_search.status_code, 200)
        yuasa_items = res_search.json()
        self.assertGreaterEqual(len(yuasa_items), 2)
        for item in yuasa_items:
            self.assertIn("Yuasa", item["name"])
        print("[OK] Test 2: Katalog & pencarian produk berfungsi akurat.")

    def test_03_lookup_product_by_barcode_sku(self):
        """Uji scan barcode SKU instan untuk pemindai kasir."""
        sku = "8991001001"  # GS Astra MF GTZ-5S
        res = self.client.get(f"/api/products/{sku}")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["sku"], sku)
        self.assertEqual(data["brand"], "GS Astra")
        self.assertEqual(data["stock_quantity"], 15)
        print("[OK] Test 3: Lookup barcode SKU kasir instan berhasil.")

    def test_04_successful_checkout(self):
        """Uji transaksi checkout kasir dengan pengurangan stok atomik."""
        # Beli 2 unit GS Astra MF GTZ-5S (harga Rp 245.000 x 2 = Rp 490.000)
        payload = {
            "items": [
                {
                    "product_id": 1,
                    "quantity": 2,
                    "serial_number": "SN-GS-GTZ5S-TEST01"
                }
            ],
            "payment_method": "CASH",
            "cash_paid": 500000.0,
            "cashier_name": "Kasir Ahmad",
            "customer_phone": "081298765432",
            "notes": "Pelanggan langganan"
        }

        res = self.client.post("/api/checkout", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()

        self.assertTrue(data["invoice_number"].startswith("BB-"))
        self.assertEqual(data["total_amount"], 490000.0)
        self.assertEqual(data["change_due"], 10000.0)
        self.assertEqual(len(data["items"]), 1)

        # Verifikasi stok di DB telah berkurang dari 15 menjadi 13
        res_prod = self.client.get("/api/products/8991001001")
        self.assertEqual(res_prod.json()["stock_quantity"], 13)
        print(f"[OK] Test 4: Checkout sukses (Invoice: {data['invoice_number']}, Stok tersisa: 13).")

        # Simpan invoice untuk pengujian berikutnya
        self.__class__.test_invoice = data["invoice_number"]

    def test_05_checkout_insufficient_stock_rejected(self):
        """Uji penolakan transaksi jika kuantitas diminta melebihi stok fisik."""
        # Coba beli 99 unit aki yang stoknya hanya belasan
        payload = {
            "items": [
                {
                    "product_id": 1,
                    "quantity": 999
                }
            ],
            "payment_method": "CASH",
            "cash_paid": 500000000.0,
            "cashier_name": "Kasir Ahmad"
        }

        res = self.client.post("/api/checkout", json=payload)
        self.assertEqual(res.status_code, 400)
        self.assertIn("tidak cukup", res.json()["detail"])
        print("[OK] Test 5: Transaksi melebihi stok berhasil ditolak secara atomik (400 Bad Request).")

    def test_06_process_return_and_restock(self):
        """Uji retur barang dari nota transaksi sebelumnya & pengembalian stok ke rak."""
        invoice_no = getattr(self.__class__, "test_invoice", None)
        self.assertIsNotNone(invoice_no)

        # Ambil rincian transaksi untuk mendapatkan transaction_item_id
        res_tx = self.client.get(f"/api/transactions/{invoice_no}")
        self.assertEqual(res_tx.status_code, 200)
        tx_data = res_tx.json()
        target_item = tx_data["items"][0]
        tx_item_id = target_item["transaction_item_id"]

        # Proses retur 1 unit aki dengan aksi 'RESTOCK'
        return_payload = {
            "invoice_number": invoice_no,
            "items": [
                {
                    "transaction_item_id": tx_item_id,
                    "quantity": 1,
                    "action": "RESTOCK"
                }
            ],
            "reason": "Salah beli tipe aki oleh pelanggan",
            "cashier_name": "Kasir Ahmad"
        }

        res_ret = self.client.post("/api/returns", json=return_payload)
        self.assertEqual(res_ret.status_code, 201)
        ret_data = res_ret.json()

        self.assertTrue(ret_data["return_number"].startswith("RET-"))
        self.assertEqual(ret_data["total_refund_amount"], 245000.0)

        # Verifikasi stok telah kembali bertambah dari 13 menjadi 14
        res_prod = self.client.get("/api/products/8991001001")
        self.assertEqual(res_prod.json()["stock_quantity"], 14)
        print(f"[OK] Test 6: Retur berhasil (Return No: {ret_data['return_number']}, Stok pulih jadi: 14).")

    def test_07_dashboard_stats(self):
        """Uji metrik pendapatan bersih (setelah retur) dan ringkasan transaksi hari ini."""
        res = self.client.get("/api/dashboard/stats")
        self.assertEqual(res.status_code, 200)
        stats = res.json()

        # Beli 2 x 245.000 = 490.000, lalu retur 1 x 245.000 => bersih 245.000
        self.assertEqual(stats["today_revenue"], 245000.0)
        self.assertGreaterEqual(stats["today_transactions_count"], 1)
        self.assertGreaterEqual(stats["total_products_count"], 12)
        print(f"[OK] Test 7: Dashboard Stats terhitung akurat (Omzet bersih: Rp {int(stats['today_revenue']):,}).")

    def test_08_multi_step_return_reaches_fully_returned(self):
        """Uji regresi bug fan-out SQL: retur bertahap (1 + 1 dari 2 unit) harus mengubah status ke FULLY_RETURNED."""
        invoice_no = getattr(self.__class__, "test_invoice", None)
        res_tx = self.client.get(f"/api/transactions/{invoice_no}")
        self.assertEqual(res_tx.status_code, 200)
        tx_item = res_tx.json()["items"][0]
        self.assertEqual(tx_item["available_for_return"], 1)

        # Retur sisa 1 unit terakhir
        res_ret2 = self.client.post("/api/returns", json={
            "invoice_number": invoice_no,
            "items": [{"transaction_item_id": tx_item["transaction_item_id"], "quantity": 1, "action": "DEFECTIVE"}],
            "reason": "Aki kedua bermasalah / klaim pabrik",
            "cashier_name": "Kasir Ahmad"
        })
        self.assertEqual(res_ret2.status_code, 201)

        res_tx_after = self.client.get(f"/api/transactions/{invoice_no}")
        self.assertEqual(res_tx_after.json()["transaction"]["status"], "FULLY_RETURNED")
        print("[OK] Test 8: Retur bertahap 2x berhasil mengubah status nota menjadi FULLY_RETURNED.")

    def test_09_duplicate_product_id_cumulative_stock_check(self):
        """Uji regresi: product_id duplikat di 1 checkout tidak boleh menembus batas stok."""
        # Produk ID 7 (Amaron 55D23L) stok awal = 4. Coba beli 3 + 3 = 6 unit dalam 1 payload.
        res = self.client.post("/api/checkout", json={
            "items": [
                {"product_id": 7, "quantity": 3, "serial_number": "SN-A1"},
                {"product_id": 7, "quantity": 3, "serial_number": "SN-A2"}
            ],
            "payment_method": "QRIS",
            "cash_paid": 0,
            "cashier_name": "Kasir Ahmad"
        })
        self.assertEqual(res.status_code, 400)
        self.assertIn("tidak cukup", res.json()["detail"])
        print("[OK] Test 9: Validasi stok kumulatif untuk product_id duplikat menolak overselling (400).")

    def test_10_rapid_checkouts_unique_invoice_and_real_warranty_receipt(self):
        """Uji nomor nota unik pada transaksi cepat, garansi asli di struk, dan karakter non-ASCII."""
        # Produk ID 5 (GS Astra MF NS40Z) punya garansi 12 bulan
        payload = {
            "items": [{"product_id": 5, "quantity": 1, "serial_number": "SN-NS40Z-12BLN"}],
            "payment_method": "QRIS",
            "cash_paid": 0,
            "cashier_name": "Kasir Éko — Shift 1"
        }
        r1 = self.client.post("/api/checkout", json=payload)
        r2 = self.client.post("/api/checkout", json=payload)
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        self.assertNotEqual(r1.json()["invoice_number"], r2.json()["invoice_number"])

        # Cetak struk dan verifikasi garansi 12 bulan (bukan hardcoded 6 bulan)
        res_print = self.client.post("/api/print/receipt", json={
            "invoice_number": r1.json()["invoice_number"],
            "printer_name": "VIRTUAL_PREVIEW",
            "paper_width_mm": 58
        })
        self.assertEqual(res_print.status_code, 200)
        self.assertIn("Garansi 12 Bln", res_print.json()["text_preview"])
        print("[OK] Test 10: Nomor nota cepat unik, garansi asli 12 Bln tampil di struk, non-ASCII aman.")

    def test_11_categories_endpoint_and_decimal_voltage(self):
        """Uji endpoint /api/categories dan presisi voltase desimal (1.2V, 3.7V)."""
        res_cat = self.client.get("/api/categories")
        self.assertEqual(res_cat.status_code, 200)
        self.assertGreaterEqual(len(res_cat.json()), 4)

        res_prod = self.client.get("/api/products/8991003001")  # Eneloop 1.2V
        self.assertEqual(res_prod.status_code, 200)
        self.assertAlmostEqual(res_prod.json()["voltage"], 1.2, places=1)
        print("[OK] Test 11: Endpoint /api/categories aktif dan voltase desimal 1.2V tersimpan akurat.")

    def test_12_transaction_history_search_by_sn_and_filters(self):
        """Uji daftar riwayat transaksi: cari via Nomor Seri (SN), No. HP, metode bayar, dan status."""
        # Cari berdasarkan SN dari Test 10 ('SN-NS40Z-12BLN')
        res_sn = self.client.get("/api/transactions?search=SN-NS40Z-12BLN")
        self.assertEqual(res_sn.status_code, 200)
        data_sn = res_sn.json()
        self.assertGreaterEqual(data_sn["total_count"], 2)
        for tx in data_sn["items"]:
            self.assertIn("SN-NS40Z-12BLN", tx["serial_numbers"])
            self.assertEqual(tx["payment_method"], "QRIS")
            # NS40Z: sell=850.000, buy=690.000 => profit=160.000
            self.assertEqual(tx["net_profit"], 160000.0)

        # Filter status FULLY_RETURNED (dari Test 4 + 6 + 8)
        res_ret = self.client.get("/api/transactions?status=FULLY_RETURNED")
        self.assertEqual(res_ret.status_code, 200)
        self.assertEqual(res_ret.json()["total_count"], 1)
        tx_ret = res_ret.json()["items"][0]
        self.assertEqual(tx_ret["net_amount"], 0.0)
        # Beli 2 @ buy=195.000 (390.000), 1 RESTOCK (-195.000), 1 DEFECTIVE (tetap beban 195.000) => net_profit = -195.000
        self.assertEqual(tx_ret["net_profit"], -195000.0)
        print("[OK] Test 12: Riwayat transaksi & pencarian Nomor Seri (SN) + filter status akurat.")

    def test_13_profit_loss_accounting_and_historical_cogs(self):
        """Uji akurasi Laporan Laba Rugi & kestabilan HPP historis meski harga modal produk berubah."""
        # Ubah harga modal NS40Z (ID 5) dari 690.000 -> 750.000 setelah transaksi terjadi
        res_upd = self.client.put("/api/products/5", json={"buy_price": 750000.0})
        self.assertEqual(res_upd.status_code, 200)

        res_pl = self.client.get("/api/reports/profit-loss")
        self.assertEqual(res_pl.status_code, 200)
        pl = res_pl.json()
        s = pl["summary"]

        # Rekap seluruh transaksi di suite ini:
        # 1) Test 4: 2x GTZ-5S (sell 245k, buy 195k) => gross_rev 490k, gross_cogs 390k
        #    Test 6: 1x RESTOCK => refund 245k, restocked_cogs 195k
        #    Test 8: 1x DEFECTIVE => refund 245k, defective_cost 195k
        # 2) Test 10: 2x transaksi (masing-masing 1x NS40Z sell 850k, historical buy 690k!)
        #    => gross_rev 1.700k, gross_cogs 1.380k (HARUS tetap pakai 690k, bukan 750k!)
        # Total:
        #   gross_revenue = 490k + 1700k = 2.190.000
        #   total_refunds = 490.000
        #   net_revenue   = 1.700.000
        #   gross_cogs    = 390k + 1380k = 1.770.000
        #   restocked_cogs = 195.000
        #   net_cogs      = 1.575.000 (termasuk defective_cost 195.000)
        #   gross_profit  = 1.700.000 - 1.575.000 = 125.000
        self.assertEqual(s["transactions_count"], 3)
        self.assertEqual(s["gross_revenue"], 2190000.0)
        self.assertEqual(s["total_refunds"], 490000.0)
        self.assertEqual(s["net_revenue"], 1700000.0)
        self.assertEqual(s["gross_cogs"], 1770000.0)
        self.assertEqual(s["restocked_cogs"], 195000.0)
        self.assertEqual(s["defective_cost"], 195000.0)
        self.assertEqual(s["net_cogs"], 1575000.0)
        self.assertEqual(s["gross_profit"], 125000.0)
        self.assertGreaterEqual(len(pl["by_payment_method"]), 2)
        self.assertGreaterEqual(len(pl["daily_breakdown"]), 1)
        self.assertGreaterEqual(len(pl["top_products"]), 2)
        print(f"[OK] Test 13: Laporan Laba Rugi & HPP historis akurat (Laba Bersih: Rp {int(s['gross_profit']):,}).")

    def test_14_export_csv_reports(self):
        """Uji unduh CSV Laporan Laba Rugi dan Riwayat Transaksi untuk Excel."""
        res_sum = self.client.get("/api/reports/export?report_type=summary")
        self.assertEqual(res_sum.status_code, 200)
        self.assertIn("text/csv", res_sum.headers["content-type"])
        self.assertIn("LAPORAN LABA RUGI - BURSA BATTERY POS", res_sum.text)
        self.assertIn("Laba Bersih (Rp),125000", res_sum.text)

        res_tx = self.client.get("/api/reports/export?report_type=transactions")
        self.assertEqual(res_tx.status_code, 200)
        self.assertIn("No. Nota", res_tx.text)
        self.assertIn("SN-NS40Z-12BLN", res_tx.text)
        print("[OK] Test 14: Export CSV Laporan Laba Rugi & Riwayat Transaksi valid (siap Excel).")

    def test_15_rbac_unauthenticated_and_kasir_restrictions(self):
        """Uji RBAC: tanpa token (401), KASIR diblokir (403) pada endpoint admin, serta masking harga modal & laba."""
        anon_client = TestClient(app)
        self.assertEqual(anon_client.get("/api/products").status_code, 401)
        self.assertEqual(anon_client.get("/api/reports/profit-loss").status_code, 401)
        self.assertEqual(anon_client.get("/api/users").status_code, 401)

        # Login sebagai KASIR (kasir1 / kasir123)
        res_k = anon_client.post("/api/auth/login", json={"username": "kasir1", "password": "kasir123"})
        self.assertEqual(res_k.status_code, 200)
        kasir_token = res_k.json()["token"]
        self.assertEqual(res_k.json()["user"]["role"], "KASIR")
        kasir_headers = {"Authorization": f"Bearer {kasir_token}"}

        # 1. KASIR boleh lihat produk, tapi buy_price harus dimasking menjadi 0
        res_prod = anon_client.get("/api/products", headers=kasir_headers)
        self.assertEqual(res_prod.status_code, 200)
        self.assertTrue(all(p["buy_price"] == 0.0 for p in res_prod.json()))

        # 2. KASIR boleh checkout, dan cashier_name dipaksa mengikuti nama akun kasir yg login
        res_co = anon_client.post("/api/checkout", headers=kasir_headers, json={
            "items": [{"product_id": 2, "quantity": 1, "serial_number": "SN-KASIR-TEST"}],
            "payment_method": "CASH",
            "cash_paid": 250000.0,
            "cashier_name": "Coba Spoof Nama Lain"
        })
        self.assertEqual(res_co.status_code, 201)
        self.assertEqual(res_co.json()["cashier_name"], "Kasir 1")

        # 3. KASIR boleh lihat riwayat transaksi (cek garansi), tapi net_cogs & net_profit dimasking 0
        res_hist = anon_client.get("/api/transactions", headers=kasir_headers)
        self.assertEqual(res_hist.status_code, 200)
        self.assertTrue(all(it["net_profit"] == 0.0 and it["net_cogs"] == 0.0 for it in res_hist.json()["items"]))

        # 4. KASIR HARUS ditolak (403 Forbidden) di seluruh endpoint khusus ADMIN
        self.assertEqual(anon_client.get("/api/reports/profit-loss", headers=kasir_headers).status_code, 403)
        self.assertEqual(anon_client.get("/api/reports/export", headers=kasir_headers).status_code, 403)
        self.assertEqual(anon_client.get("/api/users", headers=kasir_headers).status_code, 403)
        self.assertEqual(anon_client.post("/api/products/1/restock", headers=kasir_headers, json={"quantity_added": 2}).status_code, 403)
        self.assertEqual(anon_client.post("/api/returns", headers=kasir_headers, json={
            "invoice_number": res_co.json()["invoice_number"],
            "items": [{"transaction_item_id": 1, "quantity": 1, "action": "RESTOCK"}],
            "reason": "Coba retur oleh kasir"
        }).status_code, 403)
        print("[OK] Test 15: RBAC 401/403, anti-spoof kasir, dan masking harga modal/laba berjalan ketat.")

    def test_16_admin_user_management_and_session_revocation(self):
        """Uji CRUD akun pengguna oleh ADMIN, pencabutan sesi saat nonaktif, & proteksi anti-lockout."""
        # 1. Buat akun kasir baru
        res_new = self.client.post("/api/users", json={
            "username": "kasir_baru",
            "full_name": "Siti Kasir",
            "role": "KASIR",
            "password": "pass1234"
        })
        self.assertEqual(res_new.status_code, 201)
        new_uid = res_new.json()["id"]

        # 2. Login dengan akun kasir baru
        c_new = TestClient(app)
        res_l = c_new.post("/api/auth/login", json={"username": "kasir_baru", "password": "pass1234"})
        self.assertEqual(res_l.status_code, 200)
        tok = res_l.json()["token"]
        self.assertEqual(c_new.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code, 200)

        # 3. Admin menonaktifkan akun kasir baru -> sesi lama harus langsung tidak valid (401)
        res_dis = self.client.put(f"/api/users/{new_uid}", json={"is_active": False})
        self.assertEqual(res_dis.status_code, 200)
        self.assertFalse(res_dis.json()["is_active"])
        self.assertEqual(c_new.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code, 401)

        # 4. Admin tidak boleh menonaktifkan dirinya sendiri
        me = self.client.get("/api/auth/me").json()
        res_self = self.client.put(f"/api/users/{me['id']}", json={"is_active": False})
        self.assertEqual(res_self.status_code, 400)

        # 5. Hapus akun uji coba
        res_del = self.client.delete(f"/api/users/{new_uid}")
        self.assertEqual(res_del.status_code, 200)
        print("[OK] Test 16: CRUD user Admin, pencabutan sesi instan, dan anti-lockout terverifikasi.")

    def test_17_public_catalog_page_and_no_internal_data_leak(self):
        """Uji Website Katalog Publik (/katalog & /api/public/catalog) tanpa login dan tanpa bocor data internal."""
        pub = TestClient(app)

        # 1. Halaman HTML /katalog bisa diakses publik
        res_page = pub.get("/katalog")
        self.assertEqual(res_page.status_code, 200)
        self.assertIn("Katalog Produk", res_page.text)

        # 2. API katalog publik dapat diakses tanpa token
        res_api = pub.get("/api/public/catalog")
        self.assertEqual(res_api.status_code, 200)
        data = res_api.json()

        self.assertTrue(data["store"]["whatsapp_number"].startswith("62"))
        self.assertGreaterEqual(len(data["categories"]), 4)
        self.assertGreaterEqual(len(data["brands"]), 4)
        self.assertGreaterEqual(len(data["products"]), 12)

        # 3. Pastikan data sensitif (buy_price, stock_quantity, min_stock_alert) TIDAK diekspos
        for p in data["products"]:
            self.assertNotIn("buy_price", p)
            self.assertNotIn("stock_quantity", p)
            self.assertNotIn("min_stock_alert", p)
            self.assertIn(p["stock_status"], ("AVAILABLE", "LOW", "OUT_OF_STOCK"))

        # 4. Uji filter merk & pencarian
        res_filter = pub.get("/api/public/catalog?brand=Yuasa")
        self.assertEqual(res_filter.status_code, 200)
        self.assertGreaterEqual(len(res_filter.json()["products"]), 2)
        for p in res_filter.json()["products"]:
            self.assertEqual(p["brand"], "Yuasa")
        print("[OK] Test 17: Website Katalog Publik (/katalog) aktif tanpa login & bebas bocor data internal.")


if __name__ == "__main__":
    unittest.main()
