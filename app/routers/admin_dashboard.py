"""Admin Dashboard controller: high-speed batched SQL queries, 30-day filter, pagination & Audit Logs."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, noload, selectinload

from app.config import settings
from app.database import get_db
from app.models import (
    DELIVERY_METHODS,
    ORDER_CHANNELS,
    AuditLog,
    Category,
    Customer,
    Order,
    Product,
    Promo,
    Review,
    utcnow_naive,
)
from app.schemas import today_wib
from app.security import ADMIN_PIN_SETTING_KEY, get_all_app_settings
from app.services.audit_service import AUDIT_CATEGORIES, AUDIT_LEVEL_META
from app.services.customer_service import build_customer_cards
from app.services.date_filter import PERIOD_OPTIONS, resolve_date_filter
from app.services.order_service import (
    build_order_cards,
    compute_channel_counts,
    compute_dashboard_kpis,
    compute_order_tab_counts,
    matches_order_tab,
)
from app.services.pagination import paginate_query, paginate_sequence
from app.services.production_service import build_kitchen_sheet, resolve_production_window
from app.services.promo_service import format_promo_benefit, get_promo_status_meta
from app.services.schedule_service import get_po_schedule_config
from app.utils import build_product_dict, get_base_url, parse_bank_lines
from app.web import FLASH_MESSAGES, require_admin_session, templates

router = APIRouter(tags=["admin-dashboard"])

VALID_SECTIONS = {"pesanan", "produksi", "katalog", "promo", "pelanggan", "ulasan", "logs", "pengaturan"}


def _fetch_sidebar_counts(db: Session, today) -> Dict[str, int]:
    """Fetch ALL sidebar badge counters in 1 single SQL round-trip."""
    err_cutoff = utcnow_naive() - timedelta(days=7)
    stmt = select(
        select(func.count(Order.id)).scalar_subquery().label("pesanan"),
        select(func.count(Order.id))
        .where(
            Order.delivery_date >= today,
            Order.delivery_date <= today + timedelta(days=2),
            Order.production_status.notin_(("DIBATALKAN", "SELESAI")),
            Order.payment_status != "MENUNGGU_BAYAR",
        )
        .scalar_subquery()
        .label("produksi"),
        select(func.count(Product.id)).scalar_subquery().label("katalog"),
        select(func.count(Promo.id))
        .where(Promo.is_active.is_(True))
        .scalar_subquery()
        .label("promo"),
        select(func.count(Customer.id)).scalar_subquery().label("pelanggan"),
        select(func.count(Review.id))
        .where(Review.is_approved.is_(False))
        .scalar_subquery()
        .label("ulasan_pending"),
        select(func.count(Review.id)).scalar_subquery().label("ulasan_total"),
        select(func.count(AuditLog.id))
        .where(AuditLog.level == "ERROR", AuditLog.created_at >= err_cutoff)
        .scalar_subquery()
        .label("logs_errors"),
        select(func.count(AuditLog.id)).scalar_subquery().label("logs_total"),
    )
    row = db.execute(stmt).one()
    return {
        "pesanan": int(row.pesanan or 0),
        "produksi": int(row.produksi or 0),
        "katalog": int(row.katalog or 0),
        "promo": int(row.promo or 0),
        "pelanggan": int(row.pelanggan or 0),
        "ulasan_pending": int(row.ulasan_pending or 0),
        "ulasan_total": int(row.ulasan_total or 0),
        "logs_errors": int(row.logs_errors or 0),
        "logs_total": int(row.logs_total or 0),
    }


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    section: str = Query(default="pesanan"),
    tab: str = Query(default="semua"),
    review_filter: str = Query(default="pending"),
    log_level: str = Query(default="all"),
    log_category: str = Query(default="all"),
    period: str = Query(default="30d"),
    date_from: str = Query(default="", max_length=20),
    date_to: str = Query(default="", max_length=20),
    prod_range: str = Query(default="3d"),
    prod_date: str = Query(default="", max_length=20),
    include_unpaid: str = Query(default="0"),
    page: int = Query(default=1, ge=1),
    q: str = Query(default="", max_length=80),
    msg: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Render Admin Dashboard with batched SQL queries (3-4 RTT total), sidebar, 6 KPIs & logs."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    active_section = section if section in VALID_SECTIONS else "pesanan"
    date_filter = resolve_date_filter(period, date_from, date_to, default_period="30d")
    search_q = q.strip()
    search_lower = search_q.lower()
    today = today_wib()

    # 1 SQL round-trip for ALL sidebar badges
    section_counts = _fetch_sidebar_counts(db, today)

    # Lightweight product list for header '+ Tambah Order' modal & review modal (1 query)
    all_products = db.execute(select(Product).order_by(Product.id.asc())).scalars().all()
    categories: List[Category] = []
    if active_section == "katalog":
        categories = (
            db.execute(select(Category).order_by(Category.sort_order.asc(), Category.id.asc()))
            .scalars()
            .all()
        )

    # Defaults for section-specific template context
    kpis: Dict[str, int] = {
        "net_cash": 0,
        "receivables": 0,
        "awaiting_verification": 0,
        "active_production": 0,
        "packing_ready": 0,
        "completed": 0,
    }
    channel_counts: Dict[str, int] = {ch: 0 for ch in ORDER_CHANNELS}
    tab_counts: Dict[str, int] = {
        "menunggu_bayar": 0,
        "antrean_baking": 0,
        "packing_siap": 0,
        "selesai": 0,
        "dibatalkan": 0,
        "semua": 0,
    }
    active_tab = tab if tab in tab_counts else "semua"
    order_cards: List[Dict[str, Any]] = []
    category_cards: List[Dict[str, Any]] = []
    paged_products: List[Product] = []
    promo_cards: List[Dict[str, Any]] = []
    customer_cards: List[Dict[str, Any]] = []
    reviews: List[Review] = []
    review_counts: Dict[str, int] = {"pending": 0, "approved": 0, "semua": 0}
    active_review_filter = review_filter if review_filter in review_counts else "pending"
    audit_logs: List[AuditLog] = []
    active_log_level = log_level.upper() if log_level.upper() in AUDIT_LEVEL_META else "all"
    active_log_category = log_category.upper() if log_category.upper() in AUDIT_CATEGORIES else "all"
    pagination = None
    prod_window = resolve_production_window(prod_range, prod_date)
    kitchen_sheet: Dict[str, Any] = {
        "baking_summary": [],
        "delivery_rows": [],
        "total_orders": 0,
        "total_units": 0,
        "unpaid_count": 0,
    }
    include_unpaid_flag = include_unpaid in ("1", "true", "on", "yes")

    # Base query params preserved by pagination links
    base_params: Dict[str, str] = {}
    if active_section != "pesanan":
        base_params["section"] = active_section
    base_params.update(date_filter.query_params())
    if search_q:
        base_params["q"] = search_q

    # ------------------------------------------------------------------
    # SECTION 1: PESANAN & DASHBOARD PRODUKSI (10 / page + lazy item load)
    # ------------------------------------------------------------------
    if active_section == "pesanan":
        if active_tab != "semua":
            base_params["tab"] = active_tab

        # Load lightweight Order headers (noload items) for KPIs & tab counts
        order_stmt = (
            select(Order)
            .options(noload(Order.items), noload(Order.customer))
            .order_by(desc(Order.created_at), desc(Order.id))
        )
        if date_filter.start_utc is not None:
            order_stmt = order_stmt.where(Order.created_at >= date_filter.start_utc)
        if date_filter.end_utc is not None:
            order_stmt = order_stmt.where(Order.created_at <= date_filter.end_utc)

        period_orders = db.execute(order_stmt).scalars().all()
        kpis = compute_dashboard_kpis(period_orders)
        channel_counts = compute_channel_counts(period_orders)
        tab_counts = compute_order_tab_counts(period_orders)

        filtered_orders: List[Order] = []
        for o in period_orders:
            if not matches_order_tab(o, active_tab):
                continue
            if search_lower:
                haystack = (
                    f"{o.order_code} {o.customer_name} {o.customer_phone} "
                    f"{o.channel} {o.promo_code or ''}"
                ).lower()
                if search_lower not in haystack:
                    continue
            filtered_orders.append(o)

        paged_headers, pagination = paginate_sequence(
            filtered_orders,
            page=page,
            per_page=10,
            base_params=base_params,
        )
        # Fetch items ONLY for the <= 10 visible orders on this page!
        if paged_headers:
            page_ids = [o.id for o in paged_headers]
            loaded_orders = (
                db.execute(
                    select(Order)
                    .options(selectinload(Order.items), noload(Order.customer))
                    .where(Order.id.in_(page_ids))
                )
                .scalars()
                .all()
            )
            by_id = {o.id: o for o in loaded_orders}
            paged_orders = [by_id[oid] for oid in page_ids if oid in by_id]
        else:
            paged_orders = []

        base_url = get_base_url(str(request.base_url))
        order_cards = build_order_cards(paged_orders, base_url)

    # ------------------------------------------------------------------
    # SECTION 1B: JADWAL BAKING / REKAP PRODUKSI HARIAN (KITCHEN SHEET)
    # ------------------------------------------------------------------
    elif active_section == "produksi":
        kitchen_sheet = build_kitchen_sheet(
            db,
            start_date=prod_window["start"],
            end_date=prod_window["end"],
            include_unpaid=include_unpaid_flag,
        )

    # ------------------------------------------------------------------
    # SECTION 2: KATALOG & KATEGORI (9 produk / halaman)
    # ------------------------------------------------------------------
    elif active_section == "katalog":
        product_count_by_cat: Dict[str, int] = {}
        for p in all_products:
            product_count_by_cat[p.category] = product_count_by_cat.get(p.category, 0) + 1
        category_cards = [
            {"category": c, "product_count": product_count_by_cat.get(c.name, 0)}
            for c in categories
        ]

        catalog_params: Dict[str, str] = {"section": "katalog"}
        if search_q:
            catalog_params["q"] = search_q
            filtered_prods = [
                p
                for p in all_products
                if search_lower in f"{p.name} {p.category} {p.description}".lower()
            ]
        else:
            filtered_prods = list(all_products)

        paged_products, pagination = paginate_sequence(
            filtered_prods,
            page=page,
            per_page=9,
            base_params=catalog_params,
        )

    # ------------------------------------------------------------------
    # SECTION 3: PROMO & DISKON (10 / halaman)
    # ------------------------------------------------------------------
    elif active_section == "promo":
        promo_stmt = select(Promo).order_by(desc(Promo.created_at), desc(Promo.id))
        if search_q:
            pattern = f"%{search_q}%"
            promo_stmt = promo_stmt.where(
                or_(Promo.code.ilike(pattern), Promo.title.ilike(pattern))
            )
        promo_params: Dict[str, str] = {"section": "promo"}
        if search_q:
            promo_params["q"] = search_q
        paged_promos, pagination = paginate_query(
            db,
            promo_stmt,
            page=page,
            per_page=10,
            base_params=promo_params,
        )
        promo_cards = [
            {
                "promo": p,
                "status_meta": get_promo_status_meta(p),
                "benefit_text": format_promo_benefit(p),
            }
            for p in paged_promos
        ]

    # ------------------------------------------------------------------
    # SECTION 4: DATA PELANGGAN & RIWAYAT ORDER (10 / halaman + 30d filter)
    # ------------------------------------------------------------------
    elif active_section == "pelanggan":
        cust_stmt = (
            select(Customer)
            .options(noload(Customer.orders))
            .order_by(desc(Customer.updated_at), desc(Customer.id))
        )
        if date_filter.start_utc is not None:
            cust_stmt = cust_stmt.where(Customer.updated_at >= date_filter.start_utc)
        if date_filter.end_utc is not None:
            cust_stmt = cust_stmt.where(Customer.updated_at <= date_filter.end_utc)
        if search_q:
            pattern = f"%{search_q}%"
            cust_stmt = cust_stmt.where(
                or_(
                    Customer.name.ilike(pattern),
                    Customer.phone.ilike(pattern),
                    Customer.address.ilike(pattern),
                    Customer.notes.ilike(pattern),
                    Customer.source.ilike(pattern),
                )
            )
        paged_customers, pagination = paginate_query(
            db,
            cust_stmt,
            page=page,
            per_page=10,
            base_params=base_params,
        )
        customer_cards = build_customer_cards(db, paged_customers)

    # ------------------------------------------------------------------
    # SECTION 5: MODERASI ULASAN (10 / halaman + 30d filter)
    # ------------------------------------------------------------------
    elif active_section == "ulasan":
        if active_review_filter != "pending":
            base_params["review_filter"] = active_review_filter

        rev_base_stmt = select(Review).order_by(desc(Review.created_at), desc(Review.id))
        if date_filter.start_utc is not None:
            rev_base_stmt = rev_base_stmt.where(Review.created_at >= date_filter.start_utc)
        if date_filter.end_utc is not None:
            rev_base_stmt = rev_base_stmt.where(Review.created_at <= date_filter.end_utc)

        period_reviews = db.execute(rev_base_stmt).scalars().all()
        review_counts = {
            "pending": sum(1 for r in period_reviews if not r.is_approved),
            "approved": sum(1 for r in period_reviews if r.is_approved),
            "semua": len(period_reviews),
        }
        if active_review_filter == "pending":
            filtered_reviews = [r for r in period_reviews if not r.is_approved]
        elif active_review_filter == "approved":
            filtered_reviews = [r for r in period_reviews if r.is_approved]
        else:
            filtered_reviews = period_reviews

        reviews, pagination = paginate_sequence(
            filtered_reviews,
            page=page,
            per_page=10,
            base_params=base_params,
        )

    # ------------------------------------------------------------------
    # SECTION 6: LOG AKTIVITAS & ERROR SISTEM (10 / halaman + 30d filter)
    # ------------------------------------------------------------------
    elif active_section == "logs":
        if active_log_level != "all":
            base_params["log_level"] = active_log_level
        if active_log_category != "all":
            base_params["log_category"] = active_log_category

        log_stmt = select(AuditLog).order_by(desc(AuditLog.created_at), desc(AuditLog.id))
        if date_filter.start_utc is not None:
            log_stmt = log_stmt.where(AuditLog.created_at >= date_filter.start_utc)
        if date_filter.end_utc is not None:
            log_stmt = log_stmt.where(AuditLog.created_at <= date_filter.end_utc)
        if active_log_level != "all":
            log_stmt = log_stmt.where(AuditLog.level == active_log_level)
        if active_log_category != "all":
            log_stmt = log_stmt.where(AuditLog.category == active_log_category)
        if search_q:
            pattern = f"%{search_q}%"
            log_stmt = log_stmt.where(
                or_(
                    AuditLog.action.ilike(pattern),
                    AuditLog.entity_ref.ilike(pattern),
                    AuditLog.message.ilike(pattern),
                    AuditLog.actor.ilike(pattern),
                )
            )
        audit_logs, pagination = paginate_query(
            db,
            log_stmt,
            page=page,
            per_page=10,
            base_params=base_params,
        )

    # ------------------------------------------------------------------
    # SECTION 7: PENGATURAN (1 single query for ALL app_settings!)
    # ------------------------------------------------------------------
    pin_setting_row = None
    po_banner_text = settings.PO_BANNER_TEXT
    po_schedule = {"daily_po_limit": 0, "blackout_dates": [], "blackout_dates_text": ""}
    if active_section == "pengaturan":
        smap = get_all_app_settings(db)
        pin_setting_row = smap.get(ADMIN_PIN_SETTING_KEY)
        banner_row = smap.get("po_banner_text")
        if banner_row is not None:
            po_banner_text = banner_row.value
        po_schedule = get_po_schedule_config(db, settings_map=smap)

    flash = FLASH_MESSAGES.get(msg) if msg else None

    return templates.TemplateResponse(
        request,
        "admin_dashboard.html",
        {
            "csrf_token": session_data["csrf"],
            "active_section": active_section,
            "active_tab": active_tab,
            "active_review_filter": active_review_filter,
            "active_log_level": active_log_level,
            "active_log_category": active_log_category,
            "audit_logs": audit_logs,
            "audit_level_meta": AUDIT_LEVEL_META,
            "audit_categories": AUDIT_CATEGORIES,
            "date_filter": date_filter,
            "period_options": PERIOD_OPTIONS,
            "pagination": pagination,
            "search_query": search_q,
            "flash": flash,
            "kpis": kpis,
            "section_counts": section_counts,
            "channel_counts": channel_counts,
            "tab_counts": tab_counts,
            "order_cards": order_cards,
            "prod_window": prod_window,
            "kitchen_sheet": kitchen_sheet,
            "include_unpaid": include_unpaid_flag,
            "products": paged_products,
            "all_products": all_products,
            "products_json": [build_product_dict(p) for p in all_products],
            "categories": categories,
            "category_cards": category_cards,
            "promo_cards": promo_cards,
            "customer_cards": customer_cards,
            "reviews": reviews,
            "review_counts": review_counts,
            "channels": list(ORDER_CHANNELS),
            "delivery_methods": list(DELIVERY_METHODS),
            "today_iso": today.isoformat(),
            "default_delivery_iso": (today + timedelta(days=2)).isoformat(),
            "pin_has_custom_db": pin_setting_row is not None,
            "pin_updated_at": pin_setting_row.updated_at if pin_setting_row else None,
            "po_banner_text": po_banner_text,
            "po_schedule": po_schedule,
            "bank_lines": parse_bank_lines(),
        },
    )
