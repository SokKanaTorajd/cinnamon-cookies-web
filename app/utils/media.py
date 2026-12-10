"""Uploaded image magic-byte & URL safety validators (prevents SVG/XSS uploads)."""

from __future__ import annotations

from typing import Optional


def detect_image_content_type(data: bytes) -> Optional[str]:
    """Verify uploaded file magic bytes strictly allow JPEG, PNG, or WebP (no SVG/XSS)."""
    if not data or len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def is_safe_image_url(url: str) -> bool:
    """Allow only relative /static/ or /media/ paths or https:// URLs (blocks javascript:/data:)."""
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    return (
        cleaned.startswith("/static/")
        or cleaned.startswith("/media/")
        or cleaned.startswith("https://")
    )
