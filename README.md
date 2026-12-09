# Cinnamon Cookies & Pastry — Website Pre-Order & Dashboard Dapur

Aplikasi web *mobile-first* untuk **Cinnamon Cookies & Pastry** (*"Homemade, special for you."* — Situbondo, Jawa Timur). Dibangun menggunakan **FastAPI**, **Jinja2**, **Tailwind CSS**, **Alpine.js**, dan **Neon PostgreSQL**, siap di-deploy ke **Vercel Serverless Functions** tanpa proses build JavaScript yang berat.

## Fitur Utama

1. **Storefront & Profil Usaha (`/`)**
   - Katalog interaktif dengan filter kategori (`Kue Kering`, `Cake & Brownies`, `Donat & Pastry`, `Hampers`) dan keranjang belanja reaktif (Alpine.js).
   - Banner Pre-Order aktif, Trust Signals (`Halal Certified`, `Terdaftar PIRT`, `Freshly Baked`, `Kirim Situbondo & Sekitarnya`), cara pesan 3 langkah, dan testimoni pelanggan.
2. **Checkout Pre-Order DP 50% / Lunas & Alur WhatsApp (`/api/orders` & `/order/{order_code}`)**
   - Pilihan pembayaran **DP 50%** (otomatis menghitung nominal DP sekarang & sisa pelunasan H-1) atau **Bayar Lunas (100%)**.
   - Halaman konfirmasi & Magic Tracking Link (`/order/{order_code}`) dengan instruksi rekening transfer/QRIS serta tombol **Kirim Order & Bukti Transfer via WhatsApp** yang sudah terisi otomatis.
3. **Pelacakan Pesanan Publik (`/cek-pesanan` & `/order/{order_code}`)**
   - Cari pesanan dengan **Kode Order** atau **Nomor WhatsApp**.
   - Visual stepper 6 tahap produksi serta banner pembatalan & status refund jika pesanan dibatalkan.
   - **Perlindungan Privasi (PII Masking)**: hanya menampilkan nama depan & nomor telepon tersensor (`0812****890`), alamat lengkap tidak pernah dibuka ke publik.
4. **Dashboard Admin "Mama-Friendly" (`/admin`)**
   - Login PIN sederhana (`ADMIN_PIN`) dengan *signed HttpOnly session cookie*, CSRF protection, dan rate limiting anti brute-force.
   - KPI Keuangan Riil: **Uang Masuk Riil (Net Cash = Paid - Refunded)**, **Sisa Piutang**, **Menunggu Verifikasi Transfer**, dan **Antrean Produksi Aktif**, plus breakdown per channel (`Website`, `WhatsApp`, `Instagram`, `Shopee`, `Offline`).
   - Penanda **`> 24 Jam`** untuk pesanan belum dibayar yang melewati 24 jam.
   - Tombol 1-klik: **Konfirmasi DP 50% / Lunas**, update tahap produksi (`Mulai Baking` → `Packing & QC` → `Siap Kirim` → `Selesai`), **Tagih Pelunasan via WA**, **Tandai Lunas**, **Batalkan Pesanan** (dengan pilihan *Refund* atau *DP Hangus*), **+ Tambah Order Manual**, dan **Export Rekap CSV** (`/admin/export-csv`) anti CSV Formula Injection.

---

## Struktur Proyek

```text
cinnamon-cookies/
├── api/
│   └── index.py              # Entrypoint Vercel Serverless Functions
├── app/
│   ├── config.py             # Konfigurasi environment variables
│   ├── database.py           # Koneksi SQLAlchemy (NullPool untuk Neon PostgreSQL)
│   ├── main.py               # Routing FastAPI (Storefront, API, Tracking, Admin)
│   ├── models.py             # ORM: products, orders, order_items, login_attempts
│   ├── schemas.py            # Validasi ketat Pydantic & honeypot anti-spam
│   ├── security.py           # Order code acak, PIN timing-safe, CSRF, rate limit, PII masking
│   ├── seed.py               # Seeder idempoten 7 produk & 4 sampel pesanan
│   └── utils.py              # Formatter Rupiah/tanggal ID & template pesan WhatsApp
├── static/
│   ├── css/custom.css
│   └── images/               # Foto produk & hero bakery
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── order_detail.html
│   ├── cek_pesanan.html
│   ├── admin_login.html
│   └── admin_dashboard.html
├── tests/
│   └── test_app.py           # Pengujian otomatis bisnis & keamanan OWASP
├── .env.example
├── .gitignore
├── requirements.txt
└── vercel.json
```

---

## Cara Menjalankan di Lokal

1. **Buat virtual environment & pasang dependensi**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Siapkan environment variables**
   Salin `.env.example` menjadi `.env`:
   ```bash
   cp .env.example .env
   ```
   - Jika Anda sudah memiliki database **Neon PostgreSQL**, isi `DATABASE_URL` dengan *pooled connection string* (berakhiran `?sslmode=require`).
   - Jika ingin langsung mencoba di lokal tanpa setup database dulu, kosongkan `DATABASE_URL` — aplikasi otomatis memakai SQLite lokal (`./local_dev.db`) serta membuat tabel & data awal secara otomatis.

3. **Jalankan server lokal**
   ```bash
   uvicorn api.index:app --reload --port 8000
   ```
   - Storefront: `http://localhost:8000`
   - Cek Pesanan: `http://localhost:8000/cek-pesanan`
   - Dashboard Admin: `http://localhost:8000/admin` (PIN default lokal: `1234`)

4. **Jalankan pengujian otomatis**
   ```bash
   pytest -v
   ```

---

## Cara Deploy ke Vercel + Neon PostgreSQL

1. **Buat Database di [Neon.tech](https://neon.tech)**
   - Buat proyek baru (pilih region terdekat, misalnya `ap-southeast-1` Singapore).
   - Salin **Pooled Connection String** (contoh: `postgresql://user:pass@ep-xxxx-pooler.ap-southeast-1.aws.neon.tech/neondb?sslmode=require`).

2. **Push Repositori ke GitHub & Impor ke [Vercel](https://vercel.com)**
   - Klik **Add New Project** di Vercel, lalu pilih repositori ini.
   - Vercel otomatis mendeteksi `vercel.json` dan menjalankan FastAPI melalui `api/index.py`.

3. **Atur Environment Variables di Vercel Project Settings**
   Tambahkan variabel berikut di *Settings → Environment Variables*:
   - `DATABASE_URL` = *Pooled connection string dari Neon* (`?sslmode=require`)
   - `ENV` = `production` *(menonaktifkan `/docs`, `/redoc`, `/openapi.json` serta mengaktifkan cookie `Secure`)*
   - `BASE_URL` = `https://domain-anda.vercel.app` *(tanpa garis miring di akhir)*
   - `ADMIN_PIN` = PIN rahasia dapur Anda *(jangan gunakan `1234` di production)*
   - `SECRET_KEY` = String acak panjang minimal 32 karakter *(buat dengan `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`)*
   - `ADMIN_WA_NUMBER` = Nomor WA Admin format `628...` *(tanpa `+` atau spasi)*
   - `BANK_INFO` = Informasi rekening BCA/BRI/QRIS Anda *(pisahkan beberapa baris dengan tanda `|`)*

4. **Deploy!**
   Saat permintaan pertama masuk, aplikasi otomatis membuat tabel di Neon PostgreSQL dan mengisi katalog produk awal secara idempoten.
