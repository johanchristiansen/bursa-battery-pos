"""
Logika bisnis untuk katalog produk, transaksi checkout kasir, dan retur barang.
"""

import csv
import io
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime, date, timedelta
from fastapi import HTTPException, status
from backend.database import get_db_conn
from backend.schemas import (
    ProductOut, CheckoutIn, CheckoutOut, CheckoutItemOut,
    ReturnIn, ReturnOut, ReturnItemDetailOut, DashboardStatsOut,
    ProductCreateIn, ProductUpdateIn, RestockIn,
    TransactionSummaryOut, TransactionListOut,
    ProfitLossSummaryOut, PaymentMethodBreakdownOut,
    DailyBreakdownOut, TopProductProfitOut, ProfitLossReportOut,
    CategoryOut, PublicStoreInfoOut, PublicProductOut, PublicCatalogOut
)
from backend.config import STORE_NAME, STORE_TAGLINE, STORE_ADDRESS, STORE_PHONE
from psycopg2.extras import RealDictCursor

VALID_PAYMENT_METHODS = {"CASH", "QRIS", "DEBIT", "TRANSFER"}
VALID_RETURN_ACTIONS = {"RESTOCK", "DEFECTIVE"}


def _generate_unique_code(cur, table: str, column: str, prefix: str, now: datetime) -> str:
    """Menghasilkan kode unik berbasis timestamp milidetik tanpa risiko tabrakan di detik yang sama."""
    base = f"{prefix}-{now.strftime('%Y%m%d%H%M%S')}{now.microsecond // 1000:03d}"
    candidate = base
    suffix = 1
    while True:
        cur.execute(f"SELECT 1 FROM {table} WHERE {column} = %s;", (candidate,))
        if not cur.fetchone():
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


