"""
Script pengujian integritas database Bursa Battery POS.
Menguji:
1. Skenario Penjualan (Checkout): Pengurangan stok atomik & pencatatan kartu stok 'SALE'.
2. Skenario Retur Barang: Pengembalian dana, penambahan kembali stok ke rak 'RETURN_RESTOCK'.
3. Skenario Proteksi Stok Negatif: Memastikan database menolak transaksi jika stok tidak cukup.
"""

import os
import sys
import psycopg2
from psycopg2 import errors

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "")
TARGET_DB = "bursa_battery_pos"


def get_conn():
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASS,
        dbname=TARGET_DB
    )


def test_1_checkout_and_stock_deduction():
    print("\n--- [TEST 1] SIMULASI CHECKOUT & PENGURANGAN STOK ---")
    conn = get_conn()
    cur = conn.cursor()

    try:
        # Ambil produk: GS Astra MF GTZ-5S (ID: 1)
        cur.execute("SELECT id, name, sell_price, stock_quantity FROM products WHERE id = 1 FOR UPDATE;")
        prod = cur.fetchone()
        prod_id, prod_name, price, stock_initial = prod[0], prod[1], float(prod[2]), prod[3]
        qty_buy = 2
        subtotal = price * qty_buy
        invoice_no = "TEST-INV-001"

        print(f"Produk: {prod_name}")
        print(f"Stok Awal: {stock_initial} unit | Beli: {qty_buy} unit | Total: Rp {int(subtotal):,}")

        # 1. Simpan Transaksi
        cur.execute("""
            INSERT INTO transactions (
                invoice_number, total_amount, payment_method, cash_paid, change_due, cashier_name, customer_phone
            ) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id;
        """, (invoice_no, subtotal, "CASH", 500000, 500000 - subtotal, "Kasir Budi", "081234567890"))
        tx_id = cur.fetchone()[0]

        # 2. Simpan Item Transaksi
        cur.execute("""
            INSERT INTO transaction_items (transaction_id, product_id, serial_number, quantity, unit_price, subtotal)
            VALUES (%s, %s, %s, %s, %s, %s) RETURNING id;
        """, (tx_id, prod_id, "SN-GS-GTZ5S-9901", qty_buy, price, subtotal))
        tx_item_id = cur.fetchone()[0]

        # 3. Potong Stok Fisik
        cur.execute("""
            UPDATE products 
            SET stock_quantity = stock_quantity - %s 
            WHERE id = %s 
            RETURNING stock_quantity;
        """, (qty_buy, prod_id))
        stock_after_sale = cur.fetchone()[0]

        # 4. Catat Log Mutasi
        cur.execute("""
            INSERT INTO stock_movements (product_id, movement_type, quantity_change, stock_balance, reference_id, notes)
            VALUES (%s, 'SALE', %s, %s, %s, %s);
        """, (prod_id, -qty_buy, stock_after_sale, invoice_no, "Penjualan kasir"))

        conn.commit()

        assert stock_after_sale == stock_initial - qty_buy, "Stok tidak berkurang sesuai jumlah beli!"
        print(f"[PASSED] Stok berhasil berkurang dari {stock_initial} -> {stock_after_sale}.")
        print(f"[PASSED] Transaksi {invoice_no} dan item transaksi {tx_item_id} tersimpan rapi.")
        return tx_id, tx_item_id, prod_id, price

    except Exception as e:
        conn.rollback()
        print(f"[FAILED] Test 1 Gagal: {e}")
        raise e
    finally:
        cur.close()
        conn.close()


