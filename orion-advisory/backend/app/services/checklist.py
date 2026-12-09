"""Batch checklist. Automatic items are derived from data; a person can annotate or complete the rest."""
from sqlalchemy import select

from ..audit import service as audit
from ..models import entities as m
from ..models.db import now
from ..repositories import core

ITEMS = [
    ("SOURCE_UPLOADED", "INTAKE", "Source file uploaded"),
    ("SCOPE_CONFIRMED", "INTAKE", "Household/person/account confirmed"),
    ("MAPPING_COMPLETED", "INTAKE", "Column mapping completed"),
    ("DUPLICATE_CHECKED", "INTAKE", "Duplicate upload checked"),
    ("PROTECTED_IDENTIFIED", "PRECHECK", "Protected records identified"),
    ("ZERO_PRICE_IDENTIFIED", "PRECHECK", "Zero Price Table Price identified"),
    ("ZERO_AMOUNT_IDENTIFIED", "PRECHECK", "Zero Calculated Amount Price Table identified"),
    ("REVERSED_SKIPPED", "PRECHECK", "Reversed transactions skipped"),
    ("PAYDOWNS_UNTOUCHED", "PRECHECK", "Paydowns left untouched"),
    ("LIQUIDATIONS_UNTOUCHED", "PRECHECK", "Liquidations left untouched"),
    ("BUY_MAPPINGS", "RULES", "Buy mappings applied"),
    ("SELL_MAPPINGS", "RULES", "Sell mappings applied"),
    ("UNKNOWN_REVIEWED", "RULES", "Unknown mappings reviewed"),
    ("PRICE_REFERENCES", "FINANCIAL", "Price references validated"),
    ("AMOUNTS_VALIDATED", "FINANCIAL", "Calculated amounts validated"),
    ("EXISTING_REVIEWED", "REVIEW", "Existing changes reviewed"),
    ("HISTORY_REVIEWED", "REVIEW", "Existing account history reconciled"),
    ("NEW_REVIEWED", "REVIEW", "New transactions reviewed"),
    ("CORPORATE_REVIEWED", "REVIEW", "Corporate actions reviewed"),
    ("FRACTIONAL_REVIEWED", "REVIEW", "Fractional shares reviewed"),
    ("OFFSETS_REVIEWED", "REVIEW", "Offsets reviewed"),
    ("ANALYST_COMPLETED", "APPROVAL", "Analyst decisions completed"),
    ("IMPORT_VALIDATED", "IMPORT", "Custom import validated"),
    ("EXPORT_GENERATED", "IMPORT", "Export generated"),
    ("DOWNSTREAM_RECORDED", "IMPORT", "Downstream import status recorded"),
]


def _computed(session, batch) -> dict:
    """code -> (status, detail). Status is COMPLETE, PENDING or NOT_APPLICABLE."""
    changes = session.scalars(select(m.ProposedChange).where(m.ProposedChange.batch_id == batch.id)).all()
    reason = [c.correction_reason or "" for c in changes]
    statuses = [c.final_status for c in changes]
    open_states = ("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS", "EXCEPTION")

    def count(code):
        return sum(code in r for r in reason)

    def done(flag, detail=None):
        return ("COMPLETE" if flag else "PENDING"), detail

    def still_open(code):
        return sum(1 for c in changes if code in (c.correction_reason or "") and c.final_status in open_states)

    imports = session.scalars(select(m.ImportBatch).where(m.ImportBatch.source_batch_id == batch.id)).all()
    live = [i for i in imports if i.import_status != "REJECTED"]
    new_open = session.query(m.ProposedNewTransaction).filter_by(approval_status="PENDING_ANALYST").count()
    offsets_open = session.query(m.OffsetRecord).filter_by(approval_status="PENDING_ANALYST").count()
    events_open = session.query(m.CorporateAction).filter(
        m.CorporateAction.approval_status == "PENDING_ANALYST").count()
    unresolved = sum(s in open_states for s in statuses)
    decided = statuses.count("APPROVED") + statuses.count("REJECTED")

    result = {code: done(True) for code in ("SOURCE_UPLOADED", "SCOPE_CONFIRMED", "MAPPING_COMPLETED",
                                            "DUPLICATE_CHECKED", "BUY_MAPPINGS", "SELL_MAPPINGS")}
    for code, rule in (("PROTECTED_IDENTIFIED", "PROTECT_LIVE_DOWNLOADING"),
                       ("ZERO_PRICE_IDENTIFIED", "ZERO_PRICE_TABLE_PRICE"),
                       ("ZERO_AMOUNT_IDENTIFIED", "ZERO_CALCULATED_AMOUNT"),
                       ("REVERSED_SKIPPED", "REVERSED_TRANSACTION"), ("PAYDOWNS_UNTOUCHED", "IGNORE_PAYDOWN"),
                       ("LIQUIDATIONS_UNTOUCHED", "LEAVE_LIQUIDATION")):
        result[code] = done(True, f"{count(rule)} row(s)")
    result["UNKNOWN_REVIEWED"] = done(not still_open("UNKNOWN_MAPPING"), f"{still_open('UNKNOWN_MAPPING')} open")
    result["PRICE_REFERENCES"] = done(not still_open("MISSING_REFERENCE_PRICE"),
                                      f"{still_open('MISSING_REFERENCE_PRICE')} open")
    result["AMOUNTS_VALIDATED"] = done(not still_open("CALCULATED_AMOUNT"), f"{still_open('CALCULATED_AMOUNT')} open")
    result["EXISTING_REVIEWED"] = done(not unresolved, f"{unresolved} unresolved")
    accounts = {c.account_id for c in changes if c.account_id}
    history_open = session.query(m.ProposedChange).filter(
        m.ProposedChange.history_txn_id.is_not(None), m.ProposedChange.account_id.in_(accounts),
        m.ProposedChange.final_status.in_(open_states + ("PENDING_ANALYST",))).count()
    result["HISTORY_REVIEWED"] = done(not history_open, f"{history_open} open on the batch accounts")
    result["NEW_REVIEWED"] = done(not new_open, f"{new_open} open (all events)")
    result["CORPORATE_REVIEWED"] = done(not events_open, f"{events_open} event(s) open")
    result["FRACTIONAL_REVIEWED"] = ("PENDING", "manual confirmation required")
    result["OFFSETS_REVIEWED"] = done(not offsets_open, f"{offsets_open} pending (all accounts)")
    result["ANALYST_COMPLETED"] = done(not unresolved, f"{unresolved} unresolved")
    result["IMPORT_VALIDATED"] = done(bool(live))
    result["EXPORT_GENERATED"] = done(bool(live))
    result["DOWNSTREAM_RECORDED"] = done(any(i.import_status in ("IMPORTED", "FAILED") for i in imports))
    return result


