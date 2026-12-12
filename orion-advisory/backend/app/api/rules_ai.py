from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import bedrock, costs
from ..ai import service as ai
from ..audit import service as audit
from ..financial_engine.money import parse_decimal
from ..models import entities as m
from ..repositories import core
from ..schemas import requests as rq
from ..services import rules_admin
from .deps import Db, User, require

router = APIRouter()


@router.get("/rules")
def rules(session: Session = Db, user: dict = User):
    query = select(m.Rule).order_by(m.Rule.priority, m.Rule.rule_code, m.Rule.version)
    return [audit.snapshot(r) for r in session.scalars(query)]


@router.post("/rules/{ident}/test")
def test_rule(ident: int, session: Session = Db, user: dict = User):
    return rules_admin.test(session, ident)


@router.get("/rules/history/{rule_code}")
def rule_history(rule_code: str, session: Session = Db, user: dict = User):
    versions = session.scalars(select(m.Rule).where(m.Rule.rule_code == rule_code).order_by(m.Rule.version))
    entries = session.scalars(select(m.RuleVersionHistory).where(m.RuleVersionHistory.rule_code == rule_code)
                              .order_by(m.RuleVersionHistory.id))
    return {"versions": [audit.snapshot(v) for v in versions], "history": [audit.snapshot(e) for e in entries]}


@router.get("/ai/status")
def ai_status(session: Session = Db, user: dict = User):
    cfg = bedrock.config()
    return {"mode": cfg["mode"], "region": cfg["region"], "model_id": cfg["model_id"] or None,
            "guardrail_configured": bedrock.guardrail_configured(cfg),
            "guardrail_skipped": bedrock.guardrail_skipped(cfg),
            "usage": costs.recorded_usage(session)}


@router.post("/ai/explain/{change_id}")
def explain(change_id: int, session: Session = Db, user: dict = require("ANALYST")):
    return ai.explain(session, change_id, user["username"])


@router.post("/ai/query")
def query(body: rq.AiQuery, session: Session = Db, user: dict = require("ANALYST")):
    return ai.query(session, body.batch_id, body.question, user["username"])


@router.get("/ai/logs")
def logs(session: Session = Db, user: dict = User):
    return [audit.snapshot(x) for x in session.scalars(select(m.AiLog).order_by(m.AiLog.id.desc()).limit(200))]


@router.get("/ai/traces")
def traces(limit: int = 200, session: Session = Db, user: dict = User):
    """Local traces of AI calls, newest first: total ms, tokens and the timed steps of each call."""
    rows = session.scalars(select(m.AiLog).order_by(m.AiLog.id.desc()).limit(max(1, min(limit, 1000)))).all()
    changes = {c.id: c for c in session.scalars(select(m.ProposedChange).where(
        m.ProposedChange.id.in_({r.change_id for r in rows if r.change_id})))}
    return [{**audit.snapshot(r), "tokens_estimated": bool(r.tokens_estimated), "trace": r.trace or [],
             "transaction_id": changes[r.change_id].transaction_id if r.change_id in changes else None}
            for r in rows]


@router.post("/ai/cost-estimate")
def cost_estimate(body: rq.CostInput, session: Session = Db, user: dict = User):
    data = body.model_dump()
    try:
        data["percent_to_ai"] = parse_decimal(data["percent_to_ai"] or "0")
    except ValueError as exc:
        raise core.DomainError("percentage must be a number") from exc
    return costs.estimate(session, **data)
