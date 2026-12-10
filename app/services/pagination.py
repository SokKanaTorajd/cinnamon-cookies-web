"""Reusable SQL & sequence pagination helpers for Admin tables and grids."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple, TypeVar
from urllib.parse import urlencode

from sqlalchemy import func, select
from sqlalchemy.orm import Session

T = TypeVar("T")


@dataclass(frozen=True)
class PaginationMeta:
    """Normalized pagination state for rendering top & bottom pagination bars."""

    page: int
    per_page: int
    total_items: int
    total_pages: int
    start_item: int
    end_item: int
    has_prev: bool
    has_next: bool
    prev_page: int
    next_page: int
    page_numbers: List[int]
    base_params: Dict[str, str]

    def url_for(self, target_page: int) -> str:
        params = dict(self.base_params)
        if target_page > 1:
            params["page"] = str(target_page)
        else:
            params.pop("page", None)
        query_str = urlencode(params)
        return f"/admin?{query_str}" if query_str else "/admin"


def build_pagination_meta(
    *,
    page: int,
    per_page: int,
    total_items: int,
    base_params: Dict[str, str],
) -> PaginationMeta:
    """Compute bounded page index, visible item range, and compact page numbers."""
    safe_per_page = max(1, int(per_page))
    total_pages = max(1, math.ceil(total_items / safe_per_page))
    safe_page = max(1, min(int(page or 1), total_pages))

    if total_items == 0:
        start_item = 0
        end_item = 0
    else:
        start_item = (safe_page - 1) * safe_per_page + 1
        end_item = min(total_items, safe_page * safe_per_page)

    # Compact window of up to 5 page numbers centered on current page
    window_start = max(1, safe_page - 2)
    window_end = min(total_pages, window_start + 4)
    window_start = max(1, window_end - 4)
    page_numbers = list(range(window_start, window_end + 1))

    clean_params = {k: str(v) for k, v in base_params.items() if v is not None and str(v) != ""}
    clean_params.pop("page", None)

    return PaginationMeta(
        page=safe_page,
        per_page=safe_per_page,
        total_items=total_items,
        total_pages=total_pages,
        start_item=start_item,
        end_item=end_item,
        has_prev=safe_page > 1,
        has_next=safe_page < total_pages,
        prev_page=max(1, safe_page - 1),
        next_page=min(total_pages, safe_page + 1),
        page_numbers=page_numbers,
        base_params=clean_params,
    )


def paginate_query(
    db: Session,
    stmt: Any,
    *,
    page: int,
    per_page: int,
    base_params: Dict[str, str],
) -> Tuple[List[Any], PaginationMeta]:
    """Execute SQL COUNT + LIMIT/OFFSET pagination directly in the database."""
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total_items = int(db.execute(count_stmt).scalar_one() or 0)
    meta = build_pagination_meta(
        page=page,
        per_page=per_page,
        total_items=total_items,
        base_params=base_params,
    )
    offset = (meta.page - 1) * meta.per_page
    items = list(db.execute(stmt.offset(offset).limit(meta.per_page)).scalars().all())
    return items, meta


def paginate_sequence(
    items: Sequence[T],
    *,
    page: int,
    per_page: int,
    base_params: Dict[str, str],
) -> Tuple[List[T], PaginationMeta]:
    """Paginate an in-memory sequence with identical PaginationMeta contract."""
    total_items = len(items)
    meta = build_pagination_meta(
        page=page,
        per_page=per_page,
        total_items=total_items,
        base_params=base_params,
    )
    start_idx = (meta.page - 1) * meta.per_page
    return list(items[start_idx : start_idx + meta.per_page]), meta
