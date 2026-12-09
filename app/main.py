"""Main FastAPI application for Cinnamon Cookies & Pastry (Situbondo, Jawa Timur)."""

from __future__ import annotations

import csv
import io
import re
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import BASE_DIR, settings
from app.database import get_db, init_db
from app.models import (
    DELIVERY_METHODS,
    ORDER_CHANNELS,
    PRODUCT_CATEGORIES,
    Order,
    OrderItem,
    Product,
    utcnow_naive,
)
from app.schemas import GuestOrderCreate, clean_phone_number, today_wib
from app.security import (
    SecurityHeadersMiddleware,
    clear_failed_logins,
    create_admin_session_token,
    generate_order_code,
    get_admin_session,
    get_client_ip,
    is_login_rate_limited,
    mask_customer_name,
    mask_phone_number,
    record_failed_login,
    sanitize_csv_cell,
    verify_admin_pin,
    verify_csrf_token,
)
from app.utils import (
    NEXT_STAGE_MAP,
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    TRACKING_STEPS,
    build_admin_cancel_wa_url,
    build_admin_pelunasan_wa_url,
    build_admin_update_wa_url,
    build_guest_change_cancel_wa_url,
    build_guest_checkout_wa_url,
    build_product_dict,
    expected_initial_transfer,
    format_datetime_wib,
    format_rupiah,
    format_tanggal_id,
    get_base_url,
    is_unpaid_over_24h,
    normalize_wa_number,
    parse_bank_lines,
)

FLASH_MESSAGES: Dict[str, Dict[str, str]] = {
    "payment_confirmed": {
        "tone": "success",
        "text": "Pembayaran berhasil dikonfirmasi! Pesanan otomatis masuk ke Antrean Baking.",
    },
    "stage_updated": {
        "tone": "success",
        "text": "Tahap produksi pesanan berhasil diperbarui.",
    },
    "marked_paid": {
        "tone": "success",
        "text": "Pelunasan tercatat! Status pembayaran kini Lunas.",
    },
    "order_cancelled": {
        "tone": "warning",
        "text": "Pesanan telah dibatalkan dan tercatat di tab Dibatalkan.",
    },
    "manual_created": {
        "tone": "success",
        "text": "Order manual baru berhasil disimpan ke database.",
    },
    "invalid_action": {
        "tone": "error",
        "text": "Aksi tidak valid atau pesanan sudah tidak dapat diubah.",
    },
    "csrf_error": {
        "tone": "error",
        "text": "Sesi keamanan tidak valid. Silakan muat ulang halaman dan coba lagi.",
    },
}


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

# Configure Jinja2 templates (auto-escaping is enabled by default for .html)
templates = Jinja2Templates(directory=str(Path(BASE_DIR) / "templates"))
templates.env.filters["rupiah"] = format_rupiah
templates.env.filters["tanggal_id"] = format_tanggal_id
templates.env.filters["datetime_wib"] = format_datetime_wib
templates.env.filters["mask_name"] = mask_customer_name
templates.env.filters["mask_phone"] = mask_phone_number
templates.env.globals["settings"] = settings
templates.env.globals["PAYMENT_STATUS_META"] = PAYMENT_STATUS_META
templates.env.globals["PRODUCTION_STATUS_META"] = PRODUCTION_STATUS_META


def _require_admin_session(request: Request) -> Optional[Dict[str, Any]]:
    return get_admin_session(request)


def _admin_redirect(tab: str = "semua", msg: Optional[str] = None, q: str = "") -> RedirectResponse:
    params: Dict[str, str] = {}
    if tab and tab != "semua":
        params["tab"] = tab
    if msg:
        params["msg"] = msg
    if q:
        params["q"] = q
    query_str = f"?{urlencode(params)}" if params else ""
    return RedirectResponse(url=f"/admin{query_str}", status_code=status.HTTP_303_SEE_OTHER)


# ==============================================================================
# 1. PUBLIC STOREFRONT & COMPANY PROFILE
# ==============================================================================


