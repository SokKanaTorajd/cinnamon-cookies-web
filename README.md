# Cinnamon Cookies & Pastry — Website Pre-Order, Mini CMS & Dashboard Dapur

Aplikasi web *mobile-first* untuk **Cinnamon Cookies & Pastry** (*"Homemade, special for you."* — Situbondo, Jawa Timur). Dibangun menggunakan arsitektur **Layered Modular Monolith** dengan **Python FastAPI**, **Jinja2**, **Tailwind CSS (CDN)**, **Alpine.js**, **SQLAlchemy 2.0**, dan **Neon PostgreSQL**, siap di-deploy ke **Vercel Serverless Functions** tanpa proses build JavaScript.

---

## Fitur Utama

### 1. Storefront & Profil Usaha (`/`)
- **Katalog Interaktif, Quick-View, Varian & Alergen**: Filter kategori dinamis dari database (di bawah judul agar tidak terpotong), modal **Quick-View** dengan info komposisi/alergen, **pilihan varian produk** (harga tetap otoritatif di server), banner promo aktif, dan keranjang belanja reaktif (Alpine.js + `localStorage`).
- **Trust Signals & Cerita Dapur**: Badge `Halal Certified`, `Terdaftar PIRT`, `Freshly Baked`, dan `Kirim Situbondo & Sekitarnya`.
- **Ulasan Pelanggan & Moderasi**: Grid ulasan terverifikasi + tombol **"Tulis Ulasan Anda"** (`POST /api/reviews` dengan honeypot & rate limit per IP). Ulasan baru masuk antrean persetujuan Admin terlebih dahulu sebelum tampil di web.
- **Tanya Jawab (FAQ)**: Accordion interaktif seputar sistem PO, DP 50%, pengiriman luar kota, daya tahan kue, dan pelacakan pesanan.
- **Footer Sosial Media**: Tautan bersih dengan ikon SVG (Instagram, TikTok, Shopee, WhatsApp Admin).

### 2. Checkout Pre-Order, Kuota PO, Promo & Pelacakan Publik (`/api/orders`, `/cek-pesanan`, `/order/{order_code}`)
- **Kuota PO Harian & Tanggal Libur**: Validasi otomatis tanggal libur dapur (*blackout dates*) dan batas slot PO harian, plus info estimasi ongkir Situbondo/luar kota di keranjang checkout.
- **Promo & Diskon Server-Side (Atomic Quota)**: Input kode voucher di keranjang (`POST /api/promos/validate`) dengan dukungan diskon persen (plus batas maksimum potongan), potongan nominal Rupiah, minimal belanja, masa berlaku WIB, dan pengurangan kuota atomik anti *race condition*.
- **Pilihan Pembayaran DP 50% / Lunas (100%) & Salin 1-Klik**: Menghitung otomatis nominal DP dan sisa pelunasan H-1, lalu redirect ke *Magic Tracking Link* `/order/{order_code}` dengan tombol **Salin Nominal**, **Salin No. Rekening** 1-klik, dan **Kirim Order & Bukti Transfer via WhatsApp**.
- **Pelacakan Publik Aman (PII Masking)**: Cari lewat Kode Order atau Nomor WA; hanya menampilkan nama depan (`Siti ***`) dan nomor tersensor (`0812****890`). Alamat jalan lengkap tidak pernah dibuka ke publik.

