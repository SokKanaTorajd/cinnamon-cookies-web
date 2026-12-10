"""Shared Pydantic schema helpers: Indonesian WIB timezone & phone normalization."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

WIB_TZ = timezone(timedelta(hours=7))
PHONE_REGEX = re.compile(r"^(?:\+?62|0)[0-9]{8,14}$")


def today_wib() -> date:
    """Return today's date in Western Indonesian Time (UTC+7)."""
    return datetime.now(WIB_TZ).date()


def clean_phone_number(raw: str) -> str:
    """Strip whitespace, dashes, dots, and parentheses from a phone string."""
    return re.sub(r"[\s\-\.\(\)]+", "", raw.strip())
