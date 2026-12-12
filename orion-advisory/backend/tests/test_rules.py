from datetime import date
from decimal import Decimal

import pytest

from app.repositories import core
from app.rules_engine.engine import evaluate
from seed import data


def ctx(notes="", side="Buy", kind="Buy", status="Posted", price="10", amount="100"):
    return {"notes": notes, "side": side, "transaction_type": kind, "transaction_status": status,
            "price_table_price": Decimal(price), "calculated_amount_price_table": Decimal(amount)}


@pytest.fixture
def rules(session):
    return core.active_rules(session)


@pytest.mark.parametrize("side,note,target",
                         [("Buy", n, t) for _, n, t in data.BUY_TARGETS]
                         + [("Sell", n, t) for _, n, t in data.SELL_TARGETS])
def test_original_mappings(rules, side, note, target):
    result = evaluate(rules, ctx(note, side, side))
    assert (result["outcome"], result["target_transaction_type"]) == ("MAPPED", target)
    # case and spacing variants match; anything fuzzier does not
    assert evaluate(rules, ctx(f"  {note.upper()} ", side, side))["target_transaction_type"] == target
    assert evaluate(rules, ctx(note[:-1] + "zz", side, side))["outcome"] == "MANUAL_REVIEW"


@pytest.mark.parametrize("kwargs,outcome,code", [
    (dict(notes="merging to live downloading"), "PROTECTED", "PROTECT_LIVE_DOWNLOADING"),
    (dict(notes="Paydown", side="Sell"), "EXCLUDED", "IGNORE_PAYDOWN"),
    (dict(notes="", kind="Paydown", side="Sell"), "EXCLUDED", "IGNORE_PAYDOWN"),
    (dict(notes="liquidation", side="Sell"), "EXCLUDED", "LEAVE_LIQUIDATION"),
    (dict(notes="Merger", price="0"), "ZERO_VALUE", "ZERO_PRICE_TABLE_PRICE"),
    (dict(notes="Merger", amount="0.00"), "ZERO_VALUE", "ZERO_CALCULATED_AMOUNT"),
    (dict(notes="Merger", status="Reversed"), "SKIPPED_REVERSED", "REVERSED_TRANSACTION"),
    (dict(notes="something new"), "MANUAL_REVIEW", "UNKNOWN_MAPPING"),
])
def test_exclusions(rules, kwargs, outcome, code):
    result = evaluate(rules, ctx(**kwargs))
    assert result["outcome"] == outcome
    assert any(code in reason for reason in result["reasons"])


def test_priority_keeps_every_reason(rules):
    result = evaluate(rules, ctx("merging to live downloading paydown", status="Reversed", price="0"))
    assert result["outcome"] == "PROTECTED"
    codes = [r["rule_code"] for r in result["matched"]]
    assert codes[:3] == ["PROTECT_LIVE_DOWNLOADING", "REVERSED_TRANSACTION", "IGNORE_PAYDOWN"]
    assert "ZERO_PRICE_TABLE_PRICE" in codes


def test_effective_dates(rules):
    assert evaluate(rules, ctx("Merger"), date(2019, 1, 1))["outcome"] == "MANUAL_REVIEW"


def test_rule_versioning(api):
    rule = next(r for r in api.get("/rules", "admin").json() if r["rule_code"] == "BUY_MERGER")
    new = api.post(f"/rules/{rule['id']}/revise", {"priority": 40}, "admin").json()
    assert (new["version"], new["approval_status"]) == (2, "DRAFT")
    old = next(r for r in api.get("/rules").json() if r["id"] == rule["id"])
    assert (old["priority"], old["approval_status"]) == (50, "APPROVED")  # untouched until approval
    assert api.post(f"/rules/{new['id']}/action", {"action": "submit"}, "admin").status_code == 200
    assert api.post(f"/rules/{new['id']}/action", {"action": "approve"}, "admin").status_code == 403  # own rule
    assert api.post(f"/rules/{new['id']}/action", {"action": "approve"}, "checker").status_code == 200
    history = api.get("/rules/history/BUY_MERGER").json()
    assert [v["approval_status"] for v in history["versions"]] == ["SUPERSEDED", "APPROVED"]
    assert {h["action"] for h in history["history"]} >= {"SEEDED", "NEW_VERSION", "SUBMIT", "SUPERSEDED", "APPROVE"}
    assert api.post(f"/rules/{new['id']}/test", None).json()["matched"] > 0


def test_rule_admin_guards(api):
    rules = api.get("/rules").json()
    protected = next(r for r in rules if r["rule_code"] == "PROTECT_LIVE_DOWNLOADING")
    assert api.post(f"/rules/{protected['id']}/action", {"action": "deactivate"}, "admin").status_code == 403
    bad = {"rule_code": "X", "rule_name": "x", "rule_category": "MAPPING", "notes_pattern": "x",
           "target_transaction_type": "Invented type"}
    assert api.post("/rules", bad, "admin").status_code == 400
    assert api.post("/rules", {**bad, "match_type": "FUZZY"}, "admin").status_code == 400
    assert api.post("/rules", bad, "analyst").status_code == 403
