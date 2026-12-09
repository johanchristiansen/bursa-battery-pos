"""
Script inisialisasi basis data PostgreSQL untuk Bursa Battery POS.
Membuka koneksi ke PostgreSQL, membuat database bursa_battery_pos,
lalu mengeksekusi skema 01_schema.sql dan 02_seed_data.sql.
"""

import os
import sys
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "")  # Kosong jika auth lokal trust
TARGET_DB = os.getenv("DB_NAME", "bursa_battery_pos")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_FILE = os.path.join(BASE_DIR, "01_schema.sql")
SEED_FILE = os.path.join(BASE_DIR, "02_seed_data.sql")


def get_default_connection():
    """Koneksi ke database 'postgres' default untuk membuat DB baru jika belum ada."""
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASS,
            dbname="postgres"
        )
        return conn
    except Exception as e:
        print(f"[ERROR] Gagal terhubung ke PostgreSQL default: {e}")
        sys.exit(1)


def create_database_if_not_exists():
    """Membuat database TARGET_DB jika belum ada."""
    conn = get_default_connection()
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    cursor = conn.cursor()

    cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TARGET_DB,))
    exists = cursor.fetchone()

    if not exists:
        print(f"[INFO] Membuat database baru: '{TARGET_DB}'...")
        from psycopg2 import sql
        cursor.execute(sql.SQL("CREATE DATABASE {} ENCODING 'UTF8';").format(sql.Identifier(TARGET_DB)))
        print(f"[OK] Database '{TARGET_DB}' berhasil dibuat.")
    else:
        print(f"[INFO] Database '{TARGET_DB}' sudah ada. Melanjutkan...")

    cursor.close()
    conn.close()


def run_sql_file(conn, file_path):
    """Membaca dan mengeksekusi file SQL."""
    file_name = os.path.basename(file_path)
    print(f"[INFO] Mengeksekusi {file_name}...")
    with open(file_path, "r", encoding="utf-8") as f:
        sql_content = f.read()

    cursor = conn.cursor()
    cursor.execute(sql_content)
    conn.commit()
    cursor.close()
    print(f"[OK] {file_name} berhasil dieksekusi.")


def verify_tables(conn):
    """Menampilkan ringkasan tabel dan data yang berhasil diisi."""
    cursor = conn.cursor()
    cursor.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' 
        ORDER BY table_name;
    """)
    tables = [row[0] for row in cursor.fetchall()]
    print("\n" + "=" * 50)
    print(f"TABEL YANG BERHASIL DIBUAT PADA '{TARGET_DB}':")
    print("=" * 50)
    for table in tables:
        cursor.execute(f"SELECT COUNT(*) FROM {table};")
        count = cursor.fetchone()[0]
        print(f" - {table:<25} : {count} baris")

    # Cetak contoh 5 produk
    cursor.execute("""
        SELECT p.sku, p.name, p.brand, p.sell_price, p.stock_quantity, c.name
        FROM products p
        LEFT JOIN categories c ON p.category_id = c.id
        ORDER BY p.id;
    """)
    rows = cursor.fetchall()
    print("\n" + "=" * 50)
    print("KATALOG PRODUK BURSA BATTERY (TERSEDIA DI RAK):")
    print("=" * 50)
    print(f"{'SKU':<12} | {'Nama Produk':<30} | {'Merk':<12} | {'Harga':<12} | {'Stok'}")
    print("-" * 75)
    for r in rows:
        price_fmt = f"Rp {int(r[3]):,}"
        print(f"{r[0]:<12} | {r[1]:<30} | {r[2]:<12} | {price_fmt:<12} | {r[4]}")

    cursor.close()


def main():
    print("[1/4] Mengecek keberadaan database...")
    create_database_if_not_exists()

    print(f"\n[2/4] Menghubungkan ke '{TARGET_DB}'...")
    conn = psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASS,
        dbname=TARGET_DB
    )

    print("\n[3/4] Menerapkan skema dan data awal...")
    run_sql_file(conn, SCHEMA_FILE)
    run_sql_file(conn, SEED_FILE)

    # Seed akun pengguna default (admin & kasir1)
    root_dir = os.path.dirname(BASE_DIR)
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)
    from backend.auth import ensure_default_users
    ensure_default_users()
    print("[OK] Akun default berhasil disiapkan (admin / kasir1).")

    print("\n[4/4] Memverifikasi data...")
    verify_tables(conn)

    conn.close()
    print("\n[SUKSES] Database Bursa Battery POS telah siap digunakan!\n")


if __name__ == "__main__":
    main()
