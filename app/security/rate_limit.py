"""Database-backed login brute-force rate limiting (serverless-safe across instances)."""

from __future__ import annotations

from datetime import timedelta
import secrets

from fastapi import Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.auth import LoginAttempt, RateLimitEvent
from app.models.constants import utcnow_naive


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


def is_public_rate_limited(
    db: Session,
    *,
    scope: str,
    ip_address: str,
    max_requests: int,
    window_minutes: int = 15,
) -> bool:
    """Check whether an IP exceeded the allowed request budget for a public write endpoint."""
    cutoff = utcnow_naive() - timedelta(minutes=window_minutes)
    count = db.execute(
        select(func.count(RateLimitEvent.id)).where(
            RateLimitEvent.scope == scope,
            RateLimitEvent.ip_address == ip_address,
            RateLimitEvent.created_at >= cutoff,
        )
    ).scalar_one()
    return int(count) >= max_requests


def record_public_rate_limit_event(db: Session, *, scope: str, ip_address: str) -> None:
    """Record a public write event and occasionally prune stale records (>24h) without extra RTT."""
    db.add(RateLimitEvent(scope=scope, ip_address=ip_address, created_at=utcnow_naive()))
    if secrets.randbelow(20) == 0:
        stale_cutoff = utcnow_naive() - timedelta(hours=24)
        db.execute(delete(RateLimitEvent).where(RateLimitEvent.created_at < stale_cutoff))
    db.flush()
