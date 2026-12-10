# AGENTS.md — Cinnamon Cookies & Pastry

Panduan konteks, arsitektur **Layered Modular Monolith**, aturan bisnis, dan standar keamanan proyek **Cinnamon Cookies & Pastry** (*"Homemade, special for you."* — Situbondo, Jawa Timur) untuk semua agen AI (lokal maupun remote).

---

## 1. Ringkasan Proyek & Deployment
- **Repositori GitHub**: `https://github.com/SokKanaTorajd/cinnamon-cookies-web` (branch utama: `main`)
- **Production URL (Vercel)**: `https://cinnamon-cookies-web.vercel.app`
- **Database (Neon PostgreSQL)**: Project ID `frosty-cake-60696730`, Org `org-sweet-star-41608937`, Branch `production` (`neondb`, region `ap-southeast-1`)
- **Stack**: Python **FastAPI** + **Jinja2 Templates** + **Tailwind CSS (CDN)** + **Alpine.js** + **SQLAlchemy 2.0** (`psycopg2-binary`) + **Vercel Python Serverless** (`api/index.py` & `vercel.json`).
- **Arsitektur**: **Layered Modular Monolith** — seluruh lapisan (`models/`, `schemas/`, `security/`, `services/`, `routers/`, `utils/`, `templates/admin/`, `tests/`) dipecah per domain/tanggung jawab agar mudah dipelihara, ditelusuri, dan diuji.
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
  - Status Badges: Amber (Menunggu / Proses), Blue/Sky (DP 50% Masuk / Siap Kirim), Sage Green (Lunas / Selesai), Red (Dibatalkan / DP Hangus / Aksi Destruktif & Konfirmasi Permanen).
- **Tipografi**: Google Fonts *Playfair Display* (heading) + *Plus Jakarta Sans* (body & admin dashboard).
- **Aset Foto**:
  - Foto starter di `static/images/` (`hero_bakery.jpg` + 7 foto produk).
  - Foto produk yang diunggah lewat Admin Mini CMS disimpan di tabel `media_assets` (PostgreSQL/SQLite) dan disajikan lewat `GET /media/{asset_id}` agar permanen di Vercel Serverless.

---

## 3. Arsitektur File Penting (Modular Monolith)
- `api/index.py` — Entrypoint ASGI untuk Vercel Serverless Functions.
- `vercel.json` — Mengarahkan `/(.*)` ke `api/index.py` dan membundel `app/**`, `templates/**`, `static/**`.
- `app/main.py` — Perakitan tipis FastAPI app (~67 baris): lifespan, middleware, static mount, dan `include_router(...)` untuk seluruh domain router.
- `app/config.py` — Memuat `.env.local` terlebih dahulu lalu `.env`. Menyediakan `DATABASE_URL` (*pooled*), `DATABASE_URL_UNPOOLED` (*direct*), `ADMIN_WA_NUMBER` (default `6285175005490`), `ADMIN_PIN` (default lokal `1234`), `BANK_INFO`, `BASE_URL`, `SECRET_KEY`, `ENV`.
- `app/database.py` — Menggunakan `NullPool` (aman untuk serverless):
  - `engine` memakai `DATABASE_URL` (*pooled* PgBouncer `-pooler`) untuk trafik query aplikasi.
  - `migration_engine` memakai `DATABASE_URL_UNPOOLED` (*direct*, tanpa `-pooler`) untuk DDL `Base.metadata.create_all` & upgrade kolom aman (`cancel_reason`, `refunded_amount`, `cancelled_at`, `customer_id`, `subtotal_amount`, `promo_code`, `discount_amount`).
  - Fallback SQLite (`local_dev.db` di lokal, `/tmp/cinnamon_dev.db` di Vercel jika `DATABASE_URL` belum diisi).
