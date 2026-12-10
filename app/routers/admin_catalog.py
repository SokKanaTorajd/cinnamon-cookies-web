"""Admin Mini CMS routes for Categories and Products (with serverless photo upload)."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Category, Product
from app.security import get_client_ip, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.services.media_service import cleanup_unused_media_asset, save_uploaded_image
from app.utils import is_safe_image_url, serialize_product_variants
from app.web import admin_redirect, require_admin_session

router = APIRouter(tags=["admin-catalog"])


@router.post("/admin/categories/create")
def admin_create_category(
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    db: Session = Depends(get_db),
):
    """Add a new product category to the storefront catalog."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    clean_name = " ".join(name.strip().split())[:60]
    if len(clean_name) < 2:
        return admin_redirect(section="katalog", msg="invalid_action")

    existing = db.execute(
        select(Category).where(func.lower(Category.name) == clean_name.lower())
    ).scalar_one_or_none()
    if existing is not None:
        return admin_redirect(section="katalog", msg="category_duplicate")

    max_sort = db.execute(select(func.coalesce(func.max(Category.sort_order), 0))).scalar_one()
    db.add(Category(name=clean_name, sort_order=int(max_sort) + 1))
    record_audit_log(
        db, category="CATALOG", action="CATEGORY_CREATED", entity_ref=clean_name,
        message=f"Kategori baru '{clean_name}' ditambahkan.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="category_created")


@router.post("/admin/categories/{category_id}/rename")
def admin_rename_category(
    category_id: int,
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    db: Session = Depends(get_db),
):
    """Rename a category and cascade the updated name to its products."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    cat = db.execute(select(Category).where(Category.id == category_id)).scalar_one_or_none()
    if cat is None:
        return admin_redirect(section="katalog", msg="invalid_action")

    clean_name = " ".join(name.strip().split())[:60]
    if len(clean_name) < 2:
        return admin_redirect(section="katalog", msg="invalid_action")

    conflict = db.execute(
        select(Category).where(
            func.lower(Category.name) == clean_name.lower(),
            Category.id != category_id,
        )
    ).scalar_one_or_none()
    if conflict is not None:
        return admin_redirect(section="katalog", msg="category_duplicate")

    old_name = cat.name
    cat.name = clean_name
    linked_products = db.execute(select(Product).where(Product.category == old_name)).scalars().all()
    for p in linked_products:
        p.category = clean_name
    record_audit_log(
        db, category="CATALOG", action="CATEGORY_RENAMED", entity_ref=clean_name,
        message=f"Kategori '{old_name}' diubah menjadi '{clean_name}'.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="category_renamed")


@router.post("/admin/categories/{category_id}/delete")
def admin_delete_category(
    category_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Delete an unused category."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    cat = db.execute(select(Category).where(Category.id == category_id)).scalar_one_or_none()
    if cat is None:
        return admin_redirect(section="katalog", msg="invalid_action")

    in_use = db.execute(
        select(func.count(Product.id)).where(Product.category == cat.name)
    ).scalar_one()
    if int(in_use) > 0:
        return admin_redirect(section="katalog", msg="category_in_use")

    cat_name = cat.name
    db.delete(cat)
    record_audit_log(
        db, category="CATALOG", action="CATEGORY_DELETED", level="WARNING", entity_ref=cat_name,
        message=f"Kategori '{cat_name}' dihapus.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="category_deleted")


@router.post("/admin/products/create")
async def admin_create_product(
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    category: str = Form(...),
    weight_info: str = Form(...),
    price: int = Form(...),
    description: str = Form(...),
    allergens: str = Form(default=""),
    variant_label: List[str] = Form(default=[]),
    variant_price: List[str] = Form(default=[]),
    is_available: Optional[str] = Form(default="1"),
    image_url: str = Form(default=""),
    image_file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
):
    """Create a new product in the Mini CMS with optional photo upload."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    clean_name = " ".join(name.strip().split())[:150]
    clean_cat = " ".join(category.strip().split())[:60]
    clean_weight = " ".join(weight_info.strip().split())[:100]
    clean_desc = description.strip()[:1000]
    if (
        len(clean_name) < 2
        or len(clean_cat) < 2
        or len(clean_weight) < 2
        or len(clean_desc) < 4
        or price < 1000
    ):
        return admin_redirect(section="katalog", msg="invalid_action")

    final_image_url = "/static/images/hero_bakery.jpg"
    try:
        uploaded_url = await save_uploaded_image(image_file, db)
    except ValueError:
        db.rollback()
        return admin_redirect(section="katalog", msg="invalid_image")

    if uploaded_url:
        final_image_url = uploaded_url
    elif image_url.strip():
        if not is_safe_image_url(image_url):
            db.rollback()
            return admin_redirect(section="katalog", msg="invalid_image")
        final_image_url = image_url.strip()[:500]

    existing_cat = db.execute(
        select(Category).where(func.lower(Category.name) == clean_cat.lower())
    ).scalar_one_or_none()
    if existing_cat is not None:
        clean_cat = existing_cat.name
    else:
        max_sort = db.execute(select(func.coalesce(func.max(Category.sort_order), 0))).scalar_one()
        db.add(Category(name=clean_cat, sort_order=int(max_sort) + 1))

    product = Product(
        name=clean_name,
        category=clean_cat,
        weight_info=clean_weight,
        price=int(price),
        description=clean_desc,
        allergens=allergens.strip()[:400] or None,
        variants_json=serialize_product_variants(variant_label, variant_price),
        image_url=final_image_url,
        is_available=(is_available in ("1", "true", "on", "yes")),
    )
    db.add(product)
    record_audit_log(
        db, category="CATALOG", action="PRODUCT_CREATED", entity_ref=clean_name,
        message=f"Produk baru '{clean_name}' ({clean_cat}, Rp {int(price):,}) ditambahkan.".replace(",", "."),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="product_created")


@router.post("/admin/products/{product_id}/update")
async def admin_update_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(...),
    name: str = Form(...),
    category: str = Form(...),
    weight_info: str = Form(...),
    price: int = Form(...),
    description: str = Form(...),
    allergens: str = Form(default=""),
    variant_label: List[str] = Form(default=[]),
    variant_price: List[str] = Form(default=[]),
    is_available: Optional[str] = Form(default=None),
    image_url: str = Form(default=""),
    image_file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
):
    """Update product details, variants, allergens, and optionally replace its photo (cleaning orphan assets)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    product = db.execute(select(Product).where(Product.id == product_id)).scalar_one_or_none()
    if product is None:
        return admin_redirect(section="katalog", msg="invalid_action")

    clean_name = " ".join(name.strip().split())[:150]
    clean_cat = " ".join(category.strip().split())[:60]
    clean_weight = " ".join(weight_info.strip().split())[:100]
    clean_desc = description.strip()[:1000]
    if (
        len(clean_name) < 2
        or len(clean_cat) < 2
        or len(clean_weight) < 2
        or len(clean_desc) < 4
        or price < 1000
    ):
        return admin_redirect(section="katalog", msg="invalid_action")

    old_image_url = product.image_url
    try:
        uploaded_url = await save_uploaded_image(image_file, db)
    except ValueError:
        db.rollback()
        return admin_redirect(section="katalog", msg="invalid_image")

    if uploaded_url:
        product.image_url = uploaded_url
    elif image_url.strip() and image_url.strip() != product.image_url:
        if not is_safe_image_url(image_url):
            db.rollback()
            return admin_redirect(section="katalog", msg="invalid_image")
        product.image_url = image_url.strip()[:500]

    existing_cat = db.execute(
        select(Category).where(func.lower(Category.name) == clean_cat.lower())
    ).scalar_one_or_none()
    if existing_cat is not None:
        clean_cat = existing_cat.name

    product.name = clean_name
    product.category = clean_cat
    product.weight_info = clean_weight
    product.price = int(price)
    product.description = clean_desc
    product.allergens = allergens.strip()[:400] or None
    product.variants_json = serialize_product_variants(variant_label, variant_price)
    product.is_available = is_available in ("1", "true", "on", "yes")

    if old_image_url != product.image_url:
        cleanup_unused_media_asset(db, old_image_url, exclude_product_id=product.id)

    record_audit_log(
        db, category="CATALOG", action="PRODUCT_UPDATED", entity_ref=f"product#{product.id}",
        message=f"Produk '{clean_name}' diperbarui (harga Rp {int(price):,}).".replace(",", "."),
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="product_updated")


@router.post("/admin/products/{product_id}/toggle")
def admin_toggle_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Toggle product availability on the public storefront."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    product = db.execute(select(Product).where(Product.id == product_id)).scalar_one_or_none()
    if product is None:
        return admin_redirect(section="katalog", msg="invalid_action")

    product.is_available = not product.is_available
    record_audit_log(
        db, category="CATALOG", action="PRODUCT_TOGGLED",
        level="INFO" if product.is_available else "WARNING",
        entity_ref=f"product#{product.id}",
        message=f"Produk '{product.name}' diubah menjadi {'Tersedia' if product.is_available else 'Nonaktif'}.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="product_toggled")


@router.post("/admin/products/{product_id}/delete")
def admin_delete_product(
    product_id: int,
    request: Request,
    csrf_token: str = Form(...),
    db: Session = Depends(get_db),
):
    """Delete a product from the catalog (historical order snapshots remain intact)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="katalog", msg="csrf_error")

    product = db.execute(select(Product).where(Product.id == product_id)).scalar_one_or_none()
    if product is None:
        return admin_redirect(section="katalog", msg="invalid_action")

    old_image_url = product.image_url
    product_id_val = product.id
    prod_name = product.name
    db.delete(product)
    db.flush()
    cleanup_unused_media_asset(db, old_image_url, exclude_product_id=product_id_val)
    record_audit_log(
        db, category="CATALOG", action="PRODUCT_DELETED", level="WARNING",
        entity_ref=f"product#{product_id_val}",
        message=f"Produk '{prod_name}' dihapus dari katalog.",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="katalog", msg="product_deleted")
