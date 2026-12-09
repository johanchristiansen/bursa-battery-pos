"""
Pydantic Schemas untuk validasi request dan response Bursa Battery POS.
"""

from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel, Field


# --- PRODUK & KATEGORI ---
class CategoryOut(BaseModel):
    id: int
    name: str
    description: Optional[str] = None


class ProductOut(BaseModel):
    id: int
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    sku: str
    name: str
    brand: str
    battery_type: Optional[str] = None
    voltage: Optional[float] = 12.0
    capacity_ah: Optional[float] = None
    buy_price: float
    sell_price: float
    stock_quantity: int
    min_stock_alert: int
    warranty_months: int


# --- CHECKOUT / TRANSAKSI ---
class CartItemIn(BaseModel):
    product_id: int
    quantity: int = Field(..., gt=0, description="Jumlah beli harus lebih dari 0")
    serial_number: Optional[str] = Field(None, description="Nomor seri fisik aki untuk klaim garansi")


class CheckoutIn(BaseModel):
    items: List[CartItemIn] = Field(..., min_items=1, description="Keranjang belanja tidak boleh kosong")
    payment_method: str = Field("CASH", description="CASH, QRIS, DEBIT, TRANSFER")
    cash_paid: float = Field(..., ge=0, description="Uang yang diterima dari pelanggan")
    cashier_name: Optional[str] = Field(None, description="Nama kasir (diisi otomatis dari sesi login)")
    customer_phone: Optional[str] = Field(None, description="Nomor WhatsApp/HP pelanggan")
    notes: Optional[str] = None


class CheckoutItemOut(BaseModel):
    product_id: int
    sku: str
    name: str
    serial_number: Optional[str] = None
    quantity: int
    unit_price: float
    subtotal: float
    warranty_months: int


class CheckoutOut(BaseModel):
    invoice_number: str
    total_amount: float
    payment_method: str
    cash_paid: float
    change_due: float
    cashier_name: str
    customer_phone: Optional[str] = None
    items: List[CheckoutItemOut]
    created_at: datetime


# --- RETUR BARANG ---
class ReturnItemIn(BaseModel):
    transaction_item_id: int = Field(..., description="ID item transaksi yang ingin diretur")
    quantity: int = Field(..., gt=0, description="Jumlah unit yang diretur")
    action: str = Field("RESTOCK", description="'RESTOCK' (kembali ke rak jual) atau 'DEFECTIVE' (cacat/rusak)")


class ReturnIn(BaseModel):
    invoice_number: str = Field(..., description="Nomor invoice transaksi asal")
    items: List[ReturnItemIn] = Field(..., min_items=1, description="Daftar item yang diretur")
    reason: str = Field(..., min_length=3, description="Alasan retur barang")
    cashier_name: Optional[str] = Field(None, description="Nama petugas retur (diisi otomatis dari sesi login)")


class ReturnItemDetailOut(BaseModel):
    product_id: int
    product_name: str
    quantity: int
    refund_unit_price: float
    subtotal_refund: float
    action: str


class ReturnOut(BaseModel):
    return_number: str
    invoice_number: str
    total_refund_amount: float
    reason: str
    cashier_name: str
    items: List[ReturnItemDetailOut]
    created_at: datetime


# --- DASHBOARD STATS ---
class DashboardStatsOut(BaseModel):
    today_revenue: float
    today_transactions_count: int
    total_products_count: int
    low_stock_products_count: int
    low_stock_items: List[ProductOut]


# --- CMS INVENTORY MANAGEMENT ---
class ProductCreateIn(BaseModel):
    category_id: int
    sku: str = Field(..., min_length=2, description="Barcode SKU")
    name: str = Field(..., min_length=2, description="Nama lengkap aki/baterai")
    brand: str = Field(..., min_length=1, description="Merk aki (GS Astra, Yuasa, dll)")
    battery_type: Optional[str] = Field("MF (Kering)", description="Tipe baterai")
    voltage: Optional[float] = Field(12.0, gt=0, description="Voltase (misal 12V untuk aki, 1.2V-3.7V baterai kering)")
    capacity_ah: Optional[float] = Field(None, ge=0, description="Kapasitas Ampere Hour (Ah)")
    buy_price: float = Field(..., ge=0, description="Harga modal / beli")
    sell_price: float = Field(..., ge=0, description="Harga jual retail")
    stock_quantity: int = Field(0, ge=0, description="Stok awal")
    min_stock_alert: int = Field(3, ge=0, description="Batas peringatan stok menipis")
    warranty_months: int = Field(6, ge=0, description="Lama garansi resmi (bulan)")


