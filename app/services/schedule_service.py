"""Pre-Order daily slot quota & kitchen blackout (closed) dates management service."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.order import Order
from app.schemas.common import today_wib
from app.security.pin import get_all_app_settings, set_app_setting
from app.utils.formatting import format_tanggal_id

DAILY_PO_LIMIT_KEY = "daily_po_limit"
BLACKOUT_DATES_KEY = "po_blackout_dates"


def get_po_schedule_config(db: Session, settings_map: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Read daily PO quota (0 = unlimited) and sorted valid ISO blackout dates in 1 query."""
    smap = settings_map if settings_map is not None else get_all_app_settings(db)
    limit_row = smap.get(DAILY_PO_LIMIT_KEY)
    raw_limit = (limit_row.value if limit_row is not None else "0") or "0"
    try:
        daily_limit = max(0, int(raw_limit.strip()))
    except ValueError:
        daily_limit = 0

    dates_row = smap.get(BLACKOUT_DATES_KEY)
    raw_dates = (dates_row.value if dates_row is not None else "") or ""
    blackout_dates: List[str] = []
    for token in re.split(r"[\s,;]+", raw_dates):
        tok = token.strip()
        if not tok:
            continue
        try:
            parsed = date.fromisoformat(tok)
            iso = parsed.isoformat()
            if iso not in blackout_dates:
                blackout_dates.append(iso)
        except ValueError:
            continue
    blackout_dates.sort()

    return {
        "daily_po_limit": daily_limit,
        "blackout_dates": blackout_dates,
        "blackout_dates_text": ", ".join(blackout_dates),
    }


def save_po_schedule_config(
    db: Session,
    *,
    daily_po_limit: int,
    blackout_dates_raw: str,
) -> Dict[str, Any]:
    """Validate and persist daily PO quota and blackout dates in app_settings."""
    safe_limit = max(0, min(500, int(daily_po_limit)))
    valid_dates: List[str] = []
    for token in re.split(r"[\s,;]+", blackout_dates_raw or ""):
        tok = token.strip()
        if not tok:
            continue
        try:
            iso = date.fromisoformat(tok).isoformat()
            if iso not in valid_dates:
                valid_dates.append(iso)
        except ValueError:
            continue
    valid_dates.sort()

    set_app_setting(db, DAILY_PO_LIMIT_KEY, str(safe_limit))
    set_app_setting(db, BLACKOUT_DATES_KEY, ",".join(valid_dates))
    return {
        "daily_po_limit": safe_limit,
        "blackout_dates": valid_dates,
        "blackout_dates_text": ", ".join(valid_dates),
    }


def check_delivery_date_availability(
    db: Session,
    target_date: date,
    *,
    exclude_order_id: Optional[int] = None,
) -> Tuple[bool, str]:
    """Check whether a delivery date is open (not a blackout day and under daily PO quota)."""
    cfg = get_po_schedule_config(db)
    iso = target_date.isoformat()

    if iso in cfg["blackout_dates"]:
        return (
            False,
            f"Maaf, dapur sedang libur pada {format_tanggal_id(target_date, with_day=True)}. "
            "Silakan pilih tanggal pengambilan/pengiriman lain.",
        )

    limit = int(cfg["daily_po_limit"])
    if limit > 0:
        stmt = select(func.count(Order.id)).where(
            Order.delivery_date == target_date,
            Order.production_status != "DIBATALKAN",
        )
        if exclude_order_id is not None:
            stmt = stmt.where(Order.id != exclude_order_id)
        booked = int(db.execute(stmt).scalar_one() or 0)
        if booked >= limit:
            return (
                False,
                f"Maaf, slot Pre-Order untuk {format_tanggal_id(target_date, with_day=True)} "
                f"sudah penuh ({booked}/{limit} order). Silakan pilih tanggal lain.",
            )

    return True, ""


def get_full_po_dates(db: Session, *, horizon_days: int = 60) -> List[str]:
    """Return upcoming ISO dates that have already reached the configured daily_po_limit."""
    cfg = get_po_schedule_config(db)
    limit = int(cfg["daily_po_limit"])
    if limit <= 0:
        return []

    today = today_wib()
    end_d = today + timedelta(days=horizon_days)
    rows = db.execute(
        select(Order.delivery_date, func.count(Order.id))
        .where(
            Order.delivery_date >= today,
            Order.delivery_date <= end_d,
            Order.production_status != "DIBATALKAN",
        )
        .group_by(Order.delivery_date)
    ).all()

    return sorted(d.isoformat() for d, cnt in rows if int(cnt) >= limit)
