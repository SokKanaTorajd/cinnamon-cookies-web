"""Admin Order management routes (confirm payment, 1-click stages, cancel/refund, manual order, CSV)."""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, Form, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DELIVERY_METHODS, ORDER_CHANNELS, Order, utcnow_naive
from app.schemas import clean_phone_number, today_wib
from app.security import generate_order_code, get_client_ip, sanitize_csv_cell, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.services.date_filter import resolve_date_filter
from app.services.order_service import compute_authoritative_items
from app.services.promo_service import claim_promo_usage_atomic, evaluate_promo, release_promo_usage
from app.utils import (
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    build_admin_update_wa_url,
    format_datetime_wib,
    get_base_url,
    upsert_customer,
)
from app.web import admin_redirect, require_admin_session, templates

router = APIRouter(tags=["admin-orders"])


@router.post("/admin/orders/{order_code}/confirm-payment")
def admin_confirm_payment(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    confirm_type: str = Form(...),
    return_tab: str = Form(default="semua"),
    period: str = Form(default="30d"),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Confirm DP 50% or Full payment and automatically advance order into ANTRIAN_BAKING."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="csrf_error"
        )

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status == "DIBATALKAN":
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    now = utcnow_naive()
    if confirm_type == "DP_50":
        dp_amount = order.total_amount // 2
        order.payment_option = "DP_50"
        order.paid_amount = dp_amount
        order.dp_paid_amount = dp_amount
        order.dp_paid_at = now
        order.remaining_amount = order.total_amount - dp_amount
        order.payment_status = "DP_TERKONFIRMASI"
    elif confirm_type == "FULL":
        order.paid_amount = order.total_amount
        order.dp_paid_amount = 0
        order.paid_at = now
        order.remaining_amount = 0
        order.payment_status = "LUNAS"
    else:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    if order.production_status == "MENUNGGU_KONFIRMASI":
        order.production_status = "ANTRIAN_BAKING"

    record_audit_log(
        db,
        category="ORDER",
        action="PAYMENT_CONFIRMED",
        entity_ref=order.order_code,
        message=f"Konfirmasi pembayaran {confirm_type} untuk {order.order_code} ({order.customer_name}); masuk Antrean Baking.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(
        tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="payment_confirmed"
    )


@router.post("/admin/orders/{order_code}/update-stage")
def admin_update_stage(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    next_status: str = Form(...),
    return_tab: str = Form(default="semua"),
    period: str = Form(default="30d"),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Advance production stage with 1 click (only for confirmed non-cancelled orders)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="csrf_error"
        )

    allowed_stages = {"ANTRIAN_BAKING", "PROSES_BAKING", "PACKING_QC", "SIAP_KIRIM", "SELESAI"}
    if next_status not in allowed_stages:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if (
        order is None
        or order.production_status == "DIBATALKAN"
        or order.payment_status == "MENUNGGU_BAYAR"
    ):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    old_status = order.production_status
    order.production_status = next_status
    record_audit_log(
        db,
        category="ORDER",
        action="STAGE_UPDATED",
        entity_ref=order.order_code,
        message=f"Status produksi {order.order_code} diubah dari {old_status} ke {next_status}.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(
        tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="stage_updated"
    )


@router.post("/admin/orders/{order_code}/mark-paid")
def admin_mark_paid(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    return_tab: str = Form(default="semua"),
    period: str = Form(default="30d"),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Mark an active DP or unpaid order as fully paid (LUNAS)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="csrf_error"
        )

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status == "DIBATALKAN":
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    now = utcnow_naive()
    if order.dp_paid_amount == 0 and 0 < order.paid_amount < order.total_amount:
        order.dp_paid_amount = order.paid_amount
        if order.dp_paid_at is None:
            order.dp_paid_at = order.created_at
    order.paid_amount = order.total_amount
    order.remaining_amount = 0
    order.payment_status = "LUNAS"
    order.paid_at = now
    if order.production_status == "MENUNGGU_KONFIRMASI":
        order.production_status = "ANTRIAN_BAKING"

    record_audit_log(
        db,
        category="ORDER",
        action="MARKED_PAID",
        entity_ref=order.order_code,
        message=f"Pesanan {order.order_code} ({order.customer_name}) ditandai LUNAS.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(
        tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="marked_paid"
    )


