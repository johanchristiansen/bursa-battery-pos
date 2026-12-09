"""
Vercel Serverless Entrypoint untuk Bursa Battery POS & Website Katalog Publik.
Vercel secara otomatis menjalankan objek ASGI `app` dari FastAPI.
"""

from backend.main import app
