"""Public customer review Pydantic schema."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class PublicReviewCreate(BaseModel):
    """Validated public review submission (always stored pending admin approval)."""

    model_config = ConfigDict(extra="forbid")

    reviewer_name: str = Field(..., min_length=2, max_length=80)
    reviewer_location: Optional[str] = Field(default=None, max_length=80)
    product_name: Optional[str] = Field(default=None, max_length=150)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=10, max_length=600)
    # Anti-spam honeypot field (must remain empty)
    website_url: Optional[str] = Field(default="", max_length=200)

    @field_validator("reviewer_name")
    @classmethod
    def clean_reviewer_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Nama pengulas minimal 2 karakter.")
        return cleaned

    @field_validator("reviewer_location", "product_name")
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
