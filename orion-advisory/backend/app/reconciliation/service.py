"""Reconciliation runs and the Analyst decision workflow for uploaded and history records.

Source records are only read. Writes go to proposal records and the two mutable uploaded-row status columns.
"""
from sqlalchemy import select

from ..audit import service as audit
from ..financial_engine import calculations as calc
from ..financial_engine.money import parse_decimal
from ..models import entities as m
from ..repositories import core
from ..rules_engine.engine import normalize
from .assess import (LOCKED, OUTCOME_FIELDS, Context, assess_history, assess_upload, read_row,  # noqa: F401
                     rule_context)
from .sources import (HISTORY, UPLOADED, Lookups, history_by_key, of_change, of_history, of_row,  # noqa: F401
                      raw_values, view)

# Problems with the source record itself: no price or type override can make these acceptable.
SOURCE_BLOCKERS = ("CURRENCY_MISMATCH", "OUTSIDE_SELECTED", "MISSING_TRANSACTION_ID", "UNKNOWN_ACCOUNT",
                   "MISSING_SECURITY_ID", "UNKNOWN_SECURITY", "MISSING_UNITS", "MISSING_DATE", "INVALID_",
                   "HISTORY_MISMATCH", "ALREADY_PROPOSED_ON_HISTORY", "CORPORATE_ACTION_")
# An earlier upload of the same transaction counts as a duplicate only while it can still be exported.
LIVE = ("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS", "APPROVED")
INACTIVE = ("NO_ACTION", "LINKED_TO_UPLOAD")
REVIEW = ("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS")
TABS = {
    "needs_review": ("NEEDS_REVIEW", "MANUAL_REVIEW"),
    "in_progress": ("IN_PROGRESS",),
    "approved": ("APPROVED",),
    "exceptions": ("EXCEPTION",) + LOCKED,
    "rejected": ("REJECTED",),
}
PROPOSAL_FIELDS = ["proposed_transaction_type", "proposed_units", "proposed_unit_price", "proposed_amount", "analyst_status",
                   "final_status", "correction_reason"]
TRACKED = PROPOSAL_FIELDS + ["linked_history_id", "account_id"]


def untouched(change) -> bool:
    """Only proposals no person has acted on may be re-assessed."""
    return change.analyst_by is None


def _upsert(session, change, actor, *, status, fields, reasons, **identity):
    """Create or refresh one proposal. Re-running with unchanged inputs changes nothing."""
    if status == "NO_ACTION":
        if change is not None and untouched(change):
            session.delete(change)
        return "unchanged"
    values = {**fields, **identity, "final_status": status, "correction_reason": "; ".join(reasons)}
    if change is None:
        change = m.ProposedChange(**values)
        session.add(change)
        return "created"
    before = audit.snapshot(change, TRACKED)
    for key, value in values.items():
        setattr(change, key, value)
    session.flush()
    after = audit.snapshot(change, TRACKED)
    if before == after:
        return "unchanged"
    change.ai_explanation = None
    audit.record(session, actor, "PROPOSAL_REASSESSED", "proposal", change.id, before=before, after=after)
    return "updated"


def _history_mismatch(values, txn) -> list[str]:
    security = values["security"].id if values["security"] else None
    different = [name for name, a, b in (
        ("units", values["units"], txn.units), ("unit price", values["unit_price"], txn.unit_price),
        ("amount", values["amount"], txn.amount), ("security", security, txn.security_id)) if a != b]
    return [f"HISTORY_MISMATCH: upload differs from stored history in {', '.join(different)}"] if different else []