@app.get("/", response_class=HTMLResponse)
def storefront(request: Request, db: Session = Depends(get_db)):
    """Public mobile-first storefront with interactive catalog & Alpine.js cart drawer."""
    products = (
        db.execute(
            select(Product)
            .where(Product.is_available.is_(True))
            .order_by(Product.id.asc())
        )
        .scalars()
        .all()
    )
    today = today_wib()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "products": products,
            "products_json": [build_product_dict(p) for p in products],
            "categories": list(PRODUCT_CATEGORIES),
            "delivery_methods": list(DELIVERY_METHODS),
            "today_iso": today.isoformat(),
            "default_delivery_iso": (today + timedelta(days=2)).isoformat(),
            "admin_wa_url": f"https://wa.me/{settings.ADMIN_WA_NUMBER}",
        },
    )


# ==============================================================================
# 2. GUEST PRE-ORDER CHECKOUT API (SERVER-SIDE PRICING & ANTI-SPAM)
# ==============================================================================


@app.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_guest_order(
    payload: GuestOrderCreate,
    db: Session = Depends(get_db),
):
    """Create a guest Pre-Order with strict server-side pricing and anti-spam honeypot."""
    # Anti-spam honeypot check: reject silently without writing to database
    if payload.website_url and payload.website_url.strip():
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Permintaan tidak dapat diproses. Silakan coba lagi."},
        )

    # Aggregate quantities per product_id and enforce per-product max quantity <= 100
    qty_by_product: Dict[int, int] = {}
    for item in payload.items:
        qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.quantity
        if qty_by_product[item.product_id] > 100:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Jumlah pesanan maksimal 100 item per produk.",
            )

    # Fetch authoritative prices directly from PostgreSQL
    db_products = (
        db.execute(
            select(Product).where(
                Product.id.in_(list(qty_by_product.keys())),
                Product.is_available.is_(True),
            )
        )
        .scalars()
        .all()
    )
    product_map = {p.id: p for p in db_products}
    if len(product_map) != len(qty_by_product):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Salah satu produk di keranjang sedang tidak tersedia. Mohon muat ulang halaman.",
        )

    order_items: List[OrderItem] = []
    total_amount = 0
    for pid, qty in qty_by_product.items():
        product = product_map[pid]
        subtotal = product.price * qty
        total_amount += subtotal
        order_items.append(
            OrderItem(
                product_name=product.name,
                unit_price=product.price,
                quantity=qty,
                subtotal=subtotal,
            )
        )

    order_code = generate_order_code(db)
    order = Order(
        order_code=order_code,
        channel="Website",
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        delivery_date=payload.delivery_date,
        delivery_method=payload.delivery_method,
        delivery_address=payload.delivery_address,
        notes=payload.notes,
        total_amount=total_amount,
        payment_option=payload.payment_option,
        paid_amount=0,
        remaining_amount=total_amount,
        payment_status="MENUNGGU_BAYAR",
        production_status="MENUNGGU_KONFIRMASI",
        refunded_amount=0,
        items=order_items,
    )
    db.add(order)
    db.commit()
    db.refresh(order)

    return {
        "order_code": order.order_code,
        "total_amount": order.total_amount,
        "expected_transfer": expected_initial_transfer(order),
        "redirect_url": f"/order/{order.order_code}",
    }


# ==============================================================================
# 3. GUEST ORDER TRACKING & MAGIC CONFIRMATION PAGE (PII MASKED)
# ==============================================================================


