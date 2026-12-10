"""Server-side promo & discount validation and calculation service."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from sqlalchemy import desc, or_, select, update
from sqlalchemy.orm import Session

from app.models import Promo
from app.schemas import today_wib
from app.utils import format_rupiah


@dataclass(frozen=True)
class PromoEvaluation:
    """Result of server-side promo code evaluation."""

    valid: bool
    promo: Optional[Promo]
    discount_amount: int
    final_total: int
    message: str


def normalize_promo_code(raw: Optional[str]) -> str:
    """Normalize promo code to uppercase alphanumeric/dash/underscore."""
    if not raw:
        return ""
    return re.sub(r"[^A-Z0-9_-]+", "", raw.strip().upper())[:40]


def evaluate_promo(db: Session, raw_code: Optional[str], subtotal_amount: int) -> PromoEvaluation:
    """Authoritatively validate a promo code against DB rules and compute exact IDR discount."""
    code = normalize_promo_code(raw_code)
    if not code:
        return PromoEvaluation(
            valid=False,
            promo=None,
            discount_amount=0,
            final_total=subtotal_amount,
            message="Masukkan kode promo terlebih dahulu.",
        )

    promo = db.execute(select(Promo).where(Promo.code == code)).scalar_one_or_none()
    if promo is None:
        return PromoEvaluation(
            valid=False,
            promo=None,
            discount_amount=0,
            final_total=subtotal_amount,
            message=f"Kode promo '{code}' tidak ditemukan.",
        )

    if not promo.is_active:
        return PromoEvaluation(
            valid=False,
            promo=promo,
            discount_amount=0,
            final_total=subtotal_amount,
            message=f"Kode promo '{code}' sedang tidak aktif.",
        )

    today = today_wib()
    if promo.starts_at is not None and today < promo.starts_at:
        return PromoEvaluation(
            valid=False,
            promo=promo,
            discount_amount=0,
            final_total=subtotal_amount,
            message=f"Kode promo '{code}' baru berlaku mulai {promo.starts_at.strftime('%d/%m/%Y')}.",
        )
    if promo.ends_at is not None and today > promo.ends_at:
        return PromoEvaluation(
            valid=False,
            promo=promo,
            discount_amount=0,
            final_total=subtotal_amount,
            message=f"Kode promo '{code}' sudah berakhir masa berlakunya.",
        )

    if promo.usage_limit is not None and promo.used_count >= promo.usage_limit:
        return PromoEvaluation(
            valid=False,
            promo=promo,
            discount_amount=0,
            final_total=subtotal_amount,
            message=f"Maaf, kuota penggunaan kode promo '{code}' sudah habis.",
        )

    if promo.min_order_amount > 0 and subtotal_amount < promo.min_order_amount:
        return PromoEvaluation(
            valid=False,
            promo=promo,
            discount_amount=0,
            final_total=subtotal_amount,
            message=(
                f"Minimal belanja {format_rupiah(promo.min_order_amount)} untuk menggunakan "
                f"kode promo '{code}'."
            ),
        )

    if promo.discount_type == "PERCENT":
        discount = (subtotal_amount * promo.discount_value) // 100
        if promo.max_discount_amount is not None and promo.max_discount_amount > 0:
            discount = min(discount, promo.max_discount_amount)
    else:
        discount = promo.discount_value

    # Never discount more than the subtotal (keep at least Rp 1.000 or Rp 0)
    discount = max(0, min(discount, subtotal_amount))
    final_total = max(0, subtotal_amount - discount)

    return PromoEvaluation(
        valid=True,
        promo=promo,
        discount_amount=discount,
        final_total=final_total,
        message=f"Promo {promo.code} berhasil dipakai! Hemat {format_rupiah(discount)}.",
    )


def get_storefront_promos(db: Session) -> List[Promo]:
    """Return currently active, non-expired, quota-available promos marked for storefront display."""
    today = today_wib()
    candidates = (
        db.execute(
            select(Promo)
            .where(Promo.is_active.is_(True), Promo.show_in_storefront.is_(True))
            .order_by(desc(Promo.created_at), desc(Promo.id))
        )
        .scalars()
        .all()
    )
    visible: List[Promo] = []
    for p in candidates:
        if p.starts_at and today < p.starts_at:
            continue
        if p.ends_at and today > p.ends_at:
            continue
        if p.usage_limit is not None and p.used_count >= p.usage_limit:
            continue
        visible.append(p)
    return visible


def get_promo_status_meta(promo: Promo) -> Dict[str, str]:
    """Return Bahasa Indonesia status label & Tailwind badge classes for Admin promo cards."""
    today = today_wib()
    if not promo.is_active:
        return {"label": "Nonaktif", "badge": "bg-stone-200 text-stone-700 border-stone-300"}
    if promo.ends_at and today > promo.ends_at:
        return {"label": "Kedaluwarsa", "badge": "bg-red-100 text-red-800 border-red-300"}
    if promo.usage_limit is not None and promo.used_count >= promo.usage_limit:
        return {"label": "Kuota Habis", "badge": "bg-amber-100 text-amber-900 border-amber-300"}
    if promo.starts_at and today < promo.starts_at:
        return {"label": "Terjadwal", "badge": "bg-sky-100 text-sky-900 border-sky-300"}
    return {"label": "Aktif", "badge": "bg-emerald-100 text-emerald-900 border-emerald-300"}


def format_promo_benefit(promo: Promo) -> str:
    """Human-readable Bahasa Indonesia summary of promo discount terms."""
    if promo.discount_type == "PERCENT":
        text = f"Diskon {promo.discount_value}%"
        if promo.max_discount_amount:
            text += f" (maks. {format_rupiah(promo.max_discount_amount)})"
    else:
        text = f"Potongan {format_rupiah(promo.discount_value)}"
    if promo.min_order_amount > 0:
        text += f" · Min. belanja {format_rupiah(promo.min_order_amount)}"
    return text


def claim_promo_usage_atomic(db: Session, promo_id: int) -> bool:
    """Atomically increment promo.used_count only if promo is still active and within usage_limit."""
    stmt = (
        update(Promo)
        .where(
            Promo.id == promo_id,
            Promo.is_active.is_(True),
            or_(Promo.usage_limit.is_(None), Promo.used_count < Promo.usage_limit),
        )
        .values(used_count=Promo.used_count + 1)
    )
    result = db.execute(stmt)
    return int(result.rowcount or 0) == 1


def release_promo_usage(db: Session, promo_code: Optional[str]) -> None:
    """Atomically decrement promo.used_count when a promo-discounted order is cancelled."""
    if not promo_code:
        return
    stmt = (
        update(Promo)
        .where(Promo.code == promo_code, Promo.used_count > 0)
        .values(used_count=Promo.used_count - 1)
    )
    db.execute(stmt)
