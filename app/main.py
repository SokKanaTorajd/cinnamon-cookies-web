"""Main FastAPI application assembly for Cinnamon Cookies & Pastry (Modular Monolith)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.config import BASE_DIR, settings
from app.database import init_db
from app.routers import (
    admin_auth,
    admin_catalog,
    admin_customers,
    admin_dashboard,
    admin_orders,
    admin_promos,
    admin_reviews,
    admin_settings,
    orders,
    storefront,
)
from app.security import SecurityHeadersMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize database schema and seed initial data on startup."""
    init_db()
    yield


app = FastAPI(
    title=settings.BRAND_NAME,
    docs_url=None if settings.IS_PRODUCTION else "/docs",
    redoc_url=None if settings.IS_PRODUCTION else "/redoc",
    openapi_url=None if settings.IS_PRODUCTION else "/openapi.json",
    lifespan=lifespan,
)

# Attach OWASP security headers middleware
app.add_middleware(SecurityHeadersMiddleware)


@app.middleware("http")
async def ensure_initialized_middleware(request: Request, call_next):
    """Guarantee serverless cold starts initialize tables/seed before handling requests."""
    if not request.url.path.startswith("/static"):
        init_db()
    return await call_next(request)


# Mount static assets
static_dir = Path(BASE_DIR) / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Register modular domain routers
app.include_router(storefront.router)
app.include_router(orders.router)
app.include_router(admin_auth.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_orders.router)
app.include_router(admin_catalog.router)
app.include_router(admin_customers.router)
app.include_router(admin_reviews.router)
app.include_router(admin_promos.router)
app.include_router(admin_settings.router)
