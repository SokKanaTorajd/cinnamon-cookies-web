"""Tests for Kitchen Baking Sheet (Jadwal Baking), Printable Packing Slip, and Admin Edit Order."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Order, Product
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


def test_completed_order_cannot_be_cancelled_or_edited_and_shows_all_checkmarks_and_audit_logs():
    with TestClient(app) as c:
        assert login_admin(c, ip="10.120.0.2").status_code == 303

        # 1. Completed order tab hides 'Batalkan Pesanan' and 'Edit Order' card triggers
        selesai_tab = c.get("/admin?tab=selesai&q=CIN-3B8X5Q")
        assert selesai_tab.status_code == 200
        assert "X-Response-Time-Ms" in selesai_tab.headers
        assert "CIN-3B8X5Q" in selesai_tab.text
        assert "openCancelModal({" not in selesai_tab.text
        assert "openEditOrderModal({" not in selesai_tab.text
        csrf = extract_csrf(selesai_tab.text)

        # 2. Backend strictly rejects cancelling or editing a SELESAI order
        cancel_done = c.post(
            "/admin/orders/CIN-3B8X5Q/cancel",
            data={"csrf_token": csrf, "cancel_reason": "Coba batalin selesai", "return_tab": "selesai"},
            follow_redirects=False,
        )
        assert cancel_done.status_code == 303
        assert "msg=invalid_action" in cancel_done.headers["location"]

        edit_done = c.post(
            "/admin/orders/CIN-3B8X5Q/edit",
            data={
                "csrf_token": csrf,
                "delivery_date": (today_wib() + timedelta(days=2)).isoformat(),
                "delivery_method": "Ambil di Tempat",
                "delivery_address": "Situbondo",
                "return_tab": "selesai",
            },
            follow_redirects=False,
        )
        assert edit_done.status_code == 303
        assert "msg=invalid_action" in edit_done.headers["location"]

        # 3. Customer tracking page for SELESAI order shows 6 green checkmarks & direct review CTA with order code
        track_done = c.get("/order/CIN-3B8X5Q")
        assert track_done.status_code == 200
        assert track_done.text.count("&#10003;") == 6
        assert "/?tulis_ulasan=1&amp;order=CIN-3B8X5Q#ulasan" in track_done.text
        assert "/order/CIN-3B8X5Q/struk" in track_done.text

        # Admin WA link for completed/paid order invites customer to review with order-verified link
        assert "tulis_ulasan%3D1" in selesai_tab.text
        assert "order%3DCIN-3B8X5Q" in selesai_tab.text
        assert "Kirim Ucapan &amp; Link Ulasan via WA" in selesai_tab.text
        assert "Struk Lunas" in selesai_tab.text

        # 4. Admin Audit Logs section displays recorded events
        logs_res = c.get("/admin?section=logs")
        assert logs_res.status_code == 200
        assert "Log Aktivitas &amp; Error" in logs_res.text
        assert "ADMIN_LOGIN_OK" in logs_res.text


def test_digital_receipt_dp_to_lunas_and_one_time_review_invite():
    with TestClient(app) as c:
        # 1. Create a fresh DP 50% order via guest checkout
        with SessionLocal() as db:
            prod = db.execute(select(Product).where(Product.is_available.is_(True))).scalars().first()
            assert prod is not None
            prod_id = prod.id
        order_res = c.post(
            "/api/orders",
            json={
                "customer_name": "Rina Kartika",
                "customer_phone": "081234560099",
                "delivery_date": (today_wib() + timedelta(days=3)).isoformat(),
                "delivery_method": "Kurir Lokal Situbondo",
                "delivery_address": "Jl. Basuki Rahmat No. 88, Situbondo",
                "payment_option": "DP_50",
                "items": [{"product_id": prod_id, "quantity": 2}],
                "website_url": "",
            },
        )
        assert order_res.status_code == 201
        code = order_res.json()["order_code"]
        total_amount = order_res.json()["total_amount"]
        expected_dp = total_amount // 2

        # Unpaid order cannot view digital receipt -> redirects back to tracking page
        unpaid_receipt = c.get(f"/order/{code}/struk", follow_redirects=False)
        assert unpaid_receipt.status_code == 303
        assert unpaid_receipt.headers["location"].endswith(f"/order/{code}")

        # Admin logs in & confirms DP 50%
        assert login_admin(c, ip="10.120.0.3").status_code == 303
        dash = c.get("/admin")
        csrf = extract_csrf(dash.text)

        dp_res = c.post(
            f"/admin/orders/{code}/confirm-payment",
            data={"csrf_token": csrf, "confirm_type": "DP_50", "return_tab": "menunggu"},
            follow_redirects=False,
        )
        assert dp_res.status_code == 303

        # Admin sees full customer info on DP receipt
        admin_dp_receipt = c.get(f"/order/{code}/struk")
        assert admin_dp_receipt.status_code == 200
        assert "BUKTI DP 50%" in admin_dp_receipt.text
        assert "DP 50% Diterima" in admin_dp_receipt.text
        assert "Rina Kartika" in admin_dp_receipt.text
        assert "Jl. Basuki Rahmat No. 88, Situbondo" in admin_dp_receipt.text

        # Anonymous public viewer sees PII-masked DP receipt (no street address or full phone)
        with TestClient(app) as pub:
            pub_dp_receipt = pub.get(f"/order/{code}/struk")
            assert pub_dp_receipt.status_code == 200
            assert "BUKTI DP 50%" in pub_dp_receipt.text
            assert "Rina ***" in pub_dp_receipt.text
            assert "081234560099" not in pub_dp_receipt.text
            assert "Jl. Basuki Rahmat No. 88" not in pub_dp_receipt.text

        # Non-SELESAI order rejects review invite button
        early_invite = c.post(
            f"/admin/orders/{code}/send-review-invite",
            data={"csrf_token": csrf},
        )
        assert early_invite.status_code == 400

        # Admin marks order Lunas -> receipt upgrades to LUNAS while preserving prior DP + Pelunasan history
        lunas_res = c.post(
            f"/admin/orders/{code}/mark-paid",
            data={"csrf_token": csrf, "return_tab": "semua"},
            follow_redirects=False,
        )
        assert lunas_res.status_code == 303

        with SessionLocal() as db:
            ord_obj = db.execute(select(Order).where(Order.order_code == code)).scalar_one()
            assert ord_obj.dp_paid_amount == expected_dp
            assert ord_obj.dp_paid_at is not None
            assert ord_obj.paid_at is not None
            assert ord_obj.paid_amount == total_amount

        lunas_receipt = c.get(f"/order/{code}/struk")
        assert lunas_receipt.status_code == 200
        assert "Struk Pembayaran Resmi" in lunas_receipt.text
        assert "DP 50% Sebelumnya" in lunas_receipt.text
        assert "Pelunasan" in lunas_receipt.text
        assert "Total Dibayar (LUNAS)" in lunas_receipt.text
        assert "Rp 0" in lunas_receipt.text

        # 2. One-time review invite button on completed order CIN-3B8X5Q
        # Bad CSRF rejected
        bad_csrf_invite = c.post(
            "/admin/orders/CIN-3B8X5Q/send-review-invite",
            data={"csrf_token": "wrong-token"},
        )
        assert bad_csrf_invite.status_code == 403

        # Valid invite marks order as sent, persists timestamp, and logs audit event
        ok_invite = c.post(
            "/admin/orders/CIN-3B8X5Q/send-review-invite",
            data={"csrf_token": csrf},
        )
        assert ok_invite.status_code == 200
        invite_json = ok_invite.json()
        assert invite_json["ok"] is True
        assert "order%3DCIN-3B8X5Q" in invite_json["wa_url"]
        assert invite_json["sent_at_label"]

        # Subsequent reload of /admin?tab=selesai disables and greys out the button permanently
        selesai_after = c.get("/admin?tab=selesai&q=CIN-3B8X5Q")
        assert selesai_after.status_code == 200
        assert "Ucapan &amp; Link Ulasan Terkirim &#10003;" in selesai_after.text
        assert "Kirim Ucapan &amp; Link Ulasan via WA" not in selesai_after.text

        # Audit log records REVIEW_INVITE_SENT
        logs_res = c.get("/admin?section=logs&log_category=ORDER")
        assert logs_res.status_code == 200
        assert "REVIEW_INVITE_SENT" in logs_res.text
