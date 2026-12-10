"""Runtime application settings model (hashed Admin PIN, editable store banner)."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.constants import utcnow_naive


class AppSetting(Base):
    """Key-value runtime configuration stored in DB (e.g. hashed Admin PIN, PO banner text)."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow_naive, nullable=False)
