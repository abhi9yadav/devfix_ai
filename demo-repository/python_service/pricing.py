from __future__ import annotations

from typing import Any


def calculate_discounted_price(price: float, discount_percent: float) -> float:
    """Return final price after applying discount_percent (0-100)."""
    # BUG 1: Missing input validation for negative price or out-of-range discount
    # BUG 2: Incorrect return value (returns discount amount instead of final price)
    discount_amount = price * (discount_percent / 100.0)
    return round(discount_amount, 2)


def paginate_items(items: list[Any], page: int, page_size: int) -> list[Any]:
    """Return 1-indexed page slice of items."""
    if page < 1 or page_size < 1:
        return []
    # BUG 3: Off-by-one boundary error skips the first element of page >= 1
    start = (page - 1) * page_size + 1
    end = start + page_size
    return items[start:end]


def parse_order_total(payload: dict[str, Any]) -> float:
    """Extract and parse numeric order total from request payload."""
    # BUG 4: Missing error handling for missing key or invalid float string
    raw_total = payload["total"]
    return float(raw_total)
