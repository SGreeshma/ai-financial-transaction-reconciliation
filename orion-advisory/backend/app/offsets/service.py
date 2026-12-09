"""Outstanding balances and evidence-backed offsets."""
from decimal import Decimal

from sqlalchemy import select

from ..audit import service as audit
from ..financial_engine import calculations as calc
from ..financial_engine.money import parse_decimal, round_money
from ..models import entities as m
from ..repositories import core

GROUP = ("account_id", "security_id", "currency", "corporate_action_id", "effective_date")


def _key(obj) -> tuple:
    return tuple(getattr(obj, name) for name in GROUP)


def _key_text(key) -> str:
    return "|".join("" if v is None else str(v) for v in key)


def groups(session) -> list[dict]:
    accounts, securities = core.lookup(session, m.Account), core.lookup(session, m.Security)
    households, events = core.lookup(session, m.Household), core.lookup(session, m.CorporateAction)
    grouped: dict = {}
    for item in session.scalars(select(m.OutstandingItem).order_by(m.OutstandingItem.id)):
        grouped.setdefault(_key(item), []).append(item)
    offsets: dict = {}
    for record in session.scalars(select(m.OffsetRecord).order_by(m.OffsetRecord.id)):
        offsets.setdefault(_key(record), []).append(record)
    result = []
    for key, items in grouped.items():
        account = accounts[items[0].account_id]
        existing = offsets.get(key, [])
        approved = sum((o.proposed_offset_amount for o in existing if o.approval_status == "APPROVED"), Decimal(0))
        pending = sum((o.proposed_offset_amount for o in existing if o.approval_status == "PENDING_ANALYST"),
                      Decimal(0))
        total = calc.outstanding(i.signed_amount for i in items)
        event = events.get(items[0].corporate_action_id)
        result.append(audit.jsonable({
            "group_key": _key_text(key), "household_id": households[account.household_id].household_id,
            "account_number": account.account_number, "symbol": securities[items[0].security_id].symbol,
            "currency": items[0].currency, "event_id": event.event_id if event else None,
            "effective_date": items[0].effective_date,
            "items": [audit.snapshot(i) for i in items],
            "total_outstanding": total, "approved_offsets": approved, "pending_offsets": pending,
            "residual": total + approved, "residual_after_pending": total + approved + pending,
            "offsets": [audit.snapshot(o) for o in existing],
        }))
    return result


def propose(session, group_key, actor, *, amount=None, reason=None, evidence=None, transaction_ids=None):
    items = [i for i in session.scalars(select(m.OutstandingItem)) if _key_text(_key(i)) == group_key]
    if not items:
        raise core.NotFound("no outstanding items for this group")
    if not (reason or "").strip() or not (evidence or "").strip() or not transaction_ids:
        raise core.DomainError("an offset requires a reason, evidence and supporting transaction IDs")
    known = {i.source_transaction_id for i in items}
    unknown = sorted(set(transaction_ids) - known)
    if unknown:
        raise core.DomainError(f"supporting transaction IDs are not part of this balance: {', '.join(unknown)}")
    existing = [o for o in session.scalars(select(m.OffsetRecord)) if _key_text(_key(o)) == group_key]
    if any(o.approval_status == "PENDING_ANALYST" for o in existing):
        raise core.Conflict("an offset is already pending for this balance (duplicate blocked)")
    first = items[0]
    requested = None
    if amount not in (None, ""):
        try:
            requested = parse_decimal(amount)
        except (ValueError, TypeError) as exc:
            raise core.DomainError("amount must be a decimal string") from exc
        if requested != round_money(requested, first.currency, core.precision_map(session)):
            raise core.DomainError("amount has more decimal places than the currency allows")
    approved = sum((o.proposed_offset_amount for o in existing if o.approval_status == "APPROVED"), Decimal(0))
    try:
        result = calc.offset(calc.outstanding(i.signed_amount for i in items), approved, requested)
    except ValueError as exc:
        raise core.DomainError(str(exc)) from exc
    record = m.OffsetRecord(
        offset_id=core.next_code(session, m.OffsetRecord, "OFS"), **{n: getattr(first, n) for n in GROUP},
        outstanding_amount=result["outstanding"], proposed_offset_amount=result["proposed_offset"],
        residual_amount=result["residual"], supporting_evidence=evidence.strip(),
        supporting_transaction_ids=sorted(set(transaction_ids)), reason=reason.strip(), created_by=actor)
    session.add(record)
    session.flush()
    audit.record(session, actor, "OFFSET_PROPOSED", "offset", record.id, after=audit.snapshot(record), reason=reason)
    return audit.snapshot(record)


def decide(session, offset_pk, action, user, comment=None):
    record = core.get(session, m.OffsetRecord, offset_pk)
    if "ANALYST" not in user["roles"]:
        raise core.Forbidden("ANALYST role required")
    if action not in ("approve", "reject"):
        raise core.DomainError("action must be approve or reject")
    if record.approval_status != "PENDING_ANALYST":
        raise core.Conflict("already decided")
    if action == "reject" and not (comment or "").strip():
        raise core.DomainError("a reason is required to reject")
    record.approval_status = "APPROVED" if action == "approve" else "REJECTED"
    audit.approval(session, "offset", record.id, "ANALYST", record.approval_status, user["username"], comment)
    audit.record(session, user["username"], f"OFFSET_{action.upper()}", "offset", record.id,
                 after={"approval_status": record.approval_status}, reason=comment)
    return audit.snapshot(record)
