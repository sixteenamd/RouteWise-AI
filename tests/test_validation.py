from datetime import date, timedelta

import pytest

from src.validation import validate_shipment

TODAY = date(2026, 11, 24)


@pytest.fixture
def shipment():
    return {
        "mode": "Personal",
        "origin_zip": "66083",
        "destination_zip": "01234",
        "weight": 8.0,
        "length": 14.0,
        "width": 10.0,
        "height": 8.0,
        "shipping_date": TODAY,
        "priority": "Balanced",
    }


@pytest.mark.parametrize("days_ahead", [0, 1])
def test_accepts_valid_shipment(shipment, days_ahead):
    shipment["shipping_date"] = TODAY + timedelta(days=days_ahead)

    assert validate_shipment(shipment, today=TODAY) == []


@pytest.mark.parametrize("field", ["origin_zip", "destination_zip"])
@pytest.mark.parametrize("zip_code", ["", "1234", "123456", "12A45", "１２３４５"])
def test_rejects_invalid_zip(shipment, field, zip_code):
    shipment[field] = zip_code

    assert "exactly five digits" in validate_shipment(shipment, today=TODAY)[0]


@pytest.mark.parametrize("field", ["weight", "length", "width", "height"])
@pytest.mark.parametrize("value", [0, -1])
def test_rejects_non_positive_measurements(shipment, field, value):
    shipment[field] = value

    assert validate_shipment(shipment, today=TODAY) == [
        f"Package {field} must be greater than zero."
    ]


def test_rejects_past_shipping_date(shipment):
    shipment["shipping_date"] = TODAY - timedelta(days=1)

    assert validate_shipment(shipment, today=TODAY) == [
        "Shipping date must be today or a future date."
    ]


def test_rejects_unsupported_priority(shipment):
    shipment["priority"] = "Unknown"

    assert "shipping priority" in validate_shipment(shipment, today=TODAY)[0]