def run_batch(session, batch, actor, ctx=None) -> dict:
    """One proposal per uploaded row; no row is dropped. Safe to call again."""
    ctx = ctx or Context(session)
    rows = session.scalars(select(m.UploadedRow).where(m.UploadedRow.batch_id == batch.id)
                           .order_by(m.UploadedRow.source_row_number)).all()
    existing = {c.row_id: c for c in session.scalars(select(m.ProposedChange)
                                                     .where(m.ProposedChange.batch_id == batch.id))}
    earlier = {tuple(r) for r in session.execute(
        select(m.ProposedChange.account_id, m.ProposedChange.transaction_id).where(
            m.ProposedChange.batch_id < batch.id, m.ProposedChange.final_status.in_(LIVE)))}
    history = history_by_key(session)
    decided_history = {c.history_txn_id for c in session.scalars(select(m.ProposedChange).where(
        m.ProposedChange.history_txn_id.is_not(None))) if not untouched(c) and c.final_status != "REJECTED"}
    seen_ids: set[str] = set()
    summary = {k: 0 for k in ("total", "valid", "protected", "excluded", "zero_price", "zero_calculated_amount",
                              "reversed", "duplicate", "missing_data", "unmapped", "manual_review", "exception",
                              "linked_to_history")}

    for row in rows:
        values, problems = read_row(row, ctx.accounts, ctx.securities)
        raw, account = values["raw"], values["account"]
        txn_id = raw.get("transaction_id", "")
        repeated = bool(txn_id) and txn_id in seen_ids
        seen_ids.add(txn_id)
        change = existing.get(row.id)
        if change is not None and not untouched(change):
            continue
        outside = False
        if account is not None:
            if batch.account_id and account.id != batch.account_id:
                problems.append("OUTSIDE_SELECTED_ACCOUNT")
                outside = True
            elif account.person_id != batch.person_id or account.household_id != batch.household_id:
                problems.append("OUTSIDE_SELECTED_PERSON_OR_HOUSEHOLD")
                outside = True
            if raw.get("currency", "").strip() != account.currency:
                problems.append("CURRENCY_MISMATCH: row currency differs from account currency")
        if repeated:
            problems.append("DUPLICATE_TRANSACTION: repeated in this file")
        elif txn_id and account and (account.id, txn_id) in earlier:
            problems.append("DUPLICATE_TRANSACTION: already uploaded in an earlier batch")
        linked = history.get((account.id, txn_id)) if account and txn_id and not outside else None
        if linked is not None:
            problems += _history_mismatch(values, linked)
            if linked.id in decided_history:
                problems.append("ALREADY_PROPOSED_ON_HISTORY: a decision exists on the stored transaction")

        status, fields, reasons, codes = assess_upload(ctx, values, problems)
        summary["total"] += 1
        summary["protected"] += status == "PROTECTED"
        summary["excluded"] += status == "EXCLUDED"
        summary["zero_price"] += "ZERO_PRICE_TABLE_PRICE" in codes
        summary["zero_calculated_amount"] += "ZERO_CALCULATED_AMOUNT" in codes
        summary["reversed"] += "REVERSED_TRANSACTION" in codes
        summary["duplicate"] += any(r.startswith("DUPLICATE") for r in reasons)
        summary["missing_data"] += any(r.startswith(("MISSING", "INVALID", "UNKNOWN_ACCOUNT", "UNKNOWN_SECURITY"))
                                       for r in reasons)
        summary["unmapped"] += any(r.startswith("UNKNOWN_MAPPING") for r in reasons)
        summary["manual_review"] += status == "MANUAL_REVIEW"
        summary["exception"] += status == "EXCEPTION"
        summary["valid"] += status == "NEEDS_REVIEW"
        summary["linked_to_history"] += linked is not None

        row.processing_status = status
        row.exception_reason = "; ".join(reasons) if status != "NEEDS_REVIEW" else None
        _upsert(session, change, actor, status=status, fields=fields, reasons=reasons, row_id=row.id,
                batch_id=batch.id, transaction_id=txn_id, source_type=UPLOADED,
                account_id=account.id if account and not outside else None,
                linked_history_id=linked.id if linked else None)
        session.flush()

    if batch.processing_status != "PROCESSED":
        batch.total_rows = summary["total"]
        batch.valid_rows = summary["valid"]
        batch.protected_rows = summary["protected"]
        batch.excluded_rows = sum(1 for r in rows if r.processing_status in LOCKED[1:])
        batch.exception_rows = summary["exception"] + summary["manual_review"]
        batch.summary = summary
        batch.processing_status = "PROCESSED"
        audit.record(session, actor, "RULES_EXECUTED", "upload_batch", batch.id, after=summary)
    return summary


