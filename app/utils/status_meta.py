"""Bahasa Indonesia order/payment status metadata, tracking steps, and state helpers."""

from __future__ import annotations

from datetime import timedelta
from typing import Dict, List

from app.models.constants import utcnow_naive
from app.models.order import Order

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
