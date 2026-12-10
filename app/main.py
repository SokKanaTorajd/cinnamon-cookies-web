"""Main FastAPI application assembly for Cinnamon Cookies & Pastry (Modular Monolith)."""

from __future__ import annotations

import logging
import time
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
from app.security import SecurityHeadersMiddleware, get_client_ip
from app.services.audit_service import record_system_error

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
perf_logger = logging.getLogger("cinnamon.perf")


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
async def observability_and_init_middleware(request: Request, call_next):
    """Ensure DB init on serverless cold start, track response latency, and log unhandled errors."""
    start = time.perf_counter()
    if not request.url.path.startswith("/static"):
        init_db()
    try:
        response = await call_next(request)
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        record_system_error(
            method=request.method,
            path=request.url.path,
            ip_address=get_client_ip(request),
            exc=exc,
            duration_ms=elapsed_ms,
        )
        raise

    elapsed_ms = int((time.perf_counter() - start) * 1000)
    response.headers["X-Response-Time-Ms"] = str(elapsed_ms)
    if elapsed_ms >= 1000 and not request.url.path.startswith("/static"):
        perf_logger.warning(
            "Slow request: %s %s took %dms (status=%s)",
            request.method,
            request.url.path,
            elapsed_ms,
            response.status_code,
        )
    return response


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