### 3. Dashboard Admin "Mama-Friendly" & Mini CMS (`/admin`)
- **Collapsible Left Sidebar** dengan ikon SVG (bisa di-minimize di desktop & slide-over drawer di mobile) berisi **7 menu utama**:
  1. **Pesanan & Produksi**:
     - **6 Kartu KPI**: Uang Masuk Riil (*Net Cash = Paid - Refunded*), Sisa Piutang, Menunggu Verifikasi Transfer, Antrean Produksi Aktif, **Siap Packing & Kirim**, dan **Pesanan Selesai**.
     - **Filter Periode Tanggal** (default **30 Hari Terakhir** agar query tetap ringan; mendukung `7d`, `90d`, `Hari Ini`, `Pilih Tanggal` custom range, dan `Semua Waktu`).
     - Aksi 1-klik: Konfirmasi DP 50%/Lunas, update tahap produksi, Tagih Pelunasan via WA, Tandai Lunas, **Edit Order** (ubah jadwal/metode/alamat/catatan), **Slip Packing** siap cetak, Batalkan Pesanan (*Refund* / *DP Hangus*), `+ Tambah Order Manual`, dan **Export CSV** anti *CSV Formula Injection*.
  2. **Jadwal Baking (Kitchen Sheet)**: Rekap otomatis total kue/varian yang harus dipanggang berdasarkan tanggal ambil/kirim (`Hari Ini`, `Besok`, `3 Hari`, `7 Hari`, atau pilih tanggal), lengkap dengan tombol **Cetak Kitchen Sheet** dan **Cetak Slip Packing** per pesanan (`/admin/orders/{code}/packing-slip`).
  3. **Katalog & Kategori (Mini CMS)**: Kelola kategori (tambah/ubah nama/hapus) serta tambah/edit/nonaktifkan/hapus produk lengkap dengan **varian & harga**, **info alergen**, **upload foto** (JPG/PNG/WebP dengan **kompresi otomatis di browser** + *auto-cleanup* foto lama agar DB Neon tetap hemat). Pagination **9 produk/halaman** (grid 3×3) di atas & bawah.
  4. **Promo & Diskon**: CRUD kode voucher, status aktif/kedaluwarsa/kuota habis, dan toggle tampil di etalase.
  5. **Data Pelanggan & Riwayat Order (CRM)**: Pelanggan dari checkout website maupun order manual otomatis tersimpan (disatukan berdasarkan nomor WA `08...`/`628...`), bisa tambah/edit pelanggan manual, lihat **Riwayat Order** lengkap, chat WA, dan `+ Buat Order` langsung terisi otomatis.
  6. **Ulasan Pelanggan**: Moderasi ulasan baru (*Menunggu Persetujuan* → *Setujui & Tampilkan di Web*, *Sembunyikan*, *Hapus*, atau tambah testimoni manual dari WA/IG).
  7. **Pengaturan & PIN**: Ganti PIN login Admin (dienkripsi **PBKDF2-HMAC-SHA256** di database), ubah teks banner Pre-Order halaman utama, serta atur **Kuota PO Harian & Tanggal Libur Dapur**.
- **UX Aman**: Pagination atas & bawah (**10 data/halaman** untuk tabel/daftar, **9 produk/halaman** untuk katalog) serta **Pop-up Konfirmasi Merah** (*tidak bisa di-undo*) untuk setiap aksi hapus, nonaktifkan, edit, pembatalan, dan ganti PIN.

---

## Arsitektur Proyek (Layered Modular Monolith)

Aplikasi dibangun sebagai **Layered Modular Monolith**: satu aplikasi FastAPI yang mudah di-deploy, tetapi setiap tanggung jawab dipisahkan ke paket-paket kecil per domain agar mudah dipelajari, ditelusuri saat debugging, dan diuji secara terisolasi.