@router.post("/admin/orders/{order_code}/cancel")
def admin_cancel_order(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    cancel_reason: str = Form(...),
    refund_decision: Optional[str] = Form(default=None),
    refund_amount: Optional[str] = Form(default=None),
    return_tab: str = Form(default="dibatalkan"),
    period: str = Form(default="30d"),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Cancel an order with mandatory reason and refund/forfeit-DP handling if paid_amount > 0."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="csrf_error"
        )

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status in ("DIBATALKAN", "SELESAI"):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    reason_clean = cancel_reason.strip()[:300]
    if len(reason_clean) < 2:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    if order.paid_amount > 0:
        if refund_decision == "REFUND":
            try:
                parsed_refund = (
                    int(re.sub(r"\D", "", refund_amount))
                    if refund_amount and refund_amount.strip()
                    else order.paid_amount
                )
            except ValueError:
                return admin_redirect(
                    tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
                )
            if parsed_refund < 0 or parsed_refund > order.paid_amount:
                return admin_redirect(
                    tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
                )
            order.refunded_amount = parsed_refund
            order.payment_status = "REFUNDED"
        elif refund_decision == "DP_HANGUS":
            order.refunded_amount = 0
            order.payment_status = "DP_HANGUS"
        else:
            return admin_redirect(
                tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
            )
    else:
        order.refunded_amount = 0

    if order.promo_code:
        release_promo_usage(db, order.promo_code)

    order.production_status = "DIBATALKAN"
    order.remaining_amount = 0
    order.cancel_reason = reason_clean
    order.cancelled_at = utcnow_naive()

    record_audit_log(
        db,
        category="ORDER",
        action="ORDER_CANCELLED",
        level="WARNING",
        entity_ref=order.order_code,
        message=f"Pesanan {order.order_code} dibatalkan (status dana: {order.payment_status}, alasan: {reason_clean}).",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(
        tab="dibatalkan", period=period, date_from=date_from, date_to=date_to, msg="order_cancelled"
    )


@router.post("/admin/orders/manual")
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
    promo_code: str = Form(default=""),
    payment_option: str = Form(default="DP_50"),
    initial_payment_status: str = Form(default="MENUNGGU_BAYAR"),
    product_id: List[int] = Form(...),
    quantity: List[int] = Form(...),
    db: Session = Depends(get_db),
):
    """Record a manual order (WhatsApp, Instagram, Shopee, Offline, Website) directly into DB."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(msg="csrf_error")

    if channel not in ORDER_CHANNELS or delivery_method not in DELIVERY_METHODS:
        return admin_redirect(msg="invalid_action")
    if payment_option not in ("DP_50", "FULL"):
        return admin_redirect(msg="invalid_action")
    if initial_payment_status not in ("MENUNGGU_BAYAR", "DP_TERKONFIRMASI", "LUNAS"):
        return admin_redirect(msg="invalid_action")

    try:
        parsed_delivery_date = date.fromisoformat(delivery_date_str.strip())
    except ValueError:
        return admin_redirect(msg="invalid_action")

    name_clean = " ".join(customer_name.strip().split())[:100]
    phone_clean = clean_phone_number(customer_phone)[:25]
    if len(name_clean) < 2 or len(phone_clean) < 8:
        return admin_redirect(msg="invalid_action")

    if len(product_id) != len(quantity) or not product_id:
        return admin_redirect(msg="invalid_action")

    qty_by_pid: Dict[int, int] = {}
    for pid, qty in zip(product_id, quantity):
        if qty < 1 or qty > 100:
            return admin_redirect(msg="invalid_action")
        qty_by_pid[pid] = qty_by_pid.get(pid, 0) + qty

    try:
        order_items, subtotal_amount = compute_authoritative_items(
            db, qty_by_pid, require_available=False
        )
    except Exception:
        return admin_redirect(msg="invalid_action")

    applied_promo_code = None
    discount_amount = 0
    total_amount = subtotal_amount
    if promo_code and promo_code.strip():
        promo_eval = evaluate_promo(db, promo_code, subtotal_amount)
        if not promo_eval.valid or promo_eval.promo is None:
            return admin_redirect(msg="promo_invalid")
        if not claim_promo_usage_atomic(db, promo_eval.promo.id):
            return admin_redirect(msg="promo_invalid")
        applied_promo_code = promo_eval.promo.code
        discount_amount = promo_eval.discount_amount
        total_amount = promo_eval.final_total

    now = utcnow_naive()
    dp_paid_amount = 0
    dp_paid_at = None
    paid_at = None
    if initial_payment_status == "LUNAS":
        paid_amount = total_amount
        remaining_amount = 0
        paid_at = now
        production_status = "ANTRIAN_BAKING"
    elif initial_payment_status == "DP_TERKONFIRMASI":
        paid_amount = total_amount // 2
        dp_paid_amount = paid_amount
        dp_paid_at = now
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

    customer = upsert_customer(
        db,
        name=name_clean,
        phone=phone_clean,
        address=address_clean,
        source=channel,
    )

    order = Order(
        order_code=generate_order_code(db),
        customer_id=customer.id,
        channel=channel,
        customer_name=name_clean,
        customer_phone=phone_clean,
        delivery_date=parsed_delivery_date,
        delivery_method=delivery_method,
        delivery_address=address_clean or "-",
        notes=notes.strip()[:500] or None,
        subtotal_amount=subtotal_amount,
        promo_code=applied_promo_code,
        discount_amount=discount_amount,
        total_amount=total_amount,
        payment_option=payment_option,
        paid_amount=paid_amount,
        remaining_amount=remaining_amount,
        dp_paid_amount=dp_paid_amount,
        dp_paid_at=dp_paid_at,
        paid_at=paid_at,
        payment_status=initial_payment_status,
        production_status=production_status,
        refunded_amount=0,
        items=order_items,
    )
    db.add(order)
    record_audit_log(
        db,
        category="ORDER",
        action="MANUAL_ORDER_CREATED",
        entity_ref=order.order_code,
        message=f"Order manual {order.order_code} ({channel}) untuk {name_clean} dicatat.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(tab="semua", msg="manual_created")


@router.post("/admin/orders/{order_code}/edit")
def admin_edit_order(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    delivery_date_str: str = Form(..., alias="delivery_date"),
    delivery_method: str = Form(...),
    delivery_address: str = Form(default=""),
    notes: str = Form(default=""),
    return_tab: str = Form(default="semua"),
    period: str = Form(default="30d"),
    date_from: str = Form(default=""),
    date_to: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Edit an existing non-cancelled order's delivery schedule, method, address, and notes."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="csrf_error"
        )

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status in ("DIBATALKAN", "SELESAI"):
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    if delivery_method not in DELIVERY_METHODS:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    try:
        parsed_date = date.fromisoformat(delivery_date_str.strip())
    except ValueError:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    addr_clean = delivery_address.strip()[:500]
    if not addr_clean and delivery_method == "Ambil di Tempat":
        addr_clean = "Ambil langsung di Dapur Cinnamon Cookies & Pastry, Situbondo"
    if not addr_clean:
        return admin_redirect(
            tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="invalid_action"
        )

    order.delivery_date = parsed_date
    order.delivery_method = delivery_method
    order.delivery_address = addr_clean
    order.notes = notes.strip()[:500] or None
    record_audit_log(
        db,
        category="ORDER",
        action="ORDER_EDITED",
        entity_ref=order.order_code,
        message=f"Detail pengiriman/catatan order {order.order_code} diperbarui (jadwal {parsed_date.isoformat()}, {delivery_method}).",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(
        tab=return_tab, period=period, date_from=date_from, date_to=date_to, msg="order_updated"
    )


@router.get("/admin/orders/{order_code}/packing-slip", response_class=HTMLResponse)
def admin_order_packing_slip(
    order_code: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """Printable kitchen & courier packing slip for an order (Admin authenticated)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None:
        return admin_redirect(msg="invalid_action")

    return templates.TemplateResponse(
        request,
        "admin/packing_slip.html",
        {
            "order": order,
            "pay_meta": PAYMENT_STATUS_META.get(
                order.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"]
            ),
            "prod_meta": PRODUCTION_STATUS_META.get(
                order.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"]
            ),
        },
    )


