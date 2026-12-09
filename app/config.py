"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
# Load .env.local first (written by `neon deploy` / `neon env pull`), then fallback to .env
load_dotenv(BASE_DIR / ".env.local")
load_dotenv(BASE_DIR / ".env")


def _normalize_pg_url(raw: str) -> str:
    url = raw.strip()
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


class Settings:
    """Centralized runtime settings for Cinnamon Cookies & Pastry."""

    def __init__(self) -> None:
        self.ENV: str = os.getenv("ENV", "development").strip().lower()
        self.IS_PRODUCTION: bool = self.ENV == "production"
        self.IS_VERCEL: bool = bool(os.getenv("VERCEL"))

        # Neon PostgreSQL pooled URL for serverless runtime traffic (with Vercel integration fallback)
        raw_db_url = _normalize_pg_url(
            os.getenv("DATABASE_URL") or os.getenv("POSTGRES_URL") or ""
        )
        default_sqlite_path = Path("/tmp/cinnamon_dev.db") if self.IS_VERCEL else (BASE_DIR / "local_dev.db")
        self.DATABASE_URL: str = raw_db_url or f"sqlite:///{default_sqlite_path}"
        self.IS_POSTGRES: bool = self.DATABASE_URL.startswith("postgresql")

        # Neon direct/unpooled URL for DDL/schema migrations (per Neon best practices)
        raw_unpooled_url = _normalize_pg_url(
            os.getenv("DATABASE_URL_UNPOOLED") or os.getenv("POSTGRES_URL_NON_POOLING") or ""
        )
        self.DATABASE_URL_UNPOOLED: str = raw_unpooled_url or self.DATABASE_URL

        self.BASE_URL: str = os.getenv("BASE_URL", "").strip().rstrip("/")
        self.ADMIN_PIN: str = os.getenv("ADMIN_PIN", "1234").strip()
        # Generate a process-local random fallback secret if SECRET_KEY is unset in dev
        raw_secret = os.getenv("SECRET_KEY", "").strip()
        self.HAS_EXPLICIT_SECRET_KEY: bool = bool(raw_secret)
        self.SECRET_KEY: str = raw_secret or secrets.token_urlsafe(32)
        self.ADMIN_WA_NUMBER: str = (
            os.getenv("ADMIN_WA_NUMBER", "6285175005490")
            .strip()
            .lstrip("+")
            .replace(" ", "")
            .replace("-", "")
        )
        self.BANK_INFO: str = os.getenv(
            "BANK_INFO",
            "BCA 1234567890 a.n. Cinnamon Cookies & Pastry (Situbondo) | "
            "BRI 0987654321 a.n. Cinnamon Cookies & Pastry | "
            "Tersedia QRIS melalui chat WhatsApp Admin.",
        ).strip()
        self.PO_BANNER_TEXT: str = os.getenv(
            "PO_BANNER_TEXT",
            "Open PO Kue Lebaran & Mingguan — Slot Terbatas! Freshly baked langsung dari dapur Situbondo.",
        ).strip()

        # Brand metadata
        self.BRAND_NAME: str = "Cinnamon Cookies & Pastry"
        self.BRAND_TAGLINE: str = "Homemade, special for you."
        self.BRAND_LOCATION: str = "Situbondo, Jawa Timur"
        self.INSTAGRAM_HANDLE: str = "@cinnamon.cookiespastry"
        self.INSTAGRAM_URL: str = "https://instagram.com/cinnamon.cookiespastry"
        self.TIKTOK_URL: str = "https://tiktok.com/@cinnamon.cookiespastry"
        self.SHOPEE_URL: str = "https://shopee.co.id/cinnamon.cookiespastry"

        # Session & rate limit settings
        self.ADMIN_COOKIE_NAME: str = "cinnamon_admin_session"
        self.SESSION_MAX_AGE_SECONDS: int = 12 * 60 * 60  # 12 hours
        self.LOGIN_MAX_ATTEMPTS: int = 5
        self.LOGIN_WINDOW_MINUTES: int = 15


settings = Settings()