```text
cinnamon-cookies-web/
├── api/
│   └── index.py                      # Entrypoint ASGI untuk Vercel Serverless
├── app/
│   ├── main.py                       # Perakitan FastAPI app, middleware, static, & registrasi router
│   ├── config.py                     # Pembacaan environment variables (.env.local / .env)
│   ├── database.py                   # SQLAlchemy engine (NullPool), upgrade kolom aman, init_db()
│   ├── web.py                        # Instance Jinja2Templates, pesan flash, helper redirect admin
│   ├── seed.py                       # Seeder idempoten (kategori, produk, order, pelanggan, ulasan, promo)
│   ├── models/                       # ORM SQLAlchemy per domain (1 file = 1 tanggung jawab)
│   │   ├── constants.py              # Konstanta domain & helper utcnow_naive()
│   │   ├── catalog.py                # Category, Product, MediaAsset
│   │   ├── customer.py               # Customer
│   │   ├── order.py                  # Order, OrderItem
│   │   ├── promo.py                  # Promo
│   │   ├── review.py                 # Review
│   │   ├── auth.py                   # LoginAttempt
│   │   └── setting.py                # AppSetting
│   ├── schemas/                      # Validasi input Pydantic v2 (extra="forbid")
│   │   ├── common.py                 # Timezone WIB & normalisasi telepon
│   │   ├── order.py                  # GuestOrderCreate, OrderItemInput
│   │   ├── promo.py                  # PromoValidateRequest
│   │   └── review.py                 # PublicReviewCreate
│   ├── security/                     # Modul keamanan OWASP terpisah per fungsi
│   │   ├── pin.py                    # PBKDF2-HMAC-SHA256 hash/verify PIN & app_settings
│   │   ├── session.py                # Cookie sesi bertanda tangan (itsdangerous) & verifikasi CSRF
│   │   ├── rate_limit.py             # Deteksi IP & rate limiting login berbasis DB
│   │   ├── sanitization.py           # Generator kode order CIN-XXXXXX, PII masking, CSV safety
│   │   └── headers.py                # SecurityHeadersMiddleware (nosniff, DENY, Referrer-Policy)
│   ├── services/                     # Logika bisnis inti (terpisah dari HTTP/Router)
│   │   ├── pagination.py             # Helper SQL COUNT + LIMIT/OFFSET & PaginationMeta
│   │   ├── date_filter.py            # Parser periode tanggal WIB -> batas UTC (default 30 hari)
│   │   ├── order_service.py          # Harga & varian server-side, 6 KPI, & view model order
│   │   ├── production_service.py     # Rekap Jadwal Baking (Kitchen Sheet) per tanggal kirim
│   │   ├── schedule_service.py       # Kuota PO harian & tanggal libur dapur (blackout dates)
│   │   ├── promo_service.py          # Validasi promo, atomic SQL quota claim, & release kuota
│   │   ├── customer_service.py       # Agregasi riwayat order & total belanja pelanggan
│   │   └── media_service.py          # Validasi magic-bytes foto + auto-cleanup aset orphan
│   ├── routers/                      # Endpoint HTTP tipis per fitur (Controller)
│   │   ├── storefront.py             # GET /, GET /media/{id}, POST /api/reviews, POST /api/promos/validate
│   │   ├── orders.py                 # POST /api/orders, GET /cek-pesanan, GET /order/{order_code}
│   │   ├── admin_auth.py             # GET/POST /admin/login, POST /admin/logout
│   │   ├── admin_dashboard.py        # GET /admin (dispatch semua section + filter + pagination)
│   │   ├── admin_orders.py           # Konfirmasi bayar, tahap produksi, batal/refund, manual order, CSV
│   │   ├── admin_catalog.py          # CRUD Kategori & Produk + upload foto
│   │   ├── admin_promos.py           # CRUD Promo & Diskon
│   │   ├── admin_customers.py        # CRUD Data Pelanggan
│   │   ├── admin_reviews.py          # Moderasi Ulasan
│   │   └── admin_settings.py         # Ganti PIN Admin & pengaturan banner toko
│   └── utils/                        # Helper non-bisnis (format & template teks)
│       ├── formatting.py             # Format Rupiah, tanggal ID, waktu WIB, normalisasi WA
│       ├── status_meta.py            # Label badge status & langkah tracking
│       ├── whatsapp.py               # Builder URL deep-link pesan WhatsApp
│       ├── media.py                  # Deteksi magic-bytes gambar & validasi URL aman
│       └── customer.py               # Helper upsert_customer()
├── templates/
│   ├── base.html, index.html, order_detail.html, cek_pesanan.html, admin_login.html
│   ├── admin_dashboard.html          # Shell sidebar collapsible + top bar
│   └── admin/                        # Partial template per section, pagination, filter, & modal
├── static/                           # CSS kustom & foto starter
├── alembic/                          # Migrasi skema database terstruktur (Neon direct URL)
├── alembic.ini
└── tests/                            # Modular pytest suite per domain (17 tests)
    ├── conftest.py                   # Setup SQLite terisolasi & helper login/CSRF
    ├── test_storefront_and_security.py
    ├── test_orders_and_kpis.py
    ├── test_production_and_edit_order.py
    ├── test_variants_schedule_and_hardening.py
    ├── test_admin_cms_catalog.py
    ├── test_admin_customers.py
    ├── test_admin_reviews.py
    ├── test_promos.py
    └── test_admin_settings_and_auth.py
```