@app.get("/cek-pesanan", response_class=HTMLResponse)
def cek_pesanan(
    request: Request,
    q: str = Query(default="", max_length=60),
    db: Session = Depends(get_db),
):
    """Search guest orders by Order Code or WhatsApp Phone Number (with PII masking)."""
    query_str = q.strip()
    orders: List[Order] = []
    searched = bool(query_str)

    if searched:
        upper_q = query_str.upper()
        # Check exact order_code match first
        exact_order = db.execute(
            select(Order).where(Order.order_code == upper_q)
        ).scalar_one_or_none()
        if exact_order is not None:
            return RedirectResponse(
                url=f"/order/{exact_order.order_code}",
                status_code=status.HTTP_303_SEE_OTHER,
            )

        # Otherwise match by normalized Indonesian phone number (08... and 628... variants)
        digits = re.sub(r"\D", "", query_str)
        if len(digits) >= 9:
            wa_62 = normalize_wa_number(digits)
            local_0 = "0" + wa_62[2:] if wa_62.startswith("62") else digits
            candidates = {digits, wa_62, local_0, f"+{wa_62}"}
            orders = (
                db.execute(
                    select(Order)
                    .where(Order.customer_phone.in_(list(candidates)))
                    .order_by(desc(Order.created_at))
                    .limit(20)
                )
                .scalars()
                .all()
            )

    return templates.TemplateResponse(
        request,
        "cek_pesanan.html",
        {
            "query": query_str,
            "searched": searched,
            "orders": orders,
        },
    )


