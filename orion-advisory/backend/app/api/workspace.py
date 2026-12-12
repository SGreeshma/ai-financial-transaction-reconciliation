"""Client workspace, review queue, transactions, AI investigation, audit events and files."""
import io

from fastapi import APIRouter
from fastapi.responses import Response
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import health, investigation
from ..audit import service as audit
from ..configuration import settings
from ..imports import service as imports
from ..models import entities as m
from ..repositories import core
from ..schemas import requests as rq
from ..security import auth
from ..services import accepted, checklist, stats, workspace
from ..uploads import service as uploads
from .deps import Db, User, require

router = APIRouter()
DEFAULT_DEMO_PASSWORD = "ReconcileDemo!2026"


@router.get("/auth/demo")
def demo_accounts(session: Session = Db):
    """Sign-in help for development. A password the operator chose themselves is never returned."""
    if not settings.is_development():
        return {"accounts": [], "password": None}
    analyst = session.scalar(select(m.User).where(m.User.username == "analyst", m.User.active.is_(True)))
    password = settings.env("RECONCILIATION_DEV_PASSWORD", DEFAULT_DEMO_PASSWORD)
    return {"analyst": analyst is not None, "password": password if password == DEFAULT_DEMO_PASSWORD else None}


# ---- workspace -------------------------------------------------------------
@router.get("/clients")
def clients(session: Session = Db, user: dict = User):
    return workspace.clients(session)


@router.get("/overview")
def overview(household_id: int, person_id: int | None = None, account_id: int | None = None,
             session: Session = Db, user: dict = User):
    return workspace.overview(session, household_id, person_id, account_id)


@router.post("/reconciliation/preflight")
def preflight(body: rq.RunScope, session: Session = Db, user: dict = require("ANALYST")):
    return workspace.preflight(session, **body.model_dump())


@router.get("/queue")
def queue(household_id: int | None = None, person_id: int | None = None, account_id: int | None = None,
          session: Session = Db, user: dict = User):
    return workspace.queue(session, household_id, person_id, account_id)


@router.post("/stats/analyze")
def analyze_stats(household_id: int | None = None, person_id: int | None = None,
                  account_id: int | None = None, session: Session = Db,
                  user: dict = require("ANALYST")):
    return stats.analyze(session, user["username"], household_id=household_id,
                         person_id=person_id, account_id=account_id)


@router.get("/accepted")
def accepted_transactions(household_id: int | None = None, person_id: int | None = None,
                          account_id: int | None = None, session: Session = Db, user: dict = User):
    return accepted.accepted(session, household_id, person_id, account_id)


@router.get("/records")
def records(household_id: int | None = None, session: Session = Db, user: dict = User):
    return workspace.records(session, household_id)


@router.get("/records/{key}")
def record(key: str, session: Session = Db, user: dict = User):
    return workspace.record_detail(session, key)


# ---- AI --------------------------------------------------------------------
@router.get("/ai/health")
def ai_health(session: Session = Db, user: dict = User):
    return health.check(session, user["username"])


@router.post("/ai/test")
@router.post("/ai/test-connection")
def ai_test(session: Session = Db, user: dict = User):
    result = health.check(session, user["username"], force=True)
    audit.record(session, user["username"], "AI_CONNECTIVITY_TEST", "ai", "-",
                 after={"status": result["status"], "code": result["code"]})
    return result


@router.get("/ai/investigations/{change_id}")
def investigations(change_id: int, session: Session = Db, user: dict = User):
    return investigation.conversation(session, change_id)


@router.post("/ai/investigate/{change_id}")
def investigate(change_id: int, body: rq.Investigate, session: Session = Db,
                user: dict = require("ANALYST")):
    return investigation.investigate(session, change_id, user["username"], body.question)


@router.get("/ai/performance")
def performance(session: Session = Db, user: dict = User):
    return workspace.ai_performance(session)


