"""Shared domain constants and UTC timestamp helper for ORM models."""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow_naive() -> datetime:
    """Return current UTC datetime as naive timestamp for consistent Postgres/SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


PRODUCT_CATEGORIES = (
    "Kue Kering",
    "Cake & Brownies",
    "Donat & Pastry",
    "Hampers",
)

ORDER_CHANNELS = (
    "Website",
    "WhatsApp",
    "Instagram",
    "Shopee",
    "Offline",
)

DELIVERY_METHODS = (
    "Ambil di Tempat",
    "Kurir Lokal Situbondo",
    "Ekspedisi Luar Kota",
)

PAYMENT_OPTIONS = (
    "DP_50",
    "FULL",
)

PAYMENT_STATUSES = (
    "MENUNGGU_BAYAR",
    "DP_TERKONFIRMASI",
    "LUNAS",
    "REFUNDED",
    "DP_HANGUS",
)

PRODUCTION_STATUSES = (
    "MENUNGGU_KONFIRMASI",
    "ANTRIAN_BAKING",
    "PROSES_BAKING",
    "PACKING_QC",
    "SIAP_KIRIM",
    "SELESAI",
    "DIBATALKAN",
)
