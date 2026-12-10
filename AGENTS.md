# AGENTS.md — Cinnamon Cookies & Pastry

Panduan konteks, arsitektur, aturan bisnis, dan standar keamanan proyek **Cinnamon Cookies & Pastry** (*"Homemade, special for you."* — Situbondo, Jawa Timur) untuk semua agen AI (lokal maupun remote).

---

## 1. Ringkasan Proyek & Deployment
- **Repositori GitHub**: `https://github.com/SokKanaTorajd/cinnamon-cookies-web` (branch utama: `main`)
- **Production URL (Vercel)**: `https://cinnamon-cookies-web.vercel.app`
- **Database (Neon PostgreSQL)**: Project ID `frosty-cake-60696730`, Org `org-sweet-star-41608937`, Branch `production` (`neondb`, region `ap-southeast-1`)
- **Stack**: Python **FastAPI** + **Jinja2 Templates** + **Tailwind CSS (CDN)** + **Alpine.js** + **SQLAlchemy 2.0** (`psycopg2-binary`) + **Vercel Python Serverless** (`api/index.py` & `vercel.json`).
- **Bahasa UI**: Seluruh teks antarmuka, label, badge status, pesan error validasi, dan template pesan WhatsApp **wajib** memakai **Bahasa Indonesia** yang hangat dan natural.

---

## 2. Identitas Visual & Desain
- **Brand**: Cinnamon Cookies & Pastry (`@cinnamon.cookiespastry`, Situbondo, Jawa Timur)
- **Trust Signals**: Tersertifikasi PIRT & Halal, 100% Homemade, Bahan Premium, Freshly Baked by Order.
- **Palet Warna**:
  - Background: Warm Cream (`#FAF6F0`) & Soft Beige (`#F3ECE1`)
  - Primary Brand: Cinnamon Brown (`#7C4D2B`)
  - Dark Text / Accents: Deep Espresso (`#3B2314`)
  - Secondary Accent: Caramel Gold (`#C69363`)
  - Status Badges: Amber (Menunggu / Proses), Blue/Sky (DP 50% Masuk / Siap Kirim), Sage Green (Lunas / Selesai), Red (Dibatalkan / DP Hangus).
- **Tipografi**: Google Fonts *Playfair Display* (heading) + *Plus Jakarta Sans* (body & admin dashboard).
- **Aset Foto**: Disimpan di `static/images/` (`hero_bakery.jpg` + 7 foto produk kustom).

---

## 3. Arsitektur File Penting
- `api/index.py` — Entrypoint ASGI untuk Vercel Serverless Functions.
- `vercel.json` — Mengarahkan `/(.*)` ke `api/index.py` dan membundel `app/**`, `templates/**`, `static/**`.
- `app/config.py` — Memuat `.env.local` terlebih dahulu lalu `.env`. Menyediakan `DATABASE_URL` (*pooled*), `DATABASE_URL_UNPOOLED` (*direct*), `ADMIN_WA_NUMBER` (default `6285175005490`), `ADMIN_PIN` (default lokal `1234`), `BANK_INFO`, `BASE_URL`, `SECRET_KEY`, `ENV`.
- `app/database.py` — Menggunakan `NullPool` (aman untuk serverless):
  - `engine` memakai `DATABASE_URL` (*pooled* PgBouncer `-pooler`) untuk trafik query aplikasi.
  - `migration_engine` memakai `DATABASE_URL_UNPOOLED` (*direct*, tanpa `-pooler`) untuk DDL `Base.metadata.create_all` & migrasi kolom pembatalan.
  - Fallback SQLite (`local_dev.db` di lokal, `/tmp/cinnamon_dev.db` di Vercel jika `DATABASE_URL` belum diisi).
- `app/models.py` — Tabel `products`, `orders`, `order_items`, dan `login_attempts`.
- `app/schemas.py` — Skema Pydantic v2 (`GuestOrderCreate`, `OrderItemInput`) dengan `extra="forbid"`, validasi telepon Indonesia, validasi tanggal WIB, dan field honeypot `website_url`.
- `app/security.py` — Kode order acak `CIN-XXXXXX`, verifikasi PIN *timing-safe*, cookie sesi bertanda tangan `itsdangerous` (12 jam), verifikasi CSRF, rate limiting login berbasis DB, masking PII, sanitasi CSV Formula Injection, dan `SecurityHeadersMiddleware`.
- `app/utils.py` — Formatter Rupiah/tanggal ID, metadata status, deteksi `> 24 Jam`, dan builder URL WhatsApp.
- `app/seed.py` — Seeder idempoten (7 produk awal + 4 contoh pesanan jika tabel kosong).
- `app/main.py` — Seluruh route storefront (`/`), checkout API (`POST /api/orders`), pelacakan (`/cek-pesanan`, `/order/{order_code}`), dan admin dashboard (`/admin`, `/admin/login`, `/admin/export-csv`, dll.).
- `templates/` — `base.html`, `index.html`, `order_detail.html`, `cek_pesanan.html`, `admin_login.html`, `admin_dashboard.html`.
- `tests/test_app.py` — Suite pengujian otomatis bisnis & keamanan OWASP.

