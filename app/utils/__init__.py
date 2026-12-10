"""Modular utilities package — re-exports formatting, status metadata, WhatsApp, media, and customer helpers."""

from app.utils.customer import upsert_customer
from app.utils.formatting import (
    INDONESIAN_DAYS,
    INDONESIAN_MONTHS,
    build_product_dict,
    format_datetime_wib,
    format_rupiah,
    format_tanggal_id,
    get_base_url,
    normalize_wa_number,
    parse_bank_entries,
    parse_bank_lines,
    parse_product_variants,
    serialize_product_variants,
)
from app.utils.media import detect_image_content_type, is_safe_image_url
from app.utils.status_meta import (
    NEXT_STAGE_MAP,
    PAYMENT_STATUS_META,
    PRODUCTION_STATUS_META,
    TRACKING_STEPS,
    expected_initial_transfer,
    is_unpaid_over_24h,
)
from app.utils.whatsapp import (
    build_admin_cancel_wa_url,
    build_admin_pelunasan_wa_url,
    build_admin_update_wa_url,
    build_guest_change_cancel_wa_url,
    build_guest_checkout_wa_url,
)

__all__ = [
    "INDONESIAN_DAYS",
    "INDONESIAN_MONTHS",
    "NEXT_STAGE_MAP",
    "PAYMENT_STATUS_META",
    "PRODUCTION_STATUS_META",
    "TRACKING_STEPS",
    "build_admin_cancel_wa_url",
    "build_admin_pelunasan_wa_url",
    "build_admin_update_wa_url",
    "build_guest_change_cancel_wa_url",
    "build_guest_checkout_wa_url",
    "build_product_dict",
    "detect_image_content_type",
    "expected_initial_transfer",
    "format_datetime_wib",
    "format_rupiah",
    "format_tanggal_id",
    "get_base_url",
    "is_safe_image_url",
    "is_unpaid_over_24h",
    "normalize_wa_number",
    "parse_bank_entries",
    "parse_bank_lines",
    "parse_product_variants",
    "serialize_product_variants",
    "upsert_customer",
]
