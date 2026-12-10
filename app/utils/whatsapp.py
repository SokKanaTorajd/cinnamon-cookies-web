"""WhatsApp deep-link builders for guest checkout & admin customer notifications."""

from __future__ import annotations

from urllib.parse import quote

from app.config import settings
from app.models.order import Order
from app.utils.formatting import format_rupiah, format_tanggal_id, normalize_wa_number
from app.utils.status_meta import (
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    expected_initial_transfer,
)


def build_guest_checkout_wa_url(order: Order, base_url: str) -> str:
    """Build WhatsApp link for guest to send order summary & payment proof to Admin."""
    tracking_link = f"{base_url}/order/{order.order_code}"
    items_lines = "\n".join(
        f"- {item.product_name} x{item.quantity} ({format_rupiah(item.subtotal)})"
        for item in order.items
    )
    pilihan_bayar = "DP 50%" if order.payment_option == "DP_50" else "Bayar Lunas (100%)"
    nominal_transfer = expected_initial_transfer(order)

    discount_line = ""
    if getattr(order, "discount_amount", 0) and order.discount_amount > 0:
        promo_tag = f" ({order.promo_code})" if getattr(order, "promo_code", None) else ""
        discount_line = (
            f"*Subtotal:* {format_rupiah(order.subtotal_amount or (order.total_amount + order.discount_amount))}\n"
            f"*Diskon Promo{promo_tag}:* -{format_rupiah(order.discount_amount)}\n"
        )

    message = (
        f"Halo Admin Cinnamon Cookies & Pastry! 🍪\n"
        f"Saya ingin konfirmasi pesanan & mengirim bukti transfer:\n\n"
        f"*Kode Order:* {order.order_code}\n"
        f"*Nama:* {order.customer_name}\n"
        f"*Tanggal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n"
        f"*Metode:* {order.delivery_method}\n\n"
        f"*Daftar Pesanan:*\n{items_lines}\n\n"
        f"{discount_line}"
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
    """Build status update WhatsApp message; invites customer to leave a verified review when Lunas/Selesai."""
    customer_wa = normalize_wa_number(order.customer_phone)
    tracking_link = f"{base_url}/order/{order.order_code}"
    review_link = f"{base_url}/?tulis_ulasan=1&order={order.order_code}#ulasan"
    prod_label = PRODUCTION_STATUS_META.get(order.production_status, {}).get(
        "label", order.production_status
    )
    pay_label = PAYMENT_STATUS_META.get(order.payment_status, {}).get(
        "label", order.payment_status
    )

    if order.production_status == "SELESAI":
        message = (
            f"Halo Kak {order.customer_name},\n"
            f"Terima kasih banyak sudah memesan di *Cinnamon Cookies & Pastry*!\n\n"
            f"*Kode Order:* {order.order_code}\n"
            f"*Status Produksi:* {prod_label}\n"
            f"*Status Pembayaran:* {pay_label}\n"
            f"*Jadwal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n\n"
            f"Semoga kue homemade kami cocok dan disukai keluarga.\n"
            f"Jika berkenan, Kakak bisa berbagi ulasan singkat lewat link berikut ya:\n"
            f"{review_link}\n\n"
            f"Detail & bukti pesanan:\n{tracking_link}\n\n"
            f"Sampai jumpa di Pre-Order berikutnya!"
        )
    elif order.payment_status == "LUNAS":
        message = (
            f"Halo Kak {order.customer_name},\n"
            f"Update terbaru pesanan Kakak di *Cinnamon Cookies & Pastry*:\n\n"
            f"*Kode Order:* {order.order_code}\n"
            f"*Status Produksi:* {prod_label}\n"
            f"*Status Pembayaran:* {pay_label}\n"
            f"*Jadwal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n\n"
            f"Pantau progres pesanan kapan saja di link berikut:\n{tracking_link}\n\n"
            f"Setelah kue dinikmati, Kakak juga bisa berbagi ulasan di sini ya:\n{review_link}\n\n"
            f"Terima kasih sudah memesan homemade cookies kami!"
        )
    else:
        message = (
            f"Halo Kak {order.customer_name},\n"
            f"Update terbaru pesanan Kakak di *Cinnamon Cookies & Pastry*:\n\n"
            f"*Kode Order:* {order.order_code}\n"
            f"*Status Produksi:* {prod_label}\n"
            f"*Status Pembayaran:* {pay_label}\n"
            f"*Jadwal Ambil/Kirim:* {format_tanggal_id(order.delivery_date, with_day=True)}\n\n"
            f"Pantau progres pesanan kapan saja di link berikut:\n{tracking_link}\n\n"
            f"Terima kasih sudah memesan homemade cookies kami!"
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
