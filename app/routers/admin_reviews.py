"""Admin Review moderation routes (approve, hide, manual create, delete)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Review, utcnow_naive
from app.security import get_client_ip, verify_csrf_token
from app.services.audit_service import record_audit_log
from app.web import admin_redirect, require_admin_session

router = APIRouter(tags=["admin-reviews"])


@router.post("/admin/reviews/create")
def admin_create_review(
    request: Request,
    csrf_token: str = Form(...),
    reviewer_name: str = Form(...),
    reviewer_location: str = Form(default=""),
    product_name: str = Form(default=""),
    rating: int = Form(default=5),
    comment: str = Form(...),
    publish_now: Optional[str] = Form(default="1"),
    db: Session = Depends(get_db),
):
    """Manually add a customer review (e.g. from WhatsApp/Instagram chat)."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="ulasan", msg="csrf_error")

    clean_name = " ".join(reviewer_name.strip().split())[:80]
    clean_comment = " ".join(comment.strip().split())[:600]
    if len(clean_name) < 2 or len(clean_comment) < 5 or rating < 1 or rating > 5:
        return admin_redirect(section="ulasan", msg="invalid_action")

    approved = publish_now in ("1", "true", "on", "yes")
    now = utcnow_naive()
    db.add(
        Review(
            reviewer_name=clean_name,
            reviewer_location=" ".join(reviewer_location.strip().split())[:80] or None,
            product_name=" ".join(product_name.strip().split())[:150] or None,
            rating=int(rating),
            comment=clean_comment,
            is_approved=approved,
            created_at=now,
            approved_at=now if approved else None,
        )
    )
    db.commit()
    target_filter = "approved" if approved else "pending"
    return admin_redirect(section="ulasan", review_filter=target_filter, msg="review_created")


@router.post("/admin/reviews/{review_id}/approve")
def admin_approve_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(...),
    return_filter: str = Form(default="pending"),
    db: Session = Depends(get_db),
):
    """Approve a pending review so it appears publicly on the storefront."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="csrf_error")

    review = db.execute(select(Review).where(Review.id == review_id)).scalar_one_or_none()
    if review is None:
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="invalid_action")

    review.is_approved = True
    review.approved_at = utcnow_naive()
    record_audit_log(
        db, category="REVIEW", action="REVIEW_APPROVED", entity_ref=f"review#{review.id}",
        message=f"Ulasan dari '{review.reviewer_name}' disetujui & ditampilkan di web.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="ulasan", review_filter=return_filter, msg="review_approved")


@router.post("/admin/reviews/{review_id}/unapprove")
def admin_unapprove_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(...),
    return_filter: str = Form(default="approved"),
    db: Session = Depends(get_db),
):
    """Hide an approved review from the public storefront."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="csrf_error")

    review = db.execute(select(Review).where(Review.id == review_id)).scalar_one_or_none()
    if review is None:
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="invalid_action")

    review.is_approved = False
    record_audit_log(
        db, category="REVIEW", action="REVIEW_HIDDEN", level="WARNING", entity_ref=f"review#{review.id}",
        message=f"Ulasan dari '{review.reviewer_name}' disembunyikan dari web.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="ulasan", review_filter=return_filter, msg="review_hidden")


@router.post("/admin/reviews/{review_id}/delete")
def admin_delete_review(
    review_id: int,
    request: Request,
    csrf_token: str = Form(...),
    return_filter: str = Form(default="semua"),
    db: Session = Depends(get_db),
):
    """Permanently delete a review."""
    session_data = require_admin_session(request)
    if session_data is None:
        return RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    if not verify_csrf_token(session_data, csrf_token):
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="csrf_error")

    review = db.execute(select(Review).where(Review.id == review_id)).scalar_one_or_none()
    if review is None:
        return admin_redirect(section="ulasan", review_filter=return_filter, msg="invalid_action")

    rev_name = review.reviewer_name
    db.delete(review)
    record_audit_log(
        db, category="REVIEW", action="REVIEW_DELETED", level="WARNING", entity_ref=f"review#{review_id}",
        message=f"Ulasan dari '{rev_name}' dihapus permanen.", ip_address=get_client_ip(request),
    )
    db.commit()
    return admin_redirect(section="ulasan", review_filter=return_filter, msg="review_deleted")
