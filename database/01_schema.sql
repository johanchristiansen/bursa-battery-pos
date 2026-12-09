-- =============================================================================
-- Skema Database: Bursa Battery POS (Murni Retail)
-- Engine: PostgreSQL 14+
-- =============================================================================

-- Bersihkan tabel jika sudah ada (urutan penghapusan sesuai relasi foreign key)
DROP TABLE IF EXISTS user_sessions CASCADE;
DROP TABLE IF EXISTS users CASCADE;
DROP TABLE IF EXISTS stock_movements CASCADE;
DROP TABLE IF EXISTS return_items CASCADE;
DROP TABLE IF EXISTS returns CASCADE;
DROP TABLE IF EXISTS transaction_items CASCADE;
DROP TABLE IF EXISTS transactions CASCADE;
DROP TABLE IF EXISTS products CASCADE;
DROP TABLE IF EXISTS categories CASCADE;

-- -----------------------------------------------------------------------------
-- 1. TABEL: categories
-- Menyimpan pengelompokan produk aki dan baterai
-- -----------------------------------------------------------------------------
CREATE TABLE categories (
    id SERIAL PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 2. TABEL: products
-- Menyimpan katalog aki dan baterai retail
-- -----------------------------------------------------------------------------
CREATE TABLE products (
    id SERIAL PRIMARY KEY,
    category_id INT REFERENCES categories(id) ON DELETE SET NULL,
    sku VARCHAR(50) UNIQUE NOT NULL,             -- Barcode / Kode unik (misal: GS-MF-GTZ5S)
    name VARCHAR(150) NOT NULL,                 -- Nama produk
    brand VARCHAR(50) NOT NULL,                 -- GS Astra, Yuasa, Amaron, Motobatt, dll.
    battery_type VARCHAR(50),                   -- MF (Maintenance Free), Basah/Hybrid, Gel, Lithium, Alkaline
    voltage NUMERIC(5, 2) DEFAULT 12,           -- Voltase (umumnya 12V untuk motor/mobil, 1.2V-3.7V untuk baterai kering)
    capacity_ah NUMERIC(6, 2),                  -- Kapasitas Ampere Hour (Ah)
    buy_price NUMERIC(12, 2) NOT NULL,          -- Harga Beli / Modal
    sell_price NUMERIC(12, 2) NOT NULL,         -- Harga Jual Retail
    stock_quantity INT NOT NULL DEFAULT 0,      -- Stok saat ini
    min_stock_alert INT DEFAULT 5,              -- Peringatan jika stok di bawah angka ini
    warranty_months INT DEFAULT 0,              -- Lama garansi resmi (misal: 6 atau 12 bulan)
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    -- PROTEKSI LEVEL DATABASE: Stok tidak boleh minus dalam kondisi apa pun
    CONSTRAINT chk_stock_non_negative CHECK (stock_quantity >= 0)
);

-- -----------------------------------------------------------------------------
-- 3. TABEL: transactions
-- Mencatat transaksi penjualan kasir
-- -----------------------------------------------------------------------------
CREATE TABLE transactions (
    id SERIAL PRIMARY KEY,
    invoice_number VARCHAR(50) UNIQUE NOT NULL, -- Contoh: BB-20260923-0001
    total_amount NUMERIC(12, 2) NOT NULL,       -- Total belanja
    payment_method VARCHAR(30) NOT NULL,        -- CASH, QRIS, DEBIT, TRANSFER
    cash_paid NUMERIC(12, 2) DEFAULT 0,         -- Nominal uang diterima
    change_due NUMERIC(12, 2) DEFAULT 0,        -- Kembalian
    cashier_name VARCHAR(50) NOT NULL,          -- Nama kasir yang bertugas
    customer_phone VARCHAR(20),                 -- No. WhatsApp/HP untuk e-struk / data garansi
    notes TEXT,                                 -- Catatan tambahan
    status VARCHAR(30) NOT NULL DEFAULT 'COMPLETED', -- 'COMPLETED', 'PARTIALLY_RETURNED', 'FULLY_RETURNED'
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 4. TABEL: transaction_items
-- Rincian produk yang dibeli per transaksi
-- -----------------------------------------------------------------------------
CREATE TABLE transaction_items (
    id SERIAL PRIMARY KEY,
    transaction_id INT REFERENCES transactions(id) ON DELETE CASCADE,
    product_id INT REFERENCES products(id),
    serial_number VARCHAR(100),                 -- No seri fisik aki (untuk klaim garansi)
    quantity INT NOT NULL CHECK (quantity > 0),
    unit_price NUMERIC(12, 2) NOT NULL,
    unit_buy_price NUMERIC(12, 2) DEFAULT 0,    -- Snapshot harga modal saat transaksi (untuk akurasi HPP/Laba Rugi)
    subtotal NUMERIC(12, 2) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 5. TABEL: returns
-- Mencatat pengajuan retur / pengembalian barang dari nota transaksi
-- -----------------------------------------------------------------------------
CREATE TABLE returns (
    id SERIAL PRIMARY KEY,
    return_number VARCHAR(50) UNIQUE NOT NULL,  -- Contoh: RET-20260923-0001
    transaction_id INT REFERENCES transactions(id) ON DELETE RESTRICT,
    total_refund_amount NUMERIC(12, 2) NOT NULL,
    reason TEXT NOT NULL,                       -- Alasan retur (salah tipe, aki drop, cacat pabrik, dll.)
    cashier_name VARCHAR(50) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 6. TABEL: return_items
-- Rincian barang yang diretur
-- -----------------------------------------------------------------------------
CREATE TABLE return_items (
    id SERIAL PRIMARY KEY,
    return_id INT REFERENCES returns(id) ON DELETE CASCADE,
    transaction_item_id INT REFERENCES transaction_items(id) ON DELETE RESTRICT,
    product_id INT REFERENCES products(id),
    quantity INT NOT NULL CHECK (quantity > 0),
    refund_unit_price NUMERIC(12, 2) NOT NULL,
    subtotal_refund NUMERIC(12, 2) NOT NULL,
    action VARCHAR(30) NOT NULL,                -- 'RESTOCK' (kembali ke rak jual) atau 'DEFECTIVE' (rusak/klaim pabrik)
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 7. TABEL: stock_movements
-- Buku besar (audit trail) seluruh pergerakan stok
-- -----------------------------------------------------------------------------
CREATE TABLE stock_movements (
    id SERIAL PRIMARY KEY,
    product_id INT REFERENCES products(id) ON DELETE CASCADE,
    movement_type VARCHAR(30) NOT NULL,         -- 'SALE', 'RESTOCK', 'RETURN_RESTOCK', 'ADJUSTMENT'
    quantity_change INT NOT NULL,               -- Positif (+) jika masuk, Negatif (-) jika keluar
    stock_balance INT NOT NULL,                 -- Sisa stok fisik setelah mutasi
    reference_id VARCHAR(50),                   -- ID Invoice, No Retur, atau Dokumen Penerimaan
    notes TEXT,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- 8. TABEL: users & user_sessions
-- Manajemen akun pengguna (Role: ADMIN & KASIR) dan sesi login
-- -----------------------------------------------------------------------------
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    role VARCHAR(20) NOT NULL DEFAULT 'KASIR' CHECK (role IN ('ADMIN', 'KASIR')),
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE user_sessions (
    token VARCHAR(128) PRIMARY KEY,
    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- -----------------------------------------------------------------------------
-- Indeks untuk mengoptimalkan performa pencarian kasir
-- -----------------------------------------------------------------------------
CREATE INDEX idx_products_sku ON products(sku);
CREATE INDEX idx_products_name ON products(name);
CREATE INDEX idx_transactions_invoice ON transactions(invoice_number);
CREATE INDEX idx_transactions_created_at ON transactions(created_at);
CREATE INDEX idx_stock_movements_product ON stock_movements(product_id);
CREATE INDEX idx_returns_transaction ON returns(transaction_id);
CREATE INDEX idx_user_sessions_user ON user_sessions(user_id);
