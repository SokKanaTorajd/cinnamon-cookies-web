"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Centralized runtime settings for Cinnamon Cookies & Pastry."""

    def __init__(self) -> None:
        self.ENV: str = os.getenv("ENV", "development").strip().lower()
        self.IS_PRODUCTION: bool = self.ENV == "production"

        # Neon PostgreSQL DATABASE_URL (fallback to local SQLite for frictionless local dev)
        raw_db_url = os.getenv("DATABASE_URL", "").strip()
        if raw_db_url.startswith("postgres://"):
            raw_db_url = raw_db_url.replace("postgres://", "postgresql://", 1)
        default_sqlite_path = Path("/tmp/cinnamon_dev.db") if os.getenv("VERCEL") else (BASE_DIR / "local_dev.db")
        self.DATABASE_URL: str = raw_db_url or f"sqlite:///{default_sqlite_path}"
        self.IS_POSTGRES: bool = self.DATABASE_URL.startswith("postgresql")

        self.BASE_URL: str = os.getenv("BASE_URL", "").strip().rstrip("/")
        self.ADMIN_PIN: str = os.getenv("ADMIN_PIN", "1234").strip()
        # Generate a process-local random fallback secret if SECRET_KEY is unset in dev
        self.SECRET_KEY: str = (
            os.getenv("SECRET_KEY", "").strip() or secrets.token_urlsafe(32)
        )
        self.ADMIN_WA_NUMBER: str = (
            os.getenv("ADMIN_WA_NUMBER", "6281234567890")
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
