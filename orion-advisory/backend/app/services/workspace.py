"""Read models for the client workspace: clients, overview, review queue and transaction records."""
from collections import Counter

from sqlalchemy import func, select

from ..ai import costs
from ..audit.service import jsonable, snapshot
from ..imports import service as imports
from ..models import entities as m
from ..reconciliation import service as reconciliation
from ..reconciliation.assess import Context, assess_history
from ..reconciliation.sources import Lookups, of_history, of_row, view
from ..repositories import core
from . import scenarios as sc

AWAITING = ("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS", "EXCEPTION")
ANALYST_QUEUE = ("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS")


def mask(account_number) -> str | None:
    return f"••••{account_number[-4:]}" if account_number else None


def _household_changes(session) -> dict:
    """household pk -> proposals. Unidentified uploaded rows stay with their batch's household."""
    accounts = core.lookup(session, m.Account)
    batches = core.lookup(session, m.UploadBatch)
    grouped: dict = {}
    for change in session.scalars(select(m.ProposedChange)):
        key = accounts[change.account_id].household_id if change.account_id else batches[change.batch_id].household_id
        grouped.setdefault(key, []).append(change)
    return grouped


def clients(session) -> list[dict]:
    accounts = session.scalars(select(m.Account)).all()
    persons = session.scalars(select(m.Person)).all()
    changes = _household_changes(session)
    account_household = {a.id: a.household_id for a in accounts}
    totals = dict(session.execute(select(m.Transaction.household_id, func.count()).group_by(
        m.Transaction.household_id)).all())
    other_pending: Counter = Counter()
    for model, column in ((m.ProposedNewTransaction, "approval_status"), (m.OffsetRecord, "approval_status")):
        for row in session.scalars(select(model).where(getattr(model, column) == "PENDING_ANALYST")):
            other_pending[account_household[row.account_id]] += 1
    result = []
    for household in session.scalars(select(m.Household).order_by(m.Household.id)):
        mine = changes.get(household.id, [])
        run = session.scalar(select(m.ReconciliationRun).where(m.ReconciliationRun.household_id == household.id)
                             .order_by(m.ReconciliationRun.id.desc()).limit(1))
        upload = session.scalar(select(m.UploadBatch).where(m.UploadBatch.household_id == household.id)
                                .order_by(m.UploadBatch.id.desc()).limit(1))
        decided = [c.updated_at for c in mine if c.analyst_by]
        activity = [d for d in ([run and run.created_at, upload and upload.created_at] + decided) if d]
        uploaded_rows = sum(c.row_id is not None for c in mine)
        result.append(jsonable({
            "id": household.id, "household_id": household.household_id, "household_name": household.household_name,
            "region": household.region, "persons": sum(p.household_id == household.id for p in persons),
            "accounts": sum(a.household_id == household.id for a in accounts),
            "total_transactions": totals.get(household.id, 0) + uploaded_rows,
            "uploaded_awaiting": sum(c.row_id is not None and c.final_status in AWAITING for c in mine),
            "history_requiring_investigation": sum(c.history_txn_id is not None and c.final_status in AWAITING
                                                   for c in mine),
            "pending_analyst_decisions": sum(c.final_status == "PENDING_ANALYST" for c in mine) + other_pending[household.id],
            "open_exceptions": sum(c.final_status == "EXCEPTION" for c in mine),
            "last_run": run and run.created_at, "last_activity": max(activity) if activity else None,
        }))
    return result


def _scope_changes(session, household_id, person_id=None, account_id=None) -> list:
    ids = {a.id for a in reconciliation.scope_accounts(session, household_id, person_id, account_id)}
    result = []
    for change in _household_changes(session).get(household_id, []):
        if change.account_id in ids:
            result.append(change)
        elif change.account_id is None and not account_id:
            if not person_id or core.get(session, m.UploadBatch, change.batch_id).person_id == person_id:
                result.append(change)
    return result


def _runs(session, household_id) -> list[dict]:
    investigated: dict = {}
    for change_id, status in session.execute(select(m.AiConversation.change_id, m.AiConversation.source)).all():
        investigated.setdefault(change_id, set()).add(status)
    runs = session.scalars(select(m.ReconciliationRun).where(m.ReconciliationRun.household_id == household_id)
                           .order_by(m.ReconciliationRun.id.desc()).limit(10))
    return [{**snapshot(r), "ai_investigations": sum("AI" in investigated.get(i, ()) for i in r.change_ids or [])}
            for r in runs]


def ai_performance(session) -> dict:
    rows = session.scalars(select(m.AiLog).where(m.AiLog.mode == "bedrock").order_by(m.AiLog.id)).all()
    done = [r for r in rows if not r.error_status]
    latencies = [r.latency_ms for r in done if r.latency_ms is not None]
    usage = costs.recorded_usage(session)
    return jsonable({
        "completed": len(done), "failed": len(rows) - len(done),
        "last_success": done[-1].created_at if done else None,
        "average_latency_ms": sum(latencies) // len(latencies) if latencies else None,
        "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
        "estimated_cost": usage["estimated_cost"], "pricing_configured": usage["pricing_configured"],
        "guardrail_outcomes": dict(Counter(r.guardrail_outcome or "NOT_RUN" for r in rows)),
    })


