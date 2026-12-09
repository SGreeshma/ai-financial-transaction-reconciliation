"""Uploads, workbench, price consolidation, new transactions, corporate actions, offsets, checklist, imports."""
import json
import uuid

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..configuration import settings
from ..corporate_actions import service as corporate
from ..imports import service as imports
from ..models import entities as m
from ..offsets import service as offsets
from ..reconciliation import service as reconciliation
from ..repositories import core
from ..schemas import requests as rq
from ..services import approvals, checklist
from ..uploads import service as uploads
from .deps import Db, User, require

router = APIRouter()
Analyst = require("ANALYST")


def _content(file: UploadFile) -> bytes:
    return file.file.read(uploads.MAX_BYTES + 1)


# ---- uploads -------------------------------------------------------------
def _sample_files() -> dict:
    found = {}
    for folder in ("sample_uploads", "import_templates"):
        for path in sorted((settings.data_dir() / folder).glob("*")):
            if path.suffix in (".xlsx", ".csv"):
                found[path.name] = path
    return found


@router.get("/uploads/samples")
def samples(user: dict = User):
    return list(_sample_files())


@router.get("/uploads/samples/{name}")
def sample(name: str, user: dict = User):
    path = _sample_files().get(name)
    if not path:
        raise core.NotFound("unknown sample file")
    return FileResponse(path, filename=name)


@router.post("/uploads/preview")
def preview(file: UploadFile = File(...), worksheet: str = Form(""), session: Session = Db, user: dict = Analyst):
    return uploads.preview(session, _content(file), file.filename or "", worksheet or None)


@router.post("/uploads")
def upload(file: UploadFile = File(...), mapping: str = Form(...), household_id: int = Form(...),
           person_id: int = Form(...), account_id: int | None = Form(None), worksheet: str = Form(""),
           session: Session = Db, user: dict = Analyst):
    try:
        columns = json.loads(mapping)
        assert isinstance(columns, dict)
    except (ValueError, AssertionError) as exc:
        raise core.DomainError("column mapping must be a JSON object") from exc
    batch = uploads.create_batch(session, _content(file), file.filename or "", mapping=columns,
                                 household_pk=household_id, person_pk=person_id, account_pk=account_id,
                                 worksheet=worksheet or None, actor=user["username"])
    return audit.snapshot(batch)


@router.get("/batches")
def batches(session: Session = Db, user: dict = User):
    return [audit.snapshot(b) for b in session.scalars(select(m.UploadBatch).order_by(m.UploadBatch.id.desc()))]


# ---- workbench -----------------------------------------------------------
@router.get("/workbench")
def workbench(batch_id: int | None = None, household_id: int | None = None, person_id: int | None = None,
              account_id: int | None = None, security_id: int | None = None,
              session: Session = Db, user: dict = User):
    data = reconciliation.unified(session, batch_id, household_id=household_id, person_id=person_id,
                                  account_id=account_id, security_id=security_id)
    return {**data, "tabs": {tab: list(states) for tab, states in reconciliation.TABS.items()},
            "transaction_types": [t["transaction_type"] for t in core.setting(session, "transaction_types", [])]}


@router.post("/reconciliation/run")
def run_reconciliation(body: rq.RunScope, session: Session = Db, user: dict = Analyst):
    return reconciliation.run_scope(session, user["username"], **body.model_dump())


@router.get("/workbench/{change_id}")
def workbench_detail(change_id: int, session: Session = Db, user: dict = User):
    return reconciliation.detail(session, change_id)


@router.post("/workbench/bulk")
def bulk(body: rq.BulkAction, session: Session = Db, user: dict = require("ANALYST")):
    if body.action != "approve":
        raise core.DomainError("bulk decisions must use action 'approve'")
    bulk_id = f"BULK-{uuid.uuid4().hex[:12].upper()}"
    done, failed = [], []
    for change_id in dict.fromkeys(body.ids):
        point = session.begin_nested()
        try:
            proposal = core.get(session, m.ProposedChange, change_id)
            reason = approvals.ineligible_reason(proposal)
            if reason:
                raise core.Conflict(reason)
            reconciliation.act(session, change_id, "approve", user,
                               reason=body.reason or f"Bulk action {bulk_id}")
            point.commit()
            done.append(change_id)
        except core.DomainError as exc:
            point.rollback()
            failed.append({"id": change_id, "error": str(exc)})
    audit.record(session, user["username"], "BULK_PROPOSALS_APPROVED", "bulk_action", bulk_id,
                 after={"bulk_id": bulk_id, "proposal_ids": done, "failed": failed}, reason=body.reason)
    return {"bulk_id": bulk_id, "done": done, "failed": failed}


@router.post("/workbench/{change_id}/action")
def workbench_action(change_id: int, body: rq.ProposalAction, session: Session = Db, user: dict = User):
    return reconciliation.act(session, change_id, body.action, user, reason=body.reason,
                              transaction_type=body.proposed_transaction_type,
                              unit_price=body.proposed_unit_price,
                              units=body.proposed_units)


