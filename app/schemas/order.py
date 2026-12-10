"""Order checkout Pydantic validation schemas (strict server-side price integrity)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import PHONE_REGEX, clean_phone_number, today_wib


class OrderItemInput(BaseModel):
    """Client line-item payload — strictly forbids client-supplied prices."""

    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(..., ge=1)
    quantity: int = Field(..., ge=1, le=100)
    variant_label: Optional[str] = Field(default=None, max_length=80)

    @field_validator("variant_label")
    @classmethod
    def clean_variant_label(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = " ".join(value.strip().split())
        return cleaned if cleaned else None


class GuestOrderCreate(BaseModel):
    """Validated guest pre-order checkout payload."""

    model_config = ConfigDict(extra="forbid")

    customer_name: str = Field(..., min_length=2, max_length=100)
    customer_phone: str = Field(..., min_length=9, max_length=25)
    delivery_date: date
    delivery_method: Literal[
        "Ambil di Tempat",
        "Kurir Lokal Situbondo",
        "Ekspedisi Luar Kota",
    ]
    delivery_address: str = Field(default="", max_length=500)
    notes: Optional[str] = Field(default=None, max_length=500)
    payment_option: Literal["DP_50", "FULL"]
    promo_code: Optional[str] = Field(default=None, max_length=40)
    items: List[OrderItemInput] = Field(..., min_length=1, max_length=30)
    # Anti-spam honeypot field (must remain empty for legitimate users)
    website_url: Optional[str] = Field(default="", max_length=200)

    @field_validator("customer_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Nama pemesan minimal 2 karakter.")
        return cleaned

    @field_validator("customer_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = clean_phone_number(value)
        if not PHONE_REGEX.match(cleaned):
            raise ValueError(
                "Format nomor WhatsApp tidak valid. Gunakan format 08... atau 628..."
            )
        return cleaned

    @field_validator("delivery_date")
    @classmethod
    def validate_delivery_date(cls, value: date) -> date:
        today = today_wib()
        if value < today:
            raise ValueError("Tanggal ambil/kirim tidak boleh di masa lalu.")
        if value > today + timedelta(days=365):
            raise ValueError("Tanggal ambil/kirim maksimal 1 tahun ke depan.")
        return value

    @field_validator("promo_code")
    @classmethod
    def clean_promo_code(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = re.sub(r"\s+", "", value.strip().upper())
        return cleaned if cleaned else None

    @field_validator("notes")
    @classmethod
    def clean_notes(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None

    @model_validator(mode="after")
    def validate_address_by_method(self) -> "GuestOrderCreate":
        addr = self.delivery_address.strip()
        if self.delivery_method == "Ambil di Tempat":
            self.delivery_address = (
                addr if addr else "Ambil langsung di Dapur Cinnamon Cookies & Pastry, Situbondo"
            )
        else:
            if len(addr) < 8:
                raise ValueError(
                    "Mohon isi alamat lengkap pengiriman minimal 8 karakter (termasuk patokan/kecamatan)."
                )
            self.delivery_address = addr
        return self
