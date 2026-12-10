"""Kitchen baking schedule (Rekap Produksi Harian) aggregation service."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List

from sqlalchemy import asc, select
from sqlalchemy.orm import Session

from app.models.order import Order
from app.schemas.common import today_wib
from app.utils.status_meta import PAYMENT_STATUS_META, PRODUCTION_STATUS_META


def resolve_production_window(
    range_key: str,
    target_date_str: str = "",
) -> Dict[str, Any]:
    """Resolve baking schedule preset ('today', 'tomorrow', '3d', '7d', 'date') into date bounds."""
    today = today_wib()
    clean = (range_key or "tomorrow").strip().lower()

    if clean == "today":
        return {"key": "today", "label": "Hari Ini", "start": today, "end": today}
    if clean == "3d":
        return {"key": "3d", "label": "3 Hari ke Depan", "start": today, "end": today + timedelta(days=2)}
    if clean == "7d":
        return {"key": "7d", "label": "7 Hari ke Depan", "start": today, "end": today + timedelta(days=6)}
    if clean == "date" and target_date_str:
        try:
            picked = date.fromisoformat(target_date_str.strip())
            return {"key": "date", "label": picked.strftime("%d/%m/%Y"), "start": picked, "end": picked}
        except ValueError:
            pass

    # Default: tomorrow + today (or specifically 'tomorrow' / upcoming 3 days — default '3d' shows seeded orders immediately!)
    if clean == "tomorrow":
        tmrw = today + timedelta(days=1)
        return {"key": "tomorrow", "label": "Besok", "start": tmrw, "end": tmrw}

    return {"key": "3d", "label": "3 Hari ke Depan", "start": today, "end": today + timedelta(days=2)}


def build_kitchen_sheet(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    include_unpaid: bool = False,
) -> Dict[str, Any]:
    """Aggregate total item quantities to bake and delivery list for a target date range."""
    stmt = (
        select(Order)
        .where(
            Order.delivery_date >= start_date,
            Order.delivery_date <= end_date,
            Order.production_status != "DIBATALKAN",
        )
        .order_by(asc(Order.delivery_date), asc(Order.id))
    )
    all_matching = db.execute(stmt).scalars().all()

    unpaid_count = sum(1 for o in all_matching if o.payment_status == "MENUNGGU_BAYAR")
    if include_unpaid:
        orders = [o for o in all_matching if o.production_status != "SELESAI"]
    else:
        orders = [
            o
            for o in all_matching
            if o.payment_status != "MENUNGGU_BAYAR" and o.production_status != "SELESAI"
        ]

    # Aggregate quantities per product/variant snapshot name
    item_totals: Dict[str, Dict[str, Any]] = {}
    total_units = 0
    for o in orders:
        seen_in_order: set[str] = set()
        for it in o.items:
            total_units += it.quantity
            entry = item_totals.setdefault(
                it.product_name,
                {"product_name": it.product_name, "total_qty": 0, "order_count": 0},
            )
            entry["total_qty"] += it.quantity
            if it.product_name not in seen_in_order:
                entry["order_count"] += 1
                seen_in_order.add(it.product_name)

    baking_summary: List[Dict[str, Any]] = sorted(
        item_totals.values(),
        key=lambda row: (-row["total_qty"], row["product_name"]),
    )

    delivery_rows = [
        {
            "order": o,
            "pay_meta": PAYMENT_STATUS_META.get(o.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"]),
            "prod_meta": PRODUCTION_STATUS_META.get(
                o.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"]
            ),
        }
        for o in orders
    ]

    return {
        "baking_summary": baking_summary,
        "delivery_rows": delivery_rows,
        "total_orders": len(orders),
        "total_units": total_units,
        "unpaid_count": unpaid_count,
    }
