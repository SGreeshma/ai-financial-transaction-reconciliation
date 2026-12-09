"""Read-only rule inspection helpers used by the reference page and seed process."""
from sqlalchemy import select

from ..audit import service as audit
from ..models import entities as m
from ..reconciliation import service as reconciliation
from ..repositories import core
from ..rules_engine import engine


def history_entry(session, rule, action, actor):
    session.add(m.RuleVersionHistory(rule_id=rule.id, rule_code=rule.rule_code, version=rule.version,
                                     action=action, snapshot=audit.snapshot(rule), changed_by=actor))


def test(session, rule_pk, limit=100) -> dict:
    """Dry run of one rule against history and uploaded rows."""
    rule = core.rule_dict(core.get(session, m.Rule, rule_pk))
    matches, tested = [], 0
    accounts, securities = core.lookup(session, m.Account), core.lookup(session, m.Security)

    def check(origin, txn_id, ctx):
        nonlocal tested
        tested += 1
        if engine.rule_matches(rule, ctx) and len(matches) < limit:
            matches.append({"source": origin, "transaction_id": txn_id, "notes": ctx.get("notes"),
                            "transaction_type": ctx.get("transaction_type"), "side": ctx.get("side")})

    for txn in session.scalars(select(m.Transaction).order_by(m.Transaction.id)):
        check("history", txn.transaction_id, {
            "notes": txn.notes, "transaction_type": txn.transaction_type, "side": txn.transaction_side,
            "transaction_status": txn.transaction_status,
            "account_number": accounts[txn.account_id].account_number if txn.account_id else None,
            "security_id": securities[txn.security_id].security_id if txn.security_id else None})
    by_number = {a.account_number: a for a in accounts.values()}
    by_security = {s.security_id: s for s in securities.values()}
    for row in session.scalars(select(m.UploadedRow).order_by(m.UploadedRow.id)):
        values, _ = reconciliation.read_row(row, by_number, by_security)
        check("upload", row.original_transaction_id, reconciliation.rule_context(values))
    return {"tested": tested, "matched": len(matches), "matches": matches}