class ProductUpdateIn(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = None
    brand: Optional[str] = None
    battery_type: Optional[str] = None
    voltage: Optional[float] = Field(None, gt=0)
    capacity_ah: Optional[float] = Field(None, ge=0)
    buy_price: Optional[float] = Field(None, ge=0)
    sell_price: Optional[float] = Field(None, ge=0)
    min_stock_alert: Optional[int] = Field(None, ge=0)
    warranty_months: Optional[int] = Field(None, ge=0)


class RestockIn(BaseModel):
    quantity_added: int = Field(..., gt=0, description="Jumlah unit aki yang baru dibeli")
    buy_price: Optional[float] = Field(None, ge=0, description="Harga modal baru jika ada perubahan")
    supplier_notes: Optional[str] = Field(None, description="No. Faktur atau Nama Distributor")


class PrintReceiptRequest(BaseModel):
    invoice_number: str
    printer_name: Optional[str] = "VIRTUAL_PREVIEW"
    network_ip: Optional[str] = None
    paper_width_mm: int = 58
    open_drawer: bool = True


# --- RIWAYAT TRANSAKSI & LAPORAN LABA RUGI ---
class TransactionSummaryOut(BaseModel):
    id: int
    invoice_number: str
    created_at: datetime
    total_amount: float
    refunded_amount: float
    net_amount: float
    net_cogs: float
    net_profit: float
    payment_method: str
    cash_paid: float
    change_due: float
    cashier_name: str
    customer_phone: Optional[str] = None
    status: str
    items_count: int
    total_qty: int
    product_summary: str
    serial_numbers: List[str] = []


class TransactionListOut(BaseModel):
    total_count: int
    items: List[TransactionSummaryOut]


class ProfitLossSummaryOut(BaseModel):
    transactions_count: int
    total_units_sold: int
    total_units_returned_restock: int
    total_units_returned_defective: int
    gross_revenue: float
    total_refunds: float
    net_revenue: float
    gross_cogs: float
    restocked_cogs: float
    net_cogs: float
    defective_cost: float
    gross_profit: float
    profit_margin_pct: float


class PaymentMethodBreakdownOut(BaseModel):
    payment_method: str
    transactions_count: int
    gross_revenue: float


class DailyBreakdownOut(BaseModel):
    date: str
    transactions_count: int
    gross_revenue: float
    refunds: float
    net_revenue: float
    net_cogs: float
    profit: float


class TopProductProfitOut(BaseModel):
    product_id: int
    sku: str
    name: str
    brand: str
    units_sold: int
    units_returned: int
    net_units: int
    gross_revenue: float
    refunds: float
    net_revenue: float
    net_cogs: float
    profit: float
    margin_pct: float


class ProfitLossReportOut(BaseModel):
    start_date: str
    end_date: str
    summary: ProfitLossSummaryOut
    by_payment_method: List[PaymentMethodBreakdownOut]
    daily_breakdown: List[DailyBreakdownOut]
    top_products: List[TopProductProfitOut]


# --- AUTENTIKASI & MANAJEMEN PENGGUNA (RBAC) ---
class LoginIn(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class LoginOut(BaseModel):
    token: str
    expires_at: datetime
    user: UserOut


class UserCreateIn(BaseModel):
    username: str = Field(..., min_length=3)
    full_name: str = Field(..., min_length=2)
    role: str = Field("KASIR", description="'ADMIN' atau 'KASIR'")
    password: str = Field(..., min_length=4)


class UserUpdateIn(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    password: Optional[str] = None
    is_active: Optional[bool] = None


# --- KATALOG PUBLIK (READ-ONLY, TANPA DATA INTERNAL/MODAL) ---
class PublicStoreInfoOut(BaseModel):
    name: str
    tagline: str
    address: str
    phone: str
    whatsapp_number: str


class PublicProductOut(BaseModel):
    id: int
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    sku: str
    name: str
    brand: str
    battery_type: Optional[str] = None
    voltage: Optional[float] = 12.0
    capacity_ah: Optional[float] = None
    sell_price: float
    warranty_months: int
    in_stock: bool
    stock_status: str  # 'AVAILABLE', 'LOW', 'OUT_OF_STOCK'


class PublicCatalogOut(BaseModel):
    store: PublicStoreInfoOut
    categories: List[CategoryOut]
    brands: List[str]
    products: List[PublicProductOut]

