"""
Manajemen Connection Pool PostgreSQL menggunakan psycopg2.
Mendukung DATABASE_URL (cloud) maupun parameter lokal (DB_HOST/PORT/USER/PASS/NAME).
"""

import os
from contextlib import contextmanager
import psycopg2
from psycopg2.pool import ThreadedConnectionPool
from psycopg2.extras import RealDictCursor
from backend.config import DATABASE_URL, DB_HOST, DB_PORT, DB_USER, DB_PASS, DB_NAME

_pool: ThreadedConnectionPool = None
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_pool() -> ThreadedConnectionPool:
    global _pool
    if _pool is None or _pool.closed:
        if DATABASE_URL:
            _pool = ThreadedConnectionPool(
                minconn=1,
                maxconn=20,
                dsn=DATABASE_URL
            )
        else:
            _pool = ThreadedConnectionPool(
                minconn=1,
                maxconn=20,
                host=DB_HOST,
                port=DB_PORT,
                user=DB_USER,
                password=DB_PASS,
                dbname=DB_NAME
            )
    return _pool


@contextmanager
def get_db_conn():
    """Mengambil koneksi dari pool dan mengembalikannya dalam keadaan bersih."""
    pool = get_pool()
    conn = pool.getconn()
    try:
        yield conn
    except Exception:
        if conn and not conn.closed:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        if conn:
            if conn.closed:
                pool.putconn(conn, close=True)
            else:
                try:
                    # Pastikan koneksi yang dikembalikan ke pool tidak berada dalam transaksi menggantung
                    if conn.info.transaction_status != psycopg2.extensions.TRANSACTION_STATUS_IDLE:
                        conn.rollback()
                except Exception:
                    pass
                pool.putconn(conn)


@contextmanager
def get_db_cursor(commit: bool = True):
    """
    Context manager yang menyediakan RealDictCursor (hasil query berupa dict).
    Melakukan commit otomatis jika sukses, atau rollback otomatis jika error.
    """
    with get_db_conn() as conn:
        cursor = conn.cursor(cursor_factory=RealDictCursor)
        try:
            yield cursor
            if commit:
                conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cursor.close()


def check_db_connection() -> bool:
    """Mengecek apakah database dapat diakses."""
    try:
        with get_db_cursor(commit=False) as cur:
            cur.execute("SELECT 1;")
            return True
    except Exception:
        return False


def initialize_database_if_empty() -> None:
    """
    Auto-inisialisasi skema & data awal secara aman ketika deploy pertama kali
    ke PostgreSQL cloud yang masih kosong (tabel 'products' belum ada).
    Tidak akan pernah menghapus data jika tabel sudah ada.
    """
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("SELECT to_regclass('public.products') AS tbl;")
            exists = cur.fetchone()["tbl"] is not None
            if exists:
                return

            schema_path = os.path.join(_ROOT_DIR, "database", "01_schema.sql")
            seed_path = os.path.join(_ROOT_DIR, "database", "02_seed_data.sql")
            print("[INIT] Database kosong terdeteksi. Menjalankan inisialisasi skema & seed awal...")
            with open(schema_path, "r", encoding="utf-8") as f:
                cur.execute(f.read())
            with open(seed_path, "r", encoding="utf-8") as f:
                cur.execute(f.read())
            print("[INIT] Skema dan data awal Bursa Battery berhasil dibuat otomatis.")
    except Exception as e:
        print(f"[WARN] Gagal inisialisasi otomatis database kosong: {e}")


def ensure_schema_migrations() -> None:
    """
    Memastikan tabel/kolom tambahan untuk fitur terbaru tersedia pada database eksisting
    tanpa perlu reset data.
    """
    try:
        with get_db_cursor(commit=True) as cur:
            cur.execute("""
                ALTER TABLE transaction_items
                ADD COLUMN IF NOT EXISTS unit_buy_price NUMERIC(12, 2) DEFAULT 0;
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    username VARCHAR(50) UNIQUE NOT NULL,
                    full_name VARCHAR(100) NOT NULL,
                    role VARCHAR(20) NOT NULL DEFAULT 'KASIR' CHECK (role IN ('ADMIN', 'KASIR')),
                    password_hash TEXT NOT NULL,
                    is_active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS user_sessions (
                    token VARCHAR(128) PRIMARY KEY,
                    user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
                    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_user ON user_sessions(user_id);")
    except Exception as e:
        print(f"[WARN] Gagal menjalankan migrasi skema otomatis: {e}")
