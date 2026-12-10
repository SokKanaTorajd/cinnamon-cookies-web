"""Serverless-safe uploaded media validation & persistence service."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from fastapi import UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import MediaAsset, Product, utcnow_naive
from app.utils import detect_image_content_type

MAX_IMAGE_UPLOAD_BYTES = 3 * 1024 * 1024  # 3 MB


async def save_uploaded_image(upload: Optional[UploadFile], db: Session) -> Optional[str]:
    """Validate uploaded image (JPEG/PNG/WebP <= 3 MB) and store in DB for serverless safety."""
    if upload is None or not upload.filename:
        return None
    data = await upload.read()
    if not data:
        return None
    if len(data) > MAX_IMAGE_UPLOAD_BYTES:
        raise ValueError("image_too_large")
    content_type = detect_image_content_type(data)
    if content_type is None:
        raise ValueError("invalid_image_type")

    safe_name = re.sub(r"[^a-zA-Z0-9._-]+", "_", Path(upload.filename).name)[:150] or "produk.jpg"
    asset = MediaAsset(
        filename=safe_name,
        content_type=content_type,
        data=data,
        created_at=utcnow_naive(),
    )
    db.add(asset)
    db.flush()
    return f"/media/{asset.id}"


def cleanup_unused_media_asset(
    db: Session,
    image_url: Optional[str],
    *,
    exclude_product_id: Optional[int] = None,
) -> bool:
    """Delete an orphaned /media/{id} row if no other Product references it."""
    if not image_url or not image_url.startswith("/media/"):
        return False
    raw_id = image_url[len("/media/") :].strip()
    if not raw_id.isdigit():
        return False
    asset_id = int(raw_id)

    ref_stmt = select(func.count(Product.id)).where(Product.image_url == image_url)
    if exclude_product_id is not None:
        ref_stmt = ref_stmt.where(Product.id != exclude_product_id)

    ref_count = int(db.execute(ref_stmt).scalar_one() or 0)
    if ref_count > 0:
        return False

    res = db.execute(delete(MediaAsset).where(MediaAsset.id == asset_id))
    return int(res.rowcount or 0) > 0
