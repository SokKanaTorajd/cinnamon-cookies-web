"""Admin Customer CRM management routes."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ORDER_CHANNELS, Customer, Order, utcnow_naive
from app.schemas import clean_phone_number
from app.security import get_client_ip, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.utils import normalize_wa_number
from app.web import admin_redirect, require_admin_session

router = APIRouter(tags=["admin-customers"])


@router.post("/admin/customers/create")
def admin_create_customer(
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    phone: str = Form(...),
    address: str = Form(default=""),
    notes: str = Form(default=""),
    source: str = Form(default="Manual"),
    db: Session = Depends(get_db),
):
    """Manually add a new customer into the CRM directory."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pelanggan", msg="csrf_error")

    clean_name = " ".join(name.strip().split())[:120]
    clean_phone = clean_phone_number(phone)[:25]
    digits = re.sub(r"\D", "", clean_phone)
    if len(clean_name) < 2 or len(digits) < 8:
        return admin_redirect(section="pelanggan", msg="invalid_action")

    phone_norm = normalize_wa_number(clean_phone)
    existing = db.execute(
        select(Customer).where(Customer.phone_normalized == phone_norm)
    ).scalar_one_or_none()
    if existing is not None:
        return admin_redirect(section="pelanggan", msg="customer_duplicate")

    allowed_sources = set(ORDER_CHANNELS) | {"Manual"}
    clean_source = source if source in allowed_sources else "Manual"

    customer = Customer(
        name=clean_name,
        phone=clean_phone,
        phone_normalized=phone_norm,
        address=address.strip()[:500] or None,
        notes=notes.strip()[:500] or None,
        source=clean_source,
        created_at=utcnow_naive(),
        updated_at=utcnow_naive(),
    )
    db.add(customer)
    db.flush()

    unlinked = db.execute(select(Order).where(Order.customer_id.is_(None))).scalars().all()
    for o in unlinked:
        if normalize_wa_number(o.customer_phone) == phone_norm:
            o.customer_id = customer.id

    record_audit_log(
        db, category="CUSTOMER", action="CUSTOMER_CREATED", entity_ref=clean_name,
        message=f"Pelanggan manual '{clean_name}' ({clean_phone}) ditambahkan.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pelanggan", msg="customer_created")


@router.post("/admin/customers/{customer_id}/update")
def admin_update_customer(
    customer_id: int,
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    phone: str = Form(...),
    address: str = Form(default=""),
    notes: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Edit an existing customer's contact details and notes."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pelanggan", msg="csrf_error")

    customer = db.execute(select(Customer).where(Customer.id == customer_id)).scalar_one_or_none()
    if customer is None:
        return admin_redirect(section="pelanggan", msg="invalid_action")

    clean_name = " ".join(name.strip().split())[:120]
    clean_phone = clean_phone_number(phone)[:25]
    digits = re.sub(r"\D", "", clean_phone)
    if len(clean_name) < 2 or len(digits) < 8:
        return admin_redirect(section="pelanggan", msg="invalid_action")

    phone_norm = normalize_wa_number(clean_phone)
    conflict = db.execute(
        select(Customer).where(
            Customer.phone_normalized == phone_norm,
            Customer.id != customer_id,
        )
    ).scalar_one_or_none()
    if conflict is not None:
        return admin_redirect(section="pelanggan", msg="customer_duplicate")

    customer.name = clean_name
    customer.phone = clean_phone
    customer.phone_normalized = phone_norm
    customer.address = address.strip()[:500] or None
    customer.notes = notes.strip()[:500] or None
    customer.updated_at = utcnow_naive()
    record_audit_log(
        db, category="CUSTOMER", action="CUSTOMER_UPDATED", entity_ref=f"customer#{customer.id}",
        message=f"Data pelanggan '{clean_name}' diperbarui.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pelanggan", msg="customer_updated")


@router.post("/admin/customers/{customer_id}/delete")
def admin_delete_customer(
    customer_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Delete a customer record without deleting their historical orders."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pelanggan", msg="csrf_error")

    customer = db.execute(select(Customer).where(Customer.id == customer_id)).scalar_one_or_none()
    if customer is None:
        return admin_redirect(section="pelanggan", msg="invalid_action")

    linked_orders = db.execute(select(Order).where(Order.customer_id == customer_id)).scalars().all()
    for o in linked_orders:
        o.customer_id = None

    cust_name = customer.name
    db.delete(customer)
    record_audit_log(
        db, category="CUSTOMER", action="CUSTOMER_DELETED", level="WARNING", entity_ref=cust_name,
        message=f"Data pelanggan '{cust_name}' dihapus (riwayat order tetap tersimpan).", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pelanggan", msg="customer_deleted")
