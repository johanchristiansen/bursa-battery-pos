# Panduan Deploy Cepat — Bursa Battery POS & Katalog Publik

Aplikasi ini sudah siap deploy ke **Render**, **Railway**, atau **Docker VPS**. Saat pertama kali menyala di database PostgreSQL cloud yang kosong, seluruh tabel, data awal 12 produk, dan akun default (`admin` / `kasir1`) akan dibuat **otomatis** tanpa perlu import SQL manual.

---

## Opsi 1 (Paling Cepat & Gratis untuk Testing): Deploy ke Render

1. **Upload proyek ke GitHub** (jalankan di folder `D:\SNH\Samhance\BB`):
   ```powershell
   git init
   git add .
   git commit -m "Initial deploy Bursa Battery POS & Katalog"
   git branch -M main
   git remote add origin https://github.com/<username-anda>/bursa-battery-pos.git
   git push -u origin main
   ```
2. Buka **[dashboard.render.com](https://dashboard.render.com)** → klik **New +** → pilih **Blueprint**.
3. Hubungkan repository GitHub `bursa-battery-pos` Anda. Render otomatis membaca file `render.yaml` dan membuatkan:
   * Web Service `bursa-battery-pos` (Docker)
   * Database PostgreSQL `bursa-battery-db` (terhubung otomatis lewat `DATABASE_URL`)
4. Klik **Apply** dan tunggu ~2–3 menit sampai status **Live**.
5. Buka URL hasil deploy:
   * **POS Kasir & Admin:** `https://<nama-app>.onrender.com/`
   * **Website Katalog Publik:** `https://<nama-app>.onrender.com/katalog`
   * **Cek Kesehatan API:** `https://<nama-app>.onrender.com/api/health`

---

## Opsi 2: Deploy ke Railway

1. Push proyek ke GitHub (sama seperti langkah 1 di atas).
2. Buka **[railway.app](https://railway.app)** → **New Project** → **Deploy from GitHub repo**.
3. Di proyek Railway yang sama, klik **+ New** → **Database** → **Add PostgreSQL**.
4. Pada Web Service, pastikan variable `DATABASE_URL` terhubung ke `${{Postgres.DATABASE_URL}}` (Railway otomatis membaca `Dockerfile` / `Procfile` dan menyuntikkan `$PORT`).
5. Buka tab **Settings** → **Generate Domain** untuk mendapatkan URL publik.

---

## Pengaturan Info Toko & Keamanan Setelah Live

1. Di menu **Environment Variables** dashboard Render/Railway, ubah info toko asli:
   * `STORE_NAME`
   * `STORE_TAGLINE`
   * `STORE_ADDRESS`
   * `STORE_PHONE` *(otomatis dipakai untuk tombol WhatsApp di `/katalog` dan header struk)*
2. Login pertama kali dengan akun default:
   * **Admin:** `admin` / `admin123`
   * **Kasir:** `kasir1` / `kasir123`
3. **Segera ganti password `admin`** melalui menu **👥 User (`F7`)** agar akun produksi aman.
4. Untuk mencetak struk saat server berjalan di cloud, klik tombol **🖨️ Cetak via Browser** pada modal struk (format kertas thermal 58mm/80mm).
