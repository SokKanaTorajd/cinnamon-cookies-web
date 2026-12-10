"""Modular ORM models package — re-exports every domain model for metadata discovery & clean imports."""

from app.models.audit import AuditLog
from app.models.auth import LoginAttempt, RateLimitEvent
from app.models.catalog import Category, MediaAsset, Product
from app.models.constants import (
    DELIVERY_METHODS,
    ORDER_CHANNELS,
    PAYMENT_OPTIONS,
    PAYMENT_STATUSES,
    PRODUCT_CATEGORIES,
    PRODUCTION_STATUSES,
    utcnow_naive,
)
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.promo import Promo
from app.models.review import Review
from app.models.setting import AppSetting

__all__ = [
    "AppSetting",
    "AuditLog",
    "Category",
    "Customer",
    "DELIVERY_METHODS",
    "LoginAttempt",
    "MediaAsset",
    "ORDER_CHANNELS",
    "Order",
    "OrderItem",
    "PAYMENT_OPTIONS",
    "PAYMENT_STATUSES",
    "PRODUCT_CATEGORIES",
    "PRODUCTION_STATUSES",
    "Product",
    "Promo",
    "RateLimitEvent",
    "Review",
    "utcnow_naive",
]
