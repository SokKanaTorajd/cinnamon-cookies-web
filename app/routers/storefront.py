"""Public storefront, media serving, public reviews, and promo validation routes."""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import (
    DELIVERY_METHODS,
    PRODUCT_CATEGORIES,
    Category,
    MediaAsset,
    Order,
    Product,
    Review,
    utcnow_naive,
)
from app.schemas import PromoValidateRequest, PublicReviewCreate, today_wib
from app.security import (
    get_all_app_settings,
    get_client_ip,
    is_public_rate_limited,
    mask_customer_name,
    record_public_rate_limit_event,
)
from app.services.audit_service import record_audit_log
from app.services.order_service import compute_authoritative_line_items
from app.services.promo_service import evaluate_promo, format_promo_benefit, get_storefront_promos
from app.services.schedule_service import get_full_po_dates, get_po_schedule_config
from app.utils import build_product_dict
from app.web import templates

PUBLIC_REVIEW_RATE_LIMIT = 5
PUBLIC_RATE_WINDOW_MINUTES = 15

router = APIRouter(tags=["storefront"])


@router.get("/media/{asset_id}")
def serve_media_asset(asset_id: int, db: Session = Depends(get_db)):
    """Serve uploaded product images stored in PostgreSQL/SQLite with strict MIME type."""
    asset = db.execute(select(MediaAsset).where(MediaAsset.id == asset_id)).scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gambar tidak ditemukan.")
    return Response(
        content=asset.data,
        media_type=asset.content_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


def _safe_order_location(order: Order) -> str:
    """Derive a privacy-safe region label from order delivery_method (never exposes street address)."""
    if order.delivery_method in ("Ambil di Tempat", "Kurir Lokal Situbondo"):
        return "Situbondo"
    return "Luar Kota"


def _summarize_order_products(order: Order) -> str:
    """Build a concise deduplicated summary of ordered product names (<= 150 chars)."""
    names: List[str] = []
    for it in order.items:
        clean = (it.product_name or "").strip()
        if clean and clean not in names:
            names.append(clean)
    summary = ", ".join(names)
    return summary[:147] + "..." if len(summary) > 150 else summary


def _build_order_review_context(db: Session, raw_order_code: str) -> Optional[Dict[str, Any]]:
    """Lookup non-cancelled order for pre-filled verified review modal (PII-masked for public GET)."""
    code = (raw_order_code or "").strip().upper()
    if not code:
        return None
    order = db.execute(
        select(Order).where(Order.order_code == code, Order.production_status != "DIBATALKAN")
    ).scalar_one_or_none()
    if order is None:
        return None
    existing_rev = db.execute(
        select(Review.id).where(Review.order_code == order.order_code)
    ).scalar_one_or_none()
    return {
        "order_code": order.order_code,
        "display_name": mask_customer_name(order.customer_name),
        "location": _safe_order_location(order),
        "product_summary": _summarize_order_products(order),
        "already_reviewed": existing_rev is not None,
    }


@router.get("/", response_class=HTMLResponse)
def storefront(
    request: Request,
    order: str = Query(default="", max_length=20),
    db: Session = Depends(get_db),
):
    """Public mobile-first storefront with catalog, active promos, approved reviews, FAQ & cart."""
    products = (
        db.execute(
            select(Product)
            .where(Product.is_available.is_(True))
            .order_by(Product.id.asc())
        )
        .scalars()
        .all()
    )
    category_rows = (
        db.execute(select(Category).order_by(Category.sort_order.asc(), Category.id.asc()))
        .scalars()
        .all()
    )
    categories = [c.name for c in category_rows] if category_rows else list(PRODUCT_CATEGORIES)
    for p in products:
        if p.category and p.category not in categories:
            categories.append(p.category)

    approved_reviews = (
        db.execute(
            select(Review)
            .where(Review.is_approved.is_(True))
            .order_by(desc(Review.approved_at), desc(Review.id))
        )
        .scalars()
        .all()
    )
    avg_rating = (
        round(sum(r.rating for r in approved_reviews) / len(approved_reviews), 1)
        if approved_reviews
        else 5.0
    )

    active_promos = get_storefront_promos(db)
    storefront_promos = [
        {
            "code": p.code,
            "title": p.title,
            "benefit": format_promo_benefit(p),
            "description": p.description or "",
        }
        for p in active_promos
    ]

    smap = get_all_app_settings(db)
    banner_row = smap.get("po_banner_text")
    po_banner_text = banner_row.value if banner_row is not None else settings.PO_BANNER_TEXT
    po_schedule = get_po_schedule_config(db, settings_map=smap)
    full_po_dates = get_full_po_dates(db) if po_schedule["daily_po_limit"] > 0 else []
    review_order_context = _build_order_review_context(db, order) if order else None
    today = today_wib()

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "products": products,
            "products_json": [build_product_dict(p) for p in products],
            "categories": categories,
            "storefront_promos": storefront_promos,
            "approved_reviews": approved_reviews,
            "review_count": len(approved_reviews),
            "avg_rating": avg_rating,
            "review_order_context_json": review_order_context,
            "po_banner_text": po_banner_text,
            "po_daily_limit": po_schedule["daily_po_limit"],
            "po_blackout_dates_json": po_schedule["blackout_dates"],
            "po_full_dates_json": full_po_dates,
            "delivery_methods": list(DELIVERY_METHODS),
            "today_iso": today.isoformat(),
            "default_delivery_iso": (today + timedelta(days=2)).isoformat(),
            "admin_wa_url": f"https://wa.me/{settings.ADMIN_WA_NUMBER}",
        },
    )