---

## Panduan Alur Backend (Untuk Junior Developer & Pembelajar)

Bagian ini menjelaskan bagaimana sebuah request mengalir dari browser sampai ke database dan kembali lagi ke layar pengguna.

### 1. Siklus Hidup Request di FastAPI (Request Lifecycle)

```mermaid
flowchart LR
    Browser["Browser / HP Pengguna"] --> Middleware1["SecurityHeadersMiddleware<br/>(app/security/headers.py)"]
    Middleware1 --> Middleware2["ensure_initialized_middleware<br/>(init_db() saat cold start)"]
    Middleware2 --> Router["Router / Controller<br/>(app/routers/*.py)"]
    Router --> Schema["Validasi Input<br/>(app/schemas/*.py)"]
    Schema --> Service["Logika Bisnis<br/>(app/services/*.py)"]
    Service --> ORM["SQLAlchemy ORM<br/>(app/models/*.py)"]
    ORM --> DB[("Neon PostgreSQL /<br/>SQLite Lokal")]
    Router --> Response["Jinja2 HTML /<br/>JSON Response"]
    Response --> Browser
```

**Aturan pemisahan layer (agar kode mudah di-trace):**
- **`routers/`** hanya bertugas menerima HTTP request, mengecek sesi/CSRF, memanggil service, lalu mengembalikan HTML/JSON/Redirect.
- **`schemas/`** menyaring input JSON dengan ketat (`extra="forbid"` menolak field liar dari client).
- **`services/`** menyimpan aturan bisnis murni (hitung harga, hitung diskon, hitung KPI, pagination, filter tanggal).
- **`models/`** hanya mendefinisikan struktur tabel & relasi database.
- **`security/`** menangani segala hal terkait keamanan (PIN hash, cookie sesi, CSRF, rate limit, sensor PII, sanitasi CSV).

---

### 2. Alur Checkout Guest + Promo + Auto-Sync Pelanggan (`POST /api/orders`)

```mermaid
sequenceDiagram
    participant U as Pembeli (Browser)
    participant R as routers/orders.py
    participant S as schemas/order.py
    participant OS as services/order_service.py
    participant PS as services/promo_service.py
    participant DB as PostgreSQL

    U->>R: POST /api/orders (product_id, qty, promo_code, data pemesan)
    R->>S: Validasi GuestOrderCreate (extra="forbid", cek WA & tanggal WIB)
    Note over R: Cek honeypot website_url.<br/>Jika terisi -> tolak 400 (bot spam)
    R->>OS: compute_authoritative_items(product_id, qty)
    OS->>DB: SELECT products WHERE id IN (...) AND is_available = TRUE
    Note over OS: Harga SELALU diambil dari DB,<br/>tidak pernah dari browser!
    opt Jika promo_code diisi
        R->>PS: evaluate_promo(code, subtotal)
        PS->>DB: Cek aktif, tanggal WIB, min_order, kuota
        PS-->>R: discount_amount & final_total
    end
    R->>DB: upsert_customer() -> simpan/update tabel customers (by 628...)
    R->>DB: INSERT orders & order_items + promo.used_count += 1 (1 transaksi)
    R-->>U: 201 Created { order_code, redirect_url: "/order/CIN-XXXXXX" }
```