def create_for_batch(session, batch, actor) -> None:
    for code, category, text in ITEMS:
        session.add(m.ChecklistItem(batch_id=batch.id, checklist_code=code, checklist_category=category,
                                    checklist_description=text, processing_status="PENDING", assigned_to=actor))
    rows = session.scalars(select(m.UploadedRow).where(m.UploadedRow.batch_id == batch.id,
                                                       m.UploadedRow.exception_reason.is_not(None))
                           .order_by(m.UploadedRow.source_row_number))
    for row in rows:
        session.add(m.ChecklistItem(
            batch_id=batch.id, transaction_id=row.original_transaction_id, checklist_code="ROW_EXCEPTION",
            checklist_category="ROW", checklist_description=f"Row {row.source_row_number}: {row.processing_status}",
            processing_status="PENDING", exception_reason=row.exception_reason, assigned_to=actor))
    session.flush()
    refresh(session, batch)


def refresh(session, batch) -> list:
    computed = _computed(session, batch)
    items = session.scalars(select(m.ChecklistItem).where(m.ChecklistItem.batch_id == batch.id)
                            .order_by(m.ChecklistItem.id)).all()
    # Remove items left by older checklist versions so a deployed database can
    # follow the current Analyst-only checklist without requiring a data reset.
    for item in items:
        if item.checklist_code not in computed and item.checklist_code != "ROW_EXCEPTION":
            session.delete(item)
    session.flush()
    items = [item for item in items if item.checklist_code in computed or item.checklist_code == "ROW_EXCEPTION"]
    changes = {c.transaction_id: c.final_status for c in session.scalars(
        select(m.ProposedChange).where(m.ProposedChange.batch_id == batch.id).order_by(m.ProposedChange.id.desc()))}
    for item in items:
        if item.checklist_code == "ROW_EXCEPTION":
            status = changes.get(item.transaction_id)
            closed = status in ("APPROVED", "REJECTED", "PROTECTED", "EXCLUDED", "ZERO_VALUE", "SKIPPED_REVERSED")
            target, detail = ("COMPLETE" if closed else "PENDING"), item.comment
        elif item.checklist_code == "FRACTIONAL_REVIEWED" and item.resolved_by:
            continue
        else:
            target, detail = computed[item.checklist_code]
            if item.comment is None:  # never overwrite what a person recorded
                item.evidence = detail
        if target != item.processing_status:
            item.processing_status = target
            item.resolved_by = "system" if target == "COMPLETE" else None
            item.resolved_at = now() if target == "COMPLETE" else None
    session.flush()
    return items


def annotate(session, item_id, actor, *, comment, evidence=None, complete=False):
    item = core.get(session, m.ChecklistItem, item_id)
    before = audit.snapshot(item)
    if not (comment or "").strip():
        raise core.DomainError("a comment is required")
    item.comment = comment.strip()
    if evidence:
        item.evidence = evidence
    if complete:
        if item.checklist_code != "FRACTIONAL_REVIEWED":
            raise core.Conflict("this item is derived from data and completes automatically")
        if not (evidence or "").strip():
            raise core.DomainError("evidence is required to complete a manual item")
        item.processing_status, item.resolved_by, item.resolved_at = "COMPLETE", actor, now()
    session.flush()
    audit.record(session, actor, "CHECKLIST_UPDATED", "checklist", item.id, before=before,
                 after=audit.snapshot(item), reason=comment)
    return item
