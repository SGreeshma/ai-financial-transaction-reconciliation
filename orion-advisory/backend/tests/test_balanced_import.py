"""Custom import as balancing lines: the booked transaction is never overwritten.

A price, amount or unit correction adds one Adjustment line (temporary ID) carrying only the differences, so
booked + adjustment = approved for amount and units (units 0 for a price-only fix). A type correction is an
Update line that changes the type only.
"""
import io
from decimal import Decimal

from openpyxl import load_workbook

from app.imports import service as imports
from app.models import db
from app.models import entities as m


def _row(api, transaction_id):
    return next(r for r in api.rows().values() if r["transaction_id"] == transaction_id)


def _preview_line(api, transaction_id):
    preview = api.get("/imports/preview/1").json()
    return next(v for v in preview["valid"] if v["transaction_id"] == transaction_id), preview


def test_price_correction_adds_one_balancing_adjustment_line(uploaded):
    # QID-0001 is booked Buy, 100 units x 15.00 = 1500.00; price table says 20.00.
    row = _row(uploaded, "QID-0001")
    assert uploaded.act(row["id"], "edit_accept", reason="keep booked type",
                        proposed_transaction_type="Buy").status_code == 200
    item, preview = _preview_line(uploaded, "QID-0001")
    assert preview["columns"][:3] == ["Action", "Transaction ID", "Replaces Transaction ID"]
    assert len(item["lines"]) == 1
    line = item["lines"][0]
    assert line["Action"] == "Adjustment"
    assert line["Transaction ID"] == f"ADJ-{row['id']:06d}" and line["Replaces Transaction ID"] == "QID-0001"
    assert (line["Units"], line["Unit Price"], line["Amount"]) == ("0", "", "500.00")
    balance = item["balance"]
    assert Decimal(balance["booked_amount"]) + Decimal(balance["adjustment_amount"]) == Decimal("2000.00")
    assert balance["balanced"] and balance["booked_units"] == balance["units_after"] == "100"


def test_type_only_correction_is_an_update_line_without_adjustment(uploaded):
    # Same row, analyst keeps the booked price, so the amount does not change: only the type moves.
    row = _row(uploaded, "QID-0001")
    assert uploaded.act(row["id"], "edit_accept", reason="booked price confirmed",
                        proposed_unit_price="15").status_code == 200
    item, _ = _preview_line(uploaded, "QID-0001")
    assert [line["Action"] for line in item["lines"]] == ["Update"]
    line = item["lines"][0]
    assert line["Transaction ID"] == "QID-0001" and line["Transaction Type"] == "Buy - Merge In Exchange"
    assert (line["Units"], line["Unit Price"], line["Amount"]) == ("100", "15", "1500")  # as booked
    assert item["balance"]["adjustment_amount"] == "0" and item["balance"]["balanced"]


def test_type_and_price_correction_gives_update_then_adjustment_and_negative_amounts_balance(uploaded):
    for transaction_id in ("QID-0001", "QID-0027"):
        assert uploaded.act(_row(uploaded, transaction_id)["id"], "accept", reason="x").status_code == 200
    first, preview = _preview_line(uploaded, "QID-0001")
    assert [line["Action"] for line in first["lines"]] == ["Update", "Adjustment"]
    sell, _ = _preview_line(uploaded, "QID-0027")  # booked -35 units, -140.00
    assert sell["lines"][-1]["Amount"] == "-7.00" and sell["lines"][-1]["Units"] == "0"
    assert sell["balance"]["corrected_amount"] == "-147.00"
    assert preview["total_lines"] == 4