# ---- scope ---------------------------------------------------------------
def scope_accounts(session, household_id=None, person_id=None, account_id=None) -> list:
    query = select(m.Account)
    for column, value in ((m.Account.household_id, household_id), (m.Account.person_id, person_id),
                          (m.Account.id, account_id)):
        if value:
            query = query.where(column == value)
    return session.scalars(query).all()


def _history_in_scope(session, account_ids, security_id=None) -> list:
    query = select(m.Transaction).where(m.Transaction.account_id.in_(account_ids))
    if security_id:
        query = query.where(m.Transaction.security_id == security_id)
    return session.scalars(query.order_by(m.Transaction.id)).all()


def run_history(session, account_ids, actor, security_id=None, ctx=None) -> dict:
    """Assess stored transactions with the same engine. Idempotent: one proposal per history record."""
    ctx = ctx or Context(session)
    transactions = _history_in_scope(session, account_ids, security_id)
    existing = {c.history_txn_id: c for c in session.scalars(select(m.ProposedChange).where(
        m.ProposedChange.history_txn_id.in_([t.id for t in transactions])))}
    carried = set(session.scalars(select(m.ProposedChange.linked_history_id).where(
        m.ProposedChange.linked_history_id.is_not(None), m.ProposedChange.final_status != "REJECTED")))
    result = {"assessed": len(transactions), "created": 0, "updated": 0, "unchanged": 0, "kept_decisions": 0}
    seen: set = set()
    for txn in transactions:
        key = (txn.account_id, txn.transaction_id)
        duplicate = key in seen or normalize(txn.transaction_status) == "duplicate"
        seen.add(key)
        change = existing.get(txn.id)
        if change is not None and not untouched(change):
            result["kept_decisions"] += 1
            continue
        if txn.id in carried:
            status, reasons = "LINKED_TO_UPLOAD", ["LINKED_TO_UPLOAD: reconciled on the uploaded row"]
            fields = {**OUTCOME_FIELDS, "reference_transaction_ids": [], "calculation_detail": {}}
        else:
            status, fields, reasons, _ = assess_history(ctx, txn, duplicate=duplicate)
        result[_upsert(session, change, actor, status=status, fields=fields, reasons=reasons,
                       history_txn_id=txn.id, transaction_id=txn.transaction_id, source_type=HISTORY,
                       account_id=txn.account_id)] += 1
        session.flush()
    return result


SOURCES = ("BOTH", "UPLOADED", "HISTORY")


def scope_batches(session, account_ids, batch_id=None) -> list:
    """Upload batches that have proposals on these accounts (or the one batch asked for)."""
    batch_ids = set(session.scalars(select(m.ProposedChange.batch_id).where(
        m.ProposedChange.batch_id.is_not(None), m.ProposedChange.account_id.in_(account_ids))))
    if batch_id:
        if batch_id not in batch_ids:
            raise core.DomainError("that upload batch has no records in the selected scope")
        batch_ids = {batch_id}
    return [core.get(session, m.UploadBatch, i) for i in sorted(batch_ids)]


