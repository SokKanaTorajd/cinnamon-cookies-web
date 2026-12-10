"""Public customer review Pydantic schema (supports both open & verified-order submissions)."""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PublicReviewCreate(BaseModel):
    """Validated public review submission (always stored pending admin approval)."""

    model_config = ConfigDict(extra="forbid")

    order_code: Optional[str] = Field(default=None, max_length=20)
    reviewer_name: Optional[str] = Field(default=None, max_length=80)
    reviewer_location: Optional[str] = Field(default=None, max_length=80)
    product_name: Optional[str] = Field(default=None, max_length=150)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=10, max_length=600)
    # Anti-spam honeypot field (must remain empty)
    website_url: Optional[str] = Field(default="", max_length=200)

    @field_validator("order_code")
    @classmethod
    def clean_order_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", "", value.strip().upper())
        return cleaned if cleaned else None

    @field_validator("reviewer_name", "reviewer_location", "product_name")
    @classmethod
    def clean_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned if cleaned else None

    @field_validator("comment")
    @classmethod
    def clean_comment(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 10:
            raise ValueError("Ulasan minimal 10 karakter agar bermanfaat bagi pelanggan lain.")
        return cleaned

    @model_validator(mode="after")
    def require_name_if_no_order_code(self) -> "PublicReviewCreate":
        if not self.order_code:
            if not self.reviewer_name or len(self.reviewer_name) < 2:
                raise ValueError("Nama pengulas minimal 2 karakter.")
        return self
