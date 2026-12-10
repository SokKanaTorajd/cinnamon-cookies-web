"""Customer CRM domain service: order history aggregation & customer cards."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.models import Customer, Order
from app.utils import PAYMENT_STATUS_META, PRODUCTION_STATUS_META, normalize_wa_number


def build_customer_cards(db: Session, customers: Sequence[Customer]) -> List[Dict[str, Any]]:
    """Attach order history & spending stats only for the current page of customers."""
    if not customers:
        return []

    cust_ids = [c.id for c in customers]
    phone_norms = {c.phone_normalized for c in customers}

    # Fetch orders linked to any customer on the current page (or unlinked orders matching phone)
    related_orders = (
        db.execute(
            select(Order)
            .where(or_(Order.customer_id.in_(cust_ids), Order.customer_id.is_(None)))
            .order_by(desc(Order.created_at))
        )
        .scalars()
        .all()
    )

    orders_by_cust: Dict[int, List[Order]] = {}
    unlinked_by_norm: Dict[str, List[Order]] = {}
    for o in related_orders:
        if o.customer_id is not None:
            orders_by_cust.setdefault(o.customer_id, []).append(o)
        else:
            pnorm = normalize_wa_number(o.customer_phone)
            if pnorm in phone_norms:
                unlinked_by_norm.setdefault(pnorm, []).append(o)

    cards: List[Dict[str, Any]] = []
    for c in customers:
        c_orders = list(orders_by_cust.get(c.id, [])) + list(
            unlinked_by_norm.get(c.phone_normalized, [])
        )
        c_orders.sort(key=lambda item: item.created_at, reverse=True)
        total_spent = sum((o.paid_amount - o.refunded_amount) for o in c_orders)
        total_value = sum(o.total_amount for o in c_orders if o.production_status != "DIBATALKAN")

        cards.append(
            {
                "customer": c,
                "order_count": len(c_orders),
                "total_spent": total_spent,
                "total_value": total_value,
                "last_order": c_orders[0] if c_orders else None,
                "wa_url": f"https://wa.me/{c.phone_normalized}",
                "orders": [
                    {
                        "order": o,
                        "pay_meta": PAYMENT_STATUS_META.get(
                            o.payment_status, PAYMENT_STATUS_META["MENUNGGU_BAYAR"]
                        ),
                        "prod_meta": PRODUCTION_STATUS_META.get(
                            o.production_status, PRODUCTION_STATUS_META["MENUNGGU_KONFIRMASI"]
                        ),
                    }
                    for o in c_orders
                ],
            }
        )
    return cards
