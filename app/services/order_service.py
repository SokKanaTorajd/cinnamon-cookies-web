"""Order domain service: authoritative server-side pricing, KPIs (6 metrics), and card builders."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ORDER_CHANNELS, Order, OrderItem, Product
from app.utils import (
    NEXT_STAGE_MAP,
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    build_admin_cancel_wa_url,
    build_admin_pelunasan_wa_url,
    build_admin_update_wa_url,
    is_unpaid_over_24h,
    parse_product_variants,
)


def compute_authoritative_line_items(
    db: Session,
    raw_items: Sequence[Tuple[int, int, Optional[str]]],
    *,
    require_available: bool = True,
) -> Tuple[List[OrderItem], int]:
    """Fetch authoritative product & variant prices from DB and build OrderItem snapshots."""
    aggregated: Dict[Tuple[int, Optional[str]], int] = {}
    total_qty_per_product: Dict[int, int] = {}
    for pid, qty, vlabel in raw_items:
        norm_label = " ".join(vlabel.strip().split()) if vlabel and vlabel.strip() else None
        key = (int(pid), norm_label)
        aggregated[key] = aggregated.get(key, 0) + int(qty)
        total_qty_per_product[int(pid)] = total_qty_per_product.get(int(pid), 0) + int(qty)
        if total_qty_per_product[int(pid)] > 100:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Jumlah pesanan maksimal 100 item per produk.",
            )

    product_ids = list(total_qty_per_product.keys())
    stmt = select(Product).where(Product.id.in_(product_ids))
    if require_available:
        stmt = stmt.where(Product.is_available.is_(True))

    db_products = db.execute(stmt).scalars().all()
    product_map = {p.id: p for p in db_products}
    if len(product_map) != len(product_ids):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Salah satu produk di keranjang sedang tidak tersedia. Mohon muat ulang halaman.",
        )

    order_items: List[OrderItem] = []
    subtotal_amount = 0
    for (pid, variant_label), qty in aggregated.items():
        product = product_map[pid]
        variants = parse_product_variants(getattr(product, "variants_json", None))
        unit_price = product.price
        display_name = product.name

        if variant_label:
            matched = next(
                (v for v in variants if v["label"].lower() == variant_label.lower()),
                None,
            )
            if matched is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Varian '{variant_label}' untuk {product.name} tidak tersedia.",
                )
            unit_price = int(matched["price"])
            display_name = f"{product.name} ({matched['label']})"

        line_sub = unit_price * qty
        subtotal_amount += line_sub
        order_items.append(
            OrderItem(
                product_name=display_name,
                unit_price=unit_price,
                quantity=qty,
                subtotal=line_sub,
            )
        )

    return order_items, subtotal_amount


def compute_authoritative_items(
    db: Session,
    qty_by_product: Dict[int, int],
    *,
    require_available: bool = True,
) -> Tuple[List[OrderItem], int]:
    """Backwards-compatible wrapper accepting {product_id: qty} without variants."""
    raw = [(pid, qty, None) for pid, qty in qty_by_product.items()]
    return compute_authoritative_line_items(db, raw, require_available=require_available)


def compute_dashboard_kpis(orders: Sequence[Order]) -> Dict[str, int]:
    """Compute the 6 Admin KPIs (Net Cash, Piutang, Verifikasi, Baking, Packing/Siap Kirim, Selesai)."""
    net_cash = sum((o.paid_amount - o.refunded_amount) for o in orders)
    receivables = sum(o.remaining_amount for o in orders if o.production_status != "DIBATALKAN")
    awaiting_verification = sum(
        1
        for o in orders
        if o.payment_status == "MENUNGGU_BAYAR" and o.production_status != "DIBATALKAN"
    )
    active_production = sum(
        1 for o in orders if o.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
    )
    packing_ready = sum(
        1 for o in orders if o.production_status in ("PACKING_QC", "SIAP_KIRIM")
    )
    completed = sum(1 for o in orders if o.production_status == "SELESAI")

    return {
        "net_cash": net_cash,
        "receivables": receivables,
        "awaiting_verification": awaiting_verification,
        "active_production": active_production,
        "packing_ready": packing_ready,
        "completed": completed,
    }


def compute_channel_counts(orders: Sequence[Order]) -> Dict[str, int]:
    """Count orders per acquisition channel."""
    counts: Dict[str, int] = {ch: 0 for ch in ORDER_CHANNELS}
    for o in orders:
        counts[o.channel] = counts.get(o.channel, 0) + 1
    return counts


def compute_order_tab_counts(orders: Sequence[Order]) -> Dict[str, int]:
    """Count orders per status filter tab."""
    return {
        "menunggu_bayar": sum(
            1
            for o in orders
            if o.payment_status == "MENUNGGU_BAYAR" and o.production_status != "DIBATALKAN"
        ),
        "antrean_baking": sum(
            1 for o in orders if o.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
        ),
        "packing_siap": sum(
            1 for o in orders if o.production_status in ("PACKING_QC", "SIAP_KIRIM")
        ),
        "selesai": sum(1 for o in orders if o.production_status == "SELESAI"),
        "dibatalkan": sum(1 for o in orders if o.production_status == "DIBATALKAN"),
        "semua": len(orders),
    }


def matches_order_tab(order: Order, active_tab: str) -> bool:
    """Return True if an order belongs in the selected status tab."""
    if active_tab == "menunggu_bayar":
        return order.payment_status == "MENUNGGU_BAYAR" and order.production_status != "DIBATALKAN"
    if active_tab == "antrean_baking":
        return order.production_status in ("ANTRIAN_BAKING", "PROSES_BAKING")
    if active_tab == "packing_siap":
        return order.production_status in ("PACKING_QC", "SIAP_KIRIM")
    if active_tab == "selesai":
        return order.production_status == "SELESAI"
    if active_tab == "dibatalkan":
        return order.production_status == "DIBATALKAN"
    return True


def build_order_cards(orders: Sequence[Order], base_url: str) -> List[Dict[str, Any]]:
    """Build display-ready order card view models for Admin Dashboard."""
    cards: List[Dict[str, Any]] = []
    for o in orders:
        cards.append(
            {
                "order": o,
                "pay_meta": PAYMENT_STATUS_META.get(
                    o.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"]
                ),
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
    return cards
