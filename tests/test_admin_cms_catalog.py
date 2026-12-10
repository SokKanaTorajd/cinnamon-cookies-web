"""Tests for Admin Mini CMS: categories, products, photo upload, SVG XSS block, and 9/page pagination."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Category, Product
from tests.conftest import extract_csrf, login_admin


def test_admin_mini_cms_categories_products_photo_upload_and_9_per_page_pagination():
    tiny_png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
        b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
        b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as c:
        assert login_admin(c, ip="10.88.0.2").status_code == 303
        katalog_page = c.get("/admin?section=katalog")
        assert katalog_page.status_code == 200
        csrf = extract_csrf(katalog_page.text)

        # 1. CSRF blocks invalid category creation
        bad = c.post(
            "/admin/categories/create",
            data={"csrf_token": "wrong", "name": "Bolu Jadul"},
            follow_redirects=False,
        )
        assert "msg=csrf_error" in bad.headers["location"]

        # 2. Create category
        cat_res = c.post(
            "/admin/categories/create",
            data={"csrf_token": csrf, "name": "Roti & Bolu"},
            follow_redirects=False,
        )
        assert cat_res.status_code == 303
        assert "msg=category_created" in cat_res.headers["location"]
        assert "Roti &amp; Bolu" in c.get("/").text

        # 3. Block SVG XSS upload
        bad_img = c.post(
            "/admin/products/create",
            data={
                "csrf_token": csrf,
                "name": "Bolu Bahaya",
                "category": "Roti & Bolu",
                "weight_info": "Loyang 20cm",
                "price": "75000",
                "description": "Percobaan upload SVG yang seharusnya ditolak.",
                "is_available": "1",
            },
            files={"image_file": ("xss.svg", b"<svg><script>alert(1)</script></svg>", "image/svg+xml")},
            follow_redirects=False,
        )
        assert "msg=invalid_image" in bad_img.headers["location"]

        # 4. Create product with valid PNG upload
        prod_res = c.post(
            "/admin/products/create",
            data={
                "csrf_token": csrf,
                "name": "Bolu Tape Keju Situbondo",
                "category": "Roti & Bolu",
                "weight_info": "Loyang 22cm",
                "price": "88000",
                "description": "Bolu tape lembut harum butter dengan taburan keju parut melimpah.",
                "is_available": "1",
            },
            files={"image_file": ("bolu_tape.png", tiny_png, "image/png")},
            follow_redirects=False,
        )
        assert prod_res.status_code == 303
        assert "msg=product_created" in prod_res.headers["location"]

        with SessionLocal() as db:
            new_prod = db.execute(
                select(Product).where(Product.name == "Bolu Tape Keju Situbondo")
            ).scalar_one()
            assert new_prod.image_url.startswith("/media/")
            cat_row = db.execute(select(Category).where(Category.name == "Roti & Bolu")).scalar_one()

        media_res = c.get(new_prod.image_url)
        assert media_res.status_code == 200
        assert media_res.headers["content-type"] == "image/png"
        assert media_res.content == tiny_png
        assert "Bolu Tape Keju Situbondo" in c.get("/").text

        # 5. Category in use cannot be deleted
        del_cat_used = c.post(
            f"/admin/categories/{cat_row.id}/delete",
            data={"csrf_token": csrf},
            follow_redirects=False,
        )
        assert "msg=category_in_use" in del_cat_used.headers["location"]

        # 6. Verify 9-per-page pagination for product catalog (add 4 more products so total >= 12)
        with SessionLocal() as db:
            for i in range(4):
                db.add(
                    Product(
                        name=f"Kue Tambahan {i}",
                        category="Kue Kering",
                        weight_info="Toples 500gr",
                        price=75000 + i * 1000,
                        description="Kue kering lezat homemade.",
                        image_url="/static/images/hero_bakery.jpg",
                        is_available=True,
                    )
                )
            db.commit()

        cat_p1 = c.get("/admin?section=katalog")
        assert cat_p1.status_code == 200
        assert "Menampilkan <strong class=\"text-espresso\">1&ndash;9</strong>" in cat_p1.text
        assert cat_p1.text.count('aria-label="Navigasi halaman"') == 2

        cat_p2 = c.get("/admin?section=katalog&page=2")
        assert cat_p2.status_code == 200
        assert "Halaman 2 dari" in cat_p2.text
