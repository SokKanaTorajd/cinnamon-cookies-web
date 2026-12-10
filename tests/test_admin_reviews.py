"""Tests for public review submission (pending approval) and Admin review moderation."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Review
from tests.conftest import extract_csrf, login_admin


def test_public_review_submission_and_admin_moderation_workflow():
    with TestClient(app) as c:
        with SessionLocal() as db:
            before_reviews = len(db.execute(select(Review)).scalars().all())

        # Honeypot blocks spam review
        spam_rev = c.post(
            "/api/reviews",
            json={
                "reviewer_name": "Bot Spam",
                "rating": 5,
                "comment": "Beli obat murah di link ini sekarang juga!",
                "website_url": "https://spam.example.com",
            },
        )
        assert spam_rev.status_code == 400
        with SessionLocal() as db:
            assert len(db.execute(select(Review)).scalars().all()) == before_reviews

        # Valid public review saved as pending (NOT shown on storefront yet)
        unique_comment = "Browniesnya fudgy banget dan wangi cokelatnya terasa premium!"
        rev_res = c.post(
            "/api/reviews",
            json={
                "reviewer_name": "Ibu Lestari",
                "reviewer_location": "Besuki, Situbondo",
                "product_name": "Fudgy Brownies Panggang",
                "rating": 5,
                "comment": unique_comment,
                "website_url": "",
            },
        )
        assert rev_res.status_code == 201
        rev_data = rev_res.json()
        assert rev_data["is_approved"] is False
        rev_id = rev_data["id"]

        assert unique_comment not in c.get("/").text

        # Admin logs in & approves review
        assert login_admin(c, ip="10.88.0.1").status_code == 303
        ulasan_page = c.get("/admin?section=ulasan&review_filter=pending")
        assert ulasan_page.status_code == 200
        assert unique_comment in ulasan_page.text
        csrf = extract_csrf(ulasan_page.text)

        approve_res = c.post(
            f"/admin/reviews/{rev_id}/approve",
            data={"csrf_token": csrf, "return_filter": "pending"},
            follow_redirects=False,
        )
        assert approve_res.status_code == 303
        assert "msg=review_approved" in approve_res.headers["location"]

        home_after = c.get("/")
        assert unique_comment in home_after.text
        assert "Ibu Lestari" in home_after.text

        # Admin hides review -> removed from storefront
        hide_res = c.post(
            f"/admin/reviews/{rev_id}/unapprove",
            data={"csrf_token": csrf, "return_filter": "approved"},
            follow_redirects=False,
        )
        assert hide_res.status_code == 303
        assert unique_comment not in c.get("/").text


def test_verified_order_review_prefill_submission_and_admin_badge():
    with TestClient(app) as c:
        # 1. Storefront with ?tulis_ulasan=1&order=CIN-3B8X5Q injects masked verified order context
        home_verified = c.get("/?tulis_ulasan=1&order=CIN-3B8X5Q")
        assert home_verified.status_code == 200
        assert '"order_code": "CIN-3B8X5Q"' in home_verified.text
        assert '"display_name": "Nadia ***"' in home_verified.text
        assert '"location": "Luar Kota"' in home_verified.text
        # Must NOT leak full street address from the order into public HTML
        assert "Jl. Darmo Permai" not in home_verified.text

        # 2. Submitting verified review requires ONLY order_code, rating, comment (name/location/product derived server-side)
        verified_comment = "Hampers Lebarannya rapi banget, dikirim ke Surabaya aman tanpa remuk!"
        ver_res = c.post(
            "/api/reviews",
            json={
                "order_code": "CIN-3B8X5Q",
                "rating": 5,
                "comment": verified_comment,
                "website_url": "",
            },
        )
        assert ver_res.status_code == 201
        ver_data = ver_res.json()
        assert ver_data["is_approved"] is False
        assert ver_data["is_verified_buyer"] is True
        assert ver_data["order_code"] == "CIN-3B8X5Q"
        ver_id = ver_data["id"]

        with SessionLocal() as db:
            saved = db.execute(select(Review).where(Review.id == ver_id)).scalar_one()
            assert saved.reviewer_name == "Nadia Kusuma"
            assert saved.reviewer_location == "Luar Kota"
            assert saved.product_name and "Nastar Klasik Wisjman" in saved.product_name
            assert saved.is_verified_buyer is True
            assert saved.order_code == "CIN-3B8X5Q"

        # 3. Duplicate review for the same order_code is blocked
        dup_res = c.post(
            "/api/reviews",
            json={
                "order_code": "CIN-3B8X5Q",
                "rating": 5,
                "comment": "Coba kirim ulasan kedua untuk kode order yang sama.",
                "website_url": "",
            },
        )
        assert dup_res.status_code == 400

        # Invalid order_code is rejected
        bad_code_res = c.post(
            "/api/reviews",
            json={
                "order_code": "CIN-NOPE99",
                "rating": 5,
                "comment": "Kode pesanan fiktif harus ditolak oleh server.",
                "website_url": "",
            },
        )
        assert bad_code_res.status_code == 400

        # 4. Also submit an open landing-page review to compare badges in Admin
        open_comment = "Pernah nyicip di rumah saudara, nastarnya enak banget!"
        open_res = c.post(
            "/api/reviews",
            json={
                "reviewer_name": "Tamu Umum",
                "rating": 5,
                "comment": open_comment,
                "website_url": "",
            },
        )
        assert open_res.status_code == 201
        assert open_res.json()["is_verified_buyer"] is False

        # 5. Admin moderation clearly distinguishes verified order reviews vs open guest reviews
        assert login_admin(c, ip="10.88.0.2").status_code == 303
        ulasan_pending = c.get("/admin?section=ulasan&review_filter=pending")
        assert ulasan_pending.status_code == 200
        assert "Pembeli Terverifikasi &middot; CIN-3B8X5Q" in ulasan_pending.text
        assert "Pengunjung Umum (Tanpa Kode Order)" in ulasan_pending.text
        csrf = extract_csrf(ulasan_pending.text)

        # Approve verified review -> storefront shows subtle 'Terverifikasi' badge without exposing order_code
        approve_ver = c.post(
            f"/admin/reviews/{ver_id}/approve",
            data={"csrf_token": csrf, "return_filter": "pending"},
            follow_redirects=False,
        )
        assert approve_ver.status_code == 303

        home_public = c.get("/")
        assert verified_comment in home_public.text
        assert "Terverifikasi" in home_public.text
        assert "CIN-3B8X5Q" not in home_public.text
