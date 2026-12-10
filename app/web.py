"""Shared Jinja2 template engine, flash messages, and Admin HTTP helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlencode

from fastapi import Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, settings
from app.security import get_admin_session, mask_customer_name, mask_phone_number
from app.utils import (
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    format_datetime_wib,
    format_rupiah,
    format_tanggal_id,
)

FLASH_MESSAGES: Dict[str, Dict[str, str]] = {
    "payment_confirmed": {
        "tone": "success",
        "text": "Pembayaran berhasil dikonfirmasi! Pesanan otomatis masuk ke Antrean Baking.",
    },
    "stage_updated": {
        "tone": "success",
        "text": "Tahap produksi pesanan berhasil diperbarui.",
    },
    "marked_paid": {
        "tone": "success",
        "text": "Pelunasan tercatat! Status pembayaran kini Lunas.",
    },
    "order_cancelled": {
        "tone": "warning",
        "text": "Pesanan telah dibatalkan dan tercatat di tab Dibatalkan.",
    },
    "manual_created": {
        "tone": "success",
        "text": "Order manual baru berhasil disimpan & data pelanggan otomatis tercatat.",
    },
    "order_updated": {
        "tone": "success",
        "text": "Detail pesanan berhasil diperbarui.",
    },
    "schedule_updated": {
        "tone": "success",
        "text": "Kuota Pre-Order harian & tanggal libur dapur berhasil disimpan.",
    },
    "category_created": {
        "tone": "success",
        "text": "Kategori baru berhasil ditambahkan ke katalog.",
    },
    "category_renamed": {
        "tone": "success",
        "text": "Nama kategori berhasil diperbarui.",
    },
    "category_deleted": {
        "tone": "warning",
        "text": "Kategori berhasil dihapus.",
    },
    "category_duplicate": {
        "tone": "error",
        "text": "Nama kategori sudah ada. Gunakan nama kategori lain.",
    },
    "category_in_use": {
        "tone": "error",
        "text": "Kategori tidak bisa dihapus karena masih digunakan oleh produk. Pindahkan atau hapus produknya terlebih dahulu.",
    },
    "product_created": {
        "tone": "success",
        "text": "Produk baru berhasil ditambahkan dan siap tampil di etalase.",
    },
    "product_updated": {
        "tone": "success",
        "text": "Detail produk berhasil diperbarui.",
    },
    "product_toggled": {
        "tone": "success",
        "text": "Status ketersediaan produk berhasil diubah.",
    },
    "product_deleted": {
        "tone": "warning",
        "text": "Produk berhasil dihapus dari katalog.",
    },
    "invalid_image": {
        "tone": "error",
        "text": "Foto harus berformat JPG, PNG, atau WebP dengan ukuran maksimal 3 MB.",
    },
    "customer_created": {
        "tone": "success",
        "text": "Data pelanggan baru berhasil disimpan.",
    },
    "customer_updated": {
        "tone": "success",
        "text": "Data pelanggan berhasil diperbarui.",
    },
    "customer_deleted": {
        "tone": "warning",
        "text": "Data pelanggan berhasil dihapus (riwayat pesanan tetap tersimpan).",
    },
    "customer_duplicate": {
        "tone": "error",
        "text": "Nomor WhatsApp tersebut sudah terdaftar di daftar pelanggan.",
    },
    "review_approved": {
        "tone": "success",
        "text": "Ulasan disetujui dan sekarang tampil di halaman utama website!",
    },
    "review_hidden": {
        "tone": "warning",
        "text": "Ulasan disembunyikan dari halaman utama website.",
    },
    "review_created": {
        "tone": "success",
        "text": "Ulasan baru berhasil ditambahkan.",
    },
    "review_deleted": {
        "tone": "warning",
        "text": "Ulasan berhasil dihapus.",
    },
    "promo_created": {
        "tone": "success",
        "text": "Kode promo baru berhasil dibuat.",
    },
    "promo_updated": {
        "tone": "success",
        "text": "Detail promo berhasil diperbarui.",
    },
    "promo_toggled": {
        "tone": "warning",
        "text": "Status aktif promo berhasil diubah.",
    },
    "promo_deleted": {
        "tone": "warning",
        "text": "Kode promo berhasil dihapus.",
    },
    "promo_duplicate": {
        "tone": "error",
        "text": "Kode promo tersebut sudah ada. Gunakan kode promo lain.",
    },
    "promo_invalid": {
        "tone": "error",
        "text": "Kode promo tidak valid atau sudah tidak berlaku.",
    },
    "pin_updated": {
        "tone": "success",
        "text": "PIN Admin berhasil diperbarui dan tersimpan aman (terenkripsi) di database!",
    },
    "pin_wrong_current": {
        "tone": "error",
        "text": "PIN saat ini tidak cocok. Silakan periksa kembali.",
    },
    "pin_mismatch": {
        "tone": "error",
        "text": "Konfirmasi PIN baru tidak cocok atau panjang PIN harus 4–16 karakter.",
    },
    "settings_updated": {
        "tone": "success",
        "text": "Pengaturan toko berhasil disimpan.",
    },
    "invalid_action": {
        "tone": "error",
        "text": "Aksi tidak valid atau data tidak lengkap. Mohon periksa kembali input Anda.",
    },
    "csrf_error": {
        "tone": "error",
        "text": "Sesi keamanan tidak valid. Silakan muat ulang halaman dan coba lagi.",
    },
}

# Configure Jinja2 templates (auto-escaping is enabled by default for .html)
templates = Jinja2Templates(directory=str(Path(BASE_DIR) / "templates"))
templates.env.filters["rupiah"] = format_rupiah
templates.env.filters["tanggal_id"] = format_tanggal_id
templates.env.filters["datetime_wib"] = format_datetime_wib
templates.env.filters["mask_name"] = mask_customer_name
templates.env.filters["mask_phone"] = mask_phone_number
templates.env.globals["settings"] = settings
templates.env.globals["PAYMENT_STATUS_META"] = PAYMENT_STATUS_META
templates.env.globals["PRODUCTION_STATUS_META"] = PRODUCTION_STATUS_META


def require_admin_session(request: Request) -> Optional[Dict[str, Any]]:
    """Return validated admin session dict or None."""
    return get_admin_session(request)


def admin_redirect(
    *,
    tab: str = "semua",
    msg: Optional[str] = None,
    q: str = "",
    section: str = "pesanan",
    review_filter: str = "",
    period: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
) -> RedirectResponse:
    """Build clean 303 redirect back to the Admin Dashboard preserving active context."""
    params: Dict[str, str] = {}
    if section and section != "pesanan":
        params["section"] = section
    if section == "pesanan" and tab and tab != "semua":
        params["tab"] = tab
    if section == "ulasan" and review_filter and review_filter != "pending":
        params["review_filter"] = review_filter
    if period and period != "30d":
        params["period"] = period
    if period == "custom":
        if date_from:
            params["date_from"] = date_from
        if date_to:
            params["date_to"] = date_to
    if page and page > 1:
        params["page"] = str(page)
    if msg:
        params["msg"] = msg
    if q:
        params["q"] = q
    query_str = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(url=f"/admin{query_str}", status_code=status.HTTP_303_SEE_OTHER)
