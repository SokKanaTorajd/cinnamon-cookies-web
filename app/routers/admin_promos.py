"""Admin Promo & Discount voucher management routes (CSRF-protected)."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Promo, utcnow_naive
from app.security import get_client_ip, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.services.promo_service import normalize_promo_code
from app.web import admin_redirect, require_admin_session

router = APIRouter(tags=["admin-promos"])


def _parse_optional_date(raw: Optional[str]) -> Optional[date]:
    if not raw or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def _parse_optional_positive_int(raw: Optional[str]) -> Optional[int]:
    if not raw or not raw.strip():
        return None
    try:
        val = int(raw.strip())
        return val if val > 0 else None
    except ValueError:
        return None


@router.post("/admin/promos/create")
def admin_create_promo(
    request: Request,
    csrf_token: str = Form(...),
    code: str = Form(...),
    title: str = Form(...),
    description: str = Form(default=""),
    discount_type: str = Form(...),
    discount_value: int = Form(...),
    min_order_amount: int = Form(default=0),
    max_discount_amount: Optional[str] = Form(default=None),
    usage_limit: Optional[str] = Form(default=None),
    starts_at: Optional[str] = Form(default=None),
    ends_at: Optional[str] = Form(default=None),
    is_active: Optional[str] = Form(default="1"),
    show_in_storefront: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
):
    """Create a new promo voucher (percent or fixed IDR discount)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="promo", msg="csrf_error")

    norm_code = normalize_promo_code(code)
    clean_title = " ".join(title.strip().split())[:120]
    if len(norm_code) < 3 or len(clean_title) < 2 or discount_type not in ("PERCENT", "FIXED"):
        return admin_redirect(section="promo", msg="invalid_action")
    if discount_type == "PERCENT" and (discount_value < 1 or discount_value > 90):
        return admin_redirect(section="promo", msg="invalid_action")
    if discount_type == "FIXED" and discount_value < 1000:
        return admin_redirect(section="promo", msg="invalid_action")
    if min_order_amount < 0:
        return admin_redirect(section="promo", msg="invalid_action")

    existing = db.execute(select(Promo).where(Promo.code == norm_code)).scalar_one_or_none()
    if existing is not None:
        return admin_redirect(section="promo", msg="promo_duplicate")

    parsed_start = _parse_optional_date(starts_at)
    parsed_end = _parse_optional_date(ends_at)
    if parsed_start and parsed_end and parsed_end < parsed_start:
        return admin_redirect(section="promo", msg="invalid_action")

    promo = Promo(
        code=norm_code,
        title=clean_title,
        description=description.strip()[:500] or None,
        discount_type=discount_type,
        discount_value=int(discount_value),
        min_order_amount=int(min_order_amount),
        max_discount_amount=(
            _parse_optional_positive_int(max_discount_amount)
            if discount_type == "PERCENT"
            else None
        ),
        usage_limit=_parse_optional_positive_int(usage_limit),
        used_count=0,
        starts_at=parsed_start,
        ends_at=parsed_end,
        is_active=(is_active in ("1", "true", "on", "yes")),
        show_in_storefront=(show_in_storefront in ("1", "true", "on", "yes")),
        created_at=utcnow_naive(),
    )
    db.add(promo)
    record_audit_log(
        db, category="PROMO", action="PROMO_CREATED", entity_ref=norm_code,
        message=f"Kode promo '{norm_code}' ({clean_title}) dibuat.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="promo", msg="promo_created")


@router.post("/admin/promos/{promo_id}/update")
def admin_update_promo(
    promo_id: int,
    request: Request,
    csrf_token: str = Form(...),
    code: str = Form(...),
    title: str = Form(...),
    description: str = Form(default=""),
    discount_type: str = Form(...),
    discount_value: int = Form(...),
    min_order_amount: int = Form(default=0),
    max_discount_amount: Optional[str] = Form(default=None),
    usage_limit: Optional[str] = Form(default=None),
    starts_at: Optional[str] = Form(default=None),
    ends_at: Optional[str] = Form(default=None),
    is_active: Optional[str] = Form(default=None),
    show_in_storefront: Optional[str] = Form(default=None),
    db: Session = Depends(get_db),
):
    """Edit an existing promo voucher."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="promo", msg="csrf_error")

    promo = db.execute(select(Promo).where(Promo.id == promo_id)).scalar_one_or_none()
    if promo is None:
        return admin_redirect(section="promo", msg="invalid_action")

    norm_code = normalize_promo_code(code)
    clean_title = " ".join(title.strip().split())[:120]
    if len(norm_code) < 3 or len(clean_title) < 2 or discount_type not in ("PERCENT", "FIXED"):
        return admin_redirect(section="promo", msg="invalid_action")
    if discount_type == "PERCENT" and (discount_value < 1 or discount_value > 90):
        return admin_redirect(section="promo", msg="invalid_action")
    if discount_type == "FIXED" and discount_value < 1000:
        return admin_redirect(section="promo", msg="invalid_action")
    if min_order_amount < 0:
        return admin_redirect(section="promo", msg="invalid_action")

    conflict = db.execute(
        select(Promo).where(Promo.code == norm_code, Promo.id != promo_id)
    ).scalar_one_or_none()
    if conflict is not None:
        return admin_redirect(section="promo", msg="promo_duplicate")

    parsed_start = _parse_optional_date(starts_at)
    parsed_end = _parse_optional_date(ends_at)
    if parsed_start and parsed_end and parsed_end < parsed_start:
        return admin_redirect(section="promo", msg="invalid_action")

    promo.code = norm_code
    promo.title = clean_title
    promo.description = description.strip()[:500] or None
    promo.discount_type = discount_type
    promo.discount_value = int(discount_value)
    promo.min_order_amount = int(min_order_amount)
    promo.max_discount_amount = (
        _parse_optional_positive_int(max_discount_amount) if discount_type == "PERCENT" else None
    )
    promo.usage_limit = _parse_optional_positive_int(usage_limit)
    promo.starts_at = parsed_start
    promo.ends_at = parsed_end
    promo.is_active = is_active in ("1", "true", "on", "yes")
    promo.show_in_storefront = show_in_storefront in ("1", "true", "on", "yes")
    record_audit_log(
        db, category="PROMO", action="PROMO_UPDATED", entity_ref=norm_code,
        message=f"Kode promo '{norm_code}' diperbarui.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="promo", msg="promo_updated")


@router.post("/admin/promos/{promo_id}/toggle")
def admin_toggle_promo(
    promo_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Activate or deactivate a promo voucher."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="promo", msg="csrf_error")

    promo = db.execute(select(Promo).where(Promo.id == promo_id)).scalar_one_or_none()
    if promo is None:
        return admin_redirect(section="promo", msg="invalid_action")

    promo.is_active = not promo.is_active
    record_audit_log(
        db, category="PROMO", action="PROMO_TOGGLED",
        level="INFO" if promo.is_active else "WARNING",
        entity_ref=promo.code,
        message=f"Promo '{promo.code}' {'diaktifkan' if promo.is_active else 'dinonaktifkan'}.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="promo", msg="promo_toggled")


@router.post("/admin/promos/{promo_id}/delete")
def admin_delete_promo(
    promo_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Permanently delete a promo voucher (past order snapshots remain untouched)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="promo", msg="csrf_error")

    promo = db.execute(select(Promo).where(Promo.id == promo_id)).scalar_one_or_none()
    if promo is None:
        return admin_redirect(section="promo", msg="invalid_action")

    promo_code_val = promo.code
    db.delete(promo)
    record_audit_log(
        db, category="PROMO", action="PROMO_DELETED", level="WARNING", entity_ref=promo_code_val,
        message=f"Promo '{promo_code_val}' dihapus permanen.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="promo", msg="promo_deleted")
