"""Zero-overhead activity & system error audit logging service."""

from __future__ import annotations

import logging
import traceback
from typing import Dict, Optional

from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models.audit import AuditLog
from app.models.constants import utcnow_naive

logger = logging.getLogger("cinnamon.audit")

AUDIT_LEVEL_META: Dict[str, Dict[str, str]] = {
    "INFO": {"label": "Info", "badge": "bg-sky-100 text-sky-900 border-sky-300"},
    "WARNING": {"label": "Peringatan", "badge": "bg-amber-100 text-amber-900 border-amber-300"},
    "ERROR": {"label": "Error", "badge": "bg-red-100 text-red-900 border-red-300"},
}

AUDIT_CATEGORIES = (
    "ORDER",
    "AUTH",
    "CATALOG",
    "PROMO",
    "CUSTOMER",
    "REVIEW",
    "SETTINGS",
    "SYSTEM",
)


def record_audit_log(
    db: Session,
    *,
    category: str,
    action: str,
    message: str,
    actor: str = "Admin",
    entity_ref: Optional[str] = None,
    level: str = "INFO",
    ip_address: Optional[str] = None,
    duration_ms: Optional[int] = None,
) -> None:
    """Attach an AuditLog row to the caller's active DB transaction (0 extra round-trips)."""
    clean_level = level if level in AUDIT_LEVEL_META else "INFO"
    clean_cat = (category or "SYSTEM").upper()[:32]
    clean_action = (action or "EVENT").upper()[:80]
    clean_msg = (message or "").strip()[:1000]

    db.add(
        AuditLog(
            level=clean_level,
            category=clean_cat,
            action=clean_action,
            actor=(actor or "System")[:60],
            entity_ref=(entity_ref[:80] if entity_ref else None),
            message=clean_msg,
            ip_address=(ip_address[:64] if ip_address else None),
            duration_ms=duration_ms,
            created_at=utcnow_naive(),
        )
    )

    log_line = f"[{clean_level}] {clean_cat}.{clean_action} actor={actor} ref={entity_ref or '-'} ip={ip_address or '-'} :: {clean_msg}"
    if clean_level == "ERROR":
        logger.error(log_line)
    elif clean_level == "WARNING":
        logger.warning(log_line)
    else:
        logger.info(log_line)


def record_system_error(
    *,
    method: str,
    path: str,
    ip_address: Optional[str],
    exc: Exception,
    duration_ms: Optional[int] = None,
) -> None:
    """Persist an unhandled server exception to audit_logs using an isolated DB session."""
    tb_tail = "".join(traceback.format_exception_only(type(exc), exc)).strip()
    summary = f"{method} {path} gagal dengan {tb_tail}"[:1000]
    logger.exception("Unhandled server exception on %s %s", method, path)
    try:
        with SessionLocal() as err_db:
            err_db.add(
                AuditLog(
                    level="ERROR",
                    category="SYSTEM",
                    action="UNHANDLED_EXCEPTION",
                    actor="System",
                    entity_ref=f"{method} {path}"[:80],
                    message=summary,
                    ip_address=(ip_address[:64] if ip_address else None),
                    duration_ms=duration_ms,
                    created_at=utcnow_naive(),
                )
            )
            err_db.commit()
    except Exception:
        logger.exception("Failed to write AuditLog for unhandled exception.")
