"""Tests for product variants server-side pricing, 1-click bank copy, PO slots/blackout dates, orphan media cleanup, and public rate limits."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import MediaAsset, Product
from app.schemas import today_wib
from tests.conftest import extract_csrf, login_admin


def test_product_variants_authoritative_pricing_and_bank_copy_buttons():
    with TestClient(app) as c:
        with SessionLocal() as db:
            brownies = db.execute(
                select(Product).where(Product.name == "Fudgy Brownies Panggang")
            ).scalar_one()

        delivery_date = (today_wib() + timedelta(days=6)).isoformat()

        # 1. Invalid/forged variant label rejected
        bad_var = c.post(
            "/api/orders",
            headers={"x-forwarded-for": "10.150.0.1"},
            json={
                "customer_name": "Pembeli Varian",
                "customer_phone": "081244556677",
                "delivery_date": delivery_date,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "DP_50",
                "website_url": "",
                "items": [
                    {
                        "product_id": brownies.id,
                        "quantity": 1,
                        "variant_label": "Varian Palsu Rp 1000",
                    }
                ],
            },
        )
        assert bad_var.status_code == 400

        # 2. Valid variant ("Topping Keju Cheddar" = Rp 90.000) priced authoritatively from DB
        ok_var = c.post(
            "/api/orders",
            headers={"x-forwarded-for": "10.150.0.2"},
            json={
                "customer_name": "Pembeli Varian",
                "customer_phone": "081244556677",
                "delivery_date": delivery_date,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "DP_50",
                "website_url": "",
                "items": [
                    {
                        "product_id": brownies.id,
                        "quantity": 2,
                        "variant_label": "Topping Keju Cheddar",
                    }
                ],
            },
        )
        assert ok_var.status_code == 201
        odata = ok_var.json()
        assert odata["total_amount"] == 180000

        # Verify order detail shows variant name + 1-click Copy Nominal & Copy Bank Account buttons
        detail = c.get(f"/order/{odata['order_code']}")
        assert detail.status_code == 200
        assert "Fudgy Brownies Panggang (Topping Keju Cheddar)" in detail.text
        assert "Salin Nominal" in detail.text
        assert "Salin No. Rek" in detail.text


def test_po_daily_quota_and_blackout_dates_enforcement():
    with TestClient(app) as c:
        assert login_admin(c, ip="10.150.0.3").status_code == 303
        settings_page = c.get("/admin?section=pengaturan")
        csrf = extract_csrf(settings_page.text)

        closed_day = (today_wib() + timedelta(days=15)).isoformat()
        quota_day = (today_wib() + timedelta(days=16)).isoformat()

        # Set daily_po_limit = 1 and closed_day as kitchen blackout date
        save_res = c.post(
            "/admin/settings/schedule",
            data={
                "csrf_token": csrf,
                "daily_po_limit": "1",
                "blackout_dates": closed_day,
            },
            follow_redirects=False,
        )
        assert save_res.status_code == 303
        assert "msg=schedule_updated" in save_res.headers["location"]

        # Blackout date is rejected
        blackout_try = c.post(
            "/api/orders",
            headers={"x-forwarded-for": "10.150.0.4"},
            json={
                "customer_name": "Pembeli Libur",
                "customer_phone": "081299001122",
                "delivery_date": closed_day,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "FULL",
                "website_url": "",
                "items": [{"product_id": 1, "quantity": 1}],
            },
        )
        assert blackout_try.status_code == 400
        assert "libur" in blackout_try.json()["detail"].lower()

        # First order on quota_day succeeds
        first_try = c.post(
            "/api/orders",
            headers={"x-forwarded-for": "10.150.0.5"},
            json={
                "customer_name": "Pembeli Slot 1",
                "customer_phone": "081299001123",
                "delivery_date": quota_day,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "FULL",
                "website_url": "",
                "items": [{"product_id": 1, "quantity": 1}],
            },
        )
        assert first_try.status_code == 201

        # Second order on quota_day is blocked (1/1 full)
        second_try = c.post(
            "/api/orders",
            headers={"x-forwarded-for": "10.150.0.6"},
            json={
                "customer_name": "Pembeli Slot 2",
                "customer_phone": "081299001124",
                "delivery_date": quota_day,
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "",
                "payment_option": "FULL",
                "website_url": "",
                "items": [{"product_id": 1, "quantity": 1}],
            },
        )
        assert second_try.status_code == 400
        assert "penuh" in second_try.json()["detail"].lower()

        # Restore unlimited quota & no blackout dates so subsequent tests are unaffected
        c.post(
            "/admin/settings/schedule",
            data={"csrf_token": csrf, "daily_po_limit": "0", "blackout_dates": ""},
            follow_redirects=False,
        )


def test_orphan_media_asset_cleanup_on_photo_replace_and_delete():
    tiny_png_1 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    tiny_png_2 = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00"
        b"\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as c:
        assert login_admin(c, ip="10.150.0.7").status_code == 303
        csrf = extract_csrf(c.get("/admin?section=katalog").text)

        # Create product with uploaded photo #1
        c.post(
            "/admin/products/create",
            data={
                "csrf_token": csrf,
                "name": "Kue Media Cleanup Test",
                "category": "Kue Kering",
                "weight_info": "Toples 250gr",
                "price": "55000",
                "description": "Produk sementara untuk uji orphan media cleanup.",
                "allergens": "Gluten, Susu",
                "is_available": "1",
            },
            files={"image_file": ("pic1.png", tiny_png_1, "image/png")},
            follow_redirects=False,
        )
        with SessionLocal() as db:
            prod = db.execute(select(Product).where(Product.name == "Kue Media Cleanup Test")).scalar_one()
            first_asset_id = int(prod.image_url.split("/media/")[1])
            assert db.execute(select(MediaAsset).where(MediaAsset.id == first_asset_id)).scalar_one_or_none() is not None

        # Replace with photo #2 -> asset #1 must be auto-deleted!
        c.post(
            f"/admin/products/{prod.id}/update",
            data={
                "csrf_token": csrf,
                "name": "Kue Media Cleanup Test",
                "category": "Kue Kering",
                "weight_info": "Toples 250gr",
                "price": "55000",
                "description": "Produk sementara untuk uji orphan media cleanup.",
                "allergens": "Gluten, Susu",
                "is_available": "1",
            },
            files={"image_file": ("pic2.png", tiny_png_2, "image/png")},
            follow_redirects=False,
        )
        with SessionLocal() as db:
            prod_after = db.execute(select(Product).where(Product.id == prod.id)).scalar_one()
            second_asset_id = int(prod_after.image_url.split("/media/")[1])
            assert second_asset_id != first_asset_id
            assert db.execute(select(MediaAsset).where(MediaAsset.id == first_asset_id)).scalar_one_or_none() is None
            assert db.execute(select(MediaAsset).where(MediaAsset.id == second_asset_id)).scalar_one_or_none() is not None

        # Delete product -> asset #2 must also be auto-deleted!
        c.post(
            f"/admin/products/{prod.id}/delete",
            data={"csrf_token": csrf},
            follow_redirects=False,
        )
        with SessionLocal() as db:
            assert db.execute(select(MediaAsset).where(MediaAsset.id == second_asset_id)).scalar_one_or_none() is None


def test_public_review_endpoint_rate_limiting():
    with TestClient(app) as c:
        headers = {"x-forwarded-for": "10.200.0.55"}
        for i in range(5):
            r = c.post(
                "/api/reviews",
                headers=headers,
                json={
                    "reviewer_name": f"Pengulas {i}",
                    "rating": 5,
                    "comment": f"Kue sangat enak dan renyah sekali nomor {i}!",
                    "website_url": "",
                },
            )
            assert r.status_code == 201

        # 6th review within 15 minutes from same IP -> 429 Too Many Requests
        blocked = c.post(
            "/api/reviews",
            headers=headers,
            json={
                "reviewer_name": "Pengulas Spam",
                "rating": 5,
                "comment": "Kue sangat enak sekali tapi ini melewati batas rate limit!",
                "website_url": "",
            },
        )
        assert blocked.status_code == 429
