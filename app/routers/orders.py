"""Guest checkout API and public order tracking routes (with PII masking)."""

from __future__ import annotations

import re
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Order
from app.schemas import GuestOrderCreate
from app.security import (
    generate_order_code,
    get_admin_session,
    get_client_ip,
    is_public_rate_limited,
    mask_customer_name,
    mask_phone_number,
    record_public_rate_limit_event,
)
from app.services.audit_service import record_audit_log
from app.services.order_service import compute_authoritative_line_items
from app.services.promo_service import claim_promo_usage_atomic, evaluate_promo
from app.services.schedule_service import check_delivery_date_availability
from app.utils import (
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    TRACKING_STEPS,
    build_guest_change_cancel_wa_url,
    build_guest_checkout_wa_url,
    expected_initial_transfer,
    get_base_url,
    normalize_wa_number,
    parse_bank_entries,
    parse_bank_lines,
    upsert_customer,
)
from app.web import templates

router = APIRouter(tags=["orders"])

PUBLIC_ORDER_RATE_LIMIT = 10
PUBLIC_ORDER_RATE_WINDOW_MINUTES = 15


@router.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_guest_order(
    payload: GuestOrderCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Create a guest Pre-Order with server-side pricing, variant pricing, PO slot & atomic promo check."""
    if payload.website_url and payload.website_url.strip():
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Permintaan tidak dapat diproses. Silakan coba lagi."},
        )

    client_ip = get_client_ip(request)
    if is_public_rate_limited(
        db,
        scope="public_order",
        ip_address=client_ip,
        max_requests=PUBLIC_ORDER_RATE_LIMIT,
        window_minutes=PUBLIC_ORDER_RATE_WINDOW_MINUTES,
    ):
        return JSONResponse(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            content={
                "detail": "Terlalu banyak percobaan pemesanan dari perangkat ini. Mohon tunggu beberapa menit atau hubungi Admin via WhatsApp."
            },
        )

    slot_ok, slot_reason = check_delivery_date_availability(db, payload.delivery_date)
    if not slot_ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=slot_reason)

    raw_items = [(item.product_id, item.quantity, item.variant_label) for item in payload.items]
    order_items, subtotal_amount = compute_authoritative_line_items(
        db, raw_items, require_available=True
    )

    applied_promo_code = None
    discount_amount = 0
    total_amount = subtotal_amount

    if payload.promo_code:
        promo_eval = evaluate_promo(db, payload.promo_code, subtotal_amount)
        if not promo_eval.valid or promo_eval.promo is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=promo_eval.message,
            )
        if not claim_promo_usage_atomic(db, promo_eval.promo.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Maaf, kuota penggunaan kode promo '{promo_eval.promo.code}' baru saja habis.",
            )
        applied_promo_code = promo_eval.promo.code
        discount_amount = promo_eval.discount_amount
        total_amount = promo_eval.final_total

    customer = upsert_customer(
        db,
        name=payload.customer_name,
        phone=payload.customer_phone,
        address=payload.delivery_address,
        source="Website",
    )

    order_code = generate_order_code(db)
    order = Order(
        order_code=order_code,
        customer_id=customer.id,
        channel="Website",
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        delivery_date=payload.delivery_date,
        delivery_method=payload.delivery_method,
        delivery_address=payload.delivery_address,
        notes=payload.notes,
        subtotal_amount=subtotal_amount,
        promo_code=applied_promo_code,
        discount_amount=discount_amount,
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
    record_public_rate_limit_event(db, scope="public_order", ip_address=client_ip)
    record_audit_log(
        db,
        category="ORDER",
        action="ORDER_CREATED",
        actor="Guest",
        entity_ref=order.order_code,
        message=(
            f"Pesanan baru {order.order_code} dari {order.customer_name} "
            f"(Total Rp {order.total_amount:,}, opsi {order.payment_option}"
            + (f", promo {order.promo_code}" if order.promo_code else "")
            + ")."
        ).replace(",", "."),
        ip_address=client_ip,
    )
    db.commit()
    db.refresh(order)

    return {
        "order_code": order.order_code,
        "subtotal_amount": order.subtotal_amount,
        "promo_code": order.promo_code,
        "discount_amount": order.discount_amount,
        "total_amount": order.total_amount,
        "expected_transfer": expected_initial_transfer(order),
        "redirect_url": f"/order/{order.order_code}",
    }


@router.get("/cek-pesanan", response_class=HTMLResponse)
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
        exact_order = db.execute(
            select(Order).where(Order.order_code == upper_q)
        ).scalar_one_or_none()
        if exact_order is not None:
            return RedirectResponse(
                url=f"/order/{exact_order.order_code}",
                status_code=status.HTTP_303_SEE_OTHER,
            )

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


@router.get("/order/{order_code}", response_class=HTMLResponse)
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
    prod_meta = PRODUCTION_STATUS_META.get(
        order.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"]
    )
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
            "bank_entries": parse_bank_entries(),
            "expected_transfer": expected_initial_transfer(order),
            "dp_remaining_estimate": order.total_amount - expected_initial_transfer(order),
            "wa_checkout_url": build_guest_checkout_wa_url(order, base_url),
            "wa_change_cancel_url": build_guest_change_cancel_wa_url(order),
            "tracking_url": f"{base_url}/order/{order.order_code}",
            "can_view_receipt": order.payment_status in ("DP_TERKONFIRMASI", "LUNAS"),
        },
    )


@router.get("/order/{order_code}/struk", response_class=HTMLResponse)
def order_digital_receipt(
    order_code: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Printable digital payment receipt (DP 50% proof or Lunas receipt with prior DP history)."""
    normalized_code = order_code.strip().upper()
    order = db.execute(
        select(Order).where(Order.order_code == normalized_code)
    ).scalar_one_or_none()

    if order is None:
        return templates.TemplateResponse(
            request,
            "order_detail.html",
            {"order": None, "not_found_code": normalized_code},
            status_code=status.HTTP_404_NOT_FOUND,
        )

    if order.payment_status not in ("DP_TERKONFIRMASI", "LUNAS"):
        return RedirectResponse(
            url=f"/order/{order.order_code}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    is_admin = get_admin_session(request) is not None
    is_lunas = order.payment_status == "LUNAS"

    # Compute DP & pelunasan history cleanly (with safe fallback for older pre-upgrade DP orders)
    dp_amount = int(order.dp_paid_amount or 0)
    if dp_amount == 0:
        if order.payment_status == "DP_TERKONFIRMASI":
            dp_amount = int(order.paid_amount)
        elif is_lunas and order.payment_option == "DP_50":
            dp_amount = int(order.total_amount // 2)

    had_dp = dp_amount > 0 and (not is_lunas or dp_amount < order.total_amount)
    pelunasan_amount = max(0, int(order.paid_amount) - dp_amount) if (is_lunas and had_dp) else 0

    return templates.TemplateResponse(
        request,
        "order_receipt.html",
        {
            "order": order,
            "is_admin": is_admin,
            "display_name": order.customer_name if is_admin else mask_customer_name(order.customer_name),
            "display_phone": order.customer_phone if is_admin else mask_phone_number(order.customer_phone),
            "display_address": order.delivery_address if is_admin else None,
            "is_lunas": is_lunas,
            "had_dp": had_dp,
            "dp_amount": dp_amount,
            "pelunasan_amount": pelunasan_amount,
            "pay_meta": PAYMENT_STATUS_META.get(order.payment_status, PAYMENT_STATUS_META["LUNAS"]),
            "prod_meta": PRODUCTION_STATUS_META.get(
                order.production_status, PRODUCTION_STATUS_META["ANTRIAN_BAKING"]
            ),
        },
    )
