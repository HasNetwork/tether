import pytest
from checkout import calculate_total


def test_ten_percent_discount():
    # subtotal=200, 10% off -> 180, +10% tax -> 198.0
    assert calculate_total([120, 80], discount_percent=10, tax_rate=0.1) == 198.0


def test_no_discount():
    assert calculate_total([50, 50], discount_percent=0, tax_rate=0.05) == 105.0


def test_invalid_discount():
    with pytest.raises(ValueError):
        calculate_total([100], discount_percent=150)
