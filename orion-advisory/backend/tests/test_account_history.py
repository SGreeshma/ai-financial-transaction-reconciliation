"""Acceptance tests: stored account history is reconciled together with uploads."""
import io
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select, text
from sqlalchemy.exc import DatabaseError

from app.models import entities as m
from seed import data

from .conftest import scrub_csv

HH1 = {"household_id": 1}


def run(api, **scope):
    reply = api.post("/reconciliation/run", scope or {"account_id": 1})
    assert reply.status_code == 200, reply.text
    return reply.json()


def copy_of(txn_id, **changes):
    """An uploaded row describing a stored transaction (HIST-E01 by default)."""
    row = {"Transaction ID": txn_id, "Security ID": "SEC-DEMO-XYZ", "Security Symbol": "XYZ",
           "Transaction Date": "2026-02-12", "Effective Date": "2026-02-12", "Transaction Type": "Sell",
           "Transaction Side": "Sell", "Notes": "Adjustment", "Units": "10", "Unit Price": "8.00",
           "Amount": "80.00", "Price Table Price": "9.00", "Calculated Amount Price Table": "90.00"}
    return {**row, **changes}


def test_history_is_retrieved_when_an_account_is_selected(api, session):
    stored = session.scalar(select(func.count()).select_from(m.Transaction).where(m.Transaction.account_id == 1))
    before = api.get("/workbench?account_id=1").json()
    assert before["summary"]["existing_account_transactions"] == stored
    # one stored ID appears twice, and counts once
    assert before["summary"]["unique_transactions"] == before["summary"]["not_evaluated"] == stored - 1
    assert run(api)["created"] == stored
    after = api.get("/workbench?account_id=1").json()["summary"]
    assert after["not_evaluated"] == 0 and after["existing_account_transactions"] == stored


def test_history_outcomes_match_expected(api):
    run(api, **HH1)
    found = api.history("household_id=1")
    for txn, status, kind, price, amount in data.EXPECTED_HISTORY:
        row = found[txn]
        assert (row["final_status"], row["proposed_transaction_type"]) == (status, kind), (txn, row)
        assert row["proposed_amount"] is None if amount is None else \
            (D(row["proposed_unit_price"]), D(row["proposed_amount"])) == (D(price), D(amount)), txn


def test_both_sources_use_the_same_rules(api):
    api.upload("one.csv", scrub_csv([{"Transaction ID": "NEW-1", "Transaction Type": "Sell",
                                      "Transaction Side": "Sell", "Notes": "Adjustment"}]))
    upload, stored = api.rows()[2], api.history()["HIST-E01"]
    assert (upload["rule_id"], upload["rule_version"], upload["proposed_transaction_type"]) == \
           (stored["rule_id"], stored["rule_version"], stored["proposed_transaction_type"]) == \
           ("SELL_ADJUSTMENT", 1, "Sell - merge out exchange")
    assert api.history()["HIST-E04"]["rule_id"] == "PROTECT_LIVE_DOWNLOADING"


def test_history_is_price_and_corporate_action_evidence(api):
    run(api, **HH1)
    data_set = api.get("/workbench?household_id=1").json()
    rows = api.history("household_id=1")
    assert rows["HIST-E06"]["reference_transaction_ids"] == ["HIST-E05"]
    assert rows["HIST-E05"]["is_reference"] and rows["HIST-E05"]["final_status"] == "NO_ACTION"
    assert data_set["summary"]["reference_evidence"] > 0



