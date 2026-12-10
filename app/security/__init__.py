"""Modular security package — re-exports PIN auth, session/CSRF, rate limit, sanitization, and headers."""

from app.security.headers import SecurityHeadersMiddleware
from app.security.pin import (
    ADMIN_PIN_SETTING_KEY,
    PIN_PBKDF2_ITERATIONS,
    get_all_app_settings,
    get_app_setting,
    hash_admin_pin,
    set_admin_pin,
    set_app_setting,
    verify_admin_pin,
    verify_pin_against_hash,
)
from app.security.rate_limit import (
    clear_failed_logins,
    get_client_ip,
    is_login_rate_limited,
    is_public_rate_limited,
    record_failed_login,
    record_public_rate_limit_event,
)
from app.security.sanitization import (
    CSV_FORMULA_PREFIXES,
    SAFE_CODE_ALPHABET,
    generate_order_code,
    mask_customer_name,
    mask_phone_number,
    sanitize_csv_cell,
)
from app.security.session import (
    SESSION_SALT,
    create_admin_session_token,
    decode_admin_session,
    get_admin_session,
    verify_csrf_token,
)

__all__ = [
    "ADMIN_PIN_SETTING_KEY",
    "CSV_FORMULA_PREFIXES",
    "PIN_PBKDF2_ITERATIONS",
    "SAFE_CODE_ALPHABET",
    "SESSION_SALT",
    "SecurityHeadersMiddleware",
    "clear_failed_logins",
    "create_admin_session_token",
    "decode_admin_session",
    "generate_order_code",
    "get_admin_session",
    "get_all_app_settings",
    "get_app_setting",
    "get_client_ip",
    "hash_admin_pin",
    "is_login_rate_limited",
    "is_public_rate_limited",
    "mask_customer_name",
    "mask_phone_number",
    "record_failed_login",
    "record_public_rate_limit_event",
    "sanitize_csv_cell",
    "set_admin_pin",
    "set_app_setting",
    "verify_admin_pin",
    "verify_csrf_token",
    "verify_pin_against_hash",
]
