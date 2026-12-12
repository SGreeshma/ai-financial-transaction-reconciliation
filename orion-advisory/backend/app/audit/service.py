import hashlib
import json
from datetime import date, datetime
from decimal import Decimal

from ..models import entities as m
from ..models.db import now


def jsonable(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def snapshot(obj, fields=None) -> dict:
    names = fields or [c.key for c in obj.__mapper__.column_attrs]
    return {n: jsonable(getattr(obj, n)) for n in names if n != "password_hash"}


def record(session, actor, action, entity_type, entity_id, before=None, after=None, reason=None):
    event = {"actor": actor, "action": action, "entity_type": entity_type, "entity_id": str(entity_id),
             "before": jsonable(before), "after": jsonable(after), "reason": reason}
    created_at = now()
    session.add(m.AuditLog(**event, created_at=created_at, event_hash=event_hash(event, created_at)))


def event_hash(event: dict, created_at) -> str:
    text = json.dumps({**event, "created_at": created_at.isoformat()}, sort_keys=True, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def approval(session, entity_type, entity_id, stage, decision, actor, comment=None):
    session.add(m.ApprovalHistory(entity_type=entity_type, entity_id=entity_id, stage=stage,
                                  decision=decision, actor=actor, comment=comment))
