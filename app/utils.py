"""Formatting helpers, Bahasa Indonesia status metadata, and WhatsApp message builders."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List
from urllib.parse import quote

from app.config import settings
from app.models import Order, utcnow_naive

INDONESIAN_MONTHS = (
    "",
    "Januari",
    "Februari",
    "Maret",
    "April",
    "Mei",
    "Juni",
    "Juli",
    "Agustus",
    "September",
    "Oktober",
    "November",
    "Desember",
)

INDONESIAN_DAYS = (
    "Senin",
    "Selasa",
    "Rabu",
    "Kamis",
    "Jumat",
    "Sabtu",
    "Minggu",
)

# Status display metadata with brand-consistent badge styles
# Amber (Menunggu / Proses), Blue (DP 50% Masuk), Sage Green (Lunas / Selesai), Red (Dibatalkan / DP Hangus)
PAYMENT_STATUS_META: Dict[str, Dict[str, str]] = {
    "MENUNGGU_BAYAR": {
        "label": "Menunggu Pembayaran",
        "badge": "bg-amber-100 text-amber-900 border-amber-300",
        "dot": "bg-amber-500",
    },
    "DP_TERKONFIRMASI": {
        "label": "DP 50% Masuk",
        "badge": "bg-sky-100 text-sky-900 border-sky-300",
        "dot": "bg-sky-500",
    },
    "LUNAS": {
        "label": "Lunas",
        "badge": "bg-emerald-100 text-emerald-900 border-emerald-300",
        "dot": "bg-emerald-600",
    },
    "REFUNDED": {
        "label": "Sudah Di-Refund",
        "badge": "bg-rose-100 text-rose-900 border-rose-300",
        "dot": "bg-rose-500",
    },
    "DP_HANGUS": {
        "label": "DP Hangus",
        "badge": "bg-red-100 text-red-900 border-red-300",
        "dot": "bg-red-600",
    },
}

PRODUCTION_STATUS_META: Dict[str, Dict[str, str]] = {
    "MENUNGGU_KONFIRMASI": {
        "label": "Menunggu Konfirmasi",
        "short": "Menunggu Konfirmasi",
        "badge": "bg-amber-100 text-amber-900 border-amber-300",
        "step_index": "0",
    },
    "ANTRIAN_BAKING": {
        "label": "Antrean Baking",
        "short": "Antrean Baking",
        "badge": "bg-amber-100 text-amber-900 border-amber-300",
        "step_index": "1",
    },
    "PROSES_BAKING": {
        "label": "Sedang Dipanggang",
        "short": "Proses Baking",
        "badge": "bg-amber-100 text-amber-900 border-amber-300",
        "step_index": "2",
    },
    "PACKING_QC": {
        "label": "Packing & QC",
        "short": "Packing & QC",
        "badge": "bg-amber-100 text-amber-900 border-amber-300",
        "step_index": "3",
    },
    "SIAP_KIRIM": {
        "label": "Siap Diambil / Dikirim",
        "short": "Siap Kirim",
        "badge": "bg-sky-100 text-sky-900 border-sky-300",
        "step_index": "4",
    },
    "SELESAI": {
        "label": "Selesai",
        "short": "Selesai",
        "badge": "bg-emerald-100 text-emerald-900 border-emerald-300",
        "step_index": "5",
    },
    "DIBATALKAN": {
        "label": "Dibatalkan",
        "short": "Dibatalkan",
        "badge": "bg-red-100 text-red-900 border-red-300",
        "step_index": "-1",
    },
}

TRACKING_STEPS: List[Dict[str, str]] = [
    {
        "key": "MENUNGGU_KONFIRMASI",
        "title": "Menunggu Pembayaran",
        "desc": "Pesanan tercatat, menunggu konfirmasi transfer DP / Lunas.",
    },
    {
        "key": "ANTRIAN_BAKING",
        "title": "Antrean Baking",
        "desc": "Pembayaran diterima! Pesanan sudah masuk jadwal dapur kami.",
    },
    {
        "key": "PROSES_BAKING",
        "title": "Sedang Dipanggang",
        "desc": "Kue sedang dibuat & dipanggang segar dengan bahan premium.",
    },
    {
        "key": "PACKING_QC",
        "title": "Packing & QC",
        "desc": "Pengecekan kualitas rasa, kerenyahan, dan pengemasan rapi.",
    },
    {
        "key": "SIAP_KIRIM",
        "title": "Siap Diambil / Dikirim",
        "desc": "Pesanan sudah siap dijemput atau dikirim sesuai metode pilihan.",
    },
    {
        "key": "SELESAI",
        "title": "Selesai",
        "desc": "Pesanan diterima dengan selamat. Selamat menikmati!",
    },
]

NEXT_STAGE_MAP: Dict[str, Dict[str, str]] = {
    "ANTRIAN_BAKING": {"next": "PROSES_BAKING", "button": "Mulai Baking"},
    "PROSES_BAKING": {"next": "PACKING_QC", "button": "Packing & QC"},
    "PACKING_QC": {"next": "SIAP_KIRIM", "button": "Siap Kirim"},
    "SIAP_KIRIM": {"next": "SELESAI", "button": "Tandai Selesai"},
}


def format_rupiah(amount: int | float | None) -> str:
    """Format integer IDR currency nicely (e.g. 125000 -> 'Rp 125.000')."""
    if amount is None:
        return "Rp 0"
    val = int(round(amount))
    sign = "-" if val < 0 else ""
    formatted = f"{abs(val):,}".replace(",", ".")
    return f"{sign}Rp {formatted}"


def format_tanggal_id(value: date | datetime | None, with_day: bool = False) -> str:
    """Format a date/datetime in warm Bahasa Indonesia."""
    if value is None:
        return "-"
    d = value.date() if isinstance(value, datetime) else value
    base = f"{d.day} {INDONESIAN_MONTHS[d.month]} {d.year}"
    if with_day:
        return f"{INDONESIAN_DAYS[d.weekday()]}, {base}"
    return base


def format_datetime_wib(value: datetime | None) -> str:
    """Convert naive UTC datetime to WIB (+7) human-readable Indonesian timestamp."""
    if value is None:
        return "-"
    wib_dt = value + timedelta(hours=7)
    return f"{wib_dt.day} {INDONESIAN_MONTHS[wib_dt.month]} {wib_dt.year}, {wib_dt.strftime('%H:%M')} WIB"


def normalize_wa_number(phone: str) -> str:
    """Normalize Indonesian phone string to international 628... format for wa.me links."""
    digits = re.sub(r"\D", "", phone or "")
    if not digits:
        return settings.ADMIN_WA_NUMBER
    if digits.startswith("0"):
        return "62" + digits[1:]
    if digits.startswith("62"):
        return digits
    if digits.startswith("8"):
        return "62" + digits
    return digits


def get_base_url(request_base_url: str) -> str:
    """Return configured BASE_URL or derive cleanly from current request."""
    if settings.BASE_URL:
        return settings.BASE_URL.rstrip("/")
    return request_base_url.rstrip("/")


def is_unpaid_over_24h(order: Order) -> bool:
    """Return True if an active order is still unpaid more than 24 hours after creation."""
    if order.payment_status != "MENUNGGU_BAYAR" or order.production_status == "DIBATALKAN":
        return False
    return (utcnow_naive() - order.created_at) > timedelta(hours=24)


def expected_initial_transfer(order: Order) -> int:
    """Return expected initial transfer amount based on payment_option ('DP_50' or 'FULL')."""
    if order.payment_option == "DP_50":
        return order.total_amount // 2
    return order.total_amount


def build_guest_checkout_wa_url(order: Order, base_url: str) -> str:
    """Build WhatsApp link for guest to send order summary & payment proof to Admin."""
    tracking_link = f"{base_url}/order/{order.order_code}"
    items_lines = "\n".join(
        f"- {item.product_name} x{item.quantity} ({format_rupiah(item.subtotal)})"
        for item in order.items
    )
    pilihan_bayar = "DP 50%" if order.payment_option == "DP_50" else "Bayar Lunas (100%)"
    nominal_transfer = expected_initial_transfer(order)

    message = (
        f"Halo Admin Cinnamon Cookies & Pastry! 🍪\n"
        f"Saya ingin konfirmasi pesanan & mengirim bukti transfer:\n\n"
        f"*Kode Order:* {order.order_code}\n"
        f"*Nama:* {order.customer_name}\n"
        f"*Tanggal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n"
        f"*Metode:* {order.delivery_method}\n\n"
        f"*Daftar Pesanan:*\n{items_lines}\n\n"
        f"*Total Pesanan:* {format_rupiah(order.total_amount)}\n"
        f"*Pilihan Pembayaran:* {pilihan_bayar}\n"
        f"*Nominal Transfer Sekarang:* {format_rupiah(nominal_transfer)}\n"
    )
    if order.payment_option == "DP_50":
        sisa_dp = order.total_amount - nominal_transfer
        message += f"*Sisa Pelunasan (H-1):* {format_rupiah(sisa_dp)}\n"
    if order.notes:
        message += f"*Catatan:* {order.notes}\n"

    message += (
        f"\n*Link Pantau Pesanan:*\n{tracking_link}\n\n"
        f"Berikut saya lampirkan foto bukti transfernya ya Kak. Terima kasih! 🙏"
    )
    return f"https://wa.me/{settings.ADMIN_WA_NUMBER}?text={quote(message)}"


def build_guest_change_cancel_wa_url(order: Order) -> str:
    """Build WhatsApp link for guest requesting order modification or cancellation."""
    message = (
        f"Halo Admin Cinnamon Cookies & Pastry,\n"
        f"Saya ingin menanyakan perubahan / pembatalan untuk pesanan dengan kode *{order.order_code}* "
        f"(Tanggal kirim: {format_tanggal_id(order.delivery_date)}).\n"
        f"Mohon bantuannya ya Kak, terima kasih."
    )
    return f"https://wa.me/{settings.ADMIN_WA_NUMBER}?text={quote(message)}"


def build_admin_pelunasan_wa_url(order: Order, base_url: str) -> str:
    """Build polite WhatsApp pelunasan reminder from Admin to customer with exact remaining balance."""
    customer_wa = normalize_wa_number(order.customer_phone)
    tracking_link = f"{base_url}/order/{order.order_code}"
    message = (
        f"Halo Kak {order.customer_name} 🍪✨\n"
        f"Salam hangat dari *Cinnamon Cookies & Pastry Situbondo*.\n\n"
        f"Pesanan Kakak dengan kode *{order.order_code}* untuk tanggal "
        f"{format_tanggal_id(order.delivery_date, with_day=True)} sudah kami siapkan.\n\n"
        f"*Total Pesanan:* {format_rupiah(order.total_amount)}\n"
        f"*DP 50% Sudah Masuk:* {format_rupiah(order.paid_amount)}\n"
        f"*Sisa Pelunasan:* {format_rupiah(order.remaining_amount)}\n\n"
        f"Mohon berkenan melakukan pelunasan sebesar *{format_rupiah(order.remaining_amount)}* "
        f"sebelum pengambilan/pengiriman ya Kak. Rekening transfer:\n{settings.BANK_INFO}\n\n"
        f"Cek detail pesanan di sini:\n{tracking_link}\n\n"
        f"Terima kasih banyak Kak! 🙏"
    )
    return f"https://wa.me/{customer_wa}?text={quote(message)}"


def build_admin_update_wa_url(order: Order, base_url: str) -> str:
    """Build general status update WhatsApp message from Admin to customer."""
    customer_wa = normalize_wa_number(order.customer_phone)
    tracking_link = f"{base_url}/order/{order.order_code}"
    prod_label = PRODUCTION_STATUS_META.get(order.production_status, {}).get(
        "label", order.production_status
    )
    pay_label = PAYMENT_STATUS_META.get(order.payment_status, {}).get(
        "label", order.payment_status
    )
    message = (
        f"Halo Kak {order.customer_name} 🍪\n"
        f"Update terbaru pesanan Kakak di *Cinnamon Cookies & Pastry*:\n\n"
        f"*Kode Order:* {order.order_code}\n"
        f"*Status Produksi:* {prod_label}\n"
        f"*Status Pembayaran:* {pay_label}\n"
        f"*Jadwal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n\n"
        f"Pantau progres pesanan kapan saja di link berikut:\n{tracking_link}\n\n"
        f"Terima kasih sudah memesan homemade cookies kami! 💛"
    )
    return f"https://wa.me/{customer_wa}?text={quote(message)}"


def build_admin_cancel_wa_url(order: Order, base_url: str) -> str:
    """Build polite cancellation & refund info WhatsApp message from Admin to customer."""
    customer_wa = normalize_wa_number(order.customer_phone)
    tracking_link = f"{base_url}/order/{order.order_code}"
    reason = order.cancel_reason or "Sesuai konfirmasi"

    if order.payment_status == "REFUNDED" and order.refunded_amount > 0:
        refund_note = (
            f"*Status Dana:* Refund sebesar {format_rupiah(order.refunded_amount)} "
            f"sedang/telah diproses ke rekening Kakak."
        )
    elif order.payment_status == "DP_HANGUS":
        refund_note = (
            f"*Status Dana:* Sesuai kebijakan Pre-Order, DP sebesar {format_rupiah(order.paid_amount)} "
            f"bersifat non-refundable karena pesanan sudah memasuki tahap produksi."
        )
    else:
        refund_note = "*Status Dana:* Belum ada pembayaran masuk."

    message = (
        f"Halo Kak {order.customer_name},\n"
        f"Kami dari *Cinnamon Cookies & Pastry Situbondo* menginformasikan bahwa pesanan:\n\n"
        f"*Kode Order:* {order.order_code}\n"
        f"*Status:* Dibatalkan\n"
        f"*Alasan:* {reason}\n"
        f"{refund_note}\n\n"
        f"Detail pesanan dapat dilihat di:\n{tracking_link}\n\n"
        f"Jika ada pertanyaan atau ingin memesan kembali di batch berikutnya, silakan balas pesan ini ya Kak. Terima kasih 🙏"
    )
    return f"https://wa.me/{customer_wa}?text={quote(message)}"


def parse_bank_lines() -> List[str]:
    """Split BANK_INFO by '|' for clean display."""
    return [part.strip() for part in settings.BANK_INFO.split("|") if part.strip()]


def build_product_dict(product: Any) -> Dict[str, Any]:
    """Serialize Product ORM object to clean JSON-safe dict for Alpine.js catalog."""
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "description": product.description,
        "weight_info": product.weight_info,
        "price": product.price,
        "image_url": product.image_url,
        "is_available": product.is_available,
    }