# ---- audit -----------------------------------------------------------------
@router.get("/audit/events")
def audit_events(limit: int = 1000, session: Session = Db, user: dict = User):
    events = session.scalars(select(m.AuditLog).order_by(m.AuditLog.id.desc()).limit(min(limit, 5000))).all()
    roles = {u.username: ", ".join(auth.roles_of(session, u.id)) for u in session.scalars(select(m.User))}
    changes = core.lookup(session, m.ProposedChange)
    batches = core.lookup(session, m.ImportBatch)
    result = []
    for e in events:
        before, after = e.before if isinstance(e.before, dict) else {}, e.after if isinstance(e.after, dict) else {}
        change = None
        if e.entity_type == "proposal" and e.entity_id.isdigit():
            change = changes.get(int(e.entity_id))
        batch = batches.get(int(e.entity_id)) if e.entity_type == "import_batch" and e.entity_id.isdigit() else None
        approved = None
        if after.get("final_status") == "APPROVED":
            approved = {k: after.get(k) for k in ("proposed_transaction_type", "proposed_unit_price",
                                                  "proposed_amount")}
        result.append({
            "event_id": e.id, "timestamp": audit.jsonable(e.created_at), "user": e.actor,
            "role": roles.get(e.actor, "SYSTEM" if e.actor == "seed" else None), "event": e.action,
            "entity_type": e.entity_type, "entity_id": e.entity_id,
            "transaction_id": change.transaction_id if change else None,
            "proposal_id": change.id if change else None, "before": before or None,
            "proposed": None if approved else after or None, "approved": approved, "reason": e.reason,
            "ai_request": after.get("request_id"),
            "rule_version": f"{change.rule_id} v{change.rule_version}" if change and change.rule_id else
            f"{after.get('rule_code')} v{after.get('version')}" if e.entity_type == "rule" else None,
            "import_batch": batch.import_batch_id if batch else None, "event_hash": e.event_hash})
    return result


# ---- files -----------------------------------------------------------------
@router.get("/files/template")
def upload_template(fmt: str = "xlsx", user: dict = User):
    headers = list(uploads.FIELDS.values())
    if fmt == "csv":
        content, media = (",".join(headers) + "\r\n").encode("utf-8-sig"), "text/csv"
    elif fmt == "xlsx":
        book, out = Workbook(), io.BytesIO()
        book.active.append(headers)
        book.save(out)
        content, media = out.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        raise core.DomainError("format must be csv or xlsx")
    return Response(content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="scrub_upload_template.{fmt}"'})


def _csv(name: str, header, rows) -> Response:
    return Response(imports._csv_bytes(header, rows).encode("utf-8-sig"), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/files/batches/{batch_id}/exceptions.csv")
def batch_exceptions(batch_id: int, session: Session = Db, user: dict = User):
    batch = core.get(session, m.UploadBatch, batch_id)
    rows = session.scalars(select(m.UploadedRow).where(m.UploadedRow.batch_id == batch.id,
                                                       m.UploadedRow.exception_reason.is_not(None))
                           .order_by(m.UploadedRow.source_row_number))
    audit.record(session, user["username"], "EXPORT_DOWNLOADED", "upload_batch", batch.id,
                 after={"file": "exceptions"})
    return _csv(f"{batch.batch_id}_exceptions.csv", ["Source Row", "Transaction ID", "Description", "Status", "Reasons"],
                [[r.source_row_number, r.original_transaction_id, r.original_description, r.processing_status,
                  r.exception_reason] for r in rows])


@router.get("/files/batches/{batch_id}/checklist.csv")
def batch_checklist(batch_id: int, session: Session = Db, user: dict = User):
    batch = core.get(session, m.UploadBatch, batch_id)
    audit.record(session, user["username"], "EXPORT_DOWNLOADED", "upload_batch", batch.id, after={"file": "checklist"})
    return _csv(f"{batch.batch_id}_checklist.csv",
                ["Category", "Item", "Transaction ID", "Status", "Reason", "Resolved By", "Comment", "Evidence"],
                [[i.checklist_category, i.checklist_description, i.transaction_id, i.processing_status,
                  i.exception_reason, i.resolved_by, i.comment, i.evidence]
                 for i in checklist.refresh(session, batch)])