**Kenapa didesain seperti ini?**
1. **Anti-Manipulasi Harga**: Meskipun seseorang mengubah angka harga di Inspect Element browser, endpoint hanya menerima `product_id` dan `quantity` (`1..100`). Server selalu menghitung `subtotal`, `discount_amount`, `total_amount`, dan `DP 50%` dari database.
2. **Auto-Sync CRM**: Nomor telepon seperti `0812-3456-7890` dan `+6281234567890` dinormalisasi menjadi `6281234567890` di kolom `customers.phone_normalized`, sehingga repeat order dari orang yang sama otomatis terhubung ke 1 profil pelanggan beserta seluruh riwayat pesanannya.
3. **Pembatalan Mengembalikan Kuota Promo**: Jika Admin membatalkan order yang memakai promo, `release_promo_usage()` di `app/services/promo_service.py` otomatis mengurangi `used_count` agar kuota bisa dipakai pembeli lain.

---

### 3. Alur Login Admin, CSRF & Ganti PIN (`app/security/`)

```mermaid
flowchart TD
    Login["POST /admin/login (PIN)"] --> RL{"is_login_rate_limited()<br/>(>= 5 gagal / 15 mnt?)"}
    RL -- Ya --> Block["HTTP 429 Terkunci Sementara"]
    RL -- Tidak --> CheckPIN{"verify_admin_pin(pin, db)<br/>Cek hash PBKDF2 di DB,<br/>fallback ke env ADMIN_PIN"}
    CheckPIN -- Salah --> Record["record_failed_login()<br/>HTTP 401"]
    CheckPIN -- Benar --> Cookie["create_admin_session_token()<br/>Signed HttpOnly Cookie (12 jam)<br/>+ CSRF token unik per sesi"]
    Cookie --> Admin["Akses /admin"]
    Admin --> PostAction["Setiap POST /admin/*"]
    PostAction --> CSRF{"verify_csrf_token()<br/>(timing-safe)"}
    CSRF -- Gagal --> Reject["Redirect ?msg=csrf_error"]
    CSRF -- Valid --> Execute["Eksekusi Perubahan ke DB"]
```

- **Ganti PIN (`POST /admin/settings/pin`)**: PIN baru tidak pernah disimpan dalam bentuk teks polos. `app/security/pin.py` menambahkan *random 16-byte salt* dan melakukan hashing **PBKDF2-HMAC-SHA256 (260.000 iterasi)** sebelum menyimpannya di tabel `app_settings`.
- Saat login berikutnya, `verify_admin_pin()` otomatis membaca hash dari database; jika Admin belum pernah mengganti PIN lewat dashboard, sistem memakai fallback `ADMIN_PIN` dari environment variable.

---

### 4. Alur Upload Foto Produk (Serverless-Safe di Vercel)

Filesystem di Vercel Serverless bersifat *read-only* (dan `/tmp` akan terhapus saat cold start). Oleh karena itu:
1. Admin memilih foto di form `Katalog & Kategori` (`multipart/form-data`).
2. `app/services/media_service.py` membatasi ukuran maksimal **3 MB** dan memeriksa **magic bytes** file secara langsung (hanya mengizinkan header biner JPEG, PNG, dan WebP — file SVG/HTML/JS otomatis ditolak untuk mencegah XSS).
3. Binary gambar disimpan ke tabel `media_assets` di Neon PostgreSQL, lalu `product.image_url` diisi `/media/{asset_id}`.
4. Saat browser meminta `/media/{asset_id}`, `app/routers/storefront.py` menyajikannya dengan `Content-Type` valid dan header `Cache-Control: public, max-age=31536000, immutable` agar langsung di-cache oleh CDN/browser.

