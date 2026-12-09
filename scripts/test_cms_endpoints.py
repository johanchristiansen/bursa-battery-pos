"""
Pengujian otomatis modul CMS & Manajemen Stok Bursa Battery POS.
Memvalidasi pendaftaran produk baru, update harga, restock kulakan,
kartu stok mutasi, dan penghapusan produk.
"""

import os
import sys
import unittest
from fastapi.testclient import TestClient

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.main import app


class TestCmsInventoryEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        res_login = cls.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert res_login.status_code == 200, f"Login admin gagal: {res_login.text}"
        cls.client.headers.update({"Authorization": f"Bearer {res_login.json()['token']}"})

    def test_01_create_new_battery_product(self):
        """Uji penambahan produk aki baru lewat CMS."""
        payload = {
            "category_id": 2,  # Aki Mobil
            "sku": "8999990001",
            "name": "GS Astra MF Calcium 80D26L (TEST CMS)",
            "brand": "GS Astra",
            "battery_type": "MF Calcium",
            "voltage": 12,
            "capacity_ah": 70.0,
            "buy_price": 1100000.0,
            "sell_price": 1380000.0,
            "stock_quantity": 4,
            "min_stock_alert": 2,
            "warranty_months": 12
        }

        res = self.client.post("/api/products", json=payload)
        self.assertEqual(res.status_code, 201)
        data = res.json()

        self.assertEqual(data["sku"], payload["sku"])
        self.assertEqual(data["stock_quantity"], 4)
        self.assertEqual(data["sell_price"], 1380000.0)

        self.__class__.created_prod_id = data["id"]
        print(f"\n[OK] CMS 1: Berhasil mendaftarkan aki baru ID {data['id']} - '{data['name']}'.")

    def test_02_restock_battery_inventory(self):
        """Uji penambahan stok masuk (kulakan dari distributor)."""
        prod_id = getattr(self.__class__, "created_prod_id", None)
        self.assertIsNotNone(prod_id)

        # Tambah stok +6 unit (stok awal 4 -> total harus jadi 10)
        restock_payload = {
            "quantity_added": 6,
            "buy_price": 1080000.0,  # Dapat harga kulakan lebih murah
            "supplier_notes": "Faktur PT Astra Otoparts #F-2026-99"
        }

        res = self.client.post(f"/api/products/{prod_id}/restock", json=restock_payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertEqual(data["stock_quantity"], 10)
        self.assertEqual(data["buy_price"], 1080000.0)
        print(f"[OK] CMS 2: Berhasil restock +6 unit (Stok fisik sekarang: {data['stock_quantity']} unit).")

    def test_03_update_product_price(self):
        """Uji pembaruan harga jual dan nama produk."""
        prod_id = getattr(self.__class__, "created_prod_id", None)
        self.assertIsNotNone(prod_id)

        update_payload = {
            "sell_price": 1420000.0,
            "warranty_months": 18
        }

        res = self.client.put(f"/api/products/{prod_id}", json=update_payload)
        self.assertEqual(res.status_code, 200)
        data = res.json()

        self.assertEqual(data["sell_price"], 1420000.0)
        self.assertEqual(data["warranty_months"], 18)
        print(f"[OK] CMS 3: Harga jual berhasil diperbarui menjadi Rp {int(data['sell_price']):,}.")

    def test_04_verify_stock_movements_audit_trail(self):
        """Uji pencatatan kartu stok mutasi (saldo awal + restock)."""
        prod_id = getattr(self.__class__, "created_prod_id", None)
        self.assertIsNotNone(prod_id)

        res = self.client.get(f"/api/products/{prod_id}/movements")
        self.assertEqual(res.status_code, 200)
        movements = res.json()

        self.assertGreaterEqual(len(movements), 2)  # 1x Init Saldo + 1x Restock
        types = [m["movement_type"] for m in movements]
        self.assertIn("RESTOCK", types)
        print(f"[OK] CMS 4: Kartu stok mencatat {len(movements)} mutasi transparan.")

    def test_05_delete_unused_product(self):
        """Uji penghapusan produk yang belum memiliki transaksi penjualan."""
        prod_id = getattr(self.__class__, "created_prod_id", None)
        self.assertIsNotNone(prod_id)

        res = self.client.delete(f"/api/products/{prod_id}")
        self.assertEqual(res.status_code, 200)
        print(f"[OK] CMS 5: Produk uji coba ID {prod_id} berhasil dihapus.")

        # Pastikan sudah tidak ditemukan
        res_check = self.client.get("/api/products/8999990001")
        self.assertEqual(res_check.status_code, 404)


if __name__ == "__main__":
    unittest.main()
