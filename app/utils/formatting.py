"""Indonesian currency, date/time, URL, and product serialization helpers."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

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


def parse_bank_entries() -> List[Dict[str, Optional[str]]]:
    """Parse BANK_INFO lines and extract copyable account number (8+ consecutive digits) if present."""
    entries: List[Dict[str, Optional[str]]] = []
    for line in parse_bank_lines():
        match = re.search(r"\b(\d{8,20})\b", line)
        entries.append({"text": line, "account_number": match.group(1) if match else None})
    return entries


def parse_product_variants(raw_json: Optional[str]) -> List[Dict[str, Any]]:
    """Safely parse Product.variants_json into normalized [{label, price}] dicts."""
    if not raw_json or not raw_json.strip():
        return []
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError):
        return []
    if not isinstance(parsed, list):
        return []

    variants: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in parsed:
        if not isinstance(item, dict):
            continue
        label = " ".join(str(item.get("label", "")).strip().split())[:80]
        try:
            price = int(item.get("price", 0))
        except (ValueError, TypeError):
            continue
        if len(label) < 1 or price < 1000 or label.lower() in seen:
            continue
        seen.add(label.lower())
        variants.append({"label": label, "price": price})
    return variants


def serialize_product_variants(labels: List[str], prices: List[str]) -> Optional[str]:
    """Build sanitized JSON string from admin product variant form inputs."""
    variants: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for raw_label, raw_price in zip(labels, prices):
        label = " ".join((raw_label or "").strip().split())[:80]
        digits = re.sub(r"\D", "", raw_price or "")
        if not label or not digits:
            continue
        price = int(digits)
        if price < 1000 or label.lower() in seen:
            continue
        seen.add(label.lower())
        variants.append({"label": label, "price": price})
    return json.dumps(variants, ensure_ascii=False) if variants else None


def build_product_dict(product: Any) -> Dict[str, Any]:
    """Serialize Product ORM object to clean JSON-safe dict for Alpine.js catalog."""
    variants = parse_product_variants(getattr(product, "variants_json", None))
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "description": product.description,
        "weight_info": product.weight_info,
        "price": product.price,
        "image_url": product.image_url,
        "allergens": getattr(product, "allergens", None) or "",
        "variants": variants,
        "is_available": product.is_available,
    }
