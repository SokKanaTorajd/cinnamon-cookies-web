"""Customer upsert helper (normalizes Indonesian phone variants into unified Customer record)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.constants import utcnow_naive
from app.models.customer import Customer
from app.utils.formatting import normalize_wa_number


def upsert_customer(
    db: Session,
    *,
    name: str,
    phone: str,
    address: Optional[str] = None,
    notes: Optional[str] = None,
    source: str = "Website",
    overwrite_existing: bool = False,
) -> Customer:
    """Find customer by normalized Indonesian phone number, or create a new Customer record."""
    normalized = normalize_wa_number(phone)
    existing = db.execute(
        select(Customer).where(Customer.phone_normalized == normalized)
    ).scalar_one_or_none()

    clean_name = " ".join((name or "").strip().split())[:120] or "Pelanggan"
    clean_phone = (phone or "").strip()[:30]
    clean_addr = (address or "").strip()[:500] or None
    clean_notes = (notes or "").strip()[:500] or None

    is_pickup_placeholder = (
        clean_addr is not None
        and clean_addr.lower().startswith("ambil langsung di dapur cinnamon")
    )

    if existing is not None:
        if overwrite_existing:
            existing.name = clean_name
            if clean_phone:
                existing.phone = clean_phone
            if clean_addr is not None:
                existing.address = clean_addr
            if clean_notes is not None:
                existing.notes = clean_notes
        else:
            if clean_name and (not existing.name or existing.name == "Pelanggan"):
                existing.name = clean_name
            if clean_addr and not is_pickup_placeholder:
                existing.address = clean_addr
        existing.updated_at = utcnow_naive()
        db.flush()
        return existing

    customer = Customer(
        name=clean_name,
        phone=clean_phone or normalized,
        phone_normalized=normalized,
        address=None if is_pickup_placeholder else clean_addr,
        notes=clean_notes,
        source=source,
        created_at=utcnow_naive(),
        updated_at=utcnow_naive(),
    )
    db.add(customer)
    db.flush()
    return customer
