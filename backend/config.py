"""
Konfigurasi environment dan database untuk Bursa Battery POS.
Mendukung mode lokal (Windows) maupun cloud (Render, Railway, Docker, VPS).
"""

import os

# Dukungan connection string standar cloud (Render / Railway / Neon / Supabase)
_raw_db_url = os.getenv("DATABASE_URL", "").strip()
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
