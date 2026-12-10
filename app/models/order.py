"""Order domain models: Order and OrderItem."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.constants import utcnow_naive

if TYPE_CHECKING:
    from app.models.customer import Customer


class Order(Base):
    """Customer pre-order / manual bakery order."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    customer_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    channel: Mapped[str] = mapped_column(String(30), default="Website", nullable=False, index=True)
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    delivery_date: Mapped[date] = mapped_column(Date, nullable=False)
    delivery_method: Mapped[str] = mapped_column(String(60), nullable=False)
    delivery_address: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    subtotal_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    promo_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    discount_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    payment_option: Mapped[str] = mapped_column(String(20), nullable=False)  # 'DP_50' or 'FULL'
    paid_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    remaining_amount: Mapped[int] = mapped_column(Integer, nullable=False)
    dp_paid_amount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dp_paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    paid_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    review_invite_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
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

    customer: Mapped[Optional["Customer"]] = relationship("Customer", back_populates="orders")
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