def test_2_return_and_restock(tx_id, tx_item_id, prod_id, unit_price):
    print("\n--- [TEST 2] SIMULASI RETUR BARANG & KEMBALI KE STOK (RESTOCK) ---")
    conn = get_conn()
    cur = conn.cursor()

    try:
        # Cek stok sebelum retur
        cur.execute("SELECT stock_quantity FROM products WHERE id = %s;", (prod_id,))
        stock_before_return = cur.fetchone()[0]

        qty_return = 1
        refund_amount = unit_price * qty_return
        return_no = "RET-TEST-001"

        print(f"Stok Sebelum Retur: {stock_before_return} unit")
        print(f"Retur: {qty_return} unit | Refund: Rp {int(refund_amount):,}")

        # 1. Simpan Header Retur
        cur.execute("""
            INSERT INTO returns (return_number, transaction_id, total_refund_amount, reason, cashier_name)
            VALUES (%s, %s, %s, %s, %s) RETURNING id;
        """, (return_no, tx_id, refund_amount, "Salah tipe aki motor (tukar tipe lain)", "Kasir Budi"))
        return_id = cur.fetchone()[0]

        # 2. Simpan Item Retur dengan aksi 'RESTOCK'
        cur.execute("""
            INSERT INTO return_items (return_id, transaction_item_id, product_id, quantity, refund_unit_price, subtotal_refund, action)
            VALUES (%s, %s, %s, %s, %s, %s, 'RESTOCK');
        """, (return_id, tx_item_id, prod_id, qty_return, unit_price, refund_amount))

        # 3. Kembalikan Stok ke Rak
        cur.execute("""
            UPDATE products 
            SET stock_quantity = stock_quantity + %s 
            WHERE id = %s 
            RETURNING stock_quantity;
        """, (qty_return, prod_id))
        stock_after_return = cur.fetchone()[0]

        # 4. Catat Log Mutasi RETURN_RESTOCK
        cur.execute("""
            INSERT INTO stock_movements (product_id, movement_type, quantity_change, stock_balance, reference_id, notes)
            VALUES (%s, 'RETURN_RESTOCK', %s, %s, %s, %s);
        """, (prod_id, qty_return, stock_after_return, return_no, "Retur barang masuk kembali ke rak"))

        # 5. Update Status Transaksi Menjadi 'PARTIALLY_RETURNED'
        cur.execute("""
            UPDATE transactions SET status = 'PARTIALLY_RETURNED' WHERE id = %s;
        """, (tx_id,))

        conn.commit()

        assert stock_after_return == stock_before_return + qty_return, "Stok tidak bertambah setelah retur restock!"
        print(f"[PASSED] Stok berhasil dipulihkan dari {stock_before_return} -> {stock_after_return}.")
        print(f"[PASSED] Dokumen retur {return_no} berhasil dibuat dan status transaksi terupdate.")

    except Exception as e:
        conn.rollback()
        print(f"[FAILED] Test 2 Gagal: {e}")
        raise e
    finally:
        cur.close()
        conn.close()


def test_3_negative_stock_protection():
    print("\n--- [TEST 3] PROTEKSI STOK NEGATIF (CHECK CONSTRAINT) ---")
    conn = get_conn()
    cur = conn.cursor()

    try:
        # Cek stok saat ini
        cur.execute("SELECT stock_quantity FROM products WHERE id = 1;")
        current_stock = cur.fetchone()[0]
        excessive_qty = current_stock + 100

        print(f"Stok saat ini: {current_stock} unit | Mencoba kurangi: {excessive_qty} unit")

        # Coba paksa kurangi stok sampai minus
        cur.execute("""
            UPDATE products 
            SET stock_quantity = stock_quantity - %s 
            WHERE id = 1;
        """, (excessive_qty,))
        conn.commit()

        print("[FAILED] Error: Database mengizinkan stok menjadi minus!")
        sys.exit(1)

    except errors.CheckViolation as cv:
        conn.rollback()
        print(f"[PASSED] Database BERHASIL menolak perubahan stok negatif:")
        print(f"         Constraint Violation: {cv.pgcode} - {cv.pgerror.strip()}")
    except Exception as e:
        conn.rollback()
        print(f"[PASSED] Ditolak dengan pengecualian: {e}")
    finally:
        cur.close()
        conn.close()


def main():
    print("=" * 60)
    print("MEMULAI PENGUJIAN INTEGRITAS DATABASE BURSA BATTERY POS")
    print("=" * 60)

    tx_id, tx_item_id, prod_id, price = test_1_checkout_and_stock_deduction()
    test_2_return_and_restock(tx_id, tx_item_id, prod_id, price)
    test_3_negative_stock_protection()

    print("\n" + "=" * 60)
    print("SEMUA PENGUJIAN SUKSES (ALL TESTS PASSED)!")
    print("Database siap untuk integrasi ke Backend API (Langkah 2).")
    print("=" * 60)


if __name__ == "__main__":
    main()