- `app/web.py` — Konfigurasi shared `Jinja2Templates`, kamus `FLASH_MESSAGES`, `require_admin_session()`, dan `admin_redirect()`.
- `app/seed.py` — Seeder idempoten (kategori awal, 7 produk, 4 contoh order, backfill pelanggan, 3 ulasan awal, 1 promo starter `CINNAMON10`).
- `app/models/` — ORM SQLAlchemy per domain (`__init__.py` me-re-export seluruh model):
  - `constants.py` (konstanta domain & `utcnow_naive`), `catalog.py` (`Category`, `Product`, `MediaAsset`), `customer.py` (`Customer`), `order.py` (`Order`, `OrderItem`), `promo.py` (`Promo`), `review.py` (`Review`), `auth.py` (`LoginAttempt`), `setting.py` (`AppSetting`).
- `app/schemas/` — Skema Pydantic v2 (`extra="forbid"`):
  - `common.py` (WIB & normalisasi telepon), `order.py` (`GuestOrderCreate`, `OrderItemInput`), `promo.py` (`PromoValidateRequest`), `review.py` (`PublicReviewCreate`).
- `app/security/` — Modul keamanan OWASP terpisah per fungsi:
  - `pin.py` (hashing & verifikasi **PBKDF2-HMAC-SHA256** di `app_settings` + fallback `ADMIN_PIN` env), `session.py` (cookie `itsdangerous` 12 jam & CSRF timing-safe), `rate_limit.py` (IP & rate limit login berbasis DB), `sanitization.py` (kode `CIN-XXXXXX`, PII masking, sanitasi CSV), `headers.py` (`SecurityHeadersMiddleware`).
- `app/services/` — Logika bisnis terpisah dari HTTP router:
  - `pagination.py` (SQL `COUNT` + `LIMIT/OFFSET` & `PaginationMeta`), `date_filter.py` (filter periode WIB → UTC default 30 hari), `order_service.py` (harga produk & varian server-side, 6 KPI, card builder), `production_service.py` (rekap Jadwal Baking / Kitchen Sheet), `schedule_service.py` (kuota PO harian & tanggal libur dapur), `promo_service.py` (validasi promo server-side, atomic SQL quota claim, release kuota saat batal), `customer_service.py` (agregasi riwayat order pelanggan), `media_service.py` (validasi magic-bytes foto maks. 3 MB, simpan ke `media_assets`, & auto-cleanup aset orphan).
- `app/routers/` — Endpoint HTTP tipis per domain:
  - `storefront.py`, `orders.py`, `admin_auth.py`, `admin_dashboard.py`, `admin_orders.py`, `admin_catalog.py`, `admin_promos.py`, `admin_customers.py`, `admin_reviews.py`, `admin_settings.py`.
- `app/utils/` — Helper non-bisnis per tanggung jawab:
  - `formatting.py`, `status_meta.py`, `whatsapp.py`, `media.py`, `customer.py`.
- `templates/` — `base.html`, `index.html`, `order_detail.html`, `cek_pesanan.html`, `admin_login.html`, `admin_dashboard.html` (shell collapsible left sidebar), serta partial di `templates/admin/` (`_pagination.html`, `_date_filter.html`, `_section_pesanan.html`, `_section_katalog.html`, `_section_promo.html`, `_section_pelanggan.html`, `_section_ulasan.html`, `_section_pengaturan.html`, `_modals.html`).
- `alembic/` & `alembic.ini` — Migrasi skema terstruktur menggunakan `DATABASE_URL_UNPOOLED` (Neon direct URL) dan `render_as_batch=True` untuk SQLite.
- `tests/` — Suite pengujian modular per domain dengan `conftest.py` bersama (17 test lintas 9 modul):
  - `test_storefront_and_security.py`, `test_orders_and_kpis.py`, `test_production_and_edit_order.py`, `test_variants_schedule_and_hardening.py`, `test_admin_cms_catalog.py`, `test_admin_customers.py`, `test_admin_reviews.py`, `test_promos.py`, `test_admin_settings_and_auth.py`.

---

