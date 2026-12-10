"""Idempotent database seeder for starter products and sample orders."""

from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    PRODUCT_CATEGORIES,
    Category,
    Order,
    OrderItem,
    Product,
    Promo,
    Review,
    utcnow_naive,
)
from app.schemas import today_wib
from app.utils import upsert_customer

STARTER_REVIEWS = [
    {
        "reviewer_name": "Ibu Ratna",
        "reviewer_location": "Panji, Situbondo",
        "product_name": "Nastar Klasik Wisjman",
        "rating": 5,
        "comment": (
            "Nastar Wisjman-nya beneran lumer di mulut, selai nanasnya wangi banget dan nggak bikin eneg. "
            "Tahun ini repeat order 4 hampers untuk keluarga!"
        ),
        "is_approved": True,
    },
    {
        "reviewer_name": "Mbak Aulia",
        "reviewer_location": "Mimbaan, Situbondo",
        "product_name": "Kaasstengels Premium",
        "rating": 5,
        "comment": (
            "Kaasstengels-nya ngeju pol dan renyah! Suka banget sama sistem DP 50% dan link tracking-nya, "
            "jadi tenang tahu kue lagi dipanggang."
        ),
        "is_approved": True,
    },
    {
        "reviewer_name": "Pak Hendrawan",
        "reviewer_location": "Situbondo Kota",
        "product_name": "Fudgy Brownies Panggang",
        "rating": 5,
        "comment": (
            "Pesan Fudgy Brownies dan Choco Cherry Cake buat acara arisan kantor, semuanya langsung habis! "
            "Packing rapi dan pengiriman tepat waktu."
        ),
        "is_approved": True,
    },
]

STARTER_PRODUCTS = [
    {
        "name": "Kaasstengels Premium",
        "category": "Kue Kering",
        "description": (
            "Kue keju renyah nan lumer dengan perpaduan keju Edam tua impor dan taburan cheddar panggang melimpah. "
            "Gurih, wangi butter, tanpa bahan pengawet."
        ),
        "weight_info": "Toples 500gr",
        "price": 115000,
        "image_url": "/static/images/kaasstengels.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Susu & Keju, Telur.",
        "is_available": True,
    },
    {
        "name": "Palm Cheese Cookies",
        "category": "Kue Kering",
        "description": (
            "Bola kue keju mentega yang dibalut gula palem karamel wangi. "
            "Sensasi manis legit di luar dan gurih lembut di dalam, favorit segala usia."
        ),
        "weight_info": "Toples 500gr",
        "price": 95000,
        "image_url": "/static/images/palm_cheese.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Susu & Keju, Telur.",
        "is_available": True,
    },
    {
        "name": "Nastar Klasik Wisjman",
        "category": "Kue Kering",
        "description": (
            "Kulit nastar super lembut menggunakan butter Wisjman pilihan, diisi selai nanas madu homemade "
            "yang dimasak perlahan hingga legit dan harum kayu manis."
        ),
        "weight_info": "Toples 500gr",
        "price": 120000,
        "image_url": "/static/images/nastar_wisjman.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Butter/Susu, Telur.",
        "variants_json": json.dumps(
            [
                {"label": "Toples 500gr (Standar)", "price": 120000},
                {"label": "Toples 250gr (Mini)", "price": 68000},
            ],
            ensure_ascii=False,
        ),
        "is_available": True,
    },
    {
        "name": "Choco Cherry Bundt Cake",
        "category": "Cake & Brownies",
        "description": (
            "Cake cokelat moist yang kaya rasa dengan siraman dark chocolate ganache mengilap "
            "dan hiasan cherry manis segar. Cocok untuk hantaran atau ulang tahun."
        ),
        "weight_info": "Diameter 22cm",
        "price": 165000,
        "image_url": "/static/images/choco_cherry_cake.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Susu, Telur, Cokelat.",
        "is_available": True,
    },
    {
        "name": "Fudgy Brownies Panggang",
        "category": "Cake & Brownies",
        "description": (
            "Brownies panggang dengan shiny crust renyah, bagian dalam nyoklat fudgy padat, "
            "dan taburan almond panggang harum. Fresh from the oven setiap hari PO."
        ),
        "weight_info": "Loyang 20x20cm (16 potong)",
        "price": 85000,
        "image_url": "/static/images/fudgy_brownies.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Susu, Telur, Kacang Almond.",
        "variants_json": json.dumps(
            [
                {"label": "Topping Almond", "price": 85000},
                {"label": "Topping Keju Cheddar", "price": 90000},
                {"label": "Topping Mix Almond & Chocochips", "price": 95000},
            ],
            ensure_ascii=False,
        ),
        "is_available": True,
    },
    {
        "name": "Donat Cokelat Meses & Sprinkle",
        "category": "Donat & Pastry",
        "description": (
            "Donat kentang kampung empuk dan lembut, dicelup cokelat leleh premium dengan taburan meses klasik "
            "dan sprinkle warna-warni ceria."
        ),
        "weight_info": "Box isi 6",
        "price": 42000,
        "image_url": "/static/images/donat_cokelat.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Susu, Telur, Cokelat.",
        "is_available": True,
    },
    {
        "name": "Hampers Raya Cinnamon Signature",
        "category": "Hampers",
        "description": (
            "Keranjang rotan cantik berisi 3 toples favorit (Nastar Wisjman, Kaasstengels Premium, Palm Cheese), "
            "dilengkapi pita satin cinnamon, kartu ucapan custom, dan hiasan kayu manis."
        ),
        "weight_info": "Keranjang Rotan isi 3 Toples",
        "price": 345000,
        "image_url": "/static/images/hampers_cinnamon.jpg",
        "allergens": "Mengandung: Tepung Terigu (Gluten), Butter/Susu, Keju, Telur.",
        "is_available": True,
    },
]