def overview(session, household_id, person_id=None, account_id=None) -> dict:
    household = core.get(session, m.Household, household_id)
    accounts = reconciliation.scope_accounts(session, household_id, person_id, account_id)
    ids = [a.id for a in accounts]
    changes = _scope_changes(session, household_id, person_id, account_id)
    investigated = set(session.scalars(select(m.AiConversation.change_id).where(m.AiConversation.source == "AI")))
    exported = set()
    for item in session.scalars(select(m.ImportBatch).where(m.ImportBatch.import_status.in_(imports.ACTIVE))):
        exported.update(item.change_ids or [])
    count = lambda *states: sum(c.final_status in states for c in changes)
    pending_other = sum(
        session.scalar(select(func.count()).select_from(model).where(
            model.account_id.in_(ids), model.approval_status == "PENDING_ANALYST"))
        for model in (m.ProposedNewTransaction, m.OffsetRecord))
    awaiting = [c for c in changes if c.final_status in ANALYST_QUEUE and c.proposed_transaction_type]
    return {
        "household": snapshot(household),
        "metrics": {
            "existing_transactions": session.scalar(select(func.count()).select_from(m.Transaction)
                                                    .where(m.Transaction.account_id.in_(ids))),
            "uploaded_transactions": sum(c.row_id is not None for c in changes),
            "requiring_review": count(*AWAITING),
            "awaiting_analyst": len(awaiting),
            "awaiting_analyst_with_ai": sum(c.id in investigated for c in awaiting),
            "pending_analyst_decisions": count("PENDING_ANALYST") + pending_other,
            "approved": count("APPROVED"),
            "open_exceptions": count("EXCEPTION"),
            "exception_reasons": sum(len([p for p in (c.correction_reason or "").split(";") if p.strip()])
                                     for c in changes if c.final_status == "EXCEPTION"),
            "import_ready": sum(c.final_status == "APPROVED" and c.id not in exported for c in changes),
        },
        "runs": _runs(session, household_id),
        "ai": ai_performance(session),
    }


def preflight(session, *, household_id=None, person_id=None, account_id=None, security_id=None,
              batch_id=None, source="BOTH") -> dict:
    """What a run would load, and anything that would stop it. Writes nothing."""
    if source not in reconciliation.SOURCES:
        raise core.DomainError("unknown source")
    if not (household_id or person_id or account_id):
        raise core.DomainError("select a household, person or account")
    accounts = reconciliation.scope_accounts(session, household_id, person_id, account_id)
    if not accounts:
        raise core.NotFound("no accounts in that scope")
    ids = [a.id for a in accounts]
    batches = reconciliation.scope_batches(session, ids, batch_id) if source != "HISTORY" else []
    history = []
    if source != "UPLOADED":
        query = select(m.Transaction).where(m.Transaction.account_id.in_(ids))
        if security_id:
            query = query.where(m.Transaction.security_id == security_id)
        history = session.scalars(query).all()
    keys = Counter((t.account_id, t.transaction_id) for t in history)
    uploaded = session.scalars(select(m.ProposedChange).where(
        m.ProposedChange.batch_id.in_([b.id for b in batches]),
        m.ProposedChange.account_id.in_(ids) | m.ProposedChange.account_id.is_(None))).all() if batches else []
    securities = {t.security_id for t in history if t.security_id}
    checks = [
        ("Scope", f"{len(accounts)} account(s)", True),
        ("Account history", f"{len(history)} record(s)", True),
        ("Pending uploads", f"{len(uploaded)} row(s) in {len(batches)} batch(es)", True),
        ("Duplicate records", f"{sum(n - 1 for n in keys.values() if n > 1)} in history, "
         f"{sum('DUPLICATE_TRANSACTION' in (c.correction_reason or '') for c in uploaded)} in uploads", True),
        ("Approved rules", f"{len(core.active_rules(session))} active", bool(core.active_rules(session))),
        ("Securities and prices", f"{len(securities)} securities, " + str(session.scalar(
            select(func.count()).select_from(m.PriceReference).where(m.PriceReference.approval_status == "APPROVED")))
         + " approved prices", True),
    ]
    return {"checks": [{"check": c, "detail": d, "ok": ok} for c, d, ok in checks],
            "records": len(history) + len(uploaded),
            "ready": all(ok for _, _, ok in checks) and bool(history or uploaded)}