@app.get("/order/{order_code}", response_class=HTMLResponse)
def order_detail(
    order_code: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Public confirmation & magic tracking page with masked PII and WhatsApp CTA."""
    normalized_code = order_code.strip().upper()
    order = db.execute(
        select(Order).where(Order.order_code == normalized_code)
    ).scalar_one_or_none()

    if order is None:
        return templates.TemplateResponse(
            request,
            "order_detail.html",
            {
                "order": None,
                "not_found_code": normalized_code,
            },
            status_code=status.HTTP_404_NOT_FOUND,
        )

    base_url = get_base_url(str(request.base_url))
    prod_meta = PRODUCTION_STATUS_META.get(order.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"])
    pay_meta = PAYMENT_STATUS_META.get(order.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"])
    step_idx = int(prod_meta["step_index"])

    return templates.TemplateResponse(
        request,
        "order_detail.html",
        {
            "order": order,
            "masked_name": mask_customer_name(order.customer_name),
            "masked_phone": mask_phone_number(order.customer_phone),
            "prod_meta": prod_meta,
            "pay_meta": pay_meta,
            "tracking_steps": TRACKING_STEPS,
            "current_step_index": step_idx,
            "bank_lines": parse_bank_lines(),
            "expected_transfer": expected_initial_transfer(order),
            "dp_remaining_estimate": order.total_amount - expected_initial_transfer(order),
            "wa_checkout_url": build_guest_checkout_wa_url(order, base_url),
            "wa_change_cancel_url": build_guest_change_cancel_wa_url(order),
            "tracking_url": f"{base_url}/order/{order.order_code}",
        },
    )


# ==============================================================================
# 4. MAMA-FRIENDLY LITE ADMIN DASHBOARD (PIN + CSRF + RATE LIMITING)
# ==============================================================================


@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    """Render Admin PIN login screen (or redirect if already authenticated)."""
    if get_admin_session(request) is not None:
        return RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request,
        "admin_login.html",
        {"error": None, "rate_limited": False},
    )


@app.post("/admin/login", response_class=HTMLResponse)
def admin_login_submit(
    request: Request,
    pin: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Validate Admin PIN with constant-time comparison and per-IP rate limiting."""
    client_ip = get_client_ip(request)
    limited, _ = is_login_rate_limited(db, client_ip)
    if limited:
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {
                "error": (
                    f"Terlalu banyak percobaan PIN salah. Demi keamanan, "
                    f"mohon tunggu {settings.LOGIN_WINDOW_MINUTES} menit sebelum mencoba lagi."
                ),
                "rate_limited": True,
            },
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    if not verify_admin_pin(pin):
        record_failed_login(db, client_ip)
        limited_now, remaining = is_login_rate_limited(db, client_ip)
        if limited_now:
            msg = (
                f"PIN salah. Akun terkunci sementara selama {settings.LOGIN_WINDOW_MINUTES} menit "
                f"karena percobaan melebihi batas."
            )
            code = status.HTTP_429_TOO_MANY_REQUESTS
        else:
            msg = f"PIN tidak cocok. Sisa percobaan: {remaining} kali."
            code = status.HTTP_401_UNAUTHORIZED
        return templates.TemplateResponse(
            request,
            "admin_login.html",
            {"error": msg, "rate_limited": limited_now},
            status_code=code,
        )

    clear_failed_logins(db, client_ip)
    signed_cookie, _ = create_admin_session_token()
    response = RedirectResponse(url="/admin", status_code=status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        key=settings.ADMIN_COOKIE_NAME,
        value=signed_cookie,
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=settings.IS_PRODUCTION,
        samesite="lax",
        path="/",
    )
    return response


@app.post("/admin/logout")
def admin_logout(
    request: Request,
    csrf_token: str = Form(default=""),
):
    """Log out admin and clear signed session cookie (CSRF-protected)."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(msg="csrf_error")

    response = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    response.delete_cookie(key=settings.ADMIN_COOKIE_NAME, path="/")
    return response


@app.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    tab: str = Query(default="semua"),
    q: str = Query(default="", max_length=80),
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Mama-friendly Lite Admin Dashboard with Net Cash KPIs, 1-click stages, cancellation & manual order."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    all_orders = (
        db.execute(select(Order).order_by(desc(Order.created_at))).scalars().all()
    )
    products = (
        db.execute(select(Product).order_by(Product.id.asc())).scalars().all()
    )

    # Updated KPI Calculations (including refund & forfeited DP handling)
    # 1. Uang Masuk Riil (Net Cash) = SUM(paid_amount - refunded_amount) across ALL orders
    net_cash_received = sum((o.paid_amount - o.refunded_amount) for o in all_orders)
    # 2. Sisa Piutang = SUM(remaining_amount) excluding DIBATALKAN orders
    total_receivables = sum(
        o.remaining_amount for o in all_orders if o.production_status != "DIBATALKAN"
    )
    # 3. Menunggu Verifikasi Transfer = count of active MENUNGGU_BAYAR
    awaiting_verification_count = sum(
        1
        for o in all_orders
        if o.payment_status == "MENUNGGU_BAYAR" and o.production_status != "DIBATALKAN"
    )
    # 4. Antrean Produksi Aktif = count of ANTRIAN_BAKING or PROSES_BAKING
    active_production_count = sum(
        1
        for o in all_orders
        if o.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
    )

    # Channel breakdown across all orders
    channel_counts: Dict[str, int] = {ch: 0 for ch in ORDER_CHANNELS}
    for o in all_orders:
        if o.channel in channel_counts:
            channel_counts[o.channel] += 1
        else:
            channel_counts[o.channel] = 1

    # Tab counts
    tab_counts = {
        "menunggu_bayar": sum(
            1
            for o in all_orders
            if o.payment_status == "MENUNGGU_BAYAR" and o.production_status != "DIBATALKAN"
        ),
        "antrean_baking": sum(
            1 for o in all_orders if o.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
        ),
        "packing_siap": sum(
            1 for o in all_orders if o.production_status in ("PACKING_QC", "SIAP_KIRIM")
        ),
        "selesai": sum(1 for o in all_orders if o.production_status == "SELESAI"),
        "dibatalkan": sum(1 for o in all_orders if o.production_status == "DIBATALKAN"),
        "semua": len(all_orders),
    }

    valid_tabs = set(tab_counts.keys())
    active_tab = tab if tab in valid_tabs else "semua"

    def _matches_tab(o: Order) -> bool:
        if active_tab == "menunggu_bayar":
            return o.payment_status == "MENUNGGU_BAYAR" and o.production_status != "DIBATALKAN"
        if active_tab == "antrean_baking":
            return o.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
        if active_tab == "packing_siap":
            return o.production_status in ("PACKING_QC", "SIAP_KIRIM")
        if active_tab == "selesai":
            return o.production_status == "SELESAI"
        if active_tab == "dibatalkan":
            return o.production_status == "DIBATALKAN"
        return True

    search_q = q.strip().lower()
    filtered_orders: List[Order] = []
    for o in all_orders:
        if not _matches_tab(o):
            continue
        if search_q:
            haystack = f"{o.order_code} {o.customer_name} {o.customer_phone} {o.channel}".lower()
            if search_q not in haystack:
                continue
        filtered_orders.append(o)

    base_url = get_base_url(str(request.base_url))
    order_cards: List[Dict[str, Any]] = []
    for o in filtered_orders:
        order_cards.append(
            {
                "order": o,
                "pay_meta": PAYMENT_STATUS_META.get(o.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"]),
                "prod_meta": PRODUCTION_STATUS_META.get(
                    o.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"]
                ),
                "over_24h": is_unpaid_over_24h(o),
                "next_stage": NEXT_STAGE_MAP.get(o.production_status),
                "dp_half": o.total_amount // 2,
                "wa_pelunasan_url": build_admin_pelunasan_wa_url(o, base_url),
                "wa_update_url": build_admin_update_wa_url(o, base_url),
                "wa_cancel_url": build_admin_cancel_wa_url(o, base_url),
                "highlight_pelunasan": (
                    o.payment_status == "DP_TERKONFIRMASI"
                    and o.production_status in ("PACKING_QC", "SIAP_KIRIM")
                ),
            }
        )

    flash = FLASH_MESSAGES.get(msg) if msg else None
    today = today_wib()

    return templates.TemplateResponse(
        request,
        "admin_dashboard.html",
        {
            "csrf_token": session_data["csrf"],
            "active_tab": active_tab,
            "search_query": q.strip(),
            "flash": flash,
            "kpis": {
                "net_cash": net_cash_received,
                "receivables": total_receivables,
                "awaiting_verification": awaiting_verification_count,
                "active_production": active_production_count,
            },
            "channel_counts": channel_counts,
            "tab_counts": tab_counts,
            "order_cards": order_cards,
            "products": products,
            "products_json": [build_product_dict(p) for p in products],
            "channels": list(ORDER_CHANNELS),
            "delivery_methods": list(DELIVERY_METHODS),
            "default_delivery_iso": (today + timedelta(days=2)).isoformat(),
        },
    )


@app.post("/admin/orders/{order_code}/confirm-payment")
def admin_confirm_payment(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    confirm_type: str = Form(...),
    return_tab: str = Form(default="semua"),
    db: Session = Depends(get_db),
):
    """Confirm DP 50% or Full payment and automatically advance order into ANTRIAN_BAKING."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(tab=return_tab, msg="csrf_error")

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status == "DIBATALKAN":
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    if confirm_type == "DP_50":
        dp_amount = order.total_amount // 2
        order.payment_option = "DP_50"
        order.paid_amount = dp_amount
        order.remaining_amount = order.total_amount - dp_amount
        order.payment_status = "DP_TERKONFIRMASI"
    elif confirm_type == "FULL":
        order.paid_amount = order.total_amount
        order.remaining_amount = 0
        order.payment_status = "LUNAS"
    else:
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    if order.production_status == "MENUNGGU_KONFIRMASI":
        order.production_status = "ANTRIAN_BAKING"

    db.commit()
    return _admin_redirect(tab=return_tab, msg="payment_confirmed")


@app.post("/admin/orders/{order_code}/update-stage")
def admin_update_stage(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    next_status: str = Form(...),
    return_tab: str = Form(default="semua"),
    db: Session = Depends(get_db),
):
    """Advance production stage with 1 click (only for confirmed non-cancelled orders)."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(tab=return_tab, msg="csrf_error")

    allowed_stages = {"ANTRIAN_BAKING", "PROSES_BAKING", "PACKING_QC", "SIAP_KIRIM", "SELESAI"}
    if next_status not in allowed_stages:
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if (
        order is None
        or order.production_status == "DIBATALKAN"
        or order.payment_status == "MENUNGGU_BAYAR"
    ):
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    order.production_status = next_status
    db.commit()
    return _admin_redirect(tab=return_tab, msg="stage_updated")


@app.post("/admin/orders/{order_code}/mark-paid")
def admin_mark_paid(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    return_tab: str = Form(default="semua"),
    db: Session = Depends(get_db),
):
    """Mark an active DP or unpaid order as fully paid (LUNAS)."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(tab=return_tab, msg="csrf_error")

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status == "DIBATALKAN":
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    order.paid_amount = order.total_amount
    order.remaining_amount = 0
    order.payment_status = "LUNAS"
    if order.production_status == "MENUNGGU_KONFIRMASI":
        order.production_status = "ANTRIAN_BAKING"

    db.commit()
    return _admin_redirect(tab=return_tab, msg="marked_paid")


@app.post("/admin/orders/{order_code}/cancel")
def admin_cancel_order(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    cancel_reason: str = Form(...),
    refund_decision: Optional[str] = Form(default=None),
    refund_amount: Optional[str] = Form(default=None),
    return_tab: str = Form(default="dibatalkan"),
    db: Session = Depends(get_db),
):
    """Cancel an order with reason tracking and mandatory refund/forfeit-DP handling if paid_amount > 0."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(tab=return_tab, msg="csrf_error")

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status == "DIBATALKAN":
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    reason_clean = cancel_reason.strip()[:300]
    if len(reason_clean) < 2:
        return _admin_redirect(tab=return_tab, msg="invalid_action")

    if order.paid_amount > 0:
        if refund_decision == "REFUND":
            try:
                parsed_refund = (
                    int(re.sub(r"\D", "", refund_amount))
                    if refund_amount and refund_amount.strip()
                    else order.paid_amount
                )
            except ValueError:
                return _admin_redirect(tab=return_tab, msg="invalid_action")
            if parsed_refund < 0 or parsed_refund > order.paid_amount:
                return _admin_redirect(tab=return_tab, msg="invalid_action")
            order.refunded_amount = parsed_refund
            order.payment_status = "REFUNDED"
        elif refund_decision == "DP_HANGUS":
            order.refunded_amount = 0
            order.payment_status = "DP_HANGUS"
        else:
            # Required choice when paid_amount > 0
            return _admin_redirect(tab=return_tab, msg="invalid_action")
    else:
        order.refunded_amount = 0

    order.production_status = "DIBATALKAN"
    order.remaining_amount = 0
    order.cancel_reason = reason_clean
    order.cancelled_at = utcnow_naive()

    db.commit()
    return _admin_redirect(tab="dibatalkan", msg="order_cancelled")


@app.post("/admin/orders/manual")
def admin_create_manual_order(
    request: Request,
    csrf_token: str = Form(...),
    channel: str = Form(...),
    customer_name: str = Form(...),
    customer_phone: str = Form(...),
    delivery_date_str: str = Form(..., alias="delivery_date"),
    delivery_method: str = Form(...),
    delivery_address: str = Form(default=""),
    notes: str = Form(default=""),
    payment_option: str = Form(default="DP_50"),
    initial_payment_status: str = Form(default="MENUNGGU_BAYAR"),
    product_id: List[int] = Form(...),
    quantity: List[int] = Form(...),
    db: Session = Depends(get_db),
):
    """Record a manual order (WhatsApp, Instagram, Shopee, Offline, Website) directly into PostgreSQL."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return _admin_redirect(msg="csrf_error")

    if channel not in ORDER_CHANNELS or delivery_method not in DELIVERY_METHODS:
        return _admin_redirect(msg="invalid_action")
    if payment_option not in ("DP_50", "FULL"):
        return _admin_redirect(msg="invalid_action")
    if initial_payment_status not in ("MENUNGGU_BAYAR", "DP_TERKONFIRMASI", "LUNAS"):
        return _admin_redirect(msg="invalid_action")

    try:
        parsed_delivery_date = date.fromisoformat(delivery_date_str.strip())
    except ValueError:
        return _admin_redirect(msg="invalid_action")

    name_clean = " ".join(customer_name.strip().split())[:100]
    phone_clean = clean_phone_number(customer_phone)[:25]
    if len(name_clean) < 2 or len(phone_clean) < 8:
        return _admin_redirect(msg="invalid_action")

    if len(product_id) != len(quantity) or not product_id:
        return _admin_redirect(msg="invalid_action")

    qty_by_pid: Dict[int, int] = {}
    for pid, qty in zip(product_id, quantity):
        if qty < 1 or qty > 100:
            return _admin_redirect(msg="invalid_action")
        qty_by_pid[pid] = qty_by_pid.get(pid, 0) + qty

    db_products = (
        db.execute(select(Product).where(Product.id.in_(list(qty_by_pid.keys()))))
        .scalars()
        .all()
    )
    product_map = {p.id: p for p in db_products}
    if len(product_map) != len(qty_by_pid):
        return _admin_redirect(msg="invalid_action")

    order_items: List[OrderItem] = []
    total_amount = 0
    for pid, qty in qty_by_pid.items():
        p = product_map[pid]
        sub = p.price * qty
        total_amount += sub
        order_items.append(
            OrderItem(product_name=p.name, unit_price=p.price, quantity=qty, subtotal=sub)
        )

    if initial_payment_status == "LUNAS":
        paid_amount = total_amount
        remaining_amount = 0
        production_status = "ANTRIAN_BAKING"
    elif initial_payment_status == "DP_TERKONFIRMASI":
        paid_amount = total_amount // 2
        remaining_amount = total_amount - paid_amount
        payment_option = "DP_50"
        production_status = "ANTRIAN_BAKING"
    else:
        paid_amount = 0
        remaining_amount = total_amount
        production_status = "MENUNGGU_KONFIRMASI"

    address_clean = delivery_address.strip()[:500]
    if not address_clean and delivery_method == "Ambil di Tempat":
        address_clean = "Ambil langsung di Dapur Cinnamon Cookies & Pastry, Situbondo"

    order = Order(
        order_code=generate_order_code(db),
        channel=channel,
        customer_name=name_clean,
        customer_phone=phone_clean,
        delivery_date=parsed_delivery_date,
        delivery_method=delivery_method,
        delivery_address=address_clean or "-",
        notes=notes.strip()[:500] or None,
        total_amount=total_amount,
        payment_option=payment_option,
        paid_amount=paid_amount,
        remaining_amount=remaining_amount,
        payment_status=initial_payment_status,
        production_status=production_status,
        refunded_amount=0,
        items=order_items,
    )
    db.add(order)
    db.commit()
    return _admin_redirect(tab="semua", msg="manual_created")


@app.get("/admin/export-csv")
def admin_export_csv(request: Request, db: Session = Depends(get_db)):
    """Stream bookkeeping CSV with OWASP CSV Formula Injection sanitization."""
    session_data = _require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    orders = db.execute(select(Order).order_by(desc(Order.created_at))).scalars().all()

    buffer = io.StringIO()
    # UTF-8 BOM for clean Excel import on Windows/Mac
    buffer.write("\ufeff")
    writer = csv.writer(buffer)

    writer.writerow(
        [
            "Kode Order",
            "Waktu Order (WIB)",
            "Channel",
            "Nama Pemesan",
            "Nomor WhatsApp",
            "Tanggal Ambil/Kirim",
            "Metode Pengiriman",
            "Alamat Pengiriman",
            "Daftar Kue",
            "Total (Rp)",
            "Opsi Bayar",
            "Sudah Dibayar (Rp)",
            "Sisa Tagihan (Rp)",
            "Status Pembayaran",
            "Status Produksi",
            "cancel_reason",
            "refunded_amount",
            "Catatan",
        ]
    )

    for o in orders:
        items_summary = "; ".join(f"{it.product_name} x{it.quantity}" for it in o.items)
        row = [
            o.order_code,
            format_datetime_wib(o.created_at),
            o.channel,
            o.customer_name,
            o.customer_phone,
            o.delivery_date.isoformat(),
            o.delivery_method,
            o.delivery_address,
            items_summary,
            o.total_amount,
            o.payment_option,
            o.paid_amount,
            o.remaining_amount,
            o.payment_status,
            o.production_status,
            o.cancel_reason or "",
            o.refunded_amount,
            o.notes or "",
        ]
        writer.writerow([sanitize_csv_cell(cell) for cell in row])

    buffer.seek(0)
    filename = f"rekap-pesanan-cinnamon-{today_wib().isoformat()}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
