"""Tests for public storefront, FAQ, clean social links, OWASP headers, server-side pricing, honeypot, and PII masking."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Order, Product
from app.schemas import today_wib


def test_storefront_renders_faq_reviews_promos_and_security_headers(client: TestClient):
    res = client.get("/")
    assert res.status_code == 200
    assert "Cinnamon Cookies &amp; Pastry" in res.text or "Cinnamon" in res.text
    assert "Kaasstengels Premium" in res.text
    assert "Nastar Klasik Wisjman" in res.text
    assert "Hampers Raya Cinnamon Signature" in res.text
    assert "Tanya Jawab (FAQ)" in res.text
    assert "Tulis Ulasan Anda" in res.text
    assert "CINNAMON10" in res.text
    # Starter approved reviews appear
    assert "Ibu Ratna" in res.text
    assert "Mbak Aulia" in res.text
    assert "Pak Hendrawan" in res.text
    # Clean social pill label without handle text
    assert "Instagram @cinnamon.cookiespastry" not in res.text
    assert "<span>Instagram</span>" in res.text
    # OWASP Security Headers
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_server_side_price_integrity_rejects_client_prices(client: TestClient):
    delivery_date = (today_wib() + timedelta(days=3)).isoformat()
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

    code = data["order_code"]
    assert re.match(r"^CIN-[ABCDEFGHJKLMNPQRSTUVWXYZ23456789]{6}$", code)
    expected_total = (nastar.price * 2) + brownies.price
    assert data["total_amount"] == expected_total
    assert data["expected_transfer"] == expected_total // 2

    track_res = client.get(f"/order/{code}")
    assert track_res.status_code == 200
    assert "Siti ***" in track_res.text
    assert "0812****890" in track_res.text
    assert "Jl. Rahasia Pribadi No. 99" not in track_res.text
    assert "081234567890" not in track_res.text
    assert "Kirim Order &amp; Bukti Transfer via WhatsApp" in track_res.text
    assert "Ingin ubah atau batalkan pesanan? Hubungi Admin via WA" in track_res.text

    search_res = client.get("/cek-pesanan", params={"q": "081234567890"})
    assert search_res.status_code == 200
    assert code in search_res.text
    assert "0812****890" in search_res.text
    assert "Jl. Rahasia Pribadi No. 99" not in search_res.text
