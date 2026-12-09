"""
Script pengujian modul hardware printing dan ESC/POS spooler Bursa Battery POS.
Memvalidasi rasterizer logo, generator struk biner, virtual preview, dan API printing.
"""

import os
import sys
from fastapi.testclient import TestClient

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.main import app, LOGO_PATH
from backend.hardware.image_processor import convert_image_to_escpos
from backend.hardware.escpos_builder import build_receipt_escpos, generate_text_receipt
from backend.hardware.printer_spooler import list_system_printers, dispatch_print_job


def test_1_image_rasterizer():
    print("\n--- [TEST 1] RASTERIZER LOGO BURSA BATTERY ---")
    print(f"File logo: {LOGO_PATH}")
    assert os.path.exists(LOGO_PATH), "Logo.png tidak ditemukan!"

    # 1. Konversi untuk kertas 58mm (384 dots)
    bytes_58mm = convert_image_to_escpos(LOGO_PATH, target_width=384)
    print(f"[PASSED] Raster ESC/POS 58mm (384 dot): {len(bytes_58mm)} bytes dihasilkan.")
    assert bytes_58mm.startswith(b'\x1dv0\x00'), "Header GS v 0 tidak sesuai!"

    # 2. Konversi untuk kertas 80mm (512 dots)
    bytes_80mm = convert_image_to_escpos(LOGO_PATH, target_width=512)
    print(f"[PASSED] Raster ESC/POS 80mm (512 dot): {len(bytes_80mm)} bytes dihasilkan.")
    assert len(bytes_80mm) > len(bytes_58mm)


def test_2_escpos_builder_and_samples():
    print("\n--- [TEST 2] GENERATOR STRUK ESC/POS & SAMPLE FILES ---")
    sample_data = {
        "invoice_number": "BB-20260923-0001",
        "created_at": "23/09/2026 10:45:00",
        "cashier_name": "Budi Santoso",
        "customer_phone": "0812-9988-7766",
        "total_amount": 1095000.0,
        "cash_paid": 1100000.0,
        "change_due": 5000.0,
        "payment_method": "CASH",
        "items": [
            {
                "name": "GS Astra MF NS40Z (Mobil)",
                "quantity": 1,
                "unit_price": 850000.0,
                "subtotal": 850000.0,
                "serial_number": "SN-GS-NS40Z-889911",
                "warranty_months": 12
            },
            {
                "name": "GS Astra MF GTZ-5S (Motor)",
                "quantity": 1,
                "unit_price": 245000.0,
                "subtotal": 245000.0,
                "serial_number": "SN-GS-GTZ5S-334455",
                "warranty_months": 6
            }
        ]
    }

    # Generate raw ESC/POS bytes
    escpos_bytes = build_receipt_escpos(
        receipt_data=sample_data,
        logo_path=LOGO_PATH,
        paper_width_mm=58,
        open_drawer=True
    )

    # Simpan sampel file binary .bin
    bin_path = os.path.join(BASE_DIR, "receipt_sample.bin")
    with open(bin_path, "wb") as f:
        f.write(escpos_bytes)
    print(f"[PASSED] File biner ESC/POS tersimpan di: {bin_path} ({len(escpos_bytes)} bytes)")

    # Generate tampilan teks preview
    text_preview = generate_text_receipt(sample_data, paper_width_mm=58)
    txt_path = os.path.join(BASE_DIR, "receipt_sample.txt")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(text_preview)
    print(f"[PASSED] File teks preview tersimpan di: {txt_path}")

    print("\n--- PRATINJAU STRUK KASIR (58mm) ---")
    print(text_preview)
    print("------------------------------------\n")


def test_3_api_endpoints():
    print("\n--- [TEST 3] PENGUJIAN ENDPOINT API PRINTING ---")
    client = TestClient(app)
    res_login = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res_login.status_code == 200, f"Login admin gagal: {res_login.text}"
    client.headers.update({"Authorization": f"Bearer {res_login.json()['token']}"})

    # 1. Test GET /api/printers
    res_printers = client.get("/api/printers")
    assert res_printers.status_code == 200
    p_data = res_printers.json()
    print(f"[PASSED] Daftar printer terdeteksi: {[p['name'] for p in p_data['printers']]}")
    assert p_data["logo_available"] is True

    # 2. Test POST /api/print/test
    res_test = client.post("/api/print/test?printer_name=VIRTUAL_PREVIEW")
    assert res_test.status_code == 200
    print(f"[PASSED] Cetak halaman uji coba sukses: {res_test.json()['message']}")

    # 3. Checkout transaksi nyata lalu cetak struknya
    checkout_payload = {
        "items": [
            {
                "product_id": 1,
                "quantity": 1,
                "serial_number": "SN-GS-PRINT-TEST-01"
            }
        ],
        "payment_method": "CASH",
        "cash_paid": 300000.0,
        "cashier_name": "Kasir Print Test"
    }
    res_co = client.post("/api/checkout", json=checkout_payload)
    assert res_co.status_code == 201
    inv_no = res_co.json()["invoice_number"]

    # Panggil cetak struk nota
    print_payload = {
        "invoice_number": inv_no,
        "printer_name": "VIRTUAL_PREVIEW",
        "paper_width_mm": 58,
        "open_drawer": True
    }
    res_print = client.post("/api/print/receipt", json=print_payload)
    assert res_print.status_code == 200
    print_data = res_print.json()
    print(f"[PASSED] Cetak struk invoice '{inv_no}' berhasil ({print_data['bytes_sent']} bytes).")


def main():
    print("=" * 60)
    print("MEMULAI PENGUJIAN HARDWARE PRINTING & ESC/POS BURSA BATTERY")
    print("=" * 60)

    test_1_image_rasterizer()
    test_2_escpos_builder_and_samples()
    test_3_api_endpoints()

    print("\n" + "=" * 60)
    print("SEMUA PENGUJIAN HARDWARE PRINTING SUKSES!")
    print("=" * 60)


if __name__ == "__main__":
    main()