## 4. Aturan Bisnis Inti (Jangan Diubah Tanpa Instruksi)
1. **Storefront & Checkout Guest (`POST /api/orders`)**:
   - Filter kategori katalog diletakkan di bawah judul/deskripsi dengan `flex-wrap` agar tidak terpotong.
   - Mendukung kode promo/voucher (`POST /api/promos/validate` & field opsional `promo_code` saat checkout), pilihan **DP 50%** dan **Bayar Lunas (100%)**.
   - Order baru selalu dimulai dengan `payment_status = 'MENUNGGU_BAYAR'` dan `production_status = 'MENUNGGU_KONFIRMASI'`, serta otomatis menyinkronkan data pemesan ke tabel `customers`.
   - Setelah submit, redirect ke Magic Tracking Link `/order/{order_code}` dengan tombol utama **Kirim Order & Bukti Transfer via WhatsApp** ke `ADMIN_WA_NUMBER` (`6285175005490`).
2. **Aturan Antrean Produksi**:
   - Pesanan **wajib** tetap di `Menunggu Bayar` hingga admin menekan **Konfirmasi DP 50%** atau **Konfirmasi Lunas** (yang otomatis memindahkan status produksi ke `ANTRIAN_BAKING`).
   - Tahap produksi 1-klik: `ANTRIAN_BAKING` → `PROSES_BAKING` → `PACKING_QC` → `SIAP_KIRIM` → `SELESAI`.
3. **Pembatalan & Refund**:
   - **Tidak ada** tombol batal mandiri untuk pembeli; hanya tautan *"Ingin ubah atau batalkan pesanan? Hubungi Admin via WA"*.
   - Admin membatalkan via modal (wajib alasan pembatalan; jika `paid_amount > 0`, wajib pilih **Refund ke Pembeli** → `REFUNDED` atau **DP Hangus** → `DP_HANGUS`). Saat dibatalkan, `production_status = 'DIBATALKAN'`, `remaining_amount = 0`, `cancelled_at` dicatat, dan jika order memakai promo maka `promo.used_count` dikurangi 1.
   - Pesanan belum bayar `> 24 Jam` diberi badge peringatan di `/admin`.
4. **6 KPI Admin Dashboard & Filter Periode**:
   - Default tampilan data di `/admin` adalah **30 Hari Terakhir** (`period=30d`) di level SQL agar beban query ringan, dengan pilihan preset `7d`, `90d`, `today`, `custom` (`date_from`–`date_to`), dan `all`.
   - 6 KPI:
     1. **Uang Masuk Riil (Net Cash)** = `SUM(paid_amount - refunded_amount)` dari seluruh order dalam periode (DP hangus tetap masuk kas riil, refund mengurangi kas).
     2. **Sisa Piutang** = `SUM(remaining_amount)` khusus order selain `DIBATALKAN`.
     3. **Menunggu Verifikasi Transfer** = jumlah order aktif dengan `MENUNGGU_BAYAR`.
     4. **Antrean Produksi Aktif** = jumlah order `ANTRIAN_BAKING` + `PROSES_BAKING`.
     5. **Siap Packing & Kirim** = jumlah order `PACKING_QC` + `SIAP_KIRIM`.
     6. **Pesanan Selesai** = jumlah order `SELESAI`.
5. **Admin UX, Mini CMS, CRM, Promo, Moderasi Ulasan & Pengaturan**:
   - Navigasi Admin memakai **Collapsible Left Sidebar** berikon SVG (`Pesanan & Produksi`, `Katalog & Kategori`, `Promo & Diskon`, `Data Pelanggan`, `Ulasan Pelanggan`, `Pengaturan & PIN`).
   - **Pagination Atas & Bawah**: maksimal **10 item/halaman** untuk Pesanan, Promo, Pelanggan, dan Ulasan; khusus Katalog Produk **9 produk/halaman** (grid 3×3).
   - **Pop-up Konfirmasi Merah**: seluruh aksi hapus, nonaktifkan/sembunyikan, simpan edit, pembatalan, dan ganti PIN wajib menampilkan modal konfirmasi kustom dengan tombol eksekusi merah dan peringatan bahwa aksi tidak dapat di-undo.
   - **Moderasi Ulasan**: ulasan dari pengunjung (`POST /api/reviews`) wajib masuk `is_approved = False` dan hanya tampil di storefront setelah disetujui Admin.
   - **Ganti PIN Admin**: melalui menu `Pengaturan & PIN` (`POST /admin/settings/pin`), diverifikasi terhadap PIN aktif lalu disimpan dalam bentuk hash PBKDF2 di tabel `app_settings`.