def test_merger_unit_shortfall_is_proposed_then_adjusted(api):
    run(api, **HH1)
    shortfall = api.history("household_id=1")["HIST-0014"]  # merger booked 24 units where 25 were expected
    assert shortfall["final_status"] == "MANUAL_REVIEW" and "UNITS_CORRECTION" in shortfall["correction_reason"]
    assert (shortfall["original_units"], shortfall["proposed_units"], shortfall["units_corrected"]) == ("24", "25", True)
    assert shortfall["proposed_amount"] == "1000.00"  # 25 x 40.00; the booking said 24 x 40.00 = 960.00
    assert api.act(shortfall["id"], "accept").status_code in (400, 422)  # a reason is required
    assert api.act(shortfall["id"], "accept", reason="event notice: 25 units").status_code == 200
    preview = api.get(f"/imports/preview-history/{shortfall['account_id']}").json()
    item = next(v for v in preview["valid"] if v["transaction_id"] == "HIST-0014")
    assert [line["Action"] for line in item["lines"]] == ["Adjustment"]  # booked 24 / 960.00 is left as is
    line = item["lines"][0]
    assert (line["Replaces Transaction ID"], line["Units"], line["Amount"]) == ("HIST-0014", "1", "40.00")
    assert "adjust by 1 units" in shortfall["correction_reason"]
    assert item["balance"]["balanced"] and item["balance"]["units_after"] == "25"

def test_original_history_is_preserved(api, session):
    columns = "transaction_id, description, notes, transaction_type, units, unit_price, amount, transaction_date"
    query = text(f"SELECT {columns} FROM transactions ORDER BY id")
    before = session.execute(query).all()
    session.rollback()
    run(api, **HH1)
    ident = api.history()["HIST-E02"]["id"]
    api.approve(ident)
    assert session.execute(query).all() == before
    row = api.history()["HIST-E02"]
    assert row["proposed_units"] == row["original_units"] == "10" and row["original_amount"] == "100.00"
    for column in ("custodian", "transaction_side", "description", "units"):
        with pytest.raises(DatabaseError, match="immutable"):
            session.execute(text(f"UPDATE transactions SET {column} = 'x' WHERE id = 1"))
        session.rollback()


def test_rerun_is_idempotent_and_keeps_decisions(uploaded, session):
    counts = lambda: tuple(session.scalar(select(func.count()).select_from(t))
                           for t in (m.ProposedChange, m.Transaction, m.ProposedNewTransaction))
    ident = uploaded.history()["HIST-E01"]["id"]
    uploaded.act(ident, "accept")
    first = counts()
    session.rollback()
    for _ in range(2):
        result = run(uploaded, **HH1)
        assert (result["created"], result["updated"], result["kept_decisions"]) == (0, 0, 1)
    assert counts() == first
    assert uploaded.history()["HIST-E01"]["final_status"] == "PENDING_APPROVAL"


def test_rule_change_refreshes_only_untouched_proposals(api):
    run(api)
    rule = next(r for r in api.get("/rules").json() if r["rule_code"] == "SELL_ADJUSTMENT")
    new = api.post(f"/rules/{rule['id']}/revise", {"target_transaction_type": "Sell - Expired"}, "admin").json()
    api.post(f"/rules/{new['id']}/action", {"action": "submit"}, "admin")
    api.post(f"/rules/{new['id']}/action", {"action": "approve"}, "checker")
    assert run(api)["updated"] >= 1
    assert api.history()["HIST-E01"]["proposed_transaction_type"] == "Sell - Expired"
    assert any(a["action"] == "PROPOSAL_REASSESSED" for a in api.get("/audit").json()["audit"])


def test_upload_of_a_stored_transaction_is_linked_not_duplicated(api, session):
    run(api)
    stored = session.scalar(select(func.count()).select_from(m.Transaction))
    session.rollback()
    assert api.upload("same.csv", scrub_csv([copy_of("HIST-E01")])).status_code == 200
    row = api.rows()[2]
    assert row["linked_to_history"] and row["final_status"] == "NEEDS_REVIEW"
    assert api.history()["HIST-E01"]["final_status"] == "LINKED_TO_UPLOAD"
    assert api.act(api.history()["HIST-E01"]["id"], "edit", reason="x", proposed_unit_price="1").status_code == 409
    assert session.scalar(select(func.count()).select_from(m.Transaction)) == stored
    summary = api.get("/workbench?account_id=1").json()["summary"]
    assert summary["unique_transactions"] < summary["existing_account_transactions"] + summary["uploaded_transactions"]


def test_upload_that_disagrees_with_history_is_blocked(api):
    api.upload("diff.csv", scrub_csv([copy_of("HIST-E01", Units="11", **{"Calculated Amount Price Table": "99.00"})]))
    row = api.rows()[2]
    assert row["final_status"] == "EXCEPTION" and "HISTORY_MISMATCH: upload differs" in row["correction_reason"]
    assert api.act(row["id"], "accept", reason="x").status_code == 409


