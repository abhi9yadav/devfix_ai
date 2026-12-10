import pytest
from python_service.pricing import (
    calculate_discounted_price,
    paginate_items,
    parse_order_total,
)


def test_calculate_discounted_price_applies_percentage():
    assert calculate_discounted_price(100.0, 20.0) == 80.0


def test_calculate_discounted_price_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        calculate_discounted_price(-10.0, 10.0)


def test_paginate_items_first_page():
    items = ["a", "b", "c", "d"]
    assert paginate_items(items, page=1, page_size=2) == ["a", "b"]


def test_parse_order_total_handles_missing_key():
    assert parse_order_total({}) == 0.0
