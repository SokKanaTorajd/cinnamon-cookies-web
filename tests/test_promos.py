"""Tests for Promo & Discount CMS, server-side validation, checkout integration, and quota release."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Order, Product, Promo
from app.schemas import today_wib
from tests.conftest import extract_csrf, login_admin


def test_promo_crud_validation_checkout_and_cancel_quota_release():
    with TestClient(app) as c:
        assert login_admin(c, ip="10.88.0.5").status_code == 303
        promo_page = c.get("/admin?section=promo")
        assert promo_page.status_code == 200
        assert "CINNAMON10" in promo_page.text
        csrf = extract_csrf(promo_page.text)

        # 1. Create a fixed Rp 20.000 promo with min order Rp 100.000 and quota 1
        create_res = c.post(
            "/admin/promos/create",
            data={
                "csrf_token": csrf,
                "code": "hemat20k",
                "title": "Hemat 20 Ribu",
                "description": "Potongan langsung Rp 20.000.",
                "discount_type": "FIXED",
                "discount_value": "20000",
                "min_order_amount": "100000",
                "usage_limit": "1",
                "is_active": "1",
                "show_in_storefront": "1",
            },
            follow_redirects=False,
        )
        assert create_res.status_code == 303
        assert "msg=promo_created" in create_res.headers["location"]

        with SessionLocal() as db:
            donat = db.execute(
                select(Product).where(Product.name == "Donat Cokelat Meses & Sprinkle")
            ).scalar_one()
            nastar = db.execute(
                select(Product).where(Product.name == "Nastar Klasik Wisjman")
            ).scalar_one()

        # 2. Below minimum order -> rejected
        fail_min = c.post(
            "/api/promos/validate",
            json={"code": "HEMAT20K", "items": [{"product_id": donat.id, "quantity": 1}]},
        )
        assert fail_min.status_code == 400
        assert "Minimal belanja" in fail_min.json()["detail"]

        # 3. Valid order subtotal -> returns authoritative server discount
        ok_val = c.post(
            "/api/promos/validate",
            json={"code": "HEMAT20K", "items": [{"product_id": nastar.id, "quantity": 1}]},
        )
        assert ok_val.status_code == 200
        vdata = ok_val.json()
        assert vdata["valid"] is True
        assert vdata["discount_amount"] == 20000
        assert vdata["final_total"] == nastar.price - 20000

        # 4. Guest checkout with promo applies discount & increments used_count to 1
        delivery_date = (today_wib() + timedelta(days=3)).isoformat()
        order_res = c.post(
            "/api/orders",
            json={
                "customer_name": "Pembeli Promo",
                "customer_phone": "081255443322",
                "delivery_date": delivery_date,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "DP_50",
                "promo_code": "HEMAT20K",
                "website_url": "",
                "items": [{"product_id": nastar.id, "quantity": 1}],
            },
        )
        assert order_res.status_code == 201
        odata = order_res.json()
        assert odata["promo_code"] == "HEMAT20K"
        assert odata["discount_amount"] == 20000
        assert odata["total_amount"] == nastar.price - 20000

        # 5. Quota (1) is now exhausted -> second attempt blocked
        exhausted = c.post(
            "/api/promos/validate",
            json={"code": "HEMAT20K", "items": [{"product_id": nastar.id, "quantity": 1}]},
        )
        assert exhausted.status_code == 400
        assert "kuota" in exhausted.json()["detail"].lower()

        # 6. Cancelling the order releases promo usage back to 0
        cancel_res = c.post(
            f"/admin/orders/{odata['order_code']}/cancel",
            data={
                "csrf_token": csrf,
                "cancel_reason": "Pembeli batal",
                "return_tab": "dibatalkan",
            },
            follow_redirects=False,
        )
        assert cancel_res.status_code == 303
        with SessionLocal() as db:
            promo_row = db.execute(select(Promo).where(Promo.code == "HEMAT20K")).scalar_one()
            assert promo_row.used_count == 0
            order_row = db.execute(select(Order).where(Order.order_code == odata["order_code"])).scalar_one()
            assert order_row.discount_amount == 20000