---

### 5. Alur Filter Periode 30 Hari & Pagination Ringan (`GET /admin`)

1. `app/services/date_filter.py` membaca parameter `period` (default `30d` = **30 Hari Terakhir**), lalu mengonversi rentang tanggal **WIB (UTC+7)** menjadi batas timestamp UTC untuk klausa SQL `WHERE created_at >= :start AND created_at <= :end`.
2. `app/services/pagination.py` menerapkan `COUNT(*)` dan `OFFSET / LIMIT` (10 data/halaman untuk Pesanan, Promo, Pelanggan, Ulasan; 9 produk/halaman untuk Katalog) sehingga halaman Admin tetap cepat meskipun transaksi sudah ribuan.

---

## Cara Menjalankan di Lokal

### 1. Buat Virtual Environment & Install Dependensi

**Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest httpx
```

**Git Bash (Windows):**
```bash
python -m venv .venv
source .venv/Scripts/activate
pip install -r requirements.txt pytest httpx
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt pytest httpx
```

### 2. Siapkan Environment Variables (Opsional untuk Lokal)
Salin `.env.example` menjadi `.env` jika ingin menghubungkan ke Neon PostgreSQL. Jika dibiarkan kosong, aplikasi otomatis menggunakan SQLite lokal (`local_dev.db`) dan langsung mengisi data contoh secara otomatis (idempoten).

### 3. Jalankan Server Lokal
```bash
uvicorn api.index:app --reload --port 8000
```
- **Storefront**: `http://127.0.0.1:8000`
- **Cek Pesanan**: `http://127.0.0.1:8000/cek-pesanan`
- **Dashboard Admin**: `http://127.0.0.1:8000/admin` *(PIN default lokal: `1234`)*

### 4. Jalankan Verifikasi Build & Unit Test Modular
```bash
python -m compileall -q api app tests
pytest -v
```

---

## Cara Deploy ke Vercel + Neon PostgreSQL

1. **Buat Database di [Neon.tech](https://neon.tech)** (pilih region `ap-southeast-1` Singapore).
   - Salin **Pooled Connection String** (`DATABASE_URL`, mengandung `-pooler` & `?sslmode=require`) untuk trafik aplikasi.
   - Salin **Direct / Unpooled Connection String** (`DATABASE_URL_UNPOOLED`, tanpa `-pooler`) untuk DDL & migrasi skema otomatis.
2. **Push ke GitHub & Impor ke [Vercel](https://vercel.com)**: Vercel otomatis mendeteksi `vercel.json` dan menjalankan FastAPI via `api/index.py`.
3. **Atur Environment Variables di Vercel Project Settings**:
   - `DATABASE_URL` = Pooled connection string Neon
   - `DATABASE_URL_UNPOOLED` = Direct connection string Neon
   - `ENV` = `production` *(menonaktifkan `/docs`, `/redoc`, `/openapi.json` & mengaktifkan cookie `Secure`)*
   - `BASE_URL` = `https://domain-anda.vercel.app` *(tanpa `/` di akhir)*
   - `ADMIN_PIN` = PIN awal dapur Anda *(dapat diganti kapan saja lewat menu **Pengaturan & PIN** di Dashboard Admin)*
   - `SECRET_KEY` = String acak minimal 32 karakter (`python -c "import secrets; print(secrets.token_urlsafe(32))"`)
   - `ADMIN_WA_NUMBER` = Nomor WA Admin format `628...`
   - `BANK_INFO` = Info rekening BCA/BRI/QRIS *(pisahkan baris dengan `|`)*
4. **Deploy!** Saat request pertama masuk, `init_db()` otomatis membuat tabel baru, menerapkan migrasi kolom secara aman, dan mengisi data starter jika tabel masih kosong.
