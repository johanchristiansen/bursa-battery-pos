"""
Aplikasi Utama FastAPI Bursa Battery POS.
"""

from typing import List, Optional, Dict, Any
from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from backend.schemas import (
    CategoryOut, ProductOut, CheckoutIn, CheckoutOut, ReturnIn, ReturnOut,
    DashboardStatsOut, ProductCreateIn, ProductUpdateIn, RestockIn, PrintReceiptRequest,
    TransactionListOut, ProfitLossReportOut,
    LoginIn, LoginOut, UserOut, UserCreateIn, UserUpdateIn,
    PublicCatalogOut
)
from backend.services import (
    get_all_categories, get_all_products, get_product_by_sku, execute_checkout,
    get_transaction_detail, execute_return, get_dashboard_summary,
    create_product_service, update_product_service, restock_product_service,
    delete_product_service, get_product_movements_service,
    list_transactions_service, get_profit_loss_report_service, export_report_csv_service,
    get_public_catalog_service
)
from backend.auth import (
    ensure_default_users, authenticate_user, revoke_session,
    get_current_user, require_admin,
    list_users_service, create_user_service, update_user_service, delete_user_service
)
from backend.config import IS_VERCEL
from backend.database import check_db_connection, initialize_database_if_empty, ensure_schema_migrations

# Jalankan auto-inisialisasi DB kosong (cloud), migrasi skema, & seed akun default secara idempoten
if check_db_connection():
    initialize_database_if_empty()
    ensure_schema_migrations()
    ensure_default_users()

app = FastAPI(
    title="Bursa Battery POS API",
    description="Backend REST API untuk Sistem Kasir Retail Bursa Battery",
    version="1.0.0"
)

# Aktifkan CORS untuk koneksi ke antarmuka web / desktop kasir
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def disable_frontend_cache(request, call_next):
    """Mencegah browser menahan cache CSS/JS/HTML lama setelah pembaruan tampilan."""
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/katalog") or path.startswith("/css/") or path.startswith("/js/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


@app.get("/api/health", tags=["System"])
def health_check():
    """Cek status kesehatan server API dan koneksi database PostgreSQL."""
    db_ok = check_db_connection()
    return {
        "status": "online",
        "database": "connected" if db_ok else "disconnected",
        "store": "Bursa Battery"
    }


# --- AUTENTIKASI & MANAJEMEN PENGGUNA (RBAC) ---

@app.post("/api/auth/login", response_model=LoginOut, tags=["Auth"])
def login(payload: LoginIn):
    """Masuk ke sistem POS dengan username & password, mengembalikan token sesi."""
    return authenticate_user(payload.username, payload.password)