def run_scope(session, actor, *, household_id=None, person_id=None, account_id=None, security_id=None,
              batch_id=None, source="BOTH") -> dict:
    """Reconcile pending uploads and stored history for a household, person or account."""
    if source not in SOURCES:
        raise core.DomainError(f"source must be one of {', '.join(SOURCES)}")
    if not (household_id or person_id or account_id):
        raise core.DomainError("select a household, person or account")
    accounts = scope_accounts(session, household_id, person_id, account_id)
    if not accounts:
        raise core.NotFound("no accounts in that scope")
    ids = [a.id for a in accounts]
    ctx = Context(session)
    batches = scope_batches(session, ids, batch_id) if source != "HISTORY" else []
    for batch in batches:
        if batch.import_status == "NOT_GENERATED":
            run_batch(session, batch, actor, ctx)
    if source == "UPLOADED":
        result = {"assessed": 0, "created": 0, "updated": 0, "unchanged": 0, "kept_decisions": 0}
    else:
        result = run_history(session, ids, actor, security_id, ctx)
    result["upload_batches"] = len(batches)
    result["run_id"] = _record_run(session, actor, accounts, batches, security_id, source, result,
                                   person_id=person_id, account_id=account_id)
    audit.record(session, actor, "RECONCILIATION_RUN", "account_scope", ",".join(map(str, sorted(ids)))[:60],
                 after=result)
    return result


def _record_run(session, actor, accounts, batches, security_id, source, result, *, person_id, account_id) -> str:
    session.flush()
    ids = [a.id for a in accounts]
    changes = []
    if batches:
        changes += session.scalars(select(m.ProposedChange).where(
            m.ProposedChange.batch_id.in_([b.id for b in batches]),
            m.ProposedChange.account_id.in_(ids) | m.ProposedChange.account_id.is_(None))).all()
    if source != "UPLOADED":
        history = [t.id for t in _history_in_scope(session, ids, security_id)]
        changes += session.scalars(select(m.ProposedChange).where(
            m.ProposedChange.history_txn_id.in_(history))).all()
    if account_id:
        name = f"Account ••••{core.get(session, m.Account, account_id).account_number[-4:]}"
    elif person_id:
        name = core.get(session, m.Person, person_id).display_name
    else:
        name = core.get(session, m.Household, accounts[0].household_id).household_name
    parts = [name, {"BOTH": "uploads and history", "UPLOADED": "uploaded only", "HISTORY": "history only"}[source]]
    if len(batches) == 1:
        parts.append(batches[0].batch_id)
    if security_id:
        parts.append(core.get(session, m.Security, security_id).symbol)
    run = m.ReconciliationRun(
        run_id=core.next_code(session, m.ReconciliationRun, "RUN"), actor=actor,
        household_id=accounts[0].household_id, scope=" · ".join(parts), source=source,
        records_processed=len(changes), rule_matches=sum(bool(c.rule_id) for c in changes),
        exceptions=sum(c.final_status == "EXCEPTION" for c in changes), created_count=result["created"],
        updated_count=result["updated"], status="COMPLETED", change_ids=sorted(c.id for c in changes))
    session.add(run)
    session.flush()
    return run.run_id


# ---- reading -------------------------------------------------------------
def listing(session, batch_pk=None, statuses=None, *, household_id=None, person_id=None, account_id=None,
            security_id=None) -> list[dict]:
    look = Lookups(session)
    query = select(m.ProposedChange).order_by(m.ProposedChange.id)
    if batch_pk:
        query = query.where(m.ProposedChange.batch_id == batch_pk)
    if statuses:
        query = query.where(m.ProposedChange.final_status.in_(statuses))
    scoped = household_id or person_id or account_id
    ids = {a.id for a in scope_accounts(session, household_id, person_id, account_id)} if scoped else None
    security = look.securities.get(security_id) if security_id else None
    rows = {r.id: r for r in session.scalars(select(m.UploadedRow))}
    history = {t.id: t for t in session.scalars(select(m.Transaction))}
    result = []
    for change in session.scalars(query):
        if ids is not None:
            if change.account_id is None:  # unidentified or out-of-scope rows stay with their batch scope
                batch = look.batches[change.batch_id]
                if account_id or (household_id and batch.household_id != household_id) \
                        or (person_id and batch.person_id != person_id):
                    continue
            elif change.account_id not in ids:
                continue
        source = of_row(rows[change.row_id]) if change.row_id else of_history(history[change.history_txn_id], look)
        if security and source["security_id"] != security.security_id:
            continue
        result.append(view(change, source, look))
    return result


