"""Admin PIN PBKDF2-HMAC-SHA256 hashing, verification, and DB-backed runtime settings."""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Dict, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.constants import utcnow_naive
from app.models.setting import AppSetting

PIN_PBKDF2_ITERATIONS = 260_000
ADMIN_PIN_SETTING_KEY = "admin_pin_hash"


def hash_admin_pin(raw_pin: str) -> str:
    """Hash an admin PIN using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", raw_pin.strip().encode("utf-8"), salt, PIN_PBKDF2_ITERATIONS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${PIN_PBKDF2_ITERATIONS}${salt_b64}${dk_b64}"


def verify_pin_against_hash(submitted_pin: str, encoded_hash: str) -> bool:
    """Constant-time verification of a PIN against a PBKDF2-HMAC-SHA256 encoded hash."""
    try:
        scheme, iter_str, salt_b64, dk_b64 = encoded_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected_dk = base64.b64decode(dk_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False

    actual_dk = hashlib.pbkdf2_hmac(
        "sha256", (submitted_pin or "").strip().encode("utf-8"), salt, iterations
    )
    return secrets.compare_digest(actual_dk, expected_dk)


def get_app_setting(db: Session, key: str, default: Optional[str] = None) -> Optional[str]:
    """Read a runtime setting from app_settings table."""
    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    return row.value if row is not None else default


def get_all_app_settings(db: Session) -> Dict[str, AppSetting]:
    """Fetch all runtime settings in 1 single lightweight SQL query."""
    rows = db.execute(select(AppSetting)).scalars().all()
    return {row.key: row for row in rows}


def set_app_setting(db: Session, key: str, value: str) -> AppSetting:
    """Upsert a runtime setting in app_settings table."""
    row = db.execute(select(AppSetting).where(AppSetting.key == key)).scalar_one_or_none()
    now = utcnow_naive()
    if row is not None:
        row.value = value
        row.updated_at = now
    else:
        row = AppSetting(key=key, value=value, updated_at=now)
        db.add(row)
    db.flush()
    return row


def set_admin_pin(db: Session, new_pin: str) -> AppSetting:
    """Store a newly hashed Admin PIN in the database."""
    return set_app_setting(db, ADMIN_PIN_SETTING_KEY, hash_admin_pin(new_pin))


def verify_admin_pin(submitted_pin: str, db: Optional[Session] = None) -> bool:
    """Timing-safe comparison of submitted PIN against DB hash (if configured) or env ADMIN_PIN."""
    if db is not None:
        stored_hash = get_app_setting(db, ADMIN_PIN_SETTING_KEY)
        if stored_hash:
            return verify_pin_against_hash(submitted_pin, stored_hash)
    submitted = (submitted_pin or "").strip().encode("utf-8")
    expected = settings.ADMIN_PIN.encode("utf-8")
    return secrets.compare_digest(submitted, expected)