---

## 4. Aturan Bisnis Inti (Jangan Diubah Tanpa Instruksi)
1. **Checkout Guest (`POST /api/orders`)**:
   - Mendukung pilihan **DP 50%** dan **Bayar Lunas (100%)**.
   - Order baru selalu dimulai dengan `payment_status = 'MENUNGGU_BAYAR'` dan `production_status = 'MENUNGGU_KONFIRMASI'`.
   - Setelah submit, redirect ke Magic Tracking Link `/order/{order_code}` dengan tombol utama **Kirim Order & Bukti Transfer via WhatsApp** ke `ADMIN_WA_NUMBER` (`6285175005490`).
2. **Aturan Antrean Produksi**:
   - Pesanan **wajib** tetap di `Menunggu Bayar` hingga admin menekan **Konfirmasi DP 50%** atau **Konfirmasi Lunas** (yang otomatis memindahkan status produksi ke `ANTRIAN_BAKING`).
   - Tahap produksi 1-klik: `ANTRIAN_BAKING` → `PROSES_BAKING` → `PACKING_QC` → `SIAP_KIRIM` → `SELESAI`.
3. **Pembatalan & Refund**:
   - **Tidak ada** tombol batal mandiri untuk pembeli; hanya tautan *"Ingin ubah atau batalkan pesanan? Hubungi Admin via WA"*.
   - Admin membatalkan via modal (wajib alasan pembatalan; jika `paid_amount > 0`, wajib pilih **Refund ke Pembeli** → `REFUNDED` atau **DP Hangus** → `DP_HANGUS`). Saat dibatalkan, `production_status = 'DIBATALKAN'`, `remaining_amount = 0`, dan `cancelled_at` dicatat.
   - Pesanan belum bayar `> 24 Jam` diberi badge peringatan di `/admin`.
4. **Rumus KPI Admin Dashboard**:
   - **Uang Masuk Riil (Net Cash)** = `SUM(paid_amount - refunded_amount)` dari seluruh order (DP hangus tetap masuk kas riil, refund mengurangi kas).
   - **Sisa Piutang** = `SUM(remaining_amount)` khusus order selain `DIBATALKAN`.

---

## 5. Guardrail Keamanan OWASP (Wajib Dipertahankan)
- **Integritas Harga Server-Side**: `POST /api/orders` hanya menerima `product_id` & `quantity` (`1..100`) dengan `extra="forbid"`. Harga/total/DP selalu dihitung dari tabel `products` di database.
- **Anti-Enumerasi & Masking PII**: `order_code` dibuat dengan `secrets` (`CIN-` + 6 karakter tanpa `0/O/1/I`). Halaman publik `/order/{order_code}` & `/cek-pesanan` hanya menampilkan nama depan tersensor (`Nama ***`) dan telepon tersensor (`0812****890`); **jangan pernah** menampilkan alamat jalan lengkap secara publik.
- **Autentikasi Admin**: Perbandingan PIN memakai `secrets.compare_digest()`, cookie sesi `HttpOnly` + `SameSite=Lax` + `Secure` (di `ENV=production`) berlaku 12 jam, rate limiting 5 percobaan per 15 menit di `/admin/login`, dan **seluruh `POST /admin/*` wajib memverifikasi CSRF token**.
- **Anti-Spam**: Field honeypot `website_url` (disembunyikan lewat CSS `.hp-field`); jika terisi, tolak tanpa menulis ke DB.
- **XSS & SQLi & CSV Injection**: Gunakan SQLAlchemy ORM eksklusif; jangan pernah memakai `| safe` pada input pengguna di Jinja2; seluruh sel di `/admin/export-csv` disanitasi via `sanitize_csv_cell` (prefiks `'` untuk awalan `=`, `+`, `-`, `@`).
- **Production Hardening**: `/docs`, `/redoc`, `/openapi.json` nonaktif saat `ENV=production`, dan header `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin` terpasang di semua respons.

---

## 6. Perintah Pengembangan & Pengujian Lokal
```bash
# Install dependensi (Windows / macOS / Linux)
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt pytest httpx

# Jalankan server lokal
uvicorn api.index:app --reload --port 8000

# Verifikasi kompilasi & seluruh unit test (6 test bisnis + keamanan OWASP)
npm run build
pytest -v
```

> **Catatan Environment Variables**: Simpan rahasia lokal hanya di `.env.local` atau `.env` (keduanya ada di `.gitignore`, jangan pernah di-commit). Di Vercel Production, wajib isi `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `SECRET_KEY`, `BASE_URL`, `ENV=production`, `ADMIN_PIN`, `ADMIN_WA_NUMBER`, dan `BANK_INFO`.