def test_unit_correction_adds_the_unit_and_amount_difference_as_one_adjustment(uploaded):
    row = _row(uploaded, "QID-0001")  # booked 100 units x 15.00 = 1500, Buy
    assert uploaded.act(row["id"], "edit_accept", reason="custodian confirmed 120 units", proposed_units="120",
                        proposed_transaction_type="Buy", proposed_unit_price="20").status_code == 200
    accepted = _row(uploaded, "QID-0001")
    assert (accepted["original_units"], accepted["proposed_units"], accepted["proposed_amount"]) == ("100", "120", "2400.00")
    item, _ = _preview_line(uploaded, "QID-0001")
    assert [line["Action"] for line in item["lines"]] == ["Adjustment"]  # type unchanged: no Update line
    line = item["lines"][0]
    assert (line["Transaction ID"], line["Replaces Transaction ID"]) == (f"ADJ-{row['id']:06d}", "QID-0001")
    assert (line["Units"], line["Amount"]) == ("20", "900.00")  # 120 - 100 units; 2400.00 - 1500 amount
    balance = item["balance"]
    assert balance["units_changed"] and not balance["type_changed"] and balance["balanced"]
    assert (balance["booked_units"], balance["units_after"], balance["corrected_amount"]) == ("100", "120", "2400.00")


def test_units_must_be_positive_and_equal_units_mean_no_correction(uploaded):
    row = _row(uploaded, "QID-0001")
    for bad in ("0", "-5", "abc"):
        assert uploaded.act(row["id"], "edit", reason="r", proposed_units=bad).status_code in (400, 422), bad
    assert uploaded.act(row["id"], "edit", reason="r", proposed_units="100").status_code == 200
    assert _row(uploaded, "QID-0001")["units_corrected"] is False


def test_downloaded_file_has_every_line_and_balances_amounts_and_units(uploaded):
    accepted = [r for r in uploaded.rows().values()
                if uploaded.act(r["id"], "accept", reason="x").status_code == 200]
    assert accepted
    record = uploaded.post("/imports", {"batch_id": 1}).json()
    assert uploaded.post(f"/imports/{record['id']}/action", {"action": "approve"}).status_code == 200
    book = load_workbook(io.BytesIO(uploaded.get(f"/imports/{record['id']}/download/import").content))
    table = [list(r) for r in book.active.iter_rows(values_only=True)]
    header, lines = table[0], [dict(zip(table[0], r)) for r in table[1:]]
    assert header[:3] == ["Action", "Transaction ID", "Replaces Transaction ID"]
    assert {line["Action"] for line in lines} <= {"Adjustment", "Update"}
    adjustments = [line for line in lines if line["Action"] == "Adjustment"]
    assert len(adjustments) == len(accepted)  # every accepted sample row changes the amount
    assert all(line["Transaction ID"].startswith("ADJ-") for line in adjustments)
    booked = {r["transaction_id"]: r for r in uploaded.rows().values()}
    for line in adjustments:
        original = booked[line["Replaces Transaction ID"]]
        assert Decimal(original["original_amount"]) + Decimal(line["Amount"]) == Decimal(original["proposed_amount"])
        assert Decimal(original["original_units"]) + Decimal(line["Units"]) == Decimal(original["proposed_units"])
    for line in lines:
        if line["Action"] == "Update":
            assert line["Units"] == booked[line["Transaction ID"]]["original_units"]
    assert uploaded.post("/imports", {"batch_id": 1}).status_code == 409  # never exported twice
    summary = uploaded.get(f"/imports/{record['id']}/download/summary").content.decode("utf-8-sig")
    assert f"Import lines,{len(lines)}" in summary


def test_mapping_saved_in_the_old_layout_still_gets_action_columns(uploaded):
    old = [{"column": "Transaction ID", "source": "transaction_id"},
           {"column": "Unit Price", "source": "approved_unit_price"},
           {"column": "Amount", "source": "approved_amount"},
           {"column": "Units", "source": "original_units"}]
    with db.SessionLocal.begin() as s:
        s.get(m.Setting, "import_mapping").value = {"columns": old, "status": "DEMO"}
    with db.SessionLocal() as s:
        columns = imports.mapping(s)
    assert [c["column"] for c in columns] == ["Action", "Replaces Transaction ID", "Transaction ID",
                                              "Unit Price", "Amount", "Units"]
    assert {c["source"] for c in columns} <= set(imports.SOURCES)
