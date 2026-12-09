import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.models import entities as m


@pytest.mark.parametrize("column", ["original_description", "original_notes", "original_transaction_id",
                                    "original_units", "original_unit_price", "original_amount",
                                    "original_transaction_type", "raw_row_json"])
def test_uploaded_source_is_immutable_in_database(uploaded, session, column):
    with pytest.raises(DatabaseError, match="immutable"):
        session.execute(text(f"UPDATE uploaded_transaction_rows SET {column} = 'x' WHERE id = 1"))


@pytest.mark.parametrize("statement", [
    "UPDATE transactions SET units = '1' WHERE id = 1", "UPDATE transactions SET description = 'x' WHERE id = 1",
    "DELETE FROM transactions WHERE id = 1", "DELETE FROM uploaded_transaction_rows WHERE id = 1",
    "UPDATE audit_logs SET actor = 'x'", "DELETE FROM audit_logs"])
def test_history_and_audit_are_protected(uploaded, session, statement):
    with pytest.raises(DatabaseError):
        session.execute(text(statement))


def test_corrected_units_live_on_the_proposal_never_on_the_source():
    columns = m.ProposedChange.__table__.columns.keys()
    assert {"proposed_units", "approved_units"} <= set(columns)
    assert "units" not in columns  # the booked units stay only on the source record


def test_unit_and_price_corrections_leave_source_alone(uploaded):
    before = uploaded.rows()[2]
    assert uploaded.act(before["id"], "edit", reason="agreed price", proposed_unit_price="21.00").status_code == 200
    after = uploaded.rows()[2]
    assert (after["proposed_unit_price"], after["proposed_amount"]) == ("21.00", "2100.00")
    assert uploaded.act(before["id"], "edit", reason="agreed units", proposed_units="120").status_code == 200
    after = uploaded.rows()[2]
    assert (after["proposed_units"], after["proposed_unit_price"], after["proposed_amount"]) == ("120", "21.00", "2520.00")
    for key in ("transaction_id", "original_description", "original_notes", "original_units", "original_unit_price",
                "original_amount", "original_transaction_type"):
        assert after[key] == before[key]
    assert after["original_units"] == "100"
    # a correction never creates a new transaction row
    assert uploaded.get("/new-transactions").json() == []
    assert len(uploaded.rows()) == 33
