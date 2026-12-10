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
from app.security import generate_order_code, mask_customer_name, mask_phone_number
from app.services.order_service import compute_authoritative_items
from app.services.promo_service import evaluate_promo
from app.utils import (
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    TRACKING_STEPS,
    build_guest_change_cancel_wa_url,
    build_guest_checkout_wa_url,
    expected_initial_transfer,
    get_base_url,
    normalize_wa_number,
    parse_bank_lines,
    upsert_customer,
)
from app.web import templates

router = APIRouter(tags=["orders"])


@router.post("/api/orders", status_code=status.HTTP_201_CREATED)
def create_guest_order(
    payload: GuestOrderCreate,
    db: Session = Depends(get_db),
):
    """Create a guest Pre-Order with strict server-side pricing, promo validation, and anti-spam."""
    if payload.website_url and payload.website_url.strip():
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Permintaan tidak dapat diproses. Silakan coba lagi."},
        )

    qty_by_product: Dict[int, int] = {}
    for item in payload.items:
        qty_by_product[item.product_id] = qty_by_product.get(item.product_id, 0) + item.quantity
        if qty_by_product[item.product_id] > 100:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Jumlah pesanan maksimal 100 item per produk.",
            )

    order_items, subtotal_amount = compute_authoritative_items(
        db, qty_by_product, require_available=True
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
        applied_promo_code = promo_eval.promo.code
        discount_amount = promo_eval.discount_amount
        total_amount = promo_eval.final_total
        promo_eval.promo.used_count += 1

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
            "expected_transfer": expected_initial_transfer(order),
            "dp_remaining_estimate": order.total_amount - expected_initial_transfer(order),
            "wa_checkout_url": build_guest_checkout_wa_url(order, base_url),
            "wa_change_cancel_url": build_guest_change_cancel_wa_url(order),
            "tracking_url": f"{base_url}/order/{order.order_code}",
        },
    )