@router.get("/price-consolidation")
def price_consolidation(session: Session = Db, user: dict = User):
    rows = [r for r in reconciliation.listing(session)
            if (r.get("calculation_detail") or {}).get("consolidation")]
    return {"methodology": core.setting(session, "pricing_methodology"),
            "matching": core.setting(session, "price_matching"), "rows": rows}


# ---- new transactions ----------------------------------------------------
@router.get("/new-transactions")
def new_transactions(session: Session = Db, user: dict = User):
    accounts, securities = core.lookup(session, m.Account), core.lookup(session, m.Security)
    events = core.lookup(session, m.CorporateAction)
    return [{**audit.snapshot(p), "account_number": accounts[p.account_id].account_number,
             "symbol": securities[p.security_id].symbol, "event_id": events[p.corporate_action_id].event_id,
             "event_type": events[p.corporate_action_id].event_type}
            for p in session.scalars(select(m.ProposedNewTransaction).order_by(m.ProposedNewTransaction.id))]


@router.post("/new-transactions/{ident}/action")
def new_transaction_action(ident: int, body: rq.Decision, session: Session = Db, user: dict = Analyst):
    obj = core.get(session, m.ProposedNewTransaction, ident)
    corporate.decide(session, obj, "new_transaction", body.action, user, body.comment)
    return audit.snapshot(obj)


# ---- corporate actions ---------------------------------------------------
@router.get("/corporate-actions")
def corporate_actions(session: Session = Db, user: dict = User):
    ids = session.scalars(select(m.CorporateAction.id).order_by(m.CorporateAction.id)).all()
    return [corporate.evaluate(session, i) for i in ids]


@router.post("/corporate-actions/{ident}/propose")
def corporate_propose(ident: int, session: Session = Db, user: dict = Analyst):
    return {"created": corporate.propose(session, ident, user["username"])}


@router.post("/corporate-actions/{ident}/action")
def corporate_action(ident: int, body: rq.Decision, session: Session = Db, user: dict = Analyst):
    event = core.get(session, m.CorporateAction, ident)
    corporate.decide(session, event, "corporate_action", body.action, user, body.comment)
    return audit.snapshot(event)


# ---- offsets -------------------------------------------------------------
@router.get("/offsets")
def offset_groups(session: Session = Db, user: dict = User):
    return offsets.groups(session)


@router.post("/offsets")
def offset_propose(body: rq.OffsetRequest, session: Session = Db, user: dict = Analyst):
    return offsets.propose(session, body.group_key, user["username"], amount=body.amount, reason=body.reason,
                           evidence=body.evidence, transaction_ids=body.transaction_ids)


@router.post("/offsets/{ident}/action")
def offset_action(ident: int, body: rq.Decision, session: Session = Db, user: dict = Analyst):
    return offsets.decide(session, ident, body.action, user, body.comment)


# ---- checklist -----------------------------------------------------------
@router.get("/checklist/{batch_id}")
def get_checklist(batch_id: int, session: Session = Db, user: dict = User):
    batch = core.get(session, m.UploadBatch, batch_id)
    return [audit.snapshot(i) for i in checklist.refresh(session, batch)]


@router.post("/checklist/items/{item_id}")
def update_checklist(item_id: int, body: rq.ChecklistUpdate, session: Session = Db,
                     user: dict = Analyst):
    return audit.snapshot(checklist.annotate(session, item_id, user["username"], comment=body.comment,
                                             evidence=body.evidence, complete=body.complete))


# ---- custom import -------------------------------------------------------
@router.get("/imports/preview/{batch_id}")
def import_preview(batch_id: int, session: Session = Db, user: dict = User):
    return imports.build(session, core.get(session, m.UploadBatch, batch_id))


@router.get("/imports/preview-history/{account_id}")
def history_import_preview(account_id: int, session: Session = Db, user: dict = User):
    return imports.build(session, account=core.get(session, m.Account, account_id))


@router.get("/imports")
def import_list(session: Session = Db, user: dict = User):
    codes = {b.id: b.batch_id for b in session.scalars(select(m.UploadBatch))}
    accounts = core.lookup(session, m.Account)
    return [{**audit.snapshot(i), "source_batch": codes.get(i.source_batch_id) or
             f"History {accounts[i.source_account_id].account_number}"}
            for i in session.scalars(select(m.ImportBatch).order_by(m.ImportBatch.id.desc()))]


@router.post("/imports")
def import_generate(body: rq.GenerateImport, session: Session = Db, user: dict = Analyst):
    return audit.snapshot(imports.generate(session, user["username"], body.batch_id, body.account_id))


@router.post("/imports/{ident}/action")
def import_action(ident: int, body: rq.Decision, session: Session = Db, user: dict = User):
    return audit.snapshot(imports.decide(session, ident, body.action, user, body.comment))


@router.get("/imports/{ident}/download/{kind}")
def import_download(ident: int, kind: str, session: Session = Db, user: dict = User):
    path = imports.file_path(session, ident, kind)
    audit.record(session, user["username"], "IMPORT_DOWNLOADED", "import_batch", ident, after={"file": kind})
    return FileResponse(path, filename=path.name)
