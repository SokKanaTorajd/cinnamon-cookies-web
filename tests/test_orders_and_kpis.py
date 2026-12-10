"""Tests for Admin order lifecycle, 6 KPIs, 30-day default period filter, 10/page pagination, and CSV safety."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Order, OrderItem, utcnow_naive
from app.schemas import today_wib
from tests.conftest import extract_csrf, login_admin


def test_admin_payment_confirmation_cancellation_refund_6_kpis_and_csv_safety():
    with TestClient(app) as c:
        assert login_admin(c, ip="10.99.0.1").status_code == 303

        dash = c.get("/admin")
        assert dash.status_code == 200
        assert "&gt; 24 Jam" in dash.text
        # All 6 KPI cards exist (including Packing/Siap Kirim & Pesanan Selesai)
        assert 'id="kpi-net-cash"' in dash.text
        assert 'id="kpi-receivables"' in dash.text
        assert 'id="kpi-awaiting"' in dash.text
        assert 'id="kpi-production"' in dash.text
        assert 'id="kpi-packing"' in dash.text
        assert 'id="kpi-completed"' in dash.text
        csrf = extract_csrf(dash.text)

        # 1. Confirm DP 50% on CIN-7K4M2P -> enters ANTRIAN_BAKING
        confirm_res = c.post(
            "/admin/orders/CIN-7K4M2P/confirm-payment",
            data={"csrf_token": csrf, "confirm_type": "DP_50", "return_tab": "semua"},
            follow_redirects=False,
        )
        assert confirm_res.status_code == 303
        with SessionLocal() as db:
            o1 = db.execute(select(Order).where(Order.order_code == "CIN-7K4M2P")).scalar_one()
            assert o1.payment_status == "DP_TERKONFIRMASI"
            assert o1.production_status == "ANTRIAN_BAKING"

        # 2. Cancel CIN-7K4M2P with REFUND
        cancel_refund = c.post(
            "/admin/orders/CIN-7K4M2P/cancel",
            data={
                "csrf_token": csrf,
                "cancel_reason": "Pembeli batal",
                "refund_decision": "REFUND",
                "refund_amount": str(o1.paid_amount),
                "return_tab": "dibatalkan",
            },
            follow_redirects=False,
        )
        assert cancel_refund.status_code == 303
        with SessionLocal() as db:
            o1_after = db.execute(select(Order).where(Order.order_code == "CIN-7K4M2P")).scalar_one()
            assert o1_after.production_status == "DIBATALKAN"
            assert o1_after.payment_status == "REFUNDED"
            assert o1_after.refunded_amount == o1.paid_amount
            assert o1_after.remaining_amount == 0

        pub_cancel = c.get("/order/CIN-7K4M2P")
        assert pub_cancel.status_code == 200
        assert "Pesanan Ini Telah Dibatalkan" in pub_cancel.text

        # 3. Cancel CIN-9R3W8N with DP_HANGUS -> forfeited DP remains in Net Cash
        cancel_forfeit = c.post(
            "/admin/orders/CIN-9R3W8N/cancel",
            data={
                "csrf_token": csrf,
                "cancel_reason": "Batal saat proses baking",
                "refund_decision": "DP_HANGUS",
                "return_tab": "dibatalkan",
            },
            follow_redirects=False,
        )
        assert cancel_forfeit.status_code == 303
        with SessionLocal() as db:
            o2_after = db.execute(select(Order).where(Order.order_code == "CIN-9R3W8N")).scalar_one()
            assert o2_after.payment_status == "DP_HANGUS"
            assert o2_after.refunded_amount == 0

        # 4. Manual order with CSV Formula Injection characters
        manual_res = c.post(
            "/admin/orders/manual",
            data={
                "csrf_token": csrf,
                "channel": "WhatsApp",
                "customer_name": "=CMD|' /C calc'!A0",
                "customer_phone": "081233334444",
                "delivery_date": (today_wib() + timedelta(days=2)).isoformat(),
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "+SUM(A1:A2)",
                "notes": "@danger",
                "payment_option": "FULL",
                "initial_payment_status": "LUNAS",
                "product_id": "1",
                "quantity": "1",
            },
            follow_redirects=False,
        )
        assert manual_res.status_code == 303

        # 5. Export CSV & check sanitization + promo/cancel columns
        csv_res = c.get("/admin/export-csv")
        assert csv_res.status_code == 200
        csv_text = csv_res.text
        assert "Kode Promo" in csv_text
        assert "Diskon (Rp)" in csv_text
        assert "cancel_reason" in csv_text
        assert "refunded_amount" in csv_text
        assert "'=CMD|' /C calc'!A0" in csv_text
        assert "'+SUM(A1:A2)" in csv_text
        assert "'@danger" in csv_text


def test_orders_default_30d_date_filter_and_10_per_page_pagination():
    now = utcnow_naive()
    today = today_wib()

    # Insert 1 old order (60 days ago -> excluded from default 30d) and 11 recent orders (triggers page 2)
    with SessionLocal() as db:
        old_order = Order(
            order_code="CIN-OLD60D",
            channel="Website",
            customer_name="Pelanggan Lama 60 Hari",
            customer_phone="081100009900",
            delivery_date=today - timedelta(days=58),
            delivery_method="Ambil di Tempat",
            delivery_address="Situbondo",
            subtotal_amount=100000,
            total_amount=100000,
            payment_option="FULL",
            paid_amount=100000,
            remaining_amount=0,
            payment_status="LUNAS",
            production_status="SELESAI",
            created_at=now - timedelta(days=60),
            items=[OrderItem(product_name="Nastar", unit_price=100000, quantity=1, subtotal=100000)],
        )
        db.add(old_order)
        for i in range(11):
            db.add(
                Order(
                    order_code=f"CIN-PG{i:04d}",
                    channel="Website",
                    customer_name=f"Pembeli Page {i}",
                    customer_phone=f"08127700{i:04d}",
                    delivery_date=today + timedelta(days=2),
                    delivery_method="Ambil di Tempat",
                    delivery_address="Situbondo",
                    subtotal_amount=50000,
                    total_amount=50000,
                    payment_option="DP_50",
                    paid_amount=0,
                    remaining_amount=50000,
                    payment_status="MENUNGGU_BAYAR",
                    production_status="MENUNGGU_KONFIRMASI",
                    created_at=now - timedelta(minutes=i + 1),
                    items=[OrderItem(product_name="Donat", unit_price=50000, quantity=1, subtotal=50000)],
                )
            )
        db.commit()

    with TestClient(app) as c:
        assert login_admin(c, ip="10.99.0.2").status_code == 303

        # Default 30d excludes 60-day-old order & paginates at max 10 items per page
        page1 = c.get("/admin")
        assert page1.status_code == 200
        assert "CIN-OLD60D" not in page1.text
        assert "Menampilkan <strong class=\"text-espresso\">1&ndash;10</strong>" in page1.text
        assert "Halaman 1 dari" in page1.text
        # Top and bottom pagination both rendered (2 occurrences of Navigasi halaman)
        assert page1.text.count('aria-label="Navigasi halaman"') == 2

        # Page 2 works cleanly
        page2 = c.get("/admin?page=2")
        assert page2.status_code == 200
        assert "Halaman 2 dari" in page2.text

        # Switching period to 'all' reveals the 60-day-old order
        all_search = c.get("/admin?period=all&q=CIN-OLD60D")
        assert all_search.status_code == 200
        assert "CIN-OLD60D" in all_search.text

        # Verify custom date picker renders valid Alpine x-data and filters custom date ranges
        old_day = (today - timedelta(days=60)).isoformat()
        custom_res = c.get(f"/admin?period=custom&date_from={old_day}&date_to={old_day}")
        assert custom_res.status_code == 200
        assert "x-data=\"{ selectedPeriod: 'custom' }\"" in custom_res.text
        assert 'id="date-from-input"' in custom_res.text
        assert 'id="date-to-input"' in custom_res.text
        assert "CIN-OLD60D" in custom_res.text