---

## 5. Guardrail Keamanan OWASP (Wajib Dipertahankan)
- **Integritas Harga & Diskon Server-Side**: `POST /api/orders` dan `POST /api/promos/validate` hanya menerima `product_id` & `quantity` (`1..100`) dengan `extra="forbid"`. Harga, subtotal, diskon promo, total, dan DP selalu dihitung dari database.
- **Anti-Enumerasi & Masking PII**: `order_code` dibuat dengan `secrets` (`CIN-` + 6 karakter tanpa `0/O/1/I`). Halaman publik `/order/{order_code}` & `/cek-pesanan` hanya menampilkan nama depan tersensor (`Nama ***`) dan telepon tersensor (`0812****890`); **jangan pernah** menampilkan alamat jalan lengkap secara publik.
- **Autentikasi Admin & PIN**: Verifikasi PIN memakai `secrets.compare_digest()` terhadap hash PBKDF2-HMAC-SHA256 di DB (jika diset) atau env `ADMIN_PIN`, cookie sesi `HttpOnly` + `SameSite=Lax` + `Secure` (di `ENV=production`) berlaku 12 jam, rate limiting 5 percobaan per 15 menit di `/admin/login`, dan **seluruh `POST /admin/*` wajib memverifikasi CSRF token**.
- **Upload Foto Aman**: `app/services/media_service.py` memvalidasi *magic bytes* biner (hanya JPEG, PNG, WebP maks. 3 MB; melarang SVG/HTML/JS) serta memvalidasi URL gambar (`is_safe_image_url` hanya `/static/`, `/media/`, atau `https://`).
- **Anti-Spam & Rate Limiting Publik**: Field honeypot `website_url` (`.hp-field`) dan DB-backed rate limit per IP (`rate_limit_events`) pada `POST /api/orders` (maks. 10/15 menit) dan `POST /api/reviews` (maks. 5/15 menit).
- **XSS & SQLi & CSV Injection**: Gunakan SQLAlchemy ORM eksklusif; jangan pernah memakai `| safe` pada input pengguna di Jinja2; seluruh sel di `/admin/export-csv` disanitasi via `sanitize_csv_cell` (prefiks `'` untuk awalan `=`, `+`, `-`, `@`).
- **Production Hardening**: `/docs`, `/redoc`, `/openapi.json` nonaktif saat `ENV=production`, dan header `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin` terpasang di semua respons.

---

## 6. Perintah Pengembangan & Pengujian Lokal
```bash
# Install dependensi (Windows / macOS / Linux)
python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Git Bash (Windows): source .venv/Scripts/activate
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt pytest httpx

# Jalankan server lokal
uvicorn api.index:app --reload --port 8000

# Verifikasi kompilasi & seluruh unit test modular (17 test lintas 9 modul domain)
python -m compileall -q api app tests alembic
pytest -v
```

> **Catatan Environment Variables**: Simpan rahasia lokal hanya di `.env.local` atau `.env` (keduanya ada di `.gitignore`, jangan pernah di-commit). Di Vercel Production, wajib isi `DATABASE_URL`, `DATABASE_URL_UNPOOLED`, `SECRET_KEY`, `BASE_URL`, `ENV=production`, `ADMIN_PIN`, `ADMIN_WA_NUMBER`, dan `BANK_INFO`.
