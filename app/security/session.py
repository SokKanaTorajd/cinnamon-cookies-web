"""Signed HttpOnly admin session cookies (itsdangerous) and constant-time CSRF checks."""

from __future__ import annotations

import secrets
from typing import Any, Dict, Optional

from fastapi import Request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import settings

SESSION_SALT = "cinnamon-cookies-admin-session-v1"


def _get_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.SECRET_KEY, salt=SESSION_SALT)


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