def unified(session, batch_pk=None, **scope) -> dict:
    """The combined dataset: proposals from both sources plus history not yet assessed, with counts."""
    rows = listing(session, batch_pk, **scope)
    look = Lookups(session)
    assessed = set(session.scalars(select(m.ProposedChange.history_txn_id)
                                   .where(m.ProposedChange.history_txn_id.is_not(None))))
    if not batch_pk and (scope.get("household_id") or scope.get("person_id") or scope.get("account_id")):
        accounts = scope_accounts(session, scope.get("household_id"), scope.get("person_id"), scope.get("account_id"))
        security = look.securities.get(scope.get("security_id"))
        for txn in _history_in_scope(session, [a.id for a in accounts], security.id if security else None):
            if txn.id not in assessed:
                rows.append({**of_history(txn, look), "id": -txn.id, "source_type": HISTORY,
                             "history_txn_id": txn.id, "final_status": "NOT_EVALUATED", "proposed_amount": None,
                             "linked_to_history": False, "correction_reason": "Not yet evaluated"})
    evidence = _evidence_ids(session, rows)
    for row in rows:
        row["reconciliation_status"] = row["final_status"]
        row["is_reference"] = row.get("history_txn_id") in evidence
    return {"rows": rows, "summary": _summary(rows)}


def _evidence_ids(session, rows) -> set:
    """History records used as price evidence by these proposals, or booked against a corporate action."""
    wanted: dict = {}
    for row in rows:
        for txn_id in row.get("reference_transaction_ids") or []:
            wanted.setdefault(txn_id, set()).add(row.get("effective_date"))
    return {t.id for t in session.scalars(select(m.Transaction))
            if t.corporate_action_id
            or (t.effective_date and t.effective_date.isoformat() in wanted.get(t.transaction_id, ()))}


def _summary(rows) -> dict:
    """Status counts are over unique (account, transaction ID); linked and duplicate records count once."""
    primary: dict = {}
    duplicates = 0
    for index, row in enumerate(rows):
        if row["final_status"] == "LINKED_TO_UPLOAD":
            continue
        if "DUPLICATE_TRANSACTION" in (row.get("correction_reason") or ""):
            duplicates += 1
            continue
        key = (row.get("account_number"), row.get("transaction_id") or f"row-{index}")
        primary.setdefault(key, row)
    unique = list(primary.values())

    def count(*states):
        return sum(r["final_status"] in states for r in unique)

    return {
        "existing_account_transactions": sum(r["source_type"] == HISTORY for r in rows),
        "uploaded_transactions": sum(r["source_type"] == UPLOADED for r in rows),
        "unique_transactions": len(unique),
        "eligible": sum(r["final_status"] not in INACTIVE + LOCKED + ("NOT_EVALUATED",) for r in unique),
        "reference_evidence": sum(bool(r.get("is_reference")) for r in rows),
        "requiring_review": count(*REVIEW),
        "protected_or_excluded": count(*LOCKED),
        "proposed_corrections": sum(r.get("proposed_amount") is not None for r in unique),
        "approved": count("APPROVED"), "rejected": count("REJECTED"),
        "unresolved_exceptions": count("EXCEPTION"),
        "no_action": count("NO_ACTION"), "not_evaluated": count("NOT_EVALUATED"),
        "duplicate_records": duplicates,
    }


