"""Serverless-safe uploaded media validation & persistence service."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.models import MediaAsset, utcnow_naive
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
