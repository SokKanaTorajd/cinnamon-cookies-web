"""Admin Settings routes: Change Admin PIN (PBKDF2 hashed in DB) & PO banner text."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.security import get_client_ip, set_admin_pin, set_app_setting, verify_admin_pin, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.services.schedule_service import save_po_schedule_config
from app.web import admin_redirect, require_admin_session

router = APIRouter(tags=["admin-settings"])


@router.post("/admin/settings/pin")
def admin_change_pin(
    request: Request,
    csrf_token: str = Form(...),
    current_pin: str = Form(...),
    new_pin: str = Form(...),
    confirm_pin: str = Form(...),
    db: Session = Depends(get_db),
):
    """Change Admin PIN after verifying current PIN; stores salted PBKDF2-HMAC-SHA256 hash in DB."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pengaturan", msg="csrf_error")

    if not verify_admin_pin(current_pin, db=db):
        return admin_redirect(section="pengaturan", msg="pin_wrong_current")

    clean_new = new_pin.strip()
    clean_confirm = confirm_pin.strip()
    if len(clean_new) < 4 or len(clean_new) > 16 or clean_new != clean_confirm:
        return admin_redirect(section="pengaturan", msg="pin_mismatch")

    set_admin_pin(db, clean_new)
    record_audit_log(
        db, category="SETTINGS", action="PIN_CHANGED", level="WARNING",
        message="PIN Login Admin berhasil diganti (tersimpan terenkripsi PBKDF2).", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pengaturan", msg="pin_updated")


@router.post("/admin/settings/store")
def admin_update_store_settings(
    request: Request,
    csrf_token: str = Form(...),
    po_banner_text: str = Form(...),
    db: Session = Depends(get_db),
):
    """Update editable storefront announcement strip text."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pengaturan", msg="csrf_error")

    clean_banner = " ".join(po_banner_text.strip().split())[:220]
    if len(clean_banner) < 5:
        return admin_redirect(section="pengaturan", msg="invalid_action")

    set_app_setting(db, "po_banner_text", clean_banner)
    record_audit_log(
        db, category="SETTINGS", action="BANNER_UPDATED",
        message=f"Teks banner PO diperbarui menjadi: {clean_banner[:120]}", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pengaturan", msg="settings_updated")


@router.post("/admin/settings/schedule")
def admin_update_po_schedule(
    request: Request,
    csrf_token: str = Form(...),
    daily_po_limit: int = Form(default=0),
    blackout_dates: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Update daily Pre-Order slot quota and kitchen closed (blackout) dates."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="pengaturan", msg="csrf_error")

    if daily_po_limit < 0 or daily_po_limit > 500:
        return admin_redirect(section="pengaturan", msg="invalid_action")

    cfg = save_po_schedule_config(
        db,
        daily_po_limit=daily_po_limit,
        blackout_dates_raw=blackout_dates,
    )
    record_audit_log(
        db, category="SETTINGS", action="PO_SCHEDULE_UPDATED",
        message=f"Kuota PO harian diatur ke {cfg['daily_po_limit']} order/hari; hari libur: {cfg['blackout_dates_text'] or '-'}.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="pengaturan", msg="schedule_updated")