@router.post("/api/reviews", status_code=status.HTTP_201_CREATED)
def submit_public_review(
    payload: PublicReviewCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Accept a public or verified-order customer review (always pending Admin approval)."""
    if payload.website_url and payload.website_url.strip():
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Permintaan tidak dapat diproses. Silakan coba lagi."},
        )

    client_ip = get_client_ip(request)
    if is_public_rate_limited(
        db,
        scope="public_review",
        ip_address=client_ip,
        max_requests=PUBLIC_REVIEW_RATE_LIMIT,
        window_minutes=PUBLIC_RATE_WINDOW_MINUTES,
    ):
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Terlalu banyak ulasan dikirim dalam waktu singkat. Mohon coba lagi beberapa menit lagi."
            },
        )

    verified_order_code: Optional[str] = None
    is_verified = False
    final_name = payload.reviewer_name or "Pelanggan"
    final_location = payload.reviewer_location
    final_product = payload.product_name

    if payload.order_code:
        order_obj = db.execute(
            select(Order).where(
                Order.order_code == payload.order_code,
                Order.production_status != "DIBATALKAN",
            )
        ).scalar_one_or_none()
        if order_obj is None:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={"detail": "Kode pesanan tidak ditemukan atau sudah dibatalkan."},
            )
        dup_review = db.execute(
            select(Review.id).where(Review.order_code == order_obj.order_code)
        ).scalar_one_or_none()
        if dup_review is not None:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "detail": f"Terima kasih, ulasan untuk pesanan {order_obj.order_code} sudah pernah dikirim sebelumnya."
                },
            )
        # Authoritatively derive name, safe location, and ordered products from DB
        verified_order_code = order_obj.order_code
        is_verified = True
        final_name = order_obj.customer_name
        final_location = _safe_order_location(order_obj)
        final_product = _summarize_order_products(order_obj) or None

    review = Review(
        order_code=verified_order_code,
        is_verified_buyer=is_verified,
        reviewer_name=final_name,
        reviewer_location=final_location,
        product_name=final_product,
        rating=payload.rating,
        comment=payload.comment,
        is_approved=False,
        created_at=utcnow_naive(),
        approved_at=None,
    )
    db.add(review)
    record_public_rate_limit_event(db, scope="public_review", ip_address=client_ip)
    record_audit_log(
        db,
        category="REVIEW",
        action="REVIEW_SUBMITTED_VERIFIED" if is_verified else "REVIEW_SUBMITTED",
        actor="Guest",
        entity_ref=verified_order_code or final_name,
        message=(
            f"Ulasan terverifikasi ({payload.rating}★) untuk order {verified_order_code} ({final_name}) menunggu persetujuan."
            if is_verified
            else f"Ulasan pengunjung umum ({payload.rating}★) dari {final_name} menunggu persetujuan."
        ),
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(review)

    return {
        "id": review.id,
        "order_code": review.order_code,
        "is_verified_buyer": review.is_verified_buyer,
        "is_approved": False,
        "message": (
            "Terima kasih atas ulasan Anda! Ulasan sudah diterima dan akan tampil di website "
            "setelah disetujui oleh Admin."
        ),
    }


@router.post("/api/promos/validate")
def validate_promo_code(
    payload: PromoValidateRequest,
    db: Session = Depends(get_db),
):
    """Validate a promo code against authoritative DB product/variant prices."""
    raw_items = [(item.product_id, item.quantity, item.variant_label) for item in payload.items]
    _, subtotal_amount = compute_authoritative_line_items(db, raw_items, require_available=True)
    result = evaluate_promo(db, payload.code, subtotal_amount)
    if not result.valid:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"valid": False, "detail": result.message},
        )

    assert result.promo is not None
    return {
        "valid": True,
        "code": result.promo.code,
        "title": result.promo.title,
        "subtotal_amount": subtotal_amount,
        "discount_amount": result.discount_amount,
        "final_total": result.final_total,
        "message": result.message,
    }
