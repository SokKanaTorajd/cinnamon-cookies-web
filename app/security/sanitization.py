"""Anti-enumeration order code generator, PII masking helpers, and CSV Formula Injection guard."""

from __future__ import annotations

import re
import secrets
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import Order

# Excludes visually confusing characters: 0, O, 1, I
SAFE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def generate_order_code(db: Session, max_retries: int = 20) -> str:
    """Generate a non-sequential, high-entropy uppercase order code (e.g. CIN-8K4M9P)."""
    for _ in range(max_retries):
        suffix = "".join(secrets.choice(SAFE_CODE_ALPHABET) for _ in range(6))
        code = f"CIN-{suffix}"
        exists = db.execute(
            select(Order.id).where(Order.order_code == code)
        ).scalar_one_or_none()
        if exists is None:
            return code
    raise RuntimeError("Gagal membuat kode pesanan unik. Silakan coba lagi.")


def mask_customer_name(full_name: str) -> str:
    """Show only the customer's first name on public tracking pages to protect PII."""
    parts = (full_name or "").strip().split()
    if not parts:
        return "Pelanggan"
    first = parts[0]
    if len(parts) == 1:
        return first
    return f"{first} ***"


def mask_phone_number(phone: str) -> str:
    """Mask middle digits of a phone number (e.g. 081234567890 -> 0812****890)."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) <= 6:
        return "****"
    return f"{digits[:4]}****{digits[-3:]}"


def sanitize_csv_cell(value: Any) -> str:
    """Prevent CSV Formula Injection (OWASP) by quoting dangerous leading characters."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in CSV_FORMULA_PREFIXES:
        return f"'{text}"
    return text