def detail(session, change_id) -> dict:
    import json

    change = core.get(session, m.ProposedChange, change_id)
    look = Lookups(session)
    source = of_change(session, change, look)
    result = view(change, source, look)
    if change.row_id:
        result["source_row"] = json.loads(core.get(session, m.UploadedRow, change.row_id).raw_row_json)["source"]
    else:
        result["source_row"] = audit.snapshot(core.get(session, m.Transaction, change.history_txn_id))
    account = session.scalar(select(m.Account).where(m.Account.account_number == (source["account_number"] or "")))
    security = session.scalar(select(m.Security).where(m.Security.security_id == (source["security_id"] or "")))
    history = []
    if account and security and change.account_id == account.id:  # never another account's history
        history = session.scalars(select(m.Transaction).where(
            m.Transaction.account_id == account.id, m.Transaction.security_id == security.id)
            .order_by(m.Transaction.effective_date, m.Transaction.id)).all()
    result["history"] = core.history_view(session, history)
    rule = None
    if change.rule_id:
        rule = session.scalar(select(m.Rule).where(m.Rule.rule_code == change.rule_id,
                                                   m.Rule.version == change.rule_version))
    result["rule"] = audit.snapshot(rule) if rule else None
    result["approvals"] = [audit.snapshot(a) for a in session.scalars(select(m.ApprovalHistory).where(
        m.ApprovalHistory.entity_type == "proposal", m.ApprovalHistory.entity_id == change.id)
        .order_by(m.ApprovalHistory.id))]
    return result


# ---- workflow ------------------------------------------------------------
def _compute_override(session, change, source, transaction_type, unit_price, units=None):
    """Apply an analyst's type / price / units. Amount is always recomputed by the engine.

    Units are entered as a positive number; the sign follows the booking. Units equal to the booked units mean
    "no unit correction". The booked record is never changed: corrected units are exported as an adjustment line with the unit difference.
    """
    if transaction_type:
        allowed = {t["transaction_type"] for t in core.setting(session, "transaction_types", [])}
        if transaction_type not in allowed:
            raise core.DomainError(f"'{transaction_type}' is not a configured transaction type")
        change.proposed_transaction_type = transaction_type
    elif change.proposed_transaction_type is None and change.final_status == "NO_ACTION":
        change.proposed_transaction_type = source["original_transaction_type"]
    if unit_price in (None, "") and units in (None, ""):
        return
    try:
        booked = parse_decimal(source["original_units"])
        original_price = parse_decimal(source["original_unit_price"])
        original_amount = parse_decimal(source["original_amount"])
    except ValueError as exc:
        raise core.DomainError("source numbers are unreadable; investigate the source file") from exc
    if booked is None:
        raise core.DomainError("source units are missing")
    if units not in (None, ""):
        try:
            entered = parse_decimal(units)
        except (ValueError, TypeError) as exc:
            raise core.DomainError("units must be a decimal string") from exc
        if entered is None or entered <= 0:
            raise core.DomainError("enter units as a number greater than zero; the sign follows the booking")
        signed = -entered if booked < 0 else entered
        change.proposed_units = None if signed == booked else signed
    if unit_price not in (None, ""):
        try:
            price = parse_decimal(unit_price)
        except (ValueError, TypeError) as exc:
            raise core.DomainError("unit price must be a decimal string") from exc
        if price <= 0:
            raise core.DomainError("unit price must be greater than zero")
    else:
        price = change.proposed_unit_price if change.proposed_unit_price is not None else original_price
        if price is None or price <= 0:
            raise core.DomainError("enter a unit price greater than zero")
    result = calc.correct_existing(booked, original_price, original_amount, price,
                                   (source["currency"] or "").strip(), core.precision_map(session),
                                   core.rounding_mode(session), new_units=change.proposed_units)
    change.proposed_unit_price = price
    change.proposed_amount = result["proposed_amount"]
    change.price_difference = result["price_difference"]
    change.amount_difference = result["amount_difference"]
    change.calculation_method = "ANALYST_OVERRIDE"


