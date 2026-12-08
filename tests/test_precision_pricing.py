from datetime import date

from scripts.audit_precision import audit
from scripts.check_price_cells import SAMPLE
from src.education.precision_pricing import precise_estimate, postal_zone_evidence, usps_zone
from src.education.prediction import estimated_balanced


def test_separate_carrier_evidence_on_the_demo_lane():
    postal = precise_estimate(SAMPLE, "USPS", "GROUND_ADVANTAGE")
    ups = precise_estimate(SAMPLE, "UPS", "GROUND")
    fedex = precise_estimate(SAMPLE, "FEDEX", "GROUND")
    assert (postal["central_cents"], postal["zone"], postal["zone_evidence"]) == (2180, 5, "estimated")
    assert ups["zone_evidence"] == "unknown" and ups["pricing_basis"] == "historic_retail_proxy"
    assert (fedex["central_cents"], fedex["zone"], fedex["zone_evidence"], fedex["bracket"]) == (2624, 5, "confirmed", "9")
    future = precise_estimate(SAMPLE | {"shipping_date": date(2027, 1, 4)}, "FEDEX", "GROUND")
    assert future["zone_evidence"] == "unknown"
    assert future["revision"] == "2027-01-04"


def test_zone_boundary_and_scoped_sensitivity():
    assert [usps_zone(distance) for distance in (49.9, 50.5, 150.5, 600.5, 1000.5)] == [1, 2, 3, 5, 6]
    assert postal_zone_evidence(SAMPLE | {"origin_zip": "00000"})[0] == "unknown"
    base = {"estimated_comparison_group": "USPS retail postage"}
    a = {"retail": base | {"low_cents": 100, "central_cents": 200, "high_cents": 400},
         "scenario": {"days": 2, "delay_risk": 0.2}}
    b = {"retail": base | {"low_cents": 100, "central_cents": 210, "high_cents": 300},
         "scenario": {"days": 2, "delay_risk": 0.2}}
    assert estimated_balanced([a, b]) == ([a, b], True)
    assert estimated_balanced([a, b | {"retail": {"central_cents": 1}}]) is None


def test_representative_price_audit_has_independent_cells_and_narrows_the_ranges():
    summary, cases = audit()
    assert summary["cases"] >= 60 and summary["checked_tariff_values"] >= 60
    assert summary["reference_inside_pct"] == 100.0
    assert summary["new_mean_width_usd"] < summary["old_mean_width_usd"]
    assert all(not case["supported"] for case in cases if case["scope"] == "Unsupported input")
