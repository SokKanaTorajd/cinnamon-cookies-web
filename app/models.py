"""SQLAlchemy ORM models for Cinnamon Cookies & Pastry."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import List, Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow_naive() -> datetime:
    """Return current UTC datetime as naive timestamp for consistent Postgres/SQLite storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Allowed domain constants
PRODUCT_CATEGORIES = (
    "Kue Kering",
    "Cake & Brownies",
    "Donat & Pastry",
    "Hampers",
)

ORDER_CHANNELS = (
    "Website",
    "WhatsApp",
    "Instagram",
    "Shopee",
    "Offline",
)

DELIVERY_METHODS = (
    "Ambil di Tempat",
    "Kurir Lokal Situbondo",
    "Ekspedisi Luar Kota",
)

PAYMENT_OPTIONS = (
    "DP_50",
    "FULL",
)

PAYMENT_STATUSES = (
    "MENUNGGU_BAYAR",
    "DP_TERKONFIRMASI",
    "LUNAS",
    "REFUNDED",
    "DP_HANGUS",
)

PRODUCTION_STATUSES = (
    "MENUNGGU_KONFIRMASI",
    "ANTRIAN_BAKING",
    "PROSES_BAKING",
    "PACKING_QC",
    "SIAP_KIRIM",
    "SELESAI",
    "DIBATALKAN",
)


class Product(Base):
    """Bakery catalog item."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    weight_info: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    image_url: Mapped[str] = mapped_column(Text, nullable=False)
    is_available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Order(Base):
    """Customer pre-order / manual bakery order."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(30), default="Website", nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_method: Mapped[str] = mapped_column(String(60), nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_option: Mapped[str] = mapped_column(String(20), nullable=False)  # 'DP_50' or 'FULL'
    paid_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    remaining_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_status: Mapped[str] = mapped_column(
        String(30), default="MENUNGGU_BAYAR", nullable=False, index=True
    )
    production_status: Mapped[str] = mapped_column(
        String(30), default="MENUNGGU_KONFIRMASI", nullable=False, index=True
    )

    # Cancellation & refund fields
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refunded_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancelled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow_naive, nullable=False, index=True
    )

    items: Mapped[List["OrderItem"]] = relationship(
        "OrderItem",
        back_populates="order",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class OrderItem(Base):
    """Line item belonging to an order (snapshot of product name & authoritative unit price)."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    product_name: Mapped[str] = mapped_column(String(150), nullable=False)
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    subtotal: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped["Order"] = relationship("Order", back_populates="items")


class LoginAttempt(Base):
    """Tracks failed admin PIN attempts per client IP for rate limiting across serverless instances."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow_naive, nullable=False, index=True
    )