def seed_initial_data(db: Session) -> None:
    """Seed initial categories, products, sample orders, customers, and reviews idempotently."""
    cat_count = db.execute(select(func.count(Category.id))).scalar_one()
    if cat_count == 0:
        for idx, cat_name in enumerate(PRODUCT_CATEGORIES, start=1):
            db.add(Category(name=cat_name, sort_order=idx))
        db.commit()

    product_count = db.execute(select(func.count(Product.id))).scalar_one()
    if product_count == 0:
        for item in STARTER_PRODUCTS:
            db.add(Product(**item))
        db.commit()

    # Ensure any category used by existing products exists in categories table
    existing_cat_names = {
        c.name for c in db.execute(select(Category)).scalars().all()
    }
    product_cat_names = {
        p.category for p in db.execute(select(Product)).scalars().all() if p.category
    }
    missing_cats = [name for name in sorted(product_cat_names) if name not in existing_cat_names]
    if missing_cats:
        next_sort = len(existing_cat_names) + 1
        for name in missing_cats:
            db.add(Category(name=name, sort_order=next_sort))
            next_sort += 1
        db.commit()

    order_count = db.execute(select(func.count(Order.id))).scalar_one()
    if order_count == 0:
        today = today_wib()
        now = utcnow_naive()

        # 1. Unpaid order > 24 hours (showcases > 24 Jam warning badge & confirm/cancel actions)
        order1 = Order(
            order_code="CIN-7K4M2P",
            channel="Website",
            customer_name="Rina Kartika",
            customer_phone="081234561122",
            delivery_date=today + timedelta(days=3),
            delivery_method="Kurir Lokal Situbondo",
            delivery_address="Jl. Basuki Rahmat No. 45, Mimbaan, Panji, Situbondo",
            notes="Tolong pisahkan kantong untuk Kaasstengels ya Kak.",
            total_amount=235000,
            payment_option="DP_50",
            paid_amount=0,
            remaining_amount=235000,
            payment_status="MENUNGGU_BAYAR",
            production_status="MENUNGGU_KONFIRMASI",
            refunded_amount=0,
            created_at=now - timedelta(hours=30),
        )
        order1.items = [
            OrderItem(product_name="Nastar Klasik Wisjman", unit_price=120000, quantity=1, subtotal=120000),
            OrderItem(product_name="Kaasstengels Premium", unit_price=115000, quantity=1, subtotal=115000),
        ]

        # 2. DP 50% confirmed order currently in baking queue (Instagram)
        order2 = Order(
            order_code="CIN-9R3W8N",
            channel="Instagram",
            customer_name="Diah Ayu Lestari",
            customer_phone="085233447788",
            delivery_date=today + timedelta(days=2),
            delivery_method="Ambil di Tempat",
            delivery_address="Ambil langsung di Dapur Cinnamon Cookies & Pastry, Situbondo",
            notes="Ucapan kartu hampers: Selamat Hari Raya untuk Keluarga Besar Pak Hendra.",
            total_amount=430000,
            payment_option="DP_50",
            paid_amount=215000,
            remaining_amount=215000,
            payment_status="DP_TERKONFIRMASI",
            production_status="ANTRIAN_BAKING",
            refunded_amount=0,
            created_at=now - timedelta(hours=14),
        )
        order2.items = [
            OrderItem(product_name="Hampers Raya Cinnamon Signature", unit_price=345000, quantity=1, subtotal=345000),
            OrderItem(product_name="Fudgy Brownies Panggang", unit_price=85000, quantity=1, subtotal=85000),
        ]

        # 3. DP 50% order ready for delivery (showcases Tagih Pelunasan via WA + Tandai Lunas)
        order3 = Order(
            order_code="CIN-5H6T4V",
            channel="WhatsApp",
            customer_name="Budi Santoso",
            customer_phone="081355669900",
            delivery_date=today + timedelta(days=1),
            delivery_method="Kurir Lokal Situbondo",
            delivery_address="Perum Panji Permai Blok C-12, Situbondo",
            notes="Kirim sore sekitar jam 16.00 WIB ya Bu.",
            total_amount=260000,
            payment_option="DP_50",
            paid_amount=130000,
            remaining_amount=130000,
            payment_status="DP_TERKONFIRMASI",
            production_status="SIAP_KIRIM",
            refunded_amount=0,
            created_at=now - timedelta(days=2),
        )
        order3.items = [
            OrderItem(product_name="Choco Cherry Bundt Cake", unit_price=165000, quantity=1, subtotal=165000),
            OrderItem(product_name="Palm Cheese Cookies", unit_price=95000, quantity=1, subtotal=95000),
        ]

        # 4. Completed fully paid order (Shopee)
        order4 = Order(
            order_code="CIN-3B8X5Q",
            channel="Shopee",
            customer_name="Nadia Kusuma",
            customer_phone="082144558899",
            delivery_date=today - timedelta(days=1),
            delivery_method="Ekspedisi Luar Kota",
            delivery_address="Jl. Raya Darmo No. 88, Surabaya, Jawa Timur",
            notes="Packing bubble wrap tebal ya Kak.",
            total_amount=204000,
            payment_option="FULL",
            paid_amount=204000,
            remaining_amount=0,
            payment_status="LUNAS",
            production_status="SELESAI",
            refunded_amount=0,
            created_at=now - timedelta(days=4),
        )
        order4.items = [
            OrderItem(product_name="Nastar Klasik Wisjman", unit_price=120000, quantity=1, subtotal=120000),
            OrderItem(product_name="Donat Cokelat Meses & Sprinkle", unit_price=42000, quantity=2, subtotal=84000),
        ]

        db.add_all([order1, order2, order3, order4])
        db.commit()

    # Backfill Customer directory from any existing orders missing customer_id
    unlinked_orders = (
        db.execute(
            select(Order)
            .where(Order.customer_id.is_(None))
            .order_by(Order.created_at.asc())
        )
        .scalars()
        .all()
    )
    if unlinked_orders:
        for o in unlinked_orders:
            cust = upsert_customer(
                db,
                name=o.customer_name,
                phone=o.customer_phone,
                address=o.delivery_address,
                source=o.channel or "Website",
            )
            o.customer_id = cust.id
        db.commit()

    review_count = db.execute(select(func.count(Review.id))).scalar_one()
    if review_count == 0:
        now = utcnow_naive()
        for idx, rev in enumerate(STARTER_REVIEWS):
            db.add(
                Review(
                    **rev,
                    created_at=now - timedelta(days=10 - idx * 2),
                    approved_at=now - timedelta(days=10 - idx * 2),
                )
            )
        db.commit()

    # Backfill subtotal_amount on any older orders
    orders_missing_subtotal = (
        db.execute(select(Order).where(Order.subtotal_amount == 0)).scalars().all()
    )
    if orders_missing_subtotal:
        for o in orders_missing_subtotal:
            o.subtotal_amount = o.total_amount + (o.discount_amount or 0)
        db.commit()

    promo_count = db.execute(select(func.count(Promo.id))).scalar_one()
    if promo_count == 0:
        today = today_wib()
        db.add(
            Promo(
                code="CINNAMON10",
                title="Diskon 10% Pelanggan Website",
                description="Potongan 10% (maks. Rp 35.000) untuk minimal belanja Rp 150.000.",
                discount_type="PERCENT",
                discount_value=10,
                min_order_amount=150000,
                max_discount_amount=35000,
                usage_limit=100,
                used_count=0,
                starts_at=today - timedelta(days=1),
                ends_at=today + timedelta(days=90),
                is_active=True,
                show_in_storefront=True,
                created_at=utcnow_naive(),
            )
        )
        db.commit()
