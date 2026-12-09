"""End-to-end test suite for Cinnamon Cookies & Pastry (business flows, cancellation/refunds, and OWASP security)."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import timedelta

# Configure isolated SQLite test database BEFORE importing app modules
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["DATABASE_URL_UNPOOLED"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENV"] = "development"
os.environ["ADMIN_PIN"] = "2468"
os.environ["SECRET_KEY"] = "test-secret-key-for-cinnamon-cookies-suite-123456"
os.environ["ADMIN_WA_NUMBER"] = "6281234567890"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal, init_db
from app.main import app
from app.models import Order, Product
from app.schemas import today_wib


@pytest.fixture(scope="module")
def client():
    init_db(force=True)
    with TestClient(app) as c:
        yield c


def _extract_csrf(html: str) -> str:
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token not found in HTML response"
    return match.group(1)


def _login_admin(client: TestClient, pin: str = "2468"):
    res = client.post(
        "/admin/login",
        data={"pin": pin},
        follow_redirects=False,
    )
    return res


def test_storefront_renders_and_sets_security_headers(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200
    assert "Cinnamon Cookies &amp; Pastry" in res.text or "Cinnamon" in res.text
    assert "Kaasstengels Premium" in res.text
    assert "Nastar Klasik Wisjman" in res.text
    assert "Hampers Raya Cinnamon Signature" in res.text
    # OWASP Security Headers
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_server_side_price_integrity_rejects_client_prices(client: TestClient):
    delivery_date = (today_wib() + timedelta(days=3)).isoformat()
    # Attempt to inject manipulated unit_price / total_amount
    tampered_payload = {
        "customer_name": "Pembeli Nakal",
        "customer_phone": "081299998888",
        "delivery_date": delivery_date,
        "delivery_method": "Ambil di Tempat",
        "delivery_address": "",
        "payment_option": "DP_50",
        "total_amount": 1000,
        "items": [{"product_id": 1, "quantity": 2, "unit_price": 500}],
    }
    res = client.post("/api/orders", json=tampered_payload)
    assert res.status_code == 422


def test_honeypot_blocks_spam_without_writing_to_db(client: TestClient):
    with SessionLocal() as db:
        before_count = len(db.execute(select(Order)).scalars().all())

    delivery_date = (today_wib() + timedelta(days=3)).isoformat()
    spam_payload = {
        "customer_name": "Spam Bot",
        "customer_phone": "081200001111",
        "delivery_date": delivery_date,
        "delivery_method": "Ambil di Tempat",
        "delivery_address": "",
        "payment_option": "FULL",
        "website_url": "https://spam.example.com",
        "items": [{"product_id": 1, "quantity": 1}],
    }
    res = client.post("/api/orders", json=spam_payload)
    assert res.status_code == 400

    with SessionLocal() as db:
        after_count = len(db.execute(select(Order)).scalars().all())
    assert after_count == before_count


def test_guest_checkout_order_code_and_pii_masking(client: TestClient):
    with SessionLocal() as db:
        nastar = db.execute(select(Product).where(Product.name == "Nastar Klasik Wisjman")).scalar_one()
        brownies = db.execute(select(Product).where(Product.name == "Fudgy Brownies Panggang")).scalar_one()

    delivery_date = (today_wib() + timedelta(days=4)).isoformat()
    payload = {
        "customer_name": "Siti Rahmawati",
        "customer_phone": "081234567890",
        "delivery_date": delivery_date,
        "delivery_method": "Kurir Lokal Situbondo",
        "delivery_address": "Jl. Rahasia Pribadi No. 99, Panji, Situbondo",
        "notes": "Tolong kirim pagi jam 09.00",
        "payment_option": "DP_50",
        "website_url": "",
        "items": [
            {"product_id": nastar.id, "quantity": 2},
            {"product_id": brownies.id, "quantity": 1},
        ],
    }
    res = client.post("/api/orders", json=payload)
    assert res.status_code == 201
    data = res.json()

    # Check high-entropy non-sequential order code (no 0/O/1/I)
    code = data["order_code"]
    assert re.match(r"^CIN-[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$", code)
    expected_total = (nastar.price * 2) + brownies.price
    assert data["total_amount"] == expected_total
    assert data["expected_transfer"] == expected_total // 2

    # Visit public tracking page & check PII masking
    track_res = client.get(f"/order/{code}")
    assert track_res.status_code == 200
    assert "Siti ***" in track_res.text
    assert "0812****890" in track_res.text
    # Full street address and full phone MUST NOT appear on public page
    assert "Jl. Rahasia Pribadi No. 99" not in track_res.text
    assert "081234567890" not in track_res.text
    # WhatsApp confirmation CTA & contact-admin cancel link exist (no self-service cancel form)
    assert "Kirim Order &amp; Bukti Transfer via WhatsApp" in track_res.text
    assert "Ingin ubah atau batalkan pesanan? Hubungi Admin via WA" in track_res.text

    # Cek Pesanan by phone number also masks PII
    search_res = client.get("/cek-pesanan", params={"q": "081234567890"})
    assert search_res.status_code == 200
    assert code in search_res.text
    assert "0812****890" in search_res.text
    assert "Jl. Rahasia Pribadi No. 99" not in search_res.text


def test_admin_rate_limiting_and_csrf_protection():
    # Use a fresh TestClient with separate IP header so rate limit test is isolated
    with TestClient(app) as c:
        headers = {"x-forwarded-for": "10.20.30.40"}
        for attempt in range(5):
            r = c.post("/admin/login", data={"pin": "0000"}, headers=headers)
            assert r.status_code in (401, 429)
        # 6th attempt must be rate-limited (429)
        blocked = c.post("/admin/login", data={"pin": "2468"}, headers=headers)
        assert blocked.status_code == 429

    # Valid login from another IP
    with TestClient(app) as c:
        login_res = c.post("/admin/login", data={"pin": "2468"}, headers={"x-forwarded-for": "10.20.30.99"}, follow_redirects=False)
        assert login_res.status_code == 303
        assert "cinnamon_admin_session" in login_res.cookies

        # Attempt state-changing POST with wrong CSRF token -> rejected
        bad_csrf = c.post(
            "/admin/orders/CIN-7K4M2P/confirm-payment",
            data={"csrf_token": "invalid-csrf", "confirm_type": "DP_50", "return_tab": "semua"},
            follow_redirects=False,
        )
        assert bad_csrf.status_code == 303
        assert "msg=csrf_error" in bad_csrf.headers["location"]


def test_admin_payment_confirmation_cancellation_refund_kpis_and_csv_safety():
    with TestClient(app) as c:
        login_res = c.post("/admin/login", data={"pin": "2468"}, headers={"x-forwarded-for": "10.99.0.1"}, follow_redirects=False)
        assert login_res.status_code == 303

        dash = c.get("/admin")
        assert dash.status_code == 200
        assert "&gt; 24 Jam" in dash.text  # Seeded order CIN-7K4M2P is > 24h unpaid
        csrf = _extract_csrf(dash.text)

        # 1. Confirm DP 50% on CIN-7K4M2P -> moves to ANTRIAN_BAKING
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
            assert o1.paid_amount == o1.total_amount // 2
            assert o1.remaining_amount == o1.total_amount - o1.paid_amount

        # 2. Cancel CIN-7K4M2P with partial/full REFUND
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
            assert o1_after.cancel_reason == "Pembeli batal"
            assert o1_after.cancelled_at is not None

        # Verify public tracking page shows cancelled red banner
        pub_cancel = c.get("/order/CIN-7K4M2P")
        assert pub_cancel.status_code == 200
        assert "Pesanan Ini Telah Dibatalkan" in pub_cancel.text
        assert "Pembeli batal" in pub_cancel.text

        # 3. Cancel CIN-9R3W8N (DP paid 215000) with DP_HANGUS -> forfeited DP remains in Net Cash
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
            assert o2_after.production_status == "DIBATALKAN"
            assert o2_after.payment_status == "DP_HANGUS"
            assert o2_after.refunded_amount == 0
            assert o2_after.remaining_amount == 0

        # 4. Create manual order with formula-like string to verify CSV Formula Injection protection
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

        # Verify KPI Net Cash = SUM(paid - refunded) across all orders
        with SessionLocal() as db:
            all_orders = db.execute(select(Order)).scalars().all()
            expected_net_cash = sum(o.paid_amount - o.refunded_amount for o in all_orders)
            expected_receivables = sum(
                o.remaining_amount for o in all_orders if o.production_status != "DIBATALKAN"
            )

        dash_after = c.get("/admin")
        assert dash_after.status_code == 200
        expected_cash_str = f"Rp {expected_net_cash:,}".replace(",", ".")
        expected_rec_str = f"Rp {expected_receivables:,}".replace(",", ".")
        assert expected_cash_str in dash_after.text
        assert expected_rec_str in dash_after.text

        # 5. Export CSV & verify formula injection sanitization + cancel_reason/refunded_amount columns
        csv_res = c.get("/admin/export-csv")
        assert csv_res.status_code == 200
        csv_text = csv_res.text
        assert "cancel_reason" in csv_text
        assert "refunded_amount" in csv_text
        assert "'=CMD|' /C calc'!A0" in csv_text
        assert "'+SUM(A1:A2)" in csv_text
        assert "'@danger" in csv_text
