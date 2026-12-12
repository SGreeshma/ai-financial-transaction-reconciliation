from decimal import Decimal as D

import pytest

from app.financial_engine import calculations as calc
from app.financial_engine.money import parse_decimal, round_money


def test_existing_correction():
    r = calc.correct_existing(D(100), D(15), D(1500), D(20), "INR")
    assert (r["units"], r["proposed_amount"], r["price_difference"], r["amount_difference"]) == (100, 2000, 5, 500)


def test_amount_only_correction():
    r = calc.correct_existing(D(80), D("12.50"), D(100), D("12.50"), "USD")
    assert (r["proposed_amount"], r["price_difference"], r["amount_difference"]) == (D("1000.00"), 0, D("900.00"))


def test_sign_follows_source():
    assert calc.signed_amount(D(-35), D("4.20"), D(-140), "USD") == D("-147.00")
    assert calc.signed_amount(D(35), D("4.20"), D(-140), "USD") == D("-147.00")


def test_decimal_only_and_rounding():
    with pytest.raises(TypeError):
        parse_decimal(0.1)
    assert round_money(D("2.675"), "USD") == D("2.68")
    assert round_money(D("2.665"), "USD", mode="ROUND_HALF_EVEN") == D("2.66")
    assert round_money(D("10.5"), "JPY") == D("11")
    with pytest.raises(ValueError):
        round_money(D(1), "XXX")
    assert parse_decimal("(1,234.50)") == D("-1234.50")


def test_consolidation_methods():
    assert calc.consolidate_price("ARITHMETIC_AVERAGE", [(D(10), D(20))] * 3) == 20
    assert calc.new_leg_amount(D(50), D(20), "USD") == D("1000.00")
    mixed = [(D(1), D(10)), (D(3), D(20)), (D(1), D(60))]
    assert calc.consolidate_price("ARITHMETIC_AVERAGE", mixed) == 30
    assert calc.consolidate_price("WEIGHTED_AVERAGE", mixed) == 26
    assert calc.consolidate_price("MEDIAN", mixed) == 20
    assert calc.consolidate_price("APPROVED_REFERENCE_SOURCE", [], D(7)) == 7
    for method in ("ARITHMETIC_AVERAGE", "WEIGHTED_AVERAGE", "MEDIAN", "APPROVED_REFERENCE_SOURCE"):
        with pytest.raises(ValueError):
            calc.consolidate_price(method, [])


def test_stock_split():
    r = calc.stock_split(D(100), D(100), D(2), D(1), "INR")
    assert (r["units_after"], r["price_after"], r["value_before"], r["value_after"]) == (200, 50, 10000, 10000)


def test_merger_stock_cash_and_fraction():
    r = calc.merger(D(10), D("0.25"), D(2))
    assert (r["total_entitlement"], r["whole_units"], r["fractional_units"], r["cash_consideration"]) == \
        (D("2.5"), 2, D("0.5"), 20)
    assert calc.merger(D(10), D("0.25"))["cash_consideration"] is None
    assert calc.merger(D(10), None, D(2))["total_entitlement"] is None
    assert calc.cash_in_lieu(D("0.5"), D(100), "USD") == D("50.00")


def test_spin_off_does_not_double_count():
    r = calc.spin_off(D(100), D(50), D("0.2"), D("0.15"), "USD")
    assert (r["whole_units"], r["parent_value_after"], r["child_value"], r["combined_value"]) == (20, 4250, 750, 5000)
    odd = calc.spin_off(D(3), D("33.33"), D(1), D("0.333333"), "USD")
    assert odd["combined_value"] == odd["parent_value_before"]


def test_offsets():
    assert calc.outstanding([D(500), D(-380)]) == 120
    assert calc.offset(D(120))["residual"] == 0
    partial = calc.offset(D(120), D(0), D(-20))
    assert (partial["proposed_offset"], partial["residual"]) == (-20, 100)
    for args in [(D(0),), (D(120), D(-120)), (D(120), D(0), D(20)), (D(120), D(0), D(-121))]:
        with pytest.raises(ValueError):
            calc.offset(*args)


def test_reference_matching(uploaded):
    row = uploaded.rows()[21]
    detail = row["calculation_detail"]["consolidation"]
    assert detail["price"] == "20.000000" and detail["methodology"] == "ARITHMETIC_AVERAGE"
    assert row["reference_transaction_ids"] == ["HIST-0001", "HIST-0002", "HIST-0003"]
    reasons = {r["reason"] for r in detail["rejected"]}
    assert {"different account", "zero or missing price", "status Duplicate",
            "transaction type not approved for comparison"} <= reasons
    assert "HIST-0005" not in {r["transaction_id"] for r in detail["rejected"]}  # another household
    targets = {r["transaction_id"] for r in uploaded.get("/price-consolidation").json()["rows"]}
    assert targets == {"QID-0020", "QID-0025", "HIST-E06"}


def test_methodology_is_configuration(api):
    def put(value, who):
        return api.client.put("/api/settings/pricing_methodology", headers=api.headers(who), json={"value": value})

    assert put({"method": "ASK_THE_LLM"}, "admin").status_code == 400
    assert put({"method": "MEDIAN"}, "analyst").status_code == 403
    assert put({"method": "MEDIAN"}, "admin").status_code == 200
    api.upload()
    assert api.rows()[21]["calculation_method"] == "MEDIAN"
