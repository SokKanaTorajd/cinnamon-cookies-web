"""Baseline schema including products variants/allergens, promos, CRM, reviews, and rate limits.

Revision ID: 0001_initial_modular_schema
Revises:
Create Date: 2026-12-10
"""

from __future__ import annotations

from alembic import op

from app import models  # noqa: F401
from app.database import Base

revision = "0001_initial_modular_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
