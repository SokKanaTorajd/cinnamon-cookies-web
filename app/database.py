"""Database engine, session management, and serverless-safe initialization for Neon PostgreSQL."""

from __future__ import annotations

import logging
from typing import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all ORM models."""


def _build_engine(url: str, *, use_pool: bool = False):
    """Create a SQLAlchemy engine: warm small QueuePool for Neon PgBouncer runtime, NullPool for DDL/SQLite."""
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=NullPool,
            future=True,
        )

    # Neon PostgreSQL connection string (?sslmode=require)
    connect_args = {}
    if "sslmode=" not in url:
        connect_args["sslmode"] = "require"

    if use_pool:
        # Warm small pool for Neon PgBouncer (-pooler) eliminates repeated TLS/TCP handshakes per request
        return create_engine(
            url,
            pool_size=2,
            max_overflow=3,
            pool_recycle=180,
            pool_pre_ping=True,
            connect_args=connect_args,
            future=True,
        )

    return create_engine(
        url,
        poolclass=NullPool,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )


# Pooled engine for serverless request traffic (Neon PgBouncer -pooler)
engine = _build_engine(settings.DATABASE_URL, use_pool=True)
# Direct/unpooled engine for DDL & schema migrations per Neon best practices
migration_engine = (
    _build_engine(settings.DATABASE_URL_UNPOOLED, use_pool=False)
    if settings.DATABASE_URL_UNPOOLED != settings.DATABASE_URL
    else _build_engine(settings.DATABASE_URL, use_pool=False)
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_cancellation_columns() -> None:
    """Safely add add-on columns when upgrading an existing database schema (serverless safety net)."""
    inspector = inspect(migration_engine)
    table_names = set(inspector.get_table_names())
    alter_statements: list[str] = []

    if "orders" in table_names:
        existing_cols = {col["name"] for col in inspector.get_columns("orders")}
        if "cancel_reason" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN cancel_reason TEXT")
        if "refunded_amount" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN refunded_amount INTEGER DEFAULT 0 NOT NULL")
        if "cancelled_at" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN cancelled_at TIMESTAMP")
        if "customer_id" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN customer_id INTEGER")
        if "subtotal_amount" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN subtotal_amount INTEGER DEFAULT 0 NOT NULL")
        if "promo_code" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN promo_code VARCHAR(40)")
        if "discount_amount" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN discount_amount INTEGER DEFAULT 0 NOT NULL")
        if "dp_paid_amount" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN dp_paid_amount INTEGER DEFAULT 0 NOT NULL")
        if "dp_paid_at" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN dp_paid_at TIMESTAMP")
        if "paid_at" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN paid_at TIMESTAMP")
        if "review_invite_sent_at" not in existing_cols:
            alter_statements.append("ALTER TABLE orders ADD COLUMN review_invite_sent_at TIMESTAMP")

    if "products" in table_names:
        prod_cols = {col["name"] for col in inspector.get_columns("products")}
        if "allergens" not in prod_cols:
            alter_statements.append("ALTER TABLE products ADD COLUMN allergens TEXT")
        if "variants_json" not in prod_cols:
            alter_statements.append("ALTER TABLE products ADD COLUMN variants_json TEXT")

    if "reviews" in table_names:
        rev_cols = {col["name"] for col in inspector.get_columns("reviews")}
        if "order_code" not in rev_cols:
            alter_statements.append("ALTER TABLE reviews ADD COLUMN order_code VARCHAR(20)")
        if "is_verified_buyer" not in rev_cols:
            alter_statements.append("ALTER TABLE reviews ADD COLUMN is_verified_buyer BOOLEAN DEFAULT FALSE NOT NULL")

    if alter_statements:
        with migration_engine.begin() as conn:
            for stmt in alter_statements:
                conn.execute(text(stmt))
        logger.info("Applied schema upgrades for existing tables.")


_initialized = False


def init_db(force: bool = False) -> None:
    """Create tables if missing, ensure add-on columns exist, and seed initial data idempotently."""
    global _initialized
    if _initialized and not force:
        return

    # Import models so SQLAlchemy registers metadata before create_all
    from app import models  # noqa: F401
    from app.seed import seed_initial_data

    Base.metadata.create_all(bind=migration_engine)
    _ensure_cancellation_columns()

    with SessionLocal() as db:
        seed_initial_data(db)

    _initialized = True
