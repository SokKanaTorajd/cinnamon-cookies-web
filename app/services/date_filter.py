"""Period and date-range filter service (WIB UTC+7 -> naive UTC SQL bounds, default 30 days)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Dict, Optional, Tuple

from app.schemas import today_wib

PERIOD_OPTIONS: Tuple[Tuple[str, str], ...] = (
    ("30d", "30 Hari Terakhir"),
    ("7d", "7 Hari Terakhir"),
    ("90d", "90 Hari Terakhir"),
    ("today", "Hari Ini"),
    ("custom", "Pilih Tanggal"),
    ("all", "Semua Waktu"),
)

VALID_PERIODS = {key for key, _ in PERIOD_OPTIONS}


@dataclass(frozen=True)
class DateFilterState:
    """Resolved WIB date range converted to naive UTC timestamps for SQL WHERE clauses."""

    period: str
    label: str
    date_from_iso: str
    date_to_iso: str
    start_utc: Optional[datetime]
    end_utc: Optional[datetime]

    def query_params(self) -> Dict[str, str]:
        params: Dict[str, str] = {}
        if self.period != "30d":
            params["period"] = self.period
        if self.period == "custom":
            if self.date_from_iso:
                params["date_from"] = self.date_from_iso
            if self.date_to_iso:
                params["date_to"] = self.date_to_iso
        return params


def _wib_day_start_to_utc_naive(d: date) -> datetime:
    """00:00:00 WIB -> UTC naive datetime."""
    return datetime.combine(d, time.min) - timedelta(hours=7)


def _wib_day_end_to_utc_naive(d: date) -> datetime:
    """23:59:59.999999 WIB -> UTC naive datetime."""
    return datetime.combine(d, time.max) - timedelta(hours=7)


def resolve_date_filter(
    period: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    *,
    default_period: str = "30d",
) -> DateFilterState:
    """Parse user-supplied period or custom dates with a lightweight 30-day default."""
    today = today_wib()
    clean_period = (period or "").strip().lower()
    if clean_period not in VALID_PERIODS:
        clean_period = default_period

    if clean_period == "all":
        return DateFilterState(
            period="all",
            label="Semua Waktu",
            date_from_iso="",
            date_to_iso="",
            start_utc=None,
            end_utc=None,
        )

    if clean_period == "today":
        return DateFilterState(
            period="today",
            label="Hari Ini",
            date_from_iso=today.isoformat(),
            date_to_iso=today.isoformat(),
            start_utc=_wib_day_start_to_utc_naive(today),
            end_utc=_wib_day_end_to_utc_naive(today),
        )

    if clean_period == "7d":
        start_d = today - timedelta(days=6)
        return DateFilterState(
            period="7d",
            label="7 Hari Terakhir",
            date_from_iso=start_d.isoformat(),
            date_to_iso=today.isoformat(),
            start_utc=_wib_day_start_to_utc_naive(start_d),
            end_utc=_wib_day_end_to_utc_naive(today),
        )

    if clean_period == "90d":
        start_d = today - timedelta(days=89)
        return DateFilterState(
            period="90d",
            label="90 Hari Terakhir",
            date_from_iso=start_d.isoformat(),
            date_to_iso=today.isoformat(),
            start_utc=_wib_day_start_to_utc_naive(start_d),
            end_utc=_wib_day_end_to_utc_naive(today),
        )

    if clean_period == "custom":
        parsed_from: Optional[date] = None
        parsed_to: Optional[date] = None
        if date_from:
            try:
                parsed_from = date.fromisoformat(date_from.strip())
            except ValueError:
                parsed_from = None
        if date_to:
            try:
                parsed_to = date.fromisoformat(date_to.strip())
            except ValueError:
                parsed_to = None

        if parsed_from is None and parsed_to is None:
            parsed_from = today - timedelta(days=29)
            parsed_to = today
        elif parsed_from is not None and parsed_to is None:
            parsed_to = today
        elif parsed_from is None and parsed_to is not None:
            parsed_from = parsed_to - timedelta(days=29)

        if parsed_from and parsed_to and parsed_from > parsed_to:
            parsed_from, parsed_to = parsed_to, parsed_from

        assert parsed_from is not None and parsed_to is not None
        return DateFilterState(
            period="custom",
            label=f"{parsed_from.strftime('%d/%m/%Y')} – {parsed_to.strftime('%d/%m/%Y')}",
            date_from_iso=parsed_from.isoformat(),
            date_to_iso=parsed_to.isoformat(),
            start_utc=_wib_day_start_to_utc_naive(parsed_from),
            end_utc=_wib_day_end_to_utc_naive(parsed_to),
        )

    # Default: 30d (30 Hari Terakhir)
    start_d = today - timedelta(days=29)
    return DateFilterState(
        period="30d",
        label="30 Hari Terakhir",
        date_from_iso=start_d.isoformat(),
        date_to_iso=today.isoformat(),
        start_utc=_wib_day_start_to_utc_naive(start_d),
        end_utc=_wib_day_end_to_utc_naive(today),
    )
