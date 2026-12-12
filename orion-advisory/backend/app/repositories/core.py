"""Shared database reads and the errors services raise."""
from sqlalchemy import select

from ..audit.service import snapshot
from ..models import entities as m


class DomainError(Exception):
    status = 400


class NotFound(DomainError):
    status = 404


class Conflict(DomainError):
    status = 409


class Forbidden(DomainError):
    status = 403


def get(session, model, ident):
    obj = session.get(model, ident)
    if obj is None:
        raise NotFound(f"{model.__name__} {ident} not found")
    return obj


def setting(session, key, default=None):
    row = session.get(m.Setting, key)
    return default if row is None else row.value


def precision_map(session) -> dict:
    rows = setting(session, "currency_precision", [])
    return {r["currency"]: int(r["decimal_places"]) for r in rows} or None


def rounding_mode(session) -> str:
    return setting(session, "rounding_mode", "ROUND_HALF_UP")


def rule_dict(rule) -> dict:
    return {c.key: getattr(rule, c.key) for c in rule.__mapper__.column_attrs}


def active_rules(session) -> list[dict]:
    query = select(m.Rule).where(m.Rule.active_status.is_(True), m.Rule.approval_status == "APPROVED")
    return [rule_dict(r) for r in session.scalars(query)]


def lookup(session, model) -> dict:
    return {o.id: o for o in session.scalars(select(model))}


def history_view(session, rows) -> list[dict]:
    accounts, securities = lookup(session, m.Account), lookup(session, m.Security)
    events = lookup(session, m.CorporateAction)
    result = []
    for t in rows:
        item = snapshot(t)
        item["account_number"] = accounts[t.account_id].account_number if t.account_id else None
        item["symbol"] = securities[t.security_id].symbol if t.security_id else None
        item["event_id"] = events[t.corporate_action_id].event_id if t.corporate_action_id else None
        result.append(item)
    return result


def next_code(session, model, prefix) -> str:
    return f"{prefix}-{session.query(model).count() + 1:05d}"
