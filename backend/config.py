"""
Konfigurasi environment dan database untuk Bursa Battery POS.
Mendukung mode lokal (Windows + .env) maupun cloud (Vercel, Render, Railway, Docker, VPS).
"""

import os


def _load_local_dotenv() -> None:
    """Memuat file .env lokal secara aman tanpa menimpa env var dari platform cloud."""
    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env_path = os.path.join(root_dir, ".env")
    if not os.path.exists(env_path):
        return
    try:
        with open(env_path, "r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception:
        pass


_load_local_dotenv()

IS_VERCEL = bool(os.getenv("VERCEL"))

# Dukungan connection string standar cloud (Neon / Vercel Postgres / Render / Railway / Supabase)
# Pada Vercel Serverless, prioritaskan DATABASE_URL_POOLED (PgBouncer) jika tersedia.
if IS_VERCEL:
    _raw_db_url = (
        os.getenv("DATABASE_URL_POOLED")
        or os.getenv("POSTGRES_URL")
        or os.getenv("DATABASE_URL")
        or ""
    ).strip()
else:
    _raw_db_url = (
        os.getenv("DATABASE_URL_POOLED")
        or os.getenv("DATABASE_URL")
        or os.getenv("POSTGRES_URL")
        or ""
    ).strip()

if _raw_db_url.startswith("postgres://"):
    _raw_db_url = "postgresql://" + _raw_db_url[len("postgres://"):]
DATABASE_URL = _raw_db_url

# Konfigurasi Database PostgreSQL (fallback lokal jika DATABASE_URL tidak diisi)
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_USER = os.getenv("DB_USER", "postgres")
DB_PASS = os.getenv("DB_PASS", "")  # Default trust auth di localhost Windows
DB_NAME = os.getenv("DB_NAME", "bursa_battery_pos")

# Server API (cloud PaaS seperti Render/Railway otomatis mengisi env var PORT)
_cloud_port = os.getenv("PORT")
SERVER_HOST = os.getenv("SERVER_HOST", "0.0.0.0" if _cloud_port else "127.0.0.1")
SERVER_PORT = int(_cloud_port or os.getenv("SERVER_PORT", "8000"))

# Toko Info (bisa dioverride dari Environment Variables di dashboard hosting)
STORE_NAME = os.getenv("STORE_NAME", "BURSA BATTERY")
STORE_TAGLINE = os.getenv("STORE_TAGLINE", "Pusat Aki Kering dan Baterai")
STORE_ADDRESS = os.getenv("STORE_ADDRESS", "Komplek Jaya Plaza Lt. dasar Blok L No. 1 -2 Bandung")
STORE_PHONE = os.getenv("STORE_PHONE", "081-2200-1819")