def get_all_categories() -> List[Dict[str, Any]]:
    """Mendapatkan daftar kategori produk dari database."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, name, description FROM categories ORDER BY id ASC;")
            return cur.fetchall()


def get_all_products(search: Optional[str] = None, category_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Mendapatkan daftar produk dengan filter pencarian nama, merk, atau barcode SKU."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            query = """
                SELECT 
                    p.id, p.category_id, c.name as category_name, p.sku, p.name, 
                    p.brand, p.battery_type, p.voltage, p.capacity_ah, 
                    p.buy_price, p.sell_price, p.stock_quantity, p.min_stock_alert, 
                    p.warranty_months
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE 1=1
            """
            params = []

            if search:
                query += " AND (p.name ILIKE %s OR p.sku ILIKE %s OR p.brand ILIKE %s)"
                term = f"%{search}%"
                params.extend([term, term, term])

            if category_id:
                query += " AND p.category_id = %s"
                params.append(category_id)

            query += " ORDER BY p.id ASC"
            cur.execute(query, params)
            return cur.fetchall()


def get_product_by_sku(sku: str) -> Optional[Dict[str, Any]]:
    """Pencarian instan produk berdasarkan barcode SKU untuk kasir."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT 
                    p.id, p.category_id, c.name as category_name, p.sku, p.name, 
                    p.brand, p.battery_type, p.voltage, p.capacity_ah, 
                    p.buy_price, p.sell_price, p.stock_quantity, p.min_stock_alert, 
                    p.warranty_months
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.sku = %s;
            """, (sku,))
            return cur.fetchone()


def execute_checkout(payload: CheckoutIn) -> CheckoutOut:
    """
    Eksekusi transaksi checkout kasir dengan transaksi atomik dan pessimistic locking (FOR UPDATE).
    Mencegah race condition, mengupdate stok, dan mencatat audit log mutasi stok.
    """
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            # 0. Validasi metode pembayaran
            payment_method = payload.payment_method.strip().upper()
            if payment_method not in VALID_PAYMENT_METHODS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Metode pembayaran '{payload.payment_method}' tidak valid. Pilihan: {', '.join(sorted(VALID_PAYMENT_METHODS))}."
                )

            # 1. Sort product_ids untuk mencegah deadlock pada multi-kasir
            prod_map = {}
            for item in payload.items:
                prod_map[item.product_id] = prod_map.get(item.product_id, 0) + item.quantity

            sorted_ids = sorted(list(prod_map.keys()))

            # 2. Pessimistic Lock: Kunci baris produk selama proses transaksi
            cur.execute("""
                SELECT id, sku, name, buy_price, sell_price, stock_quantity, warranty_months 
                FROM products 
                WHERE id = ANY(%s) 
                FOR UPDATE;
            """, (sorted_ids,))
            locked_products = {row["id"]: row for row in cur.fetchall()}

            # 3. Validasi keberadaan produk & kecukupan stok kumulatif per product_id
            for pid, total_qty_needed in prod_map.items():
                product = locked_products.get(pid)
                if not product:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Produk dengan ID {pid} tidak ditemukan."
                    )
                if product["stock_quantity"] < total_qty_needed:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Stok untuk '{product['name']}' tidak cukup! Tersedia: {product['stock_quantity']}, Diminta: {total_qty_needed}."
                    )

            total_amount = 0.0
            checkout_items = []

            for item in payload.items:
                product = locked_products[item.product_id]
                unit_price = float(product["sell_price"])
                unit_buy_price = float(product["buy_price"])
                subtotal = unit_price * item.quantity
                total_amount += subtotal

                checkout_items.append({
                    "product_id": product["id"],
                    "sku": product["sku"],
                    "name": product["name"],
                    "quantity": item.quantity,
                    "unit_price": unit_price,
                    "unit_buy_price": unit_buy_price,
                    "subtotal": subtotal,
                    "serial_number": item.serial_number.strip() if item.serial_number else None,
                    "warranty_months": product["warranty_months"]
                })

            # 4. Validasi pembayaran tunai & non-tunai
            if payment_method == "CASH":
                if payload.cash_paid < total_amount:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Uang tunai (Rp {int(payload.cash_paid):,}) kurang dari total belanja (Rp {int(total_amount):,})."
                    )
                effective_cash_paid = float(payload.cash_paid)
                change_due = max(0.0, effective_cash_paid - total_amount)
            else:
                effective_cash_paid = total_amount
                change_due = 0.0

            now = datetime.now()
            invoice_number = _generate_unique_code(cur, "transactions", "invoice_number", "BB", now)

            # 5. Insert ke tabel transactions
            cur.execute("""
                INSERT INTO transactions (
                    invoice_number, total_amount, payment_method, cash_paid, 
                    change_due, cashier_name, customer_phone, notes, status, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'COMPLETED', %s)
                RETURNING id;
            """, (
                invoice_number, total_amount, payment_method,
                effective_cash_paid, change_due, payload.cashier_name.strip(),
                payload.customer_phone.strip() if payload.customer_phone else None,
                payload.notes, now
            ))
            transaction_id = cur.fetchone()["id"]

            # 6. Insert transaction_items (dengan snapshot harga modal HPP), kurangi stok, dan catat stock_movements
            for ci in checkout_items:
                # Simpan item transaksi
                cur.execute("""
                    INSERT INTO transaction_items (
                        transaction_id, product_id, serial_number, quantity, unit_price, unit_buy_price, subtotal
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s);
                """, (
                    transaction_id, ci["product_id"], ci["serial_number"],
                    ci["quantity"], ci["unit_price"], ci["unit_buy_price"], ci["subtotal"]
                ))

                # Kurangi stok produk secara atomik
                cur.execute("""
                    UPDATE products 
                    SET stock_quantity = stock_quantity - %s,
                        updated_at = %s
                    WHERE id = %s
                    RETURNING stock_quantity;
                """, (ci["quantity"], now, ci["product_id"]))
                new_stock = cur.fetchone()["stock_quantity"]

                # Catat mutasi stok
                cur.execute("""
                    INSERT INTO stock_movements (
                        product_id, movement_type, quantity_change, stock_balance, reference_id, notes, created_at
                    ) VALUES (%s, 'SALE', %s, %s, %s, %s, %s);
                """, (
                    ci["product_id"], -ci["quantity"], new_stock, invoice_number,
                    f"Penjualan Kasir #{invoice_number}", now
                ))

            # 7. Selesai - Commit transaksi database
            conn.commit()

            return CheckoutOut(
                invoice_number=invoice_number,
                total_amount=total_amount,
                payment_method=payment_method,
                cash_paid=effective_cash_paid,
                change_due=change_due,
                cashier_name=payload.cashier_name.strip(),
                customer_phone=payload.customer_phone.strip() if payload.customer_phone else None,
                items=[CheckoutItemOut(**ci) for ci in checkout_items],
                created_at=now
            )

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def get_transaction_detail(invoice_number: str) -> Dict[str, Any]:
    """Mendapatkan data lengkap transaksi beserta rincian item untuk nota atau validasi retur."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM transactions WHERE invoice_number = %s;
            """, (invoice_number,))
            tx = cur.fetchone()
            if not tx:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Transaksi dengan nota {invoice_number} tidak ditemukan."
                )

            # Ambil item (termasuk garansi produk untuk cetak ulang struk)
            cur.execute("""
                SELECT 
                    ti.id as transaction_item_id, ti.product_id, p.sku, p.name as product_name,
                    p.warranty_months,
                    ti.serial_number, ti.quantity, ti.unit_price, ti.subtotal,
                    COALESCE(SUM(ri.quantity), 0) as already_returned_qty
                FROM transaction_items ti
                JOIN products p ON ti.product_id = p.id
                LEFT JOIN return_items ri ON ti.id = ri.transaction_item_id
                WHERE ti.transaction_id = %s
                GROUP BY ti.id, ti.product_id, p.sku, p.name, p.warranty_months, ti.serial_number, ti.quantity, ti.unit_price, ti.subtotal
                ORDER BY ti.id ASC;
            """, (tx["id"],))
            items = cur.fetchall()

            # Hitung sisa unit yang masih bisa diretur
            for it in items:
                it["already_returned_qty"] = int(it["already_returned_qty"])
                it["available_for_return"] = it["quantity"] - it["already_returned_qty"]

            # Ambil riwayat retur terkait transaksi ini jika ada
            cur.execute("""
                SELECT r.id, r.return_number, r.total_refund_amount, r.reason, r.cashier_name, r.created_at
                FROM returns r
                WHERE r.transaction_id = %s
                ORDER BY r.created_at DESC;
            """, (tx["id"],))
            returns_list = cur.fetchall()

            return {
                "transaction": tx,
                "items": items,
                "returns": returns_list
            }


def execute_return(payload: ReturnIn) -> ReturnOut:
    """
    Memproses retur barang dari suatu nota transaksi.
    Mendukung opsi 'RESTOCK' (barang masuk kembali ke rak jual) atau 'DEFECTIVE' (barang rusak/klaim distributor).
    """
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            # 1. Validasi transaksi asal
            cur.execute("""
                SELECT id, invoice_number, status 
                FROM transactions 
                WHERE invoice_number = %s 
                FOR UPDATE;
            """, (payload.invoice_number,))
            tx = cur.fetchone()
            if not tx:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Nota transaksi {payload.invoice_number} tidak ditemukan."
                )

            if tx["status"] == "FULLY_RETURNED":
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Semua item pada transaksi ini sudah pernah diretur sepenuhnya."
                )

            now = datetime.now()
            return_number = _generate_unique_code(cur, "returns", "return_number", "RET", now)
            total_refund = 0.0
            return_details = []

            # 2. Validasi aksi retur & total kuantitas kumulatif per transaction_item_id
            requested_per_tx_item: Dict[int, int] = {}
            for ret_item in payload.items:
                action = ret_item.action.strip().upper()
                if action not in VALID_RETURN_ACTIONS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Aksi retur '{ret_item.action}' tidak valid. Gunakan 'RESTOCK' atau 'DEFECTIVE'."
                    )
                requested_per_tx_item[ret_item.transaction_item_id] = (
                    requested_per_tx_item.get(ret_item.transaction_item_id, 0) + ret_item.quantity
                )

            item_data_map: Dict[int, Dict[str, Any]] = {}
            for tx_item_id, total_req_qty in requested_per_tx_item.items():
                cur.execute("""
                    SELECT 
                        ti.id, ti.product_id, ti.quantity as original_qty, ti.unit_price,
                        p.name as product_name,
                        COALESCE(SUM(ri.quantity), 0) as total_returned
                    FROM transaction_items ti
                    JOIN products p ON ti.product_id = p.id
                    LEFT JOIN return_items ri ON ti.id = ri.transaction_item_id
                    WHERE ti.id = %s AND ti.transaction_id = %s
                    GROUP BY ti.id, ti.product_id, ti.quantity, ti.unit_price, p.name;
                """, (tx_item_id, tx["id"]))
                item_data = cur.fetchone()

                if not item_data:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Item ID {tx_item_id} bukan bagian dari transaksi {payload.invoice_number}."
                    )

                available_qty = item_data["original_qty"] - int(item_data["total_returned"])
                if total_req_qty > available_qty:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Kuantitas retur '{item_data['product_name']}' ({total_req_qty}) melebihi kuantitas yang dapat diretur ({available_qty})."
                    )
                item_data_map[tx_item_id] = item_data

            for ret_item in payload.items:
                item_data = item_data_map[ret_item.transaction_item_id]
                unit_price = float(item_data["unit_price"])
                subtotal_refund = unit_price * ret_item.quantity
                total_refund += subtotal_refund

                return_details.append({
                    "transaction_item_id": item_data["id"],
                    "product_id": item_data["product_id"],
                    "product_name": item_data["product_name"],
                    "quantity": ret_item.quantity,
                    "refund_unit_price": unit_price,
                    "subtotal_refund": subtotal_refund,
                    "action": ret_item.action.strip().upper()
                })

            # Kunci baris produk yang akan di-RESTOCK dalam urutan ID terurut untuk cegah deadlock
            restock_product_ids = sorted({rd["product_id"] for rd in return_details if rd["action"] == "RESTOCK"})
            if restock_product_ids:
                cur.execute("SELECT id FROM products WHERE id = ANY(%s) FOR UPDATE;", (restock_product_ids,))

            # 3. Simpan Header Dokumen Retur
            cur.execute("""
                INSERT INTO returns (
                    return_number, transaction_id, total_refund_amount, reason, cashier_name, created_at
                ) VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (
                return_number, tx["id"], total_refund, payload.reason.strip(), payload.cashier_name.strip(), now
            ))
            return_id = cur.fetchone()["id"]

            # 4. Simpan return_items dan sesuaikan stok jika RESTOCK
            for rd in return_details:
                cur.execute("""
                    INSERT INTO return_items (
                        return_id, transaction_item_id, product_id, quantity, 
                        refund_unit_price, subtotal_refund, action, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
                """, (
                    return_id, rd["transaction_item_id"], rd["product_id"],
                    rd["quantity"], rd["refund_unit_price"], rd["subtotal_refund"],
                    rd["action"], now
                ))

                if rd["action"] == "RESTOCK":
                    # Kembalikan stok ke rak
                    cur.execute("""
                        UPDATE products 
                        SET stock_quantity = stock_quantity + %s,
                            updated_at = %s
                        WHERE id = %s
                        RETURNING stock_quantity;
                    """, (rd["quantity"], now, rd["product_id"]))
                    restocked_balance = cur.fetchone()["stock_quantity"]

                    # Catat log mutasi RETURN_RESTOCK
                    cur.execute("""
                        INSERT INTO stock_movements (
                            product_id, movement_type, quantity_change, stock_balance, reference_id, notes, created_at
                        ) VALUES (%s, 'RETURN_RESTOCK', %s, %s, %s, %s, %s);
                    """, (
                        rd["product_id"], rd["quantity"], restocked_balance, return_number,
                        f"Retur restock nota #{payload.invoice_number}", now
                    ))

            # 5. Cek apakah seluruh barang pada transaksi ini sudah diretur (subquery terpisah untuk hindari fan-out JOIN)
            cur.execute("""
                SELECT
                    (SELECT COALESCE(SUM(quantity), 0) FROM transaction_items WHERE transaction_id = %s) AS total_bought,
                    (SELECT COALESCE(SUM(ri.quantity), 0)
                     FROM return_items ri
                     JOIN transaction_items ti ON ri.transaction_item_id = ti.id
                     WHERE ti.transaction_id = %s) AS total_returned;
            """, (tx["id"], tx["id"]))
            summary = cur.fetchone()
            new_status = "FULLY_RETURNED" if int(summary["total_bought"]) == int(summary["total_returned"]) else "PARTIALLY_RETURNED"

            cur.execute("UPDATE transactions SET status = %s WHERE id = %s;", (new_status, tx["id"]))

            conn.commit()

            return ReturnOut(
                return_number=return_number,
                invoice_number=payload.invoice_number,
                total_refund_amount=total_refund,
                reason=payload.reason.strip(),
                cashier_name=payload.cashier_name.strip(),
                items=[ReturnItemDetailOut(**rd) for rd in return_details],
                created_at=now
            )

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def get_dashboard_summary() -> DashboardStatsOut:
    """Mengambil metrik ringkas penjualan bersih hari ini (dikurangi retur) dan peringatan stok menipis."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # 1. Total penjualan kotor & jumlah transaksi hari ini (menggunakan timezone DB)
            cur.execute("""
                SELECT 
                    COALESCE(SUM(total_amount), 0) as gross_revenue,
                    COUNT(id) as today_transactions_count
                FROM transactions 
                WHERE created_at >= DATE_TRUNC('day', CURRENT_TIMESTAMP);
            """)
            sales_data = cur.fetchone()

            # 1b. Total refund dari retur hari ini
            cur.execute("""
                SELECT COALESCE(SUM(total_refund_amount), 0) as today_refunds
                FROM returns
                WHERE created_at >= DATE_TRUNC('day', CURRENT_TIMESTAMP);
            """)
            refund_data = cur.fetchone()
            net_today_revenue = float(sales_data["gross_revenue"]) - float(refund_data["today_refunds"])

            # 2. Total produk terdaftar
            cur.execute("SELECT COUNT(id) as total_products FROM products;")
            total_products = cur.fetchone()["total_products"]

            # 3. Produk stok menipis (stock <= min_stock_alert)
            cur.execute("""
                SELECT 
                    p.id, p.category_id, c.name as category_name, p.sku, p.name, 
                    p.brand, p.battery_type, p.voltage, p.capacity_ah, 
                    p.buy_price, p.sell_price, p.stock_quantity, p.min_stock_alert, 
                    p.warranty_months
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.stock_quantity <= p.min_stock_alert
                ORDER BY p.stock_quantity ASC;
            """)
            low_stock_rows = cur.fetchall()

            return DashboardStatsOut(
                today_revenue=net_today_revenue,
                today_transactions_count=int(sales_data["today_transactions_count"]),
                total_products_count=int(total_products),
                low_stock_products_count=len(low_stock_rows),
                low_stock_items=[ProductOut(**r) for r in low_stock_rows]
            )


# --- CMS INVENTORY MANAGEMENT SERVICES ---

def create_product_service(payload: ProductCreateIn) -> Dict[str, Any]:
    """Menambahkan produk aki/baterai baru ke katalog dan mencatat saldo awal di kartu stok."""
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            # 1. Validasi kategori tersedia
            cur.execute("SELECT id FROM categories WHERE id = %s;", (payload.category_id,))
            if not cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Kategori dengan ID {payload.category_id} tidak ditemukan."
                )

            # 2. Cek duplikasi SKU
            sku_clean = payload.sku.strip()
            cur.execute("SELECT id FROM products WHERE sku = %s;", (sku_clean,))
            if cur.fetchone():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Barcode / SKU '{sku_clean}' sudah digunakan produk lain."
                )

            now = datetime.now()
            # 3. Insert ke tabel products
            cur.execute("""
                INSERT INTO products (
                    category_id, sku, name, brand, battery_type, voltage, capacity_ah,
                    buy_price, sell_price, stock_quantity, min_stock_alert, warranty_months,
                    created_at, updated_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id;
            """, (
                payload.category_id, sku_clean, payload.name.strip(),
                payload.brand.strip(), payload.battery_type, payload.voltage,
                payload.capacity_ah, payload.buy_price, payload.sell_price,
                payload.stock_quantity, payload.min_stock_alert, payload.warranty_months,
                now, now
            ))
            new_id = cur.fetchone()["id"]

            # 4. Catat saldo awal jika ada stok > 0
            if payload.stock_quantity > 0:
                cur.execute("""
                    INSERT INTO stock_movements (
                        product_id, movement_type, quantity_change, stock_balance,
                        reference_id, notes, created_at
                    ) VALUES (%s, 'RESTOCK', %s, %s, 'INIT-PRODUCT', 'Saldo awal pendaftaran produk', %s);
                """, (new_id, payload.stock_quantity, payload.stock_quantity, now))

            conn.commit()

            # Return produk yang baru dibuat
            cur.execute("""
                SELECT p.*, c.name as category_name
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id = %s;
            """, (new_id,))
            return cur.fetchone()

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def update_product_service(product_id: int, payload: ProductUpdateIn) -> Dict[str, Any]:
    """Memperbarui informasi produk (nama, harga jual/modal, alert stok, garansi)."""
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            cur.execute("SELECT id FROM products WHERE id = %s;", (product_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")

            updates = []
            params = []

            dump_func = getattr(payload, "model_dump", getattr(payload, "dict"))
            data = dump_func(exclude_unset=True)

            if "category_id" in data and data["category_id"] is not None:
                cur.execute("SELECT id FROM categories WHERE id = %s;", (data["category_id"],))
                if not cur.fetchone():
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Kategori dengan ID {data['category_id']} tidak ditemukan."
                    )

            for field, val in data.items():
                if val is not None:
                    if isinstance(val, str):
                        val = val.strip()
                        if field in ("name", "brand") and not val:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Field '{field}' tidak boleh kosong."
                            )
                    updates.append(f"{field} = %s")
                    params.append(val)

            if not updates:
                raise HTTPException(status_code=400, detail="Tidak ada data yang diubah.")

            updates.append("updated_at = %s")
            params.append(datetime.now())
            params.append(product_id)

            query = f"UPDATE products SET {', '.join(updates)} WHERE id = %s RETURNING id;"
            cur.execute(query, params)
            conn.commit()

            cur.execute("""
                SELECT p.*, c.name as category_name
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id = %s;
            """, (product_id,))
            return cur.fetchone()

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def restock_product_service(product_id: int, payload: RestockIn) -> Dict[str, Any]:
    """Menambahkan stok masuk dari kulakan distributor dan mencatat riwayat mutasi."""
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            # Lock row
            cur.execute("""
                SELECT id, name, stock_quantity, buy_price 
                FROM products 
                WHERE id = %s 
                FOR UPDATE;
            """, (product_id,))
            prod = cur.fetchone()
            if not prod:
                raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")

            now = datetime.now()
            new_stock = prod["stock_quantity"] + payload.quantity_added

            # Update buy_price jika diinput
            if payload.buy_price is not None and payload.buy_price > 0:
                cur.execute("""
                    UPDATE products 
                    SET stock_quantity = %s, buy_price = %s, updated_at = %s 
                    WHERE id = %s;
                """, (new_stock, payload.buy_price, now, product_id))
            else:
                cur.execute("""
                    UPDATE products 
                    SET stock_quantity = %s, updated_at = %s 
                    WHERE id = %s;
                """, (new_stock, now, product_id))

            # Catat mutasi kartu stok RESTOCK
            ref_id = f"RESTOCK-{now.strftime('%Y%m%d%H%M%S')}{now.microsecond // 1000:03d}"
            notes = payload.supplier_notes or "Kulakan restock stok toko"
            cur.execute("""
                INSERT INTO stock_movements (
                    product_id, movement_type, quantity_change, stock_balance,
                    reference_id, notes, created_at
                ) VALUES (%s, 'RESTOCK', %s, %s, %s, %s, %s);
            """, (product_id, payload.quantity_added, new_stock, ref_id, notes, now))

            conn.commit()

            cur.execute("""
                SELECT p.*, c.name as category_name
                FROM products p
                LEFT JOIN categories c ON p.category_id = c.id
                WHERE p.id = %s;
            """, (product_id,))
            return cur.fetchone()

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def delete_product_service(product_id: int) -> Dict[str, Any]:
    """Menghapus produk jika belum pernah ada transaksi penjualan."""
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            # Cek apakah pernah ada transaksi
            cur.execute("SELECT COUNT(id) as tx_count FROM transaction_items WHERE product_id = %s;", (product_id,))
            tx_count = cur.fetchone()["tx_count"]
            if tx_count > 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Produk ini sudah memiliki {tx_count} transaksi riwayat penjualan dan tidak boleh dihapus permanen demi integritas laporan keuangan."
                )

            # Hapus mutasi stok terlebih dahulu lalu produk
            cur.execute("DELETE FROM stock_movements WHERE product_id = %s;", (product_id,))
            cur.execute("DELETE FROM products WHERE id = %s RETURNING name;", (product_id,))
            deleted = cur.fetchone()
            if not deleted:
                raise HTTPException(status_code=404, detail="Produk tidak ditemukan.")

            conn.commit()
            return {"status": "success", "message": f"Produk '{deleted['name']}' berhasil dihapus."}

        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def get_product_movements_service(product_id: int, limit: int = 50) -> List[Dict[str, Any]]:
    """Mengambil riwayat mutasi keluar/masuk kartu stok untuk suatu produk."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT sm.*, p.name as product_name, p.sku
                FROM stock_movements sm
                JOIN products p ON sm.product_id = p.id
                WHERE sm.product_id = %s
                ORDER BY sm.created_at DESC
                LIMIT %s;
            """, (product_id, limit))
            return cur.fetchall()


# --- RIWAYAT TRANSAKSI & LAPORAN LABA RUGI ---

def _parse_date_str(value: Optional[str], field_name: str) -> Optional[date]:
    if not value or not value.strip():
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Format tanggal '{field_name}' tidak valid. Gunakan YYYY-MM-DD."
        )


def _resolve_report_period(start_date: Optional[str], end_date: Optional[str]) -> Tuple[date, date, datetime, datetime]:
    today = date.today()
    s_date = _parse_date_str(start_date, "start_date") or today.replace(day=1)
    e_date = _parse_date_str(end_date, "end_date") or today
    if s_date > e_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tanggal mulai (start_date) tidak boleh lebih besar dari tanggal akhir (end_date)."
        )
    start_dt = datetime.combine(s_date, datetime.min.time())
    end_dt_excl = datetime.combine(e_date + timedelta(days=1), datetime.min.time())
    return s_date, e_date, start_dt, end_dt_excl


def list_transactions_service(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    search: Optional[str] = None,
    payment_method: Optional[str] = None,
    tx_status: Optional[str] = None,
    limit: int = 100,
    offset: int = 0
) -> TransactionListOut:
    """
    Mengambil daftar riwayat transaksi lengkap dengan filter tanggal, metode bayar, status,
    serta pencarian lintas No. Nota, No. HP pelanggan, Kasir, Nama Produk, atau No. Seri (SN) aki.
    """
    s_date = _parse_date_str(start_date, "start_date")
    e_date = _parse_date_str(end_date, "end_date")
    if s_date and e_date and s_date > e_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tanggal mulai tidak boleh lebih besar dari tanggal akhir."
        )

    where_clauses = ["1=1"]
    params: List[Any] = []

    if s_date:
        where_clauses.append("t.created_at >= %s")
        params.append(datetime.combine(s_date, datetime.min.time()))

    if e_date:
        where_clauses.append("t.created_at < %s")
        params.append(datetime.combine(e_date + timedelta(days=1), datetime.min.time()))

    if payment_method and payment_method.strip():
        pm = payment_method.strip().upper()
        where_clauses.append("t.payment_method = %s")
        params.append(pm)

    if tx_status and tx_status.strip():
        where_clauses.append("t.status = %s")
        params.append(tx_status.strip().upper())

    if search and search.strip():
        term = f"%{search.strip()}%"
        where_clauses.append("""(
            t.invoice_number ILIKE %s
            OR COALESCE(t.customer_phone, '') ILIKE %s
            OR t.cashier_name ILIKE %s
            OR EXISTS (
                SELECT 1
                FROM transaction_items ti_s
                JOIN products p_s ON ti_s.product_id = p_s.id
                WHERE ti_s.transaction_id = t.id
                  AND (
                      COALESCE(ti_s.serial_number, '') ILIKE %s
                      OR p_s.name ILIKE %s
                      OR p_s.sku ILIKE %s
                      OR p_s.brand ILIKE %s
                  )
            )
        )""")
        params.extend([term, term, term, term, term, term, term])

    where_sql = " AND ".join(where_clauses)
    safe_limit = max(1, min(limit, 500))
    safe_offset = max(0, offset)

    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"SELECT COUNT(t.id) AS total_count FROM transactions t WHERE {where_sql};", params)
            total_count = int(cur.fetchone()["total_count"])

            query = f"""
                SELECT
                    t.id,
                    t.invoice_number,
                    t.created_at,
                    t.total_amount,
                    t.payment_method,
                    t.cash_paid,
                    t.change_due,
                    t.cashier_name,
                    t.customer_phone,
                    t.status,
                    COALESCE((
                        SELECT SUM(r.total_refund_amount)
                        FROM returns r
                        WHERE r.transaction_id = t.id
                    ), 0) AS refunded_amount,
                    COALESCE((
                        SELECT COUNT(ti.id)
                        FROM transaction_items ti
                        WHERE ti.transaction_id = t.id
                    ), 0) AS items_count,
                    COALESCE((
                        SELECT SUM(ti.quantity)
                        FROM transaction_items ti
                        WHERE ti.transaction_id = t.id
                    ), 0) AS total_qty,
                    COALESCE((
                        SELECT SUM(ti.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price))
                        FROM transaction_items ti
                        JOIN products p ON ti.product_id = p.id
                        WHERE ti.transaction_id = t.id
                    ), 0) AS gross_cogs,
                    COALESCE((
                        SELECT SUM(ri.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price))
                        FROM return_items ri
                        JOIN transaction_items ti ON ri.transaction_item_id = ti.id
                        JOIN products p ON ti.product_id = p.id
                        WHERE ti.transaction_id = t.id
                          AND ri.action = 'RESTOCK'
                    ), 0) AS restocked_cogs,
                    COALESCE((
                        SELECT STRING_AGG(p.name || ' x' || ti.quantity, ', ' ORDER BY ti.id)
                        FROM transaction_items ti
                        JOIN products p ON ti.product_id = p.id
                        WHERE ti.transaction_id = t.id
                    ), '-') AS product_summary,
                    COALESCE((
                        SELECT ARRAY_AGG(ti.serial_number ORDER BY ti.id)
                        FROM transaction_items ti
                        WHERE ti.transaction_id = t.id
                          AND ti.serial_number IS NOT NULL
                          AND TRIM(ti.serial_number) <> ''
                    ), ARRAY[]::TEXT[]) AS serial_numbers
                FROM transactions t
                WHERE {where_sql}
                ORDER BY t.created_at DESC, t.id DESC
                LIMIT %s OFFSET %s;
            """
            cur.execute(query, params + [safe_limit, safe_offset])
            rows = cur.fetchall()

    items_out = []
    for r in rows:
        gross_rev = float(r["total_amount"])
        refunded = float(r["refunded_amount"])
        net_rev = gross_rev - refunded
        net_cogs = float(r["gross_cogs"]) - float(r["restocked_cogs"])
        net_profit = net_rev - net_cogs
        items_out.append(TransactionSummaryOut(
            id=r["id"],
            invoice_number=r["invoice_number"],
            created_at=r["created_at"],
            total_amount=gross_rev,
            refunded_amount=refunded,
            net_amount=net_rev,
            net_cogs=net_cogs,
            net_profit=net_profit,
            payment_method=r["payment_method"],
            cash_paid=float(r["cash_paid"]),
            change_due=float(r["change_due"]),
            cashier_name=r["cashier_name"],
            customer_phone=r["customer_phone"],
            status=r["status"],
            items_count=int(r["items_count"]),
            total_qty=int(r["total_qty"]),
            product_summary=r["product_summary"] or "-",
            serial_numbers=list(r["serial_numbers"] or [])
        ))

    return TransactionListOut(total_count=total_count, items=items_out)


def get_profit_loss_report_service(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> ProfitLossReportOut:
    """
    Menghitung Laporan Laba Rugi (Profit & Loss) untuk periode tertentu:
    - Omzet kotor, total retur/refund, omzet bersih
    - HPP kotor, HPP kembali ke rak (RESTOCK), HPP bersih, serta kerugian/klaim DEFECTIVE
    - Laba bersih & margin laba (%)
    - Rekap per metode pembayaran, rincian harian, dan produk paling menguntungkan.
    """
    s_date, e_date, start_dt, end_dt_excl = _resolve_report_period(start_date, end_date)

    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # 1. Ringkasan transaksi & omzet kotor
            cur.execute("""
                SELECT
                    COUNT(id) AS transactions_count,
                    COALESCE(SUM(total_amount), 0) AS gross_revenue
                FROM transactions
                WHERE created_at >= %s AND created_at < %s;
            """, (start_dt, end_dt_excl))
            tx_agg = cur.fetchone()

            # 2. Ringkasan unit terjual & HPP kotor (menggunakan snapshot unit_buy_price jika tersedia)
            cur.execute("""
                SELECT
                    COALESCE(SUM(ti.quantity), 0) AS total_units_sold,
                    COALESCE(SUM(ti.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)), 0) AS gross_cogs
                FROM transaction_items ti
                JOIN transactions t ON ti.transaction_id = t.id
                JOIN products p ON ti.product_id = p.id
                WHERE t.created_at >= %s AND t.created_at < %s;
            """, (start_dt, end_dt_excl))
            item_agg = cur.fetchone()

            # 3. Ringkasan retur (refund, restock COGS, defective cost)
            cur.execute("""
                SELECT COALESCE(SUM(total_refund_amount), 0) AS total_refunds
                FROM returns
                WHERE created_at >= %s AND created_at < %s;
            """, (start_dt, end_dt_excl))
            refund_agg = cur.fetchone()

            cur.execute("""
                SELECT
                    COALESCE(SUM(CASE WHEN ri.action = 'RESTOCK' THEN ri.quantity ELSE 0 END), 0) AS restock_units,
                    COALESCE(SUM(CASE WHEN ri.action = 'DEFECTIVE' THEN ri.quantity ELSE 0 END), 0) AS defective_units,
                    COALESCE(SUM(
                        CASE WHEN ri.action = 'RESTOCK'
                        THEN ri.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)
                        ELSE 0 END
                    ), 0) AS restocked_cogs,
                    COALESCE(SUM(
                        CASE WHEN ri.action = 'DEFECTIVE'
                        THEN ri.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)
                        ELSE 0 END
                    ), 0) AS defective_cost
                FROM return_items ri
                JOIN returns r ON ri.return_id = r.id
                JOIN transaction_items ti ON ri.transaction_item_id = ti.id
                JOIN products p ON ti.product_id = p.id
                WHERE r.created_at >= %s AND r.created_at < %s;
            """, (start_dt, end_dt_excl))
            ret_item_agg = cur.fetchone()

            gross_revenue = float(tx_agg["gross_revenue"])
            total_refunds = float(refund_agg["total_refunds"])
            net_revenue = gross_revenue - total_refunds

            gross_cogs = float(item_agg["gross_cogs"])
            restocked_cogs = float(ret_item_agg["restocked_cogs"])
            net_cogs = gross_cogs - restocked_cogs
            defective_cost = float(ret_item_agg["defective_cost"])

            gross_profit = net_revenue - net_cogs
            profit_margin_pct = round((gross_profit / net_revenue) * 100.0, 2) if net_revenue > 0 else 0.0

            summary = ProfitLossSummaryOut(
                transactions_count=int(tx_agg["transactions_count"]),
                total_units_sold=int(item_agg["total_units_sold"]),
                total_units_returned_restock=int(ret_item_agg["restock_units"]),
                total_units_returned_defective=int(ret_item_agg["defective_units"]),
                gross_revenue=gross_revenue,
                total_refunds=total_refunds,
                net_revenue=net_revenue,
                gross_cogs=gross_cogs,
                restocked_cogs=restocked_cogs,
                net_cogs=net_cogs,
                defective_cost=defective_cost,
                gross_profit=gross_profit,
                profit_margin_pct=profit_margin_pct
            )

            # 4. Rekap per metode pembayaran
            cur.execute("""
                SELECT
                    payment_method,
                    COUNT(id) AS transactions_count,
                    COALESCE(SUM(total_amount), 0) AS gross_revenue
                FROM transactions
                WHERE created_at >= %s AND created_at < %s
                GROUP BY payment_method
                ORDER BY gross_revenue DESC;
            """, (start_dt, end_dt_excl))
            by_payment = [
                PaymentMethodBreakdownOut(
                    payment_method=row["payment_method"],
                    transactions_count=int(row["transactions_count"]),
                    gross_revenue=float(row["gross_revenue"])
                )
                for row in cur.fetchall()
            ]

            # 5. Rincian harian (gabungan penjualan harian & retur harian tanpa fan-out JOIN)
            cur.execute("""
                SELECT
                    TO_CHAR(created_at, 'YYYY-MM-DD') AS day_str,
                    COUNT(id) AS transactions_count,
                    COALESCE(SUM(total_amount), 0) AS gross_revenue
                FROM transactions
                WHERE created_at >= %s AND created_at < %s
                GROUP BY day_str;
            """, (start_dt, end_dt_excl))
            daily_sales_rows = cur.fetchall()

            cur.execute("""
                SELECT
                    TO_CHAR(t.created_at, 'YYYY-MM-DD') AS day_str,
                    COALESCE(SUM(ti.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)), 0) AS gross_cogs
                FROM transaction_items ti
                JOIN transactions t ON ti.transaction_id = t.id
                JOIN products p ON ti.product_id = p.id
                WHERE t.created_at >= %s AND t.created_at < %s
                GROUP BY day_str;
            """, (start_dt, end_dt_excl))
            daily_cogs_map = {r["day_str"]: float(r["gross_cogs"]) for r in cur.fetchall()}

            cur.execute("""
                SELECT
                    TO_CHAR(created_at, 'YYYY-MM-DD') AS day_str,
                    COALESCE(SUM(total_refund_amount), 0) AS refunds
                FROM returns
                WHERE created_at >= %s AND created_at < %s
                GROUP BY day_str;
            """, (start_dt, end_dt_excl))
            daily_refund_map = {r["day_str"]: float(r["refunds"]) for r in cur.fetchall()}

            cur.execute("""
                SELECT
                    TO_CHAR(r.created_at, 'YYYY-MM-DD') AS day_str,
                    COALESCE(SUM(ri.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)), 0) AS restocked_cogs
                FROM return_items ri
                JOIN returns r ON ri.return_id = r.id
                JOIN transaction_items ti ON ri.transaction_item_id = ti.id
                JOIN products p ON ti.product_id = p.id
                WHERE r.created_at >= %s AND r.created_at < %s
                  AND ri.action = 'RESTOCK'
                GROUP BY day_str;
            """, (start_dt, end_dt_excl))
            daily_restock_cogs_map = {r["day_str"]: float(r["restocked_cogs"]) for r in cur.fetchall()}

            daily_map: Dict[str, Dict[str, Any]] = {}
            for r in daily_sales_rows:
                d_str = r["day_str"]
                daily_map[d_str] = {
                    "transactions_count": int(r["transactions_count"]),
                    "gross_revenue": float(r["gross_revenue"]),
                    "gross_cogs": daily_cogs_map.get(d_str, 0.0),
                    "refunds": 0.0,
                    "restocked_cogs": 0.0
                }
            for d_str, ref_val in daily_refund_map.items():
                if d_str not in daily_map:
                    daily_map[d_str] = {
                        "transactions_count": 0,
                        "gross_revenue": 0.0,
                        "gross_cogs": 0.0,
                        "refunds": 0.0,
                        "restocked_cogs": 0.0
                    }
                daily_map[d_str]["refunds"] = ref_val
                daily_map[d_str]["restocked_cogs"] = daily_restock_cogs_map.get(d_str, 0.0)

            daily_breakdown = []
            for d_str in sorted(daily_map.keys(), reverse=True):
                d = daily_map[d_str]
                d_net_rev = d["gross_revenue"] - d["refunds"]
                d_net_cogs = d["gross_cogs"] - d["restocked_cogs"]
                daily_breakdown.append(DailyBreakdownOut(
                    date=d_str,
                    transactions_count=d["transactions_count"],
                    gross_revenue=d["gross_revenue"],
                    refunds=d["refunds"],
                    net_revenue=d_net_rev,
                    net_cogs=d_net_cogs,
                    profit=d_net_rev - d_net_cogs
                ))

            # 6. Produk terlaris & paling menguntungkan pada periode ini
            cur.execute("""
                SELECT
                    p.id AS product_id,
                    p.sku,
                    p.name,
                    p.brand,
                    COALESCE(SUM(ti.quantity), 0) AS units_sold,
                    COALESCE(SUM(ti.subtotal), 0) AS gross_revenue,
                    COALESCE(SUM(ti.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)), 0) AS gross_cogs
                FROM transaction_items ti
                JOIN transactions t ON ti.transaction_id = t.id
                JOIN products p ON ti.product_id = p.id
                WHERE t.created_at >= %s AND t.created_at < %s
                GROUP BY p.id, p.sku, p.name, p.brand;
            """, (start_dt, end_dt_excl))
            prod_sales = cur.fetchall()

            cur.execute("""
                SELECT
                    ri.product_id,
                    COALESCE(SUM(ri.quantity), 0) AS units_returned,
                    COALESCE(SUM(ri.subtotal_refund), 0) AS refunds,
                    COALESCE(SUM(
                        CASE WHEN ri.action = 'RESTOCK'
                        THEN ri.quantity * COALESCE(NULLIF(ti.unit_buy_price, 0), p.buy_price)
                        ELSE 0 END
                    ), 0) AS restocked_cogs
                FROM return_items ri
                JOIN returns r ON ri.return_id = r.id
                JOIN transaction_items ti ON ri.transaction_item_id = ti.id
                JOIN products p ON ti.product_id = p.id
                WHERE r.created_at >= %s AND r.created_at < %s
                GROUP BY ri.product_id;
            """, (start_dt, end_dt_excl))
            prod_ret_map = {r["product_id"]: r for r in cur.fetchall()}

            top_products = []
            for ps in prod_sales:
                pid = ps["product_id"]
                pret = prod_ret_map.get(pid)
                u_sold = int(ps["units_sold"])
                u_ret = int(pret["units_returned"]) if pret else 0
                g_rev = float(ps["gross_revenue"])
                ref = float(pret["refunds"]) if pret else 0.0
                n_rev = g_rev - ref
                g_cogs = float(ps["gross_cogs"])
                r_cogs = float(pret["restocked_cogs"]) if pret else 0.0
                n_cogs = g_cogs - r_cogs
                prof = n_rev - n_cogs
                margin = round((prof / n_rev) * 100.0, 2) if n_rev > 0 else 0.0

                top_products.append(TopProductProfitOut(
                    product_id=pid,
                    sku=ps["sku"],
                    name=ps["name"],
                    brand=ps["brand"],
                    units_sold=u_sold,
                    units_returned=u_ret,
                    net_units=u_sold - u_ret,
                    gross_revenue=g_rev,
                    refunds=ref,
                    net_revenue=n_rev,
                    net_cogs=n_cogs,
                    profit=prof,
                    margin_pct=margin
                ))

            top_products.sort(key=lambda x: (x.profit, x.units_sold), reverse=True)

            return ProfitLossReportOut(
                start_date=s_date.isoformat(),
                end_date=e_date.isoformat(),
                summary=summary,
                by_payment_method=by_payment,
                daily_breakdown=daily_breakdown,
                top_products=top_products
            )


def export_report_csv_service(
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    report_type: str = "summary",
    search: Optional[str] = None,
    payment_method: Optional[str] = None,
    tx_status: Optional[str] = None
) -> Tuple[str, str]:
    """
    Menghasilkan konten CSV (UTF-8 dengan BOM untuk Excel) beserta nama file.
    report_type: 'summary' (Laporan Laba Rugi) atau 'transactions' (Riwayat Transaksi).
    """
    buf = io.StringIO()
    # BOM UTF-8 agar Excel Windows membaca karakter & format dengan benar
    buf.write("\ufeff")
    writer = csv.writer(buf)

    if report_type == "transactions":
        tx_data = list_transactions_service(
            start_date=start_date,
            end_date=end_date,
            search=search,
            payment_method=payment_method,
            tx_status=tx_status,
            limit=500,
            offset=0
        )
        writer.writerow([
            "Waktu", "No. Nota", "Kasir", "No. HP Pelanggan", "Metode Bayar",
            "Status", "Ringkasan Produk", "Nomor Seri (SN)",
            "Omzet Kotor (Rp)", "Refund Retur (Rp)", "Omzet Bersih (Rp)",
            "HPP Bersih (Rp)", "Laba Bersih (Rp)"
        ])
        for tx in tx_data.items:
            writer.writerow([
                tx.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                tx.invoice_number,
                tx.cashier_name,
                tx.customer_phone or "",
                tx.payment_method,
                tx.status,
                tx.product_summary,
                "; ".join(tx.serial_numbers),
                int(round(tx.total_amount)),
                int(round(tx.refunded_amount)),
                int(round(tx.net_amount)),
                int(round(tx.net_cogs)),
                int(round(tx.net_profit))
            ])
        s_label = start_date or "awal"
        e_label = end_date or date.today().isoformat()
        filename = f"riwayat_transaksi_bursa_battery_{s_label}_sd_{e_label}.csv"
        return filename, buf.getvalue()

    # Default: Laporan Laba Rugi ('summary')
    report = get_profit_loss_report_service(start_date=start_date, end_date=end_date)
    s = report.summary

    writer.writerow(["LAPORAN LABA RUGI - BURSA BATTERY POS"])
    writer.writerow(["Periode", f"{report.start_date} s/d {report.end_date}"])
    writer.writerow([])
    writer.writerow(["RINGKASAN LABA RUGI", "Nilai"])
    writer.writerow(["Jumlah Transaksi", s.transactions_count])
    writer.writerow(["Total Unit Terjual", s.total_units_sold])
    writer.writerow(["Unit Retur Kembali ke Rak (RESTOCK)", s.total_units_returned_restock])
    writer.writerow(["Unit Retur Rusak/Klaim (DEFECTIVE)", s.total_units_returned_defective])
    writer.writerow(["Omzet Kotor (Rp)", int(round(s.gross_revenue))])
    writer.writerow(["Total Refund Retur (Rp)", int(round(s.total_refunds))])
    writer.writerow(["Omzet Bersih (Rp)", int(round(s.net_revenue))])
    writer.writerow(["HPP Kotor (Rp)", int(round(s.gross_cogs))])
    writer.writerow(["HPP Kembali ke Rak (Rp)", int(round(s.restocked_cogs))])
    writer.writerow(["HPP Bersih (Rp)", int(round(s.net_cogs))])
    writer.writerow(["Nilai Modal Barang Rusak/Klaim (Rp)", int(round(s.defective_cost))])
    writer.writerow(["Laba Bersih (Rp)", int(round(s.gross_profit))])
    writer.writerow(["Margin Laba (%)", f"{s.profit_margin_pct:.2f}%"])
    writer.writerow([])

    writer.writerow(["REKAP PER METODE PEMBAYARAN"])
    writer.writerow(["Metode Bayar", "Jumlah Nota", "Omzet Kotor (Rp)"])
    for pm in report.by_payment_method:
        writer.writerow([pm.payment_method, pm.transactions_count, int(round(pm.gross_revenue))])
    writer.writerow([])

    writer.writerow(["RINCIAN HARIAN"])
    writer.writerow(["Tanggal", "Jumlah Nota", "Omzet Kotor (Rp)", "Refund (Rp)", "Omzet Bersih (Rp)", "HPP Bersih (Rp)", "Laba (Rp)"])
    for d in report.daily_breakdown:
        writer.writerow([
            d.date, d.transactions_count, int(round(d.gross_revenue)),
            int(round(d.refunds)), int(round(d.net_revenue)),
            int(round(d.net_cogs)), int(round(d.profit))
        ])
    writer.writerow([])

    writer.writerow(["PERFORMA PRODUK (TERLARIS & LABA)"])
    writer.writerow(["SKU", "Nama Produk", "Merk", "Terjual", "Retur", "Netto", "Omzet Bersih (Rp)", "HPP Bersih (Rp)", "Laba (Rp)", "Margin (%)"])
    for p in report.top_products:
        writer.writerow([
            p.sku, p.name, p.brand, p.units_sold, p.units_returned, p.net_units,
            int(round(p.net_revenue)), int(round(p.net_cogs)),
            int(round(p.profit)), f"{p.margin_pct:.2f}%"
        ])

    filename = f"laporan_laba_rugi_bursa_battery_{report.start_date}_sd_{report.end_date}.csv"
    return filename, buf.getvalue()


# --- KATALOG PUBLIK (READ-ONLY UNTUK PELANGGAN) ---

def _normalize_whatsapp_number(phone: str) -> str:
    """Mengubah nomor telepon Indonesia (08xx / +628xx) ke format internasional wa.me (628xx)."""
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())
    if digits.startswith("0"):
        return "62" + digits[1:]
    if digits.startswith("62"):
        return digits
    return digits


def get_public_catalog_service(
    search: Optional[str] = None,
    category_id: Optional[int] = None,
    brand: Optional[str] = None,
    in_stock_only: bool = False
) -> PublicCatalogOut:
    """
    Menyediakan katalog produk real-time untuk halaman pelanggan (/katalog).
    Tidak mengekspos harga modal (buy_price), angka stok mentah, maupun data internal lainnya.
    """
    categories = [CategoryOut(**c) for c in get_all_categories()]
    all_rows = get_all_products()
    brands = sorted({r["brand"].strip() for r in all_rows if r.get("brand") and r["brand"].strip()})

    filtered_rows = get_all_products(search=search, category_id=category_id)
    public_products: List[PublicProductOut] = []

    for r in filtered_rows:
        if brand and brand.strip() and (r.get("brand") or "").strip().lower() != brand.strip().lower():
            continue

        qty = int(r["stock_quantity"])
        min_alert = int(r["min_stock_alert"])
        if qty <= 0:
            stock_status = "OUT_OF_STOCK"
        elif qty <= min_alert:
            stock_status = "LOW"
        else:
            stock_status = "AVAILABLE"

        if in_stock_only and qty <= 0:
            continue

        public_products.append(PublicProductOut(
            id=r["id"],
            category_id=r["category_id"],
            category_name=r["category_name"],
            sku=r["sku"],
            name=r["name"],
            brand=r["brand"],
            battery_type=r["battery_type"],
            voltage=float(r["voltage"]) if r.get("voltage") is not None else 12.0,
            capacity_ah=float(r["capacity_ah"]) if r.get("capacity_ah") is not None else None,
            sell_price=float(r["sell_price"]),
            warranty_months=int(r["warranty_months"] or 0),
            in_stock=(qty > 0),
            stock_status=stock_status
        ))

    store = PublicStoreInfoOut(
        name=STORE_NAME,
        tagline=STORE_TAGLINE,
        address=STORE_ADDRESS,
        phone=STORE_PHONE,
        whatsapp_number=_normalize_whatsapp_number(STORE_PHONE)
    )

    return PublicCatalogOut(
        store=store,
        categories=categories,
        brands=brands,
        products=public_products
    )

