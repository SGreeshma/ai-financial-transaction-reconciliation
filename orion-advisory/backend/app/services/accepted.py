"""Read model for the Accepted Transactions page: every Analyst-accepted correction and new transaction in a
scope, with the booked values, the accepted values, the balancing import lines and where they were exported.
Reads only; nothing here changes a record."""
from decimal import Decimal

from sqlalchemy import select

from ..audit import service as audit
from ..financial_engine.money import plain
from ..imports import service as imports
from ..models import entities as m
from ..reconciliation import service as reconciliation
from ..repositories import core


def _accepted_at(session, entity_type) -> dict:
    """entity id -> (actor, time, comment) of its latest APPROVED decision."""
    latest = {}
    for item in session.scalars(select(m.ApprovalHistory).where(
            m.ApprovalHistory.entity_type == entity_type, m.ApprovalHistory.decision == "APPROVED")
            .order_by(m.ApprovalHistory.id)):
        latest[item.entity_id] = item
    return latest


def _exports(session) -> dict:
    """proposal id -> latest import batch that contains it."""
    found = {}
    for batch in session.scalars(select(m.ImportBatch).order_by(m.ImportBatch.id)):
        for change_id in batch.change_ids or []:
            found[change_id] = batch
    return found


def accepted(session, household_id=None, person_id=None, account_id=None) -> dict:
    decisions = _accepted_at(session, "proposal")
    exports = _exports(session)
    corrections = []
    for row in reconciliation.listing(session, statuses=("APPROVED",), household_id=household_id,
                                      person_id=person_id, account_id=account_id):
        change = session.get(m.ProposedChange, row["id"])
        try:
            lines, balance = imports.balanced_lines(change, row)
        except (TypeError, ValueError):
            lines, balance = [], None
        decision = decisions.get(change.id)
        export = exports.get(change.id)
        corrections.append({
            "id": change.id, "transaction_id": row["transaction_id"],
            "source": f"Upload {row['upload_batch']}" if row.get("upload_batch") else "Account history",
            "account_number": row["account_number"], "security_id": row["security_id"],
            "transaction_date": row["transaction_date"], "description": row["original_description"],
            "currency": row["currency"], "units": row["original_units"],
            "accepted_units": balance["approved_units"] if balance else row["original_units"],
            "units_changed": bool(balance and balance["units_changed"]),
            "original_transaction_type": row["original_transaction_type"],
            "accepted_transaction_type": change.approved_transaction_type,
            "type_changed": bool(balance and balance["type_changed"]),
            "original_unit_price": row["original_unit_price"],
            "accepted_unit_price": plain(change.approved_unit_price),
            "original_amount": row["original_amount"], "accepted_amount": plain(change.approved_amount),
            "adjustment_amount": balance["adjustment_amount"] if balance else None,
            "balanced": balance["balanced"] if balance else None,
            "import_lines": [line["line_action"] for line in lines],
            "adjustment_id": next((line["transaction_id"] for line in lines
                                   if line["line_action"] == imports.ADJUSTMENT), None),
            "adjustment_units": balance["adjustment_units"] if balance else None,
            "rule_id": change.rule_id, "accepted_by": decision.actor if decision else change.analyst_by,
            "accepted_at": audit.jsonable(decision.created_at) if decision else None,
            "reason": (decision.comment if decision else None) or change.analyst_comment,
            "import_batch": export.import_batch_id if export else None,
            "import_status": export.import_status if export else "NOT_EXPORTED",
        })

    accounts = {a.id for a in reconciliation.scope_accounts(session, household_id, person_id, account_id)} \
        if (household_id or person_id or account_id) else None
    look_accounts, securities = core.lookup(session, m.Account), core.lookup(session, m.Security)
    events = core.lookup(session, m.CorporateAction)
    new_decisions = _accepted_at(session, "new_transaction")
    new_transactions = []
    for item in session.scalars(select(m.ProposedNewTransaction).where(
            m.ProposedNewTransaction.approval_status == "APPROVED").order_by(m.ProposedNewTransaction.id)):
        if accounts is not None and item.account_id not in accounts:
            continue
        decision = new_decisions.get(item.id)
        new_transactions.append({
            "id": item.id, "transaction_id": item.proposed_transaction_id,
            "parent_transaction_id": item.parent_transaction_id,
            "event_id": events[item.corporate_action_id].event_id, "leg_type": item.leg_type,
            "account_number": look_accounts[item.account_id].account_number,
            "symbol": securities[item.security_id].symbol, "transaction_type": item.transaction_type,
            "units": plain(item.proposed_units), "unit_price": plain(item.proposed_unit_price),
            "amount": plain(item.proposed_amount), "currency": item.currency,
            "accepted_by": decision.actor if decision else item.analyst_by,
            "accepted_at": audit.jsonable(decision.created_at) if decision else None,
            "reason": decision.comment if decision else None, "import_status": item.import_status,
        })

    adjustments: dict[str, Decimal] = {}
    for r in corrections:
        if r["adjustment_amount"] not in (None, ""):
            currency = (r["currency"] or "").strip()
            adjustments[currency] = adjustments.get(currency, Decimal(0)) + Decimal(r["adjustment_amount"])

    return {
        "corrections": corrections, "new_transactions": new_transactions,
        "summary": {"corrections": len(corrections), "new_transactions": len(new_transactions),
                    "exported": sum(r["import_status"] != "NOT_EXPORTED" for r in corrections),
                    "not_exported": sum(r["import_status"] == "NOT_EXPORTED" for r in corrections),
                    "type_changes": sum(r["type_changed"] for r in corrections),
                    "unit_changes": sum(r["units_changed"] for r in corrections),
                    "adjustment_lines": sum(r["adjustment_id"] is not None for r in corrections),
                    "adjustment_total_by_currency": {c: plain(v) for c, v in sorted(adjustments.items())}},
    }

