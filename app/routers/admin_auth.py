"""Admin PIN authentication routes (DB-hashed PIN + fallback env PIN + rate limit + CSRF)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.security import (
    clear_failed_logins,
    create_admin_session_token,
    get_admin_session,
    get_client_ip,
    is_login_rate_limited,
    record_failed_login,
    verify_admin_pin,
    verify_csrf_token,
)
from app.services.audit_service import record_audit_log
from app.web import admin_redirect, require_admin_session, templates

router = APIRouter(tags=["admin-auth"])


@router.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    """Render Admin PIN login screen (or redirect if already authenticated)."""
    if get_admin_session(request) is not None:
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request,
        "admin_login.html",
        {"error": None, "rate_limited": False},
    )


@router.post("/admin/login", response_class=HTMLResponse)
def admin_login_submit(
    request: Request,
    pin: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Validate Admin PIN with constant-time comparison (DB PBKDF2 hash or env) & rate limit."""
    client_ip = get_client_ip(request)
    limited, _ = is_login_rate_limited(db, client_ip)
    if limited:
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {
                "error": (
                    f"Terlalu banyak percobaan PIN salah. Demi keamanan, "
                    f"mohon tunggu {settings.LOGIN_WINDOW_MINUTES} menit sebelum mencoba lagi."
                ),
                "rate_limited": True,
            },
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if not verify_admin_pin(pin, db=db):
        record_failed_login(db, client_ip)
        limited_now, remaining = is_login_rate_limited(db, client_ip)
        record_audit_log(
            db,
            category="AUTH",
            action="ADMIN_LOGIN_LOCKED" if limited_now else "ADMIN_LOGIN_FAILED",
            actor="Anonymous",
            level="WARNING",
            message=(
                f"Login Admin gagal (IP terkunci {settings.LOGIN_WINDOW_MINUTES} menit)."
                if limited_now
                else f"Percobaan PIN Admin salah (sisa percobaan: {remaining})."
            ),
            ip_address=client_ip,
        )
        db.commit()
        if limited_now:
            msg = (
                f"PIN salah. Akun terkunci sementara selama {settings.LOGIN_WINDOW_MINUTES} menit "
                f"karena percobaan melebihi batas."
            )
            code = status.HTTP_429_TOO_MANY_REQUESTS
        else:
            msg = f"PIN tidak cocok. Sisa percobaan: {remaining} kali."
            code = status.HTTP_401_UNAUTHORIZED
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {"error": msg, "rate_limited": limited_now},
            status_code=code,
        )

    clear_failed_logins(db, client_ip)
    record_audit_log(
        db,
        category="AUTH",
        action="ADMIN_LOGIN_OK",
        actor="Admin",
        message="Admin berhasil masuk ke Dashboard.",
        ip_address=client_ip,
    )
    db.commit()
    signed_cookie, _ = create_admin_session_token()
    response = RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=settings.ADMIN_COOKIE_NAME,
        value=signed_cookie,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.IS_PRODUCTION,
        samesite="lax",
        path="/",
    )
    return response


@router.post("/admin/logout")
def admin_logout(
    request: Request,
    csrf_token: str = Form(default=""),
):
    """Log out admin and clear signed session cookie (CSRF-protected)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(msg="csrf_error")

    response = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key=settings.ADMIN_COOKIE_NAME, path="/")
    return response