@app.post("/api/auth/logout", tags=["Auth"])
def logout(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Keluar dari sistem POS dan mencabut token sesi aktif."""
    revoke_session(current_user["token"])
    return {"status": "success", "message": "Berhasil logout."}


@app.get("/api/auth/me", response_model=UserOut, tags=["Auth"])
def get_me(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Mengambil informasi akun & role pengguna yang sedang login."""
    return {
        "id": current_user["id"],
        "username": current_user["username"],
        "full_name": current_user["full_name"],
        "role": current_user["role"],
        "is_active": current_user["is_active"]
    }


@app.get("/api/users", response_model=List[UserOut], tags=["Users (Admin)"])
def list_users(admin: Dict[str, Any] = Depends(require_admin)):
    """[ADMIN] Daftar seluruh akun kasir dan admin."""
    return list_users_service()


@app.post("/api/users", response_model=UserOut, status_code=status.HTTP_201_CREATED, tags=["Users (Admin)"])
def create_user(payload: UserCreateIn, admin: Dict[str, Any] = Depends(require_admin)):
    """[ADMIN] Menambahkan akun kasir atau admin baru."""
    return create_user_service(
        username=payload.username,
        full_name=payload.full_name,
        role=payload.role,
        password=payload.password
    )


@app.put("/api/users/{user_id}", response_model=UserOut, tags=["Users (Admin)"])
def update_user(user_id: int, payload: UserUpdateIn, admin: Dict[str, Any] = Depends(require_admin)):
    """[ADMIN] Mengubah nama, role, status aktif, atau reset password akun."""
    return update_user_service(
        target_user_id=user_id,
        acting_admin_id=admin["id"],
        full_name=payload.full_name,
        role=payload.role,
        password=payload.password,
        is_active=payload.is_active
    )


@app.delete("/api/users/{user_id}", tags=["Users (Admin)"])
def delete_user(user_id: int, admin: Dict[str, Any] = Depends(require_admin)):
    """[ADMIN] Menghapus akun pengguna."""
    return delete_user_service(target_user_id=user_id, acting_admin_id=admin["id"])


def _mask_product_for_role(product: Dict[str, Any], role: str) -> Dict[str, Any]:
    """Menyembunyikan harga modal (buy_price) dari akun non-ADMIN."""
    if role == "ADMIN":
        return product
    masked = dict(product)
    masked["buy_price"] = 0.0
    return masked


@app.get("/api/categories", response_model=List[CategoryOut], tags=["Products"])
def list_categories(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Mendapatkan daftar kategori produk baterai/aki."""
    return get_all_categories()


@app.get("/api/products", response_model=List[ProductOut], tags=["Products"])
def list_products(
    search: Optional[str] = Query(None, description="Pencarian berdasarkan nama, merk, atau barcode SKU"),
    category_id: Optional[int] = Query(None, description="Filter ID Kategori"),
    current_user: Dict[str, Any] = Depends(get_current_user)
):
    """Mendapatkan daftar katalog baterai/aki dengan opsi pencarian kasir."""
    rows = get_all_products(search=search, category_id=category_id)
    return [_mask_product_for_role(r, current_user["role"]) for r in rows]


@app.get("/api/products/{sku}", response_model=ProductOut, tags=["Products"])
def get_product_by_barcode(sku: str, current_user: Dict[str, Any] = Depends(get_current_user)):
    """Pencarian instan produk berdasarkan barcode SKU (ditembak oleh scanner barcode USB)."""
    product = get_product_by_sku(sku)
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Produk dengan barcode SKU '{sku}' tidak ditemukan di sistem."
        )
    return _mask_product_for_role(product, current_user["role"])


# --- CMS INVENTORY ENDPOINTS (KHUSUS ADMIN) ---

@app.post("/api/products", response_model=ProductOut, status_code=status.HTTP_201_CREATED, tags=["CMS Inventory"])
def create_new_product(payload: ProductCreateIn, admin: Dict[str, Any] = Depends(require_admin)):
    """[CMS - ADMIN] Menambahkan tipe aki/baterai baru ke sistem."""
    return create_product_service(payload)


@app.put("/api/products/{product_id}", response_model=ProductOut, tags=["CMS Inventory"])
def update_product_info(product_id: int, payload: ProductUpdateIn, admin: Dict[str, Any] = Depends(require_admin)):
    """[CMS - ADMIN] Memperbarui nama, harga jual/modal, alert stok, dan garansi aki."""
    return update_product_service(product_id, payload)


@app.post("/api/products/{product_id}/restock", response_model=ProductOut, tags=["CMS Inventory"])
def restock_product_inventory(product_id: int, payload: RestockIn, admin: Dict[str, Any] = Depends(require_admin)):
    """[CMS - ADMIN] Menambah stok fisik aki masuk (kulakan dari distributor)."""
    return restock_product_service(product_id, payload)


@app.delete("/api/products/{product_id}", tags=["CMS Inventory"])
def delete_product_by_id(product_id: int, admin: Dict[str, Any] = Depends(require_admin)):
    """[CMS - ADMIN] Menghapus produk aki jika belum pernah ada transaksi penjualan."""
    return delete_product_service(product_id)


@app.get("/api/products/{product_id}/movements", tags=["CMS Inventory"])
def get_product_stock_movements(product_id: int, limit: int = 50, admin: Dict[str, Any] = Depends(require_admin)):
    """[CMS - ADMIN] Melihat kartu stok / audit trail keluar masuk aki."""
    return get_product_movements_service(product_id, limit=limit)


@app.post("/api/checkout", response_model=CheckoutOut, status_code=status.HTTP_201_CREATED, tags=["Checkout"])
def checkout(payload: CheckoutIn, current_user: Dict[str, Any] = Depends(get_current_user)):
    """
    Memproses transaksi penjualan kasir secara atomik.
    - Untuk akun KASIR, nama kasir otomatis diikat ke nama akun yang login.
    """
    if current_user["role"] != "ADMIN" or not payload.cashier_name or not payload.cashier_name.strip():
        payload.cashier_name = current_user["full_name"]
    return execute_checkout(payload)


@app.get("/api/transactions", response_model=TransactionListOut, tags=["Transactions"])
def list_transactions(
    start_date: Optional[str] = Query(None, description="Tanggal mulai (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Tanggal akhir (YYYY-MM-DD)"),
    search: Optional[str] = Query(None, description="Cari No. Nota, No. HP, Kasir, Nama Produk, atau No. Seri (SN) aki"),
    payment_method: Optional[str] = Query(None, description="Filter metode bayar: CASH, QRIS, DEBIT, TRANSFER"),
    tx_status: Optional[str] = Query(None, alias="status", description="Filter status: COMPLETED, PARTIALLY_RETURNED, FULLY_RETURNED"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: Dict[str, Any] = Depends(get_current_user)
):
    """Mengambil daftar riwayat transaksi (data HPP & laba hanya tampil untuk ADMIN)."""
    result = list_transactions_service(
        start_date=start_date,
        end_date=end_date,
        search=search,
        payment_method=payment_method,
        tx_status=tx_status,
        limit=limit,
        offset=offset
    )
    if current_user["role"] != "ADMIN":
        for item in result.items:
            item.net_cogs = 0.0
            item.net_profit = 0.0
    return result


@app.get("/api/transactions/{invoice_number}", tags=["Transactions"])
def get_transaction(invoice_number: str, current_user: Dict[str, Any] = Depends(get_current_user)):
    """Mengambil rincian nota transaksi (untuk cetak ulang atau validasi retur)."""
    return get_transaction_detail(invoice_number)


@app.get("/api/reports/profit-loss", response_model=ProfitLossReportOut, tags=["Reports"])
def get_profit_loss_report(
    start_date: Optional[str] = Query(None, description="Tanggal mulai (YYYY-MM-DD), default awal bulan"),
    end_date: Optional[str] = Query(None, description="Tanggal akhir (YYYY-MM-DD), default hari ini"),
    admin: Dict[str, Any] = Depends(require_admin)
):
    """[ADMIN] Laporan Laba Rugi (Omzet, Retur, HPP Bersih, Laba, Margin, Rekap Metode Bayar, Harian, & Produk Terlaris)."""
    return get_profit_loss_report_service(start_date=start_date, end_date=end_date)


@app.get("/api/reports/export", tags=["Reports"])
def export_report_csv(
    report_type: str = Query("summary", description="'summary' (Laba Rugi) atau 'transactions' (Riwayat Transaksi)"),
    start_date: Optional[str] = Query(None, description="Tanggal mulai (YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="Tanggal akhir (YYYY-MM-DD)"),
    search: Optional[str] = Query(None),
    payment_method: Optional[str] = Query(None),
    tx_status: Optional[str] = Query(None, alias="status"),
    admin: Dict[str, Any] = Depends(require_admin)
):
    """[ADMIN] Mengunduh Laporan Laba Rugi atau Riwayat Transaksi dalam format CSV siap buka di Excel."""
    filename, csv_content = export_report_csv_service(
        start_date=start_date,
        end_date=end_date,
        report_type=report_type,
        search=search,
        payment_method=payment_method,
        tx_status=tx_status
    )
    return Response(
        content=csv_content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@app.post("/api/returns", response_model=ReturnOut, status_code=status.HTTP_201_CREATED, tags=["Returns"])
def process_return(payload: ReturnIn, admin: Dict[str, Any] = Depends(require_admin)):
    """
    [ADMIN] Memproses pengembalian barang dari nota transaksi.
    - Opsi aksi: 'RESTOCK' (stok kembali ke rak) atau 'DEFECTIVE' (barang rusak/klaim pabrik).
    """
    if not payload.cashier_name or not payload.cashier_name.strip():
        payload.cashier_name = admin["full_name"]
    return execute_return(payload)


from backend.hardware.printer_spooler import list_system_printers, dispatch_print_job
from backend.hardware.escpos_builder import build_receipt_escpos, generate_text_receipt
import os

LOGO_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Logo.png")


@app.get("/api/dashboard/stats", response_model=DashboardStatsOut, tags=["Dashboard"])
def get_stats(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Mengambil metrik ringkas pendapatan hari ini dan peringatan stok menipis."""
    stats = get_dashboard_summary()
    if current_user["role"] != "ADMIN":
        for item in stats.low_stock_items:
            item.buy_price = 0.0
    return stats


# --- HARDWARE & PRINTING ENDPOINTS ---

@app.get("/api/printers", tags=["Printing"])
def get_printers(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Mendapatkan daftar printer Windows yang tersedia di komputer kasir."""
    return {
        "printers": list_system_printers(),
        "logo_available": os.path.exists(LOGO_PATH)
    }


@app.post("/api/print/receipt", tags=["Printing"])
def print_receipt(payload: PrintReceiptRequest, current_user: Dict[str, Any] = Depends(get_current_user)):
    """
    Mencetak struk kasir dari nomor nota invoice.
    Menghasilkan byte ESC/POS mentah lengkap dengan logo, rincian barang, nomor seri aki,
    dan barcode nota, lalu mengirimkannya ke printer Windows / LAN / Virtual Preview.
    """
    paper_width = payload.paper_width_mm if payload.paper_width_mm in (58, 80) else 58

    # 1. Ambil data nota dari database
    tx_data = get_transaction_detail(payload.invoice_number)
    tx = tx_data["transaction"]
    items = tx_data["items"]

    receipt_dict = {
        "invoice_number": tx["invoice_number"],
        "created_at": tx["created_at"],
        "cashier_name": tx["cashier_name"],
        "customer_phone": tx["customer_phone"],
        "total_amount": float(tx["total_amount"]),
        "cash_paid": float(tx["cash_paid"]),
        "change_due": float(tx["change_due"]),
        "payment_method": tx["payment_method"],
        "items": [
            {
                "name": it["product_name"],
                "quantity": it["quantity"],
                "unit_price": float(it["unit_price"]),
                "subtotal": float(it["subtotal"]),
                "serial_number": it["serial_number"],
                "warranty_months": int(it["warranty_months"]) if it.get("warranty_months") is not None else 0
            }
            for it in items
        ]
    }

    # 2. Bangun byte array ESC/POS biner
    escpos_bytes = build_receipt_escpos(
        receipt_data=receipt_dict,
        logo_path=LOGO_PATH if os.path.exists(LOGO_PATH) else None,
        paper_width_mm=paper_width,
        open_drawer=payload.open_drawer
    )

    # 3. Bangun tampilan teks untuk preview layar
    text_preview = generate_text_receipt(
        receipt_data=receipt_dict,
        paper_width_mm=paper_width
    )

    # 4. Kirim job cetak ke spooler (LAN jika network_ip diisi, atau Windows/Virtual)
    result = dispatch_print_job(
        raw_bytes=escpos_bytes,
        target_printer=payload.printer_name,
        network_ip=payload.network_ip
    )

    return {
        "status": result["status"],
        "message": result["message"],
        "bytes_sent": len(escpos_bytes),
        "text_preview": text_preview
    }


@app.post("/api/print/test", tags=["Printing"])
def print_test_page(
    printer_name: Optional[str] = "VIRTUAL_PREVIEW",
    paper_width_mm: int = 58,
    network_ip: Optional[str] = None,
    current_user: Dict[str, Any] = Depends(get_current_user)
):
    """Mencetak halaman uji coba printer kasir (logo, teks, dan auto-cut)."""
    paper_width = paper_width_mm if paper_width_mm in (58, 80) else 58
    test_dict = {
        "invoice_number": "TEST-HARDWARE-001",
        "created_at": "UJI COBA PRINTER",
        "cashier_name": "Teknisi",
        "customer_phone": "0812-0000-0000",
        "total_amount": 245000,
        "cash_paid": 300000,
        "change_due": 55000,
        "payment_method": "CASH",
        "items": [
            {
                "name": "GS Astra MF GTZ-5S (TEST)",
                "quantity": 1,
                "unit_price": 245000,
                "subtotal": 245000,
                "serial_number": "SN-TEST-888999",
                "warranty_months": 6
            }
        ]
    }

    escpos_bytes = build_receipt_escpos(
        receipt_data=test_dict,
        logo_path=LOGO_PATH if os.path.exists(LOGO_PATH) else None,
        paper_width_mm=paper_width,
        open_drawer=True
    )

    text_preview = generate_text_receipt(test_dict, paper_width_mm=paper_width)
    result = dispatch_print_job(
        raw_bytes=escpos_bytes,
        target_printer=printer_name,
        network_ip=network_ip
    )

    return {
        "status": result["status"],
        "message": result["message"],
        "text_preview": text_preview
    }


# --- FRONTEND STATIC HOSTING ---
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

FRONTEND_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend")
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_WEB_LOGO_CACHE: Optional[bytes] = None


@app.get("/Logo.png", tags=["Assets"])
def get_store_logo(size: Optional[str] = Query(None, description="Gunakan 'web' untuk versi ringan (<=360px)")):
    """Menyajikan file logo toko Bursa Battery (mendukung versi ringan ter-cache untuk web/mobile)."""
    global _WEB_LOGO_CACHE
    logo_file = os.path.join(ROOT_DIR, "Logo.png")
    if not os.path.exists(logo_file):
        raise HTTPException(status_code=404, detail="Logo tidak ditemukan")

    if size == "web" or IS_VERCEL:
        if _WEB_LOGO_CACHE is None:
            try:
                import io
                from PIL import Image
                with Image.open(logo_file) as img:
                    img.thumbnail((360, 360), Image.Resampling.LANCZOS)
                    out = io.BytesIO()
                    img.save(out, format="PNG", optimize=True)
                    _WEB_LOGO_CACHE = out.getvalue()
            except Exception:
                return FileResponse(logo_file, media_type="image/png")
        return Response(
            content=_WEB_LOGO_CACHE,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"}
        )

    return FileResponse(logo_file, media_type="image/png")


# Mount direktori CSS dan JS statis
if os.path.exists(FRONTEND_DIR):
    css_dir = os.path.join(FRONTEND_DIR, "css")
    js_dir = os.path.join(FRONTEND_DIR, "js")
    if os.path.exists(css_dir):
        app.mount("/css", StaticFiles(directory=css_dir), name="css")
    if os.path.exists(js_dir):
        app.mount("/js", StaticFiles(directory=js_dir), name="js")


@app.get("/api/public/catalog", response_model=PublicCatalogOut, tags=["Public Catalog"])
def get_public_catalog(
    search: Optional[str] = Query(None, description="Cari nama aki, merk, atau kode SKU"),
    category_id: Optional[int] = Query(None, description="Filter kategori"),
    brand: Optional[str] = Query(None, description="Filter merk"),
    in_stock_only: bool = Query(False, description="Tampilkan hanya produk yang tersedia")
):
    """Endpoint publik (tanpa login) untuk Website Katalog Pelanggan Bursa Battery."""
    return get_public_catalog_service(
        search=search,
        category_id=category_id,
        brand=brand,
        in_stock_only=in_stock_only
    )


@app.get("/", tags=["Frontend"])
def serve_pos_ui():
    """Menyajikan antarmuka kasir Web POS Bursa Battery."""
    index_file = os.path.join(FRONTEND_DIR, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file, media_type="text/html")
    return {"message": "Frontend index.html tidak ditemukan"}


@app.get("/katalog", tags=["Frontend"])
def serve_public_catalog_ui():
    """Menyajikan Website Katalog Publik Bursa Battery untuk pelanggan."""
    catalog_file = os.path.join(FRONTEND_DIR, "katalog.html")
    if os.path.exists(catalog_file):
        return FileResponse(catalog_file, media_type="text/html")
    return {"message": "Frontend katalog.html tidak ditemukan"}


if __name__ == "__main__":
    import uvicorn
    from backend.config import SERVER_HOST, SERVER_PORT
    print(f"Menjalankan Bursa Battery POS di http://{SERVER_HOST}:{SERVER_PORT}")
    uvicorn.run("backend.main:app", host=SERVER_HOST, port=SERVER_PORT, reload=True)
