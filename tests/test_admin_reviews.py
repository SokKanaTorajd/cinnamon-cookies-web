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
