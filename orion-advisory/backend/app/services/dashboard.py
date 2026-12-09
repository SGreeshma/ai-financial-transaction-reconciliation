from collections import Counter

from sqlalchemy import func, select

from ..ai import costs
from ..audit.service import snapshot
from ..models import entities as m
from ..offsets import service as offsets


def build(session) -> dict:
    statuses = dict(session.execute(select(m.ProposedChange.final_status, func.count())
                                    .group_by(m.ProposedChange.final_status)).all())
    total = lambda *keys: sum(statuses.get(k, 0) for k in keys)
    count = lambda model, *where: session.scalar(select(func.count()).select_from(model).where(*where))

    trends: Counter = Counter()
    for text in session.scalars(select(m.UploadedRow.exception_reason).where(m.UploadedRow.exception_reason.is_not(None))):
        trends.update({part.split(":")[0].strip() for part in text.split(";") if part.strip()})

    mappings = set(session.scalars(select(m.Rule.rule_code).where(m.Rule.rule_category == "MAPPING")))
    for code in mappings:  # a matched mapping is context, not an exception
        trends.pop(code, None)

    approved = session.scalars(select(m.ProposedChange).where(m.ProposedChange.final_status == "APPROVED")).all()
    exported = set()
    for item in session.scalars(select(m.ImportBatch).where(
            m.ImportBatch.import_status.in_(["GENERATED", "APPROVED", "IMPORTED"]))):
        exported.update(item.change_ids or [])
    open_balances = sum(1 for g in offsets.groups(session) if g["residual"].strip("-0."))
    usage = costs.recorded_usage(session)
    average = session.scalar(select(func.avg(m.UploadBatch.processing_ms)))

    return {
        "synthetic_data": True,
        "metrics": {
            "total_transactions": count(m.Transaction),
            "uploaded_rows": count(m.UploadedRow),
            "total_batches": count(m.UploadBatch),
            "pending_reviews": total("NEEDS_REVIEW", "MANUAL_REVIEW", "IN_PROGRESS"),
            "protected": total("PROTECTED"),
            "excluded": total("EXCLUDED", "ZERO_VALUE", "SKIPPED_REVERSED"),
            "exceptions": total("EXCEPTION"),
            "pending_analyst": total("PENDING_ANALYST")
            + count(m.ProposedNewTransaction, m.ProposedNewTransaction.approval_status == "PENDING_ANALYST")
            + count(m.OffsetRecord, m.OffsetRecord.approval_status == "PENDING_ANALYST"),
            "approved": total("APPROVED"),
            "existing_changes": count(m.ProposedChange, m.ProposedChange.proposed_amount.is_not(None)),
            "new_transactions": count(m.ProposedNewTransaction),
            "corporate_action_cases": count(m.CorporateAction),
            "outstanding_balances": open_balances,
            "import_ready": sum(1 for c in approved if c.id not in exported),
            "failed_imports": count(m.ImportBatch, m.ImportBatch.import_status == "FAILED"),
        },
        "recent_uploads": [snapshot(b, ["id", "batch_id", "file_name", "created_at", "total_rows", "valid_rows",
                                        "exception_rows", "approved_rows", "import_status"])
                           for b in session.scalars(select(m.UploadBatch).order_by(m.UploadBatch.id.desc()).limit(5))],
        "recent_activity": [snapshot(a, ["id", "actor", "action", "entity_type", "entity_id", "created_at"])
                            for a in session.scalars(select(m.AuditLog).order_by(m.AuditLog.id.desc()).limit(10))],
        "progress": statuses,
        "exception_trends": [{"code": c, "count": n} for c, n in trends.most_common(10)],
        "ai_usage": usage,
        "average_processing_ms": None if average is None else int(average),
    }