def test_upload_after_a_history_decision_is_blocked(api):
    run(api)
    api.act(api.history()["HIST-E01"]["id"], "accept")
    api.upload("late.csv", scrub_csv([copy_of("HIST-E01")]))
    assert "ALREADY_PROPOSED_ON_HISTORY" in api.rows()[2]["correction_reason"]


def test_account_and_household_boundaries(uploaded):
    for query, accounts in (("account_id=1", {"DEMO-ACC-0001"}),
                            ("person_id=1", {"DEMO-ACC-0001", "DEMO-ACC-0002"}),
                            ("household_id=2", {"DEMO-ACC-0003", "DEMO-ACC-0004"})):
        rows = uploaded.get(f"/workbench?{query}").json()["rows"]
        assert rows and {r["account_number"] for r in rows if r["account_number"]} <= accounts, query
    run(uploaded, account_id=3)
    other = uploaded.get("/workbench?household_id=2").json()["rows"]
    assert not any(r["source_type"] == "UPLOADED" for r in other)
    detail = uploaded.get(f"/workbench/{uploaded.history()['HIST-E01']['id']}").json()
    assert {h["account_number"] for h in detail["history"]} == {"DEMO-ACC-0001"}
    security = uploaded.get("/workbench?account_id=1&security_id=2").json()["rows"]
    assert {r["symbol"] for r in security} == {"XYZ"}


def test_history_correction_needs_both_approvals_then_exports_once(api):
    run(api)
    ident = api.history()["HIST-E02"]["id"]
    assert api.post("/imports", {"account_id": 1}).status_code == 409
    assert api.act(ident, "approve", "checker").status_code == 409
    api.approve(ident)
    stages = [a["stage"] for a in api.get(f"/workbench/{ident}").json()["approvals"]]
    assert stages == ["ANALYST", "CHECKER"]
    preview = api.get("/imports/preview-history/1").json()
    assert [v["transaction_id"] for v in preview["valid"]] == ["HIST-E02"]
    reference = {r["transaction_id"] for r in api.history().values() if r["final_status"] == "NO_ACTION"}
    assert not reference & {r["transaction_id"] for r in preview["rejected"] if r["status"] == "NO_ACTION"}
    record = api.post("/imports", {"account_id": 1}).json()
    assert api.post(f"/imports/{record['id']}/action", {"action": "approve"}, "checker").status_code == 200
    book = load_workbook(io.BytesIO(api.get(f"/imports/{record['id']}/download/import").content))
    table = [list(r) for r in book.active.iter_rows(values_only=True)]
    assert len(table) == 2 and table[1][:5] == ["HIST-E02", "Buy", "12.00", "120.00", "10"]
    assert api.post("/imports", {"account_id": 1}).status_code == 409
    assert api.get("/new-transactions").json() == []
    actions = {a["action"] for a in api.get("/audit").json()["audit"] if a["entity_id"] == str(ident)}
    assert {"PROPOSAL_ACCEPT", "PROPOSAL_APPROVE"} <= actions


def test_analyst_can_correct_a_reference_only_record_with_a_reason(api):
    run(api, **HH1)
    ident = api.history("household_id=1")["HIST-E05"]["id"]
    assert api.act(ident, "accept").status_code == 409
    assert api.act(ident, "edit", proposed_unit_price="9.50").status_code == 400
    edited = api.act(ident, "edit", reason="custodian advice", proposed_unit_price="9.50").json()
    assert (edited["proposed_transaction_type"], edited["proposed_amount"]) == ("Sell", "38.00")


def test_only_analysts_run_reconciliation(api):
    assert api.post("/reconciliation/run", {"account_id": 1}, "auditor").status_code == 403
    assert api.post("/reconciliation/run", {}).status_code == 400


def test_ai_explains_a_history_record(api):
    run(api)
    result = api.post(f"/ai/explain/{api.history()['HIST-E02']['id']}").json()
    assert result["status"] == "OK" and "120.00" in result["recommendation"]["explanation"]
