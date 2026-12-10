"""Tests for Admin login rate limiting, CSRF protection, PBKDF2 Admin PIN change, and store settings."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.database import SessionLocal
from app.main import app
from app.models import AppSetting
from app.security import ADMIN_PIN_SETTING_KEY
from tests.conftest import extract_csrf, login_admin


def test_admin_rate_limiting_and_csrf_protection():
    with TestClient(app) as c:
        headers = {"x-forwarded-for": "10.20.30.40"}
        for _ in range(5):
            r = c.post("/admin/login", data={"pin": "0000"}, headers=headers)
            assert r.status_code in (401, 429)
        blocked = c.post("/admin/login", data={"pin": "2468"}, headers=headers)
        assert blocked.status_code == 429

    with TestClient(app) as c:
        login_res = login_admin(c, pin="2468", ip="10.20.30.99")
        assert login_res.status_code == 303
        assert "cinnamon_admin_session" in login_res.cookies

        bad_csrf = c.post(
            "/admin/orders/CIN-7K4M2P/confirm-payment",
            data={"csrf_token": "invalid-csrf", "confirm_type": "DP_50", "return_tab": "semua"},
            follow_redirects=False,
        )
        assert bad_csrf.status_code == 303
        assert "msg=csrf_error" in bad_csrf.headers["location"]


def test_admin_change_pin_and_store_banner_settings():
    with TestClient(app) as c:
        assert login_admin(c, pin="2468", ip="10.77.0.1").status_code == 303
        settings_page = c.get("/admin?section=pengaturan")
        assert settings_page.status_code == 200
        assert "Ganti PIN Login Admin" in settings_page.text
        csrf = extract_csrf(settings_page.text)

        # 1. Wrong current PIN rejected
        wrong_cur = c.post(
            "/admin/settings/pin",
            data={
                "csrf_token": csrf,
                "current_pin": "9999",
                "new_pin": "778899",
                "confirm_pin": "778899",
            },
            follow_redirects=False,
        )
        assert "msg=pin_wrong_current" in wrong_cur.headers["location"]

        # 2. Mismatched confirm PIN rejected
        mismatch = c.post(
            "/admin/settings/pin",
            data={
                "csrf_token": csrf,
                "current_pin": "2468",
                "new_pin": "778899",
                "confirm_pin": "112233",
            },
            follow_redirects=False,
        )
        assert "msg=pin_mismatch" in mismatch.headers["location"]

        # 3. Valid PIN change saves PBKDF2 hash in DB and immediately takes effect
        ok_pin = c.post(
            "/admin/settings/pin",
            data={
                "csrf_token": csrf,
                "current_pin": "2468",
                "new_pin": "778899",
                "confirm_pin": "778899",
            },
            follow_redirects=False,
        )
        assert ok_pin.status_code == 303
        assert "msg=pin_updated" in ok_pin.headers["location"]

        # 4. Update storefront PO banner text
        banner_res = c.post(
            "/admin/settings/store",
            data={
                "csrf_token": csrf,
                "po_banner_text": "Open PO Batch Spesial Akhir Pekan Situbondo!",
            },
            follow_redirects=False,
        )
        assert "msg=settings_updated" in banner_res.headers["location"]
        assert "Open PO Batch Spesial Akhir Pekan Situbondo!" in c.get("/").text

    # 5. Verify old PIN fails & new PIN succeeds on fresh client
    with TestClient(app) as c2:
        old_login = login_admin(c2, pin="2468", ip="10.77.0.2")
        assert old_login.status_code == 401
        new_login = login_admin(c2, pin="778899", ip="10.77.0.3")
        assert new_login.status_code == 303

    # Restore default env PIN state so test ordering never affects other tests
    with SessionLocal() as db:
        db.execute(delete(AppSetting).where(AppSetting.key == ADMIN_PIN_SETTING_KEY))
        db.commit()
