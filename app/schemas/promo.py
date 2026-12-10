"""Promo validation Pydantic schema."""

from __future__ import annotations

import re
from typing import List

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.order import OrderItemInput


class PromoValidateRequest(BaseModel):
    """Server-side promo code validation payload (prices always fetched from DB)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=2, max_length=40)
    items: List[OrderItemInput] = Field(..., min_length=1, max_length=30)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        cleaned = re.sub(r"\s+", "", value.strip().upper())
        if len(cleaned) < 2:
            raise ValueError("Kode promo minimal 2 karakter.")
        return cleaned
