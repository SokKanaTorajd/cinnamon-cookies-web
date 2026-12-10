"""Admin Dashboard controller: dispatches section queries with 30-day default filter & pagination."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    DELIVERY_METHODS,
    ORDER_CHANNELS,
    AppSetting,
    Category,
    Customer,
    Order,
    Product,
    Promo,
    Review,
)
from app.schemas import today_wib
from app.security import ADMIN_PIN_SETTING_KEY, get_app_setting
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

VALID_SECTIONS = {"pesanan", "produksi", "katalog", "promo", "pelanggan", "ulasan", "pengaturan"}


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    section: str = Query(default="pesanan"),
    tab: str = Query(default="semua"),
    review_filter: str = Query(default="pending"),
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
    """Render Admin Dashboard with collapsible left sidebar, 30-day filter, 6 KPIs, & pagination."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    active_section = section if section in VALID_SECTIONS else "pesanan"
    date_filter = resolve_date_filter(period, date_from, date_to, default_period="30d")
    search_q = q.strip()
    search_lower = search_q.lower()

    today = today_wib()

    # Lightweight SQL counts for collapsible sidebar badges
    section_counts = {
        "pesanan": int(db.execute(select(func.count(Order.id))).scalar_one() or 0),
        "produksi": int(
            db.execute(
                select(func.count(Order.id)).where(
                    Order.delivery_date >= today,
                    Order.delivery_date <= today + timedelta(days=2),
                    Order.production_status.notin_(("DIBATALKAN", "SELESAI")),
                    Order.payment_status != "MENUNGGU_BAYAR",
                )
            ).scalar_one()
            or 0
        ),
        "katalog": int(db.execute(select(func.count(Product.id))).scalar_one() or 0),
        "promo": int(
            db.execute(select(func.count(Promo.id)).where(Promo.is_active.is_(True))).scalar_one()
            or 0
        ),
        "pelanggan": int(db.execute(select(func.count(Customer.id))).scalar_one() or 0),
        "ulasan_pending": int(
            db.execute(select(func.count(Review.id)).where(Review.is_approved.is_(False))).scalar_one()
            or 0
        ),
        "ulasan_total": int(db.execute(select(func.count(Review.id))).scalar_one() or 0),
    }

    # Products & categories needed across modals (manual order, review product select, catalog)
    all_products = db.execute(select(Product).order_by(Product.id.asc())).scalars().all()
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
    # SECTION 1: PESANAN & DASHBOARD PRODUKSI (10 / page + 30d default)
    # ------------------------------------------------------------------
    if active_section == "pesanan":
        if active_tab != "semua":
            base_params["tab"] = active_tab

        order_stmt = select(Order).order_by(desc(Order.created_at), desc(Order.id))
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

        paged_orders, pagination = paginate_sequence(
            filtered_orders,
            page=page,
            per_page=10,
            base_params=base_params,
        )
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

        prod_stmt = select(Product).order_by(Product.id.asc())
        if search_q:
            pattern = f"%{search_q}%"
            prod_stmt = prod_stmt.where(
                or_(
                    Product.name.ilike(pattern),
                    Product.category.ilike(pattern),
                    Product.description.ilike(pattern),
                )
            )
        # Catalog pagination does not depend on period filter
        catalog_params: Dict[str, str] = {"section": "katalog"}
        if search_q:
            catalog_params["q"] = search_q
        paged_products, pagination = paginate_query(
            db,
            prod_stmt,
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
        cust_stmt = select(Customer).order_by(desc(Customer.updated_at), desc(Customer.id))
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
    # SECTION 6: PENGATURAN (GANTI PIN ADMIN & INFO TOKO)
    # ------------------------------------------------------------------
    pin_setting_row = db.execute(
        select(AppSetting).where(AppSetting.key == ADMIN_PIN_SETTING_KEY)
    ).scalar_one_or_none()
    po_banner_text = get_app_setting(db, "po_banner_text", settings.PO_BANNER_TEXT)
    po_schedule = get_po_schedule_config(db)

    flash = FLASH_MESSAGES.get(msg) if msg else None

    return templates.TemplateResponse(
        request,
        "admin_dashboard.html",
        {
            "csrf_token": session_data["csrf"],
            "active_section": active_section,
            "active_tab": active_tab,
            "active_review_filter": active_review_filter,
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
