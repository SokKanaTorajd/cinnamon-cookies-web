"""Tests for Kitchen Baking Sheet (Jadwal Baking), Printable Packing Slip, and Admin Edit Order."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Order
from app.schemas import today_wib
from tests.conftest import extract_csrf, login_admin


def test_kitchen_baking_sheet_packing_slip_and_edit_order():
    with TestClient(app) as c:
        # Packing slip requires admin auth
        unauth = c.get("/admin/orders/CIN-5H6T4V/packing-slip", follow_redirects=False)
        assert unauth.status_code == 303
        assert "/admin/login" in unauth.headers["location"]

        assert login_admin(c, ip="10.120.0.1").status_code == 303

        # 1. Kitchen Baking Sheet (3 days ahead includes seeded confirmed order CIN-5H6T4V due tomorrow)
        sheet_res = c.get("/admin?section=produksi&prod_range=3d")
        assert sheet_res.status_code == 200
        assert "Jadwal Baking" in sheet_res.text
        assert "Choco Cherry Bundt Cake" in sheet_res.text
        assert "CIN-5H6T4V" in sheet_res.text

        # 2. Printable Packing Slip renders order checklist & balance
        slip_res = c.get("/admin/orders/CIN-5H6T4V/packing-slip")
        assert slip_res.status_code == 200
        assert "Checklist Item Packing" in slip_res.text
        assert "CIN-5H6T4V" in slip_res.text
        assert "Budi Santoso" in slip_res.text
        assert "Choco Cherry Bundt Cake" in slip_res.text

        # 3. Edit Order updates delivery_date, delivery_method, delivery_address, and notes
        dash = c.get("/admin")
        csrf = extract_csrf(dash.text)
        new_date = (today_wib() + timedelta(days=4)).isoformat()

        edit_res = c.post(
            "/admin/orders/CIN-5H6T4V/edit",
            data={
                "csrf_token": csrf,
                "delivery_date": new_date,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "Ambil sore jam 17.00 WIB",
                "notes": "Tambahkan pita ucapan terima kasih",
                "return_tab": "semua",
            },
            follow_redirects=False,
        )
        assert edit_res.status_code == 303
        assert "msg=order_updated" in edit_res.headers["location"]

        with SessionLocal() as db:
            updated = db.execute(select(Order).where(Order.order_code == "CIN-5H6T4V")).scalar_one()
            assert updated.delivery_date.isoformat() == new_date
            assert updated.delivery_method == "Ambil di Tempat"
            assert updated.delivery_address == "Ambil sore jam 17.00 WIB"
            assert updated.notes == "Tambahkan pita ucapan terima kasih"
