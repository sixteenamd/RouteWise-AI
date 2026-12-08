from datetime import date

from scripts.check_price_cells import SAMPLE, audit
from src.education.pricing import price_estimate, zip_distance
from src.us_simulation.simulator import SERVICE_DAYS


def test_published_reference_cells_and_unsupported_cases():
    result = audit()
    assert result["checked_cells"] == 15
    assert result["range_misses"] == 0
    assert result["unsupported_rejected"] == result["unsupported_cases"]


def test_all_six_services_use_distinct_qualified_price_evidence():
    estimates = {key: price_estimate(SAMPLE, *key) for key in SERVICE_DAYS}
    assert all(offer and offer["zone"] is None and offer["low_cents"] <= offer["high_cents"]
               for offer in estimates.values())
    assert estimates["USPS", "GROUND_ADVANTAGE"]["pricing_basis"] == "published_retail"
    assert estimates["FEDEX", "GROUND"]["pricing_basis"] == "published_retail_proxy"
    assert estimates["UPS", "GROUND"]["pricing_basis"] == "historic_retail_proxy"
    assert estimates["UPS", "2ND_DAY_AIR"]["bracket"] == "8"
    assert estimates["FEDEX", "2DAY"]["bracket"] == "9"
    assert "include" in estimates["FEDEX", "GROUND"]["included"]
    assert zip_distance(SAMPLE) > 800


def test_fedex_switches_by_ship_date_and_valid_usps_zone_narrows_price():
    before = price_estimate(SAMPLE | {"shipping_date": date(2027, 1, 3)}, "FEDEX", "2DAY")
    after = price_estimate(SAMPLE | {"shipping_date": date(2027, 1, 4)}, "FEDEX", "2DAY")
    assert before["revision"] == "2026-04-20"
    assert after["revision"] == "2027-01-04"
    assert before["source"] != after["source"]
    confirmed = price_estimate(SAMPLE, "USPS", "GROUND_ADVANTAGE", confirmed_zone=5)
    assert confirmed["low_cents"] == confirmed["high_cents"] and confirmed["zone"] == 5