@router.post("/admin/orders/{order_code}/send-review-invite")
def admin_mark_review_invite_sent(
    order_code: str,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Record one-time sending of thank-you & review invitation WA link for a completed order."""
    session_data = require_admin_session(request)
    if session_data is None:
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": "Sesi admin habis."})
    if not verify_csrf_token(session_data, csrf_token):
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": "CSRF tidak valid."})

    order = db.execute(
        select(Order).where(Order.order_code == order_code.strip().upper())
    ).scalar_one_or_none()
    if order is None or order.production_status != "SELESAI":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": "Ucapan & link ulasan hanya tersedia untuk pesanan berstatus Selesai."},
        )

    base_url = get_base_url(str(request.base_url))
    already_sent = order.review_invite_sent_at is not None
    if not already_sent:
        order.review_invite_sent_at = utcnow_naive()
        record_audit_log(
            db,
            category="ORDER",
            action="REVIEW_INVITE_SENT",
            entity_ref=order.order_code,
            message=f"Ucapan terima kasih & link ulasan dikirim via WA ke {order.customer_name} ({order.order_code}).",
            ip_address=get_client_ip(request),
        )
        db.commit()

    return {
        "ok": True,
        "already_sent": already_sent,
        "sent_at_label": format_datetime_wib(order.review_invite_sent_at),
        "wa_url": build_admin_update_wa_url(order, base_url),
    }


@router.get("/admin/export-csv")
def admin_export_csv(
    request: Request,
    period: str = Query(default="30d"),
    date_from: str = Query(default="", max_length=20),
    date_to: str = Query(default="", max_length=20),
    db: Session = Depends(get_db),
):
    """Stream bookkeeping CSV with OWASP CSV Formula Injection sanitization and period filter."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)

    date_filter = resolve_date_filter(period, date_from, date_to, default_period="30d")
    stmt = select(Order).order_by(desc(Order.created_at))
    if date_filter.start_utc is not None:
        stmt = stmt.where(Order.created_at >= date_filter.start_utc)
    if date_filter.end_utc is not None:
        stmt = stmt.where(Order.created_at <= date_filter.end_utc)
    orders = db.execute(stmt).scalars().all()

    buffer = io.StringIO()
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
            "Subtotal (Rp)",
            "Kode Promo",
            "Diskon (Rp)",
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
            o.subtotal_amount or o.total_amount,
            o.promo_code or "",
            o.discount_amount or 0,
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
