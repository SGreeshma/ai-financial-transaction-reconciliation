"""Authentication, master data, reference data, dashboard and audit."""
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import service as audit
from ..imports import service as imports
from ..models import entities as m
from ..repositories import core
from ..schemas import requests as rq
from ..security import auth
from ..services import dashboard
from .deps import Db, User

router = APIRouter()


@router.post("/auth/login")
def login(body: rq.Login, session: Session = Db):
    user = session.scalar(select(m.User).where(m.User.username == body.username, m.User.active.is_(True)))
    if not user or not auth.verify_password(body.password, user.password_hash):
        audit.record(session, body.username, "LOGIN_FAILED", "user", body.username)
        session.commit()
        raise HTTPException(401, "invalid username or password")
    audit.record(session, user.username, "LOGIN", "user", user.id)
    return {"token": auth.issue_token(user.username), "username": user.username,
            "display_name": user.display_name, "roles": auth.roles_of(session, user.id)}


@router.get("/auth/me")
def me(user: dict = User):
    return user


@router.get("/dashboard")
def get_dashboard(session: Session = Db, user: dict = User):
    return dashboard.build(session)


@router.get("/master")
def master(session: Session = Db, user: dict = User):
    def every(model):
        return [audit.snapshot(o) for o in session.scalars(select(model).order_by(model.id))]
    return {"households": every(m.Household), "persons": every(m.Person), "accounts": every(m.Account),
            "securities": every(m.Security), "price_references": every(m.PriceReference)}


@router.get("/transactions")
def transactions(account_id: int | None = None, security_id: int | None = None,
                 session: Session = Db, user: dict = User):
    query = select(m.Transaction).order_by(m.Transaction.effective_date, m.Transaction.id)
    if account_id:
        query = query.where(m.Transaction.account_id == account_id)
    if security_id:
        query = query.where(m.Transaction.security_id == security_id)
    return core.history_view(session, session.scalars(query))


REFERENCE_KEYS = ["transaction_types", "custodian_reference", "currency_precision", "price_methodologies",
                  "rounding_mode", "pricing_methodology", "price_matching", "import_mapping", "ai_pricing"]


@router.get("/reference")
def reference(session: Session = Db, user: dict = User):
    values = {key: core.setting(session, key) for key in REFERENCE_KEYS}
    values["import_mapping"] = {**(values["import_mapping"] or {}), "columns": imports.mapping(session),
                                "available_sources": list(imports.SOURCES)}
    return values


@router.get("/audit")
def audit_log(entity_type: str | None = None, limit: int = 500, session: Session = Db, user: dict = User):
    query = select(m.AuditLog).order_by(m.AuditLog.id.desc()).limit(min(limit, 2000))
    if entity_type:
        query = query.where(m.AuditLog.entity_type == entity_type)
    return {"audit": [audit.snapshot(a) for a in session.scalars(query)],
            "approvals": [audit.snapshot(a) for a in session.scalars(
                select(m.ApprovalHistory).order_by(m.ApprovalHistory.id.desc()).limit(500))],
            "imports": [audit.snapshot(a) for a in session.scalars(
                select(m.ImportBatch).order_by(m.ImportBatch.id.desc()))]}
