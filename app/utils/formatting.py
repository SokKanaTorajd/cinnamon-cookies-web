"""Indonesian currency, date/time, URL, and product serialization helpers."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List

from app.config import settings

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
