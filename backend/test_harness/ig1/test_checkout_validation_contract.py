"""Authored checkout validation test. Execute only in the checkout sandbox."""

import pytest

from services.checkout import checkout_total


def test_missing_price_returns_validation_error():
    with pytest.raises(ValueError, match=r"^Price is required$"):
        checkout_total([{"quantity": 2}])


def test_zero_price_is_valid():
    assert checkout_total([{"price_cents": 0, "quantity": 2}]) == 0


def test_default_quantity_is_one():
    assert checkout_total([{"price_cents": 500}]) == 500