def queue(session, household_id=None, person_id=None, account_id=None) -> list[dict]:
    """Proposals with their scenario and latest AI state."""
    rows = reconciliation.listing(session, household_id=household_id, person_id=person_id, account_id=account_id)
    ctx = sc.Context(session)
    rules = {(r.rule_code, r.version): r.rule_name for r in session.scalars(select(m.Rule))}
    latest: dict = {}
    for record in session.scalars(select(m.AiConversation).order_by(m.AiConversation.id)):
        latest[record.change_id] = record
    run_ids: dict = {}
    for run in session.scalars(select(m.ReconciliationRun).order_by(m.ReconciliationRun.id)):
        for change_id in run.change_ids or []:
            run_ids.setdefault(change_id, []).append(run.run_id)
    for row in rows:
        record = latest.get(row["id"])
        found = sc.detect(ctx, row)
        row.update(
            account_masked=mask(row.get("account_number")), rule_name=rules.get((row["rule_id"], row["rule_version"])),
            scenarios=found, scenario=found[0], run_ids=run_ids.get(row["id"], []),
            ai_status=None if record is None else "INVESTIGATED" if record.source == "AI" else "UNAVAILABLE",
            ai_confidence=record.response.get("confidence") if record is not None and record.source == "AI" else None)
    return rows


def records(session, household_id=None) -> list[dict]:
    """Stored history and uploaded rows as one list of source transactions."""
    look = Lookups(session)
    statuses = {}
    for change in session.scalars(select(m.ProposedChange)):
        statuses[("H", change.history_txn_id) if change.history_txn_id else ("U", change.row_id)] = change
    by_number = {a.account_number: a for a in look.accounts.values()}
    symbols = {s.security_id: s.symbol for s in look.securities.values()}
    result = []

    assessment = Context(session)

    def add(kind, ident, source, account, transaction_status, change, household, assessed_status=None,
            assessed_reason=None):
        if household_id and household != household_id:
            return
        status = change.final_status if change else (assessed_status or "NOT_EVALUATED")
        reversed_ = (transaction_status or "").casefold() == "reversed" or status == "SKIPPED_REVERSED"
        result.append({
            "key": f"{kind}-{ident}", "source_type": "HISTORY" if kind == "H" else "UPLOADED",
            "date": source["effective_date"] or source["transaction_date"], "transaction_id": source["transaction_id"],
            "account_number": account.account_number if account else source["account_number"],
            "account_name": account.account_name if account else None,
            "account_masked": mask(source["account_number"]),
            "account_id": account.id if account else None, "person_id": account.person_id if account else None,
            "household_id": household, "description": source["original_description"],
            "symbol": source["symbol"] or symbols.get(source["security_id"]), "security_id": source["security_id"],
            "transaction_type": source["original_transaction_type"], "amount": source["original_amount"],
            "units": source["original_units"], "unit_price": source["original_unit_price"],
            "currency": source["currency"], "custodian": source["custodian"] or (account.custodian if account else None),
            "status": status, "transaction_status": transaction_status, "notes": source["original_notes"],
            "excluded": "Reversed" if reversed_ else
            "Excluded" if status in ("PROTECTED", "EXCLUDED", "ZERO_VALUE") else None,
            "change_id": change.id if change else None,
            "proposed_transaction_type": change.proposed_transaction_type if change else None,
            "proposed_unit_price": change.proposed_unit_price if change else None,
            "proposed_amount": change.proposed_amount if change else None,
            "reason": (change.correction_reason or ("No change required" if status == "NO_ACTION" else "Needs investigation"))
            if change else (assessed_reason or ("No change required" if status == "NO_ACTION" else "Needs investigation"))})

    seen_history = set()
    for txn in session.scalars(select(m.Transaction).order_by(m.Transaction.id)):
        source = of_history(txn, look)
        change = statuses.get(("H", txn.id))
        key = (txn.account_id, txn.transaction_id)
        duplicate = key in seen_history or (txn.transaction_status or "").casefold() == "duplicate"
        seen_history.add(key)
        outcome = assess_history(assessment, txn, duplicate=duplicate) if change is None else None
        add("H", txn.id, source, look.accounts.get(txn.account_id), txn.transaction_status, change,
            txn.household_id, outcome[0] if outcome else None,
            "; ".join(outcome[2]) if outcome else None)
    from ..reconciliation.sources import raw_values

    for row in session.scalars(select(m.UploadedRow)):
        source = of_row(row)
        account = by_number.get((source["account_number"] or "").strip())
        batch = look.batches[row.batch_id]
        change = statuses.get(("U", row.id))
        if account is not None and account.household_id != batch.household_id:
            account = None
        add("U", row.id, source, account, row.processing_status or raw_values(row).get("transaction_status"),
            change, batch.household_id, row.processing_status,
            row.exception_reason or ("No change required" if row.processing_status == "NO_ACTION" else None))
    return sorted(result, key=lambda r: (r["date"] or "", r["key"]), reverse=True)


def record_detail(session, key: str) -> dict:
    everything = records(session)
    record = next((r for r in everything if r["key"] == key), None)
    if record is None:
        raise core.NotFound("unknown transaction")
    related = [r for r in everything if r["key"] != key and record["account_id"] and
               r["account_id"] == record["account_id"] and r["security_id"] == record["security_id"]]
    proposals = []
    if record["change_id"]:
        change = core.get(session, m.ProposedChange, record["change_id"])
        look = Lookups(session)
        proposals = [view(change, reconciliation.of_change(session, change, look), look)]
    return {"record": record, "related": related, "proposals": proposals}
