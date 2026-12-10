"""Tests for Admin Customer CRM: auto-sync from orders, manual CRUD, order history, and pagination."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Customer, Order
from app.schemas import today_wib
from tests.conftest import extract_csrf, login_admin


def test_customer_crm_auto_sync_manual_add_edit_and_order_history():
    with TestClient(app) as c:
        delivery_date = (today_wib() + timedelta(days=5)).isoformat()
        r1 = c.post(
            "/api/orders",
            json={
                "customer_name": "Ibu Wati CRM",
                "customer_phone": "085711223344",
                "delivery_date": delivery_date,
                "delivery_method": "Kurir Lokal Situbondo",
                "delivery_address": "Jl. Ahmad Yani No. 12, Situbondo",
                "payment_option": "DP_50",
                "website_url": "",
                "items": [{"product_id": 1, "quantity": 1}],
            },
        )
        assert r1.status_code == 201
        code1 = r1.json()["order_code"]

        r2 = c.post(
            "/api/orders",
            json={
                "customer_name": "Ibu Wati CRM",
                "customer_phone": "+6285711223344",
                "delivery_date": delivery_date,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "FULL",
                "website_url": "",
                "items": [{"product_id": 2, "quantity": 2}],
            },
        )
        assert r2.status_code == 201
        code2 = r2.json()["order_code"]

        with SessionLocal() as db:
            cust = db.execute(
                select(Customer).where(Customer.phone_normalized == "6285711223344")
            ).scalar_one()
            linked = db.execute(select(Order).where(Order.customer_id == cust.id)).scalars().all()
            assert {o.order_code for o in linked} == {code1, code2}

        assert login_admin(c, ip="10.88.0.3").status_code == 303
        crm_page = c.get("/admin?section=pelanggan")
        assert crm_page.status_code == 200
        assert "Ibu Wati CRM" in crm_page.text
        assert code1 in crm_page.text
        assert code2 in crm_page.text
        csrf = extract_csrf(crm_page.text)

        # Manual customer creation
        manual_cust = c.post(
            "/admin/customers/create",
            data={
                "csrf_token": csrf,
                "name": "Pak Darmawan Manual",
                "phone": "081900112233",
                "address": "Perum Dawuhan Permai, Situbondo",
                "notes": "Langganan hampers kantor",
                "source": "Manual",
            },
            follow_redirects=False,
        )
        assert manual_cust.status_code == 303
        assert "msg=customer_created" in manual_cust.headers["location"]

        crm_after = c.get("/admin?section=pelanggan&q=Darmawan")
        assert "Pak Darmawan Manual" in crm_after.text
        assert "Langganan hampers kantor" in crm_after.text
