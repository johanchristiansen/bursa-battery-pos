"""
Single-runner launcher untuk Bursa Battery POS.
1. Mengecek konektivitas database.
2. Membuka browser ke antarmuka kasir (http://127.0.0.1:8000).
3. Menjalankan server FastAPI backend.
"""

import sys
import os
import time
import webbrowser
import threading
import uvicorn

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend.config import SERVER_HOST, SERVER_PORT
from backend.database import check_db_connection
from database.setup_db import main as setup_database


def open_browser():
    """Membuka browser kasir setelah server menyala."""
    time.sleep(1.2)
    url = f"http://{SERVER_HOST}:{SERVER_PORT}"
    print(f"\n[INFO] Membuka antarmuka kasir di browser: {url}")
    print("[TIPS] Tekan F11 di browser untuk mengaktifkan Fullscreen / Kiosk Mode.\n")
    try:
        webbrowser.open(url)
    except Exception as e:
        print(f"[WARN] Gagal membuka browser otomatis: {e}")


def main():
    print("=" * 60)
    print("        BURSA BATTERY - SISTEM KASIR POINT OF SALE")
    print("=" * 60)

    # 1. Cek koneksi DB
    print("[1/2] Mengecek koneksi basis data PostgreSQL...")
    if not check_db_connection():
        print("[WARN] Basis data belum diinisialisasi. Menjalankan setup database...")
        setup_database()
    else:
        print("[OK] Basis data 'bursa_battery_pos' terhubung dengan aman.")

    # 2. Buka browser di thread terpisah
    threading.Thread(target=open_browser, daemon=True).start()

    # 3. Jalankan server FastAPI
    print(f"[2/2] Menjalankan server kasir di http://{SERVER_HOST}:{SERVER_PORT}...")
    print("Tekan Ctrl+C di terminal ini untuk mematikan sistem kasir.\n")
    uvicorn.run("backend.main:app", host=SERVER_HOST, port=SERVER_PORT, reload=False)


if __name__ == "__main__":
    main()
