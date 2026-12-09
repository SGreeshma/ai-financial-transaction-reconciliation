"""One shape for the original values of an uploaded row or a stored history transaction. Read-only."""
import json

from sqlalchemy import select

from ..audit import service as audit
from ..financial_engine.money import plain
from ..models import entities as m
from ..repositories import core

UPLOADED, HISTORY = "UPLOADED", "HISTORY"


def raw_values(row) -> dict:
    """Mapped values of a stored source row (canonical field -> exact source text)."""
    data = json.loads(row.raw_row_json)
    return {field: data["source"].get(column, "") for field, column in data["mapping"].items() if column}


class Lookups:
    def __init__(self, session):
        self.households = core.lookup(session, m.Household)
        self.persons = core.lookup(session, m.Person)
        self.accounts = core.lookup(session, m.Account)
        self.securities = core.lookup(session, m.Security)
        self.batches = core.lookup(session, m.UploadBatch)


def of_row(row) -> dict:
    raw = raw_values(row)
    return {
        "source_row_number": row.source_row_number, "transaction_id": row.original_transaction_id,
        "household_id": raw.get("household_id"), "person_id": raw.get("person_id"),
        "account_number": raw.get("account_number"), "security_id": raw.get("security_id"),
        "symbol": raw.get("security_symbol"), "custodian": raw.get("custodian"),
        "transaction_date": raw.get("transaction_date"), "effective_date": raw.get("effective_date"),
        "transaction_side": raw.get("transaction_side"), "currency": raw.get("currency"),
        "original_transaction_type": row.original_transaction_type,
        "original_description": row.original_description, "original_notes": row.original_notes,
        "original_units": row.original_units, "original_unit_price": row.original_unit_price,
        "original_amount": row.original_amount, "price_table_price": row.price_table_price,
        "calculated_amount_price_table": row.calculated_amount_price_table,
    }


def of_history(txn, look: Lookups) -> dict:
    account = look.accounts.get(txn.account_id)
    security = look.securities.get(txn.security_id)
    household = look.households.get(txn.household_id)
    person = look.persons.get(txn.person_id)
    day = lambda d: d.isoformat() if d else ""
    return {
        "source_row_number": None, "transaction_id": txn.transaction_id,
        "household_id": household.household_id if household else None,
        "person_id": person.person_id if person else None,
        "account_number": account.account_number if account else None,
        "security_id": security.security_id if security else None,
        "symbol": security.symbol if security else None, "custodian": txn.custodian,
        "transaction_date": day(txn.transaction_date), "effective_date": day(txn.effective_date),
        "transaction_side": txn.transaction_side, "currency": txn.currency,
        "original_transaction_type": txn.transaction_type, "original_description": txn.description,
        "original_notes": txn.notes, "original_units": plain(txn.units),
        "original_unit_price": plain(txn.unit_price), "original_amount": plain(txn.amount),
        "price_table_price": None, "calculated_amount_price_table": None,
    }


def of_change(session, change, look: Lookups | None = None) -> dict:
    if change.row_id:
        return of_row(core.get(session, m.UploadedRow, change.row_id))
    return of_history(core.get(session, m.Transaction, change.history_txn_id), look or Lookups(session))


def view(change, source: dict, look: Lookups) -> dict:
    """Original and proposed values side by side. Proposed units equal the booked units unless corrected."""
    result = audit.snapshot(change)
    batch = look.batches.get(change.batch_id)
    result.update(source)
    result.update({
        "transaction_id": change.transaction_id,
        "proposed_units": source["original_units"] if change.proposed_units is None else plain(change.proposed_units),
        "units_corrected": change.proposed_units is not None,
        "upload_batch": batch.batch_id if batch else None,
        "linked_to_history": change.linked_history_id is not None,
    })
    return result


def history_by_key(session) -> dict:
    """(account pk, transaction id) -> first stored history record."""
    result: dict = {}
    for txn in session.scalars(select(m.Transaction).order_by(m.Transaction.id)):
        result.setdefault((txn.account_id, txn.transaction_id), txn)
    return result
