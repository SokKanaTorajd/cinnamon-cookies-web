"""Security helpers: cryptographically safe order codes, PIN auth, CSRF, rate limiting, PII masking, CSV safety."""

from __future__ import annotations

import re
import secrets
from datetime import timedelta
from typing import Any, Dict, Optional

from fastapi import Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.config import settings
from app.models import LoginAttempt, Order, utcnow_naive

# Excludes visually confusing characters: 0, O, 1, I
SAFE_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
SESSION_SALT = "cinnamon-cookies-admin-session-v1"
CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.SECRET_KEY, salt=SESSION_SALT)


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


def verify_admin_pin(submitted_pin: str) -> bool:
    """Timing-safe comparison of submitted PIN against ADMIN_PIN."""
    submitted = (submitted_pin or "").strip().encode("utf-8")
    expected = settings.ADMIN_PIN.encode("utf-8")
    return secrets.compare_digest(submitted, expected)


def create_admin_session_token() -> tuple[str, str]:
    """Create a signed admin session token containing a fresh per-session CSRF token."""
    csrf_token = secrets.token_urlsafe(32)
    payload = {"role": "admin", "csrf": csrf_token}
    signed = _get_serializer().dumps(payload)
    return signed, csrf_token


def decode_admin_session(token: Optional[str]) -> Optional[Dict[str, Any]]:
    """Verify signature and 12-hour expiration of an admin session cookie."""
    if not token:
        return None
    try:
        data = _get_serializer().loads(token, max_age=settings.SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict) or data.get("role") != "admin" or not data.get("csrf"):
        return None
    return data


def get_admin_session(request: Request) -> Optional[Dict[str, Any]]:
    """Extract and validate admin session from HttpOnly cookie."""
    cookie_val = request.cookies.get(settings.ADMIN_COOKIE_NAME)
    return decode_admin_session(cookie_val)


def verify_csrf_token(session_data: Optional[Dict[str, Any]], submitted_token: Optional[str]) -> bool:
    """Constant-time verification of CSRF token against active admin session."""
    if not session_data or not submitted_token:
        return False
    expected = str(session_data.get("csrf", "")).encode("utf-8")
    provided = str(submitted_token).strip().encode("utf-8")
    if not expected or not provided:
        return False
    return secrets.compare_digest(expected, provided)


def get_client_ip(request: Request) -> str:
    """Extract client IP address safely (respecting Vercel x-forwarded-for)."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


def is_login_rate_limited(db: Session, ip_address: str) -> tuple[bool, int]:
    """Return (is_limited, remaining_attempts) for admin PIN login attempts."""
    cutoff = utcnow_naive() - timedelta(minutes=settings.LOGIN_WINDOW_MINUTES)
    count = db.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.ip_address == ip_address,
            LoginAttempt.attempted_at >= cutoff,
        )
    ).scalar_one()
    remaining = max(0, settings.LOGIN_MAX_ATTEMPTS - int(count))
    return int(count) >= settings.LOGIN_MAX_ATTEMPTS, remaining


def record_failed_login(db: Session, ip_address: str) -> None:
    """Record a failed login attempt and prune stale attempts older than 24 hours."""
    db.add(LoginAttempt(ip_address=ip_address, attempted_at=utcnow_naive()))
    stale_cutoff = utcnow_naive() - timedelta(hours=24)
    db.execute(delete(LoginAttempt).where(LoginAttempt.attempted_at < stale_cutoff))
    db.commit()


def clear_failed_logins(db: Session, ip_address: str) -> None:
    """Clear tracked failed attempts for an IP after a successful login."""
    db.execute(delete(LoginAttempt).where(LoginAttempt.ip_address == ip_address))
    db.commit()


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


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard OWASP HTTP security headers on every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response
