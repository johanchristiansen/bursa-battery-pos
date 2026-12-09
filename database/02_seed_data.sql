-- =============================================================================
-- Data Awal (Seed Data): Bursa Battery POS
-- =============================================================================

-- 1. Insert Kategori
INSERT INTO categories (id, name, description) VALUES
(1, 'Aki Motor', 'Aki untuk sepeda motor bebek, matic, sport, dan moge'),
(2, 'Aki Mobil', 'Aki untuk mobil penumpang, SUV, MPV, dan sedan'),
(3, 'Aki Niaga & Truk', 'Aki kapasitas besar untuk truk, bus, alat berat, dan genset'),
(4, 'Baterai Kering & Khusus', 'Baterai isi ulang AA/AAA, baterai kancing remote, 18650, dll.')
ON CONFLICT (id) DO NOTHING;

SELECT setval('categories_id_seq', (SELECT MAX(id) FROM categories));

-- 2. Insert Master Produk Baterai / Aki
INSERT INTO products (
    id, category_id, sku, name, brand, battery_type, voltage, capacity_ah, 
    buy_price, sell_price, stock_quantity, min_stock_alert, warranty_months
) VALUES
-- Aki Motor
(1, 1, '8991001001', 'GS Astra MF GTZ-5S', 'GS Astra', 'MF (Kering)', 12, 3.5, 195000, 245000, 15, 3, 6),
(2, 1, '8991001002', 'Yuasa YTZ5S MF', 'Yuasa', 'MF (Kering)', 12, 3.5, 188000, 235000, 12, 3, 6),
(3, 1, '8991001003', 'Motobatt Quadflex MTZ5S', 'Motobatt', 'Gel', 12, 4.2, 220000, 275000, 8, 2, 12),
(4, 1, '8991001004', 'GS Astra MF GTZ-7S', 'GS Astra', 'MF (Kering)', 12, 6.0, 265000, 330000, 10, 2, 6),

-- Aki Mobil
(5, 2, '8991002001', 'GS Astra MF NS40Z', 'GS Astra', 'MF (Kering)', 12, 35.0, 690000, 850000, 6, 2, 12),
(6, 2, '8991002002', 'Incoe Gold 34B19R', 'Incoe', 'Hybrid', 12, 34.0, 540000, 680000, 5, 2, 6),
(7, 2, '8991002003', 'Amaron Hi-Life 55D23L', 'Amaron', 'MF (Kering)', 12, 60.0, 1180000, 1450000, 4, 1, 12),
(8, 2, '8991002004', 'Yuasa Pafecta 55D23L Basah', 'Yuasa', 'Basah Konvensional', 12, 60.0, 790000, 980000, 5, 1, 6),
(9, 2, '8991002005', 'GS Astra Calcium 65B24L', 'GS Astra', 'Calcium MF', 12, 55.0, 920000, 1150000, 4, 1, 12),

-- Baterai Kering & Khusus
(10, 4, '8991003001', 'Panasonic Eneloop Pro AA 4pcs', 'Panasonic', 'Ni-MH Rechargeable', 1.2, 2.5, 185000, 235000, 20, 5, 0),
(11, 4, '8991003002', 'Maxell CR2032 Lithium Coin (1 Strip/5pcs)', 'Maxell', 'Lithium Coin', 3.0, 0.22, 20000, 35000, 50, 10, 0),
(12, 4, '8991003003', 'Sony Murata VTC6 18650 3000mAh', 'Sony', 'Li-ion', 3.7, 3.0, 45000, 65000, 30, 5, 1)
ON CONFLICT (id) DO NOTHING;

SELECT setval('products_id_seq', (SELECT MAX(id) FROM products));

-- 3. Catat Saldo Awal ke Tabel Mutasi Stok (Audit Trail Inisial)
INSERT INTO stock_movements (product_id, movement_type, quantity_change, stock_balance, reference_id, notes)
SELECT 
    id, 
    'RESTOCK', 
    stock_quantity, 
    stock_quantity, 
    'INIT-STOCK-2026', 
    'Stok awal pembukaan toko Bursa Battery'
FROM products;
