"""Customer review / testimonial domain model."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.constants import utcnow_naive


class Review(Base):
    """Customer testimonials submitted publicly (pending admin approval) or added by admin."""

    __tablename__ = "reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    is_verified_buyer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reviewer_name: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewer_location: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    product_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    rating: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    is_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow_naive, nullable=False, index=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