def act(session, change_id, action, user, *, reason=None, transaction_type=None, unit_price=None,
        units=None) -> dict:
    """Workflow transitions. `user` is {username, roles}."""
    change = core.get(session, m.ProposedChange, change_id)
    look = Lookups(session)
    source = of_change(session, change, look)
    row = core.get(session, m.UploadedRow, change.row_id) if change.row_id else None
    actor, roles = user["username"], set(user["roles"])
    reason = (reason or "").strip() or None
    before = audit.snapshot(change, PROPOSAL_FIELDS)
    if action == "comment":  # recorded in history only; the proposal and who owns it do not change
        if "ANALYST" not in roles:
            raise core.Forbidden("ANALYST role required for 'comment'")
        if not reason:
            raise core.DomainError("enter a comment")
        audit.approval(session, "proposal", change.id, "ANALYST", "COMMENT", actor, reason)
        audit.record(session, actor, "PROPOSAL_COMMENT", "proposal", change.id, reason=reason)
        return view(change, source, look)
    if "ANALYST" not in roles:
        raise core.Forbidden("ANALYST role required")
    if change.final_status in LOCKED:
        raise core.Conflict(f"{change.final_status} rows are left untouched and cannot be actioned")
    if change.final_status == "LINKED_TO_UPLOAD":
        raise core.Conflict("this transaction is reconciled on its uploaded row")
    if change.final_status == "APPROVED":
        raise core.Conflict("approved proposals are final")
    if change.batch_id and core.get(session, m.UploadBatch, change.batch_id).import_status == "IMPORTED":
        raise core.Conflict("batch already imported")

    if action in ("accept", "approve", "edit_accept"):
        if action == "edit_accept":
            _compute_override(session, change, source, transaction_type, unit_price, units)
        if change.proposed_transaction_type is None or change.proposed_unit_price is None \
                or change.proposed_amount is None:
            raise core.Conflict("type, price and amount must all be proposed before acceptance")
        if "DUPLICATE_TRANSACTION" in (change.correction_reason or ""):
            raise core.Conflict("duplicate transactions cannot be accepted; reject them")
        if any(code in (change.correction_reason or "") for code in SOURCE_BLOCKERS):
            raise core.Conflict("source data or corporate-action problems cannot be overridden: reject, or fix at source")
        if session.scalar(select(m.ProposedChange.id).where(
                m.ProposedChange.transaction_id == change.transaction_id, m.ProposedChange.id != change.id,
                m.ProposedChange.account_id == change.account_id,
                m.ProposedChange.final_status == "APPROVED").limit(1)):
            raise core.Conflict("this transaction ID is already pending or approved on another row")
        if change.final_status in ("EXCEPTION", "MANUAL_REVIEW") and not reason:
            raise core.DomainError("a reason is required to accept an exception or manual-review item")
        change.analyst_status = "ACCEPTED"
        change.final_status = "APPROVED"
        change.approved_transaction_type = change.proposed_transaction_type
        change.approved_units = change.proposed_units
        change.approved_unit_price = change.proposed_unit_price
        change.approved_amount = change.proposed_amount
        change.analyst_by, change.analyst_comment = actor, reason
        audit.approval(session, "proposal", change.id, "ANALYST", "APPROVED", actor, reason)
    else:
        if action == "edit":
            if not reason:
                raise core.DomainError("a reason is required for manual overrides")
            _compute_override(session, change, source, transaction_type, unit_price, units)
            change.analyst_status, change.final_status = "EDITED", "IN_PROGRESS"
        elif action in ("reject", "request_evidence", "investigate"):
            if not reason:
                raise core.DomainError("a reason is required")
            change.analyst_status = {"reject": "REJECTED", "request_evidence": "EVIDENCE_REQUESTED",
                                     "investigate": "INVESTIGATING"}[action]
            change.final_status = "REJECTED" if action == "reject" else "IN_PROGRESS"
        else:
            raise core.DomainError(f"unknown action '{action}'")
        change.analyst_by, change.analyst_comment = actor, reason
        audit.approval(session, "proposal", change.id, "ANALYST", change.analyst_status, actor, reason)

    session.flush()
    if row is not None:
        row.processing_status = change.final_status
        batch = core.get(session, m.UploadBatch, change.batch_id)
        batch.approved_rows = session.query(m.ProposedChange).filter_by(batch_id=batch.id,
                                                                        final_status="APPROVED").count()
    audit.record(session, actor, f"PROPOSAL_{action.upper()}", "proposal", change.id,
                 before=before, after=audit.snapshot(change, PROPOSAL_FIELDS), reason=reason)
    return view(change, source, look)
