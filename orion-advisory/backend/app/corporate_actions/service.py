"""Corporate-action expectation vs custodian actuals. Proposals live apart from source data."""
from decimal import Decimal

from sqlalchemy import select

from ..audit import service as audit
from ..financial_engine import calculations as calc
from ..financial_engine.money import plain
from ..models import entities as m
from ..repositories import core
from ..rules_engine.engine import normalize

# Expected leg -> custodian transaction types that represent it.
LEG_TYPES = {
    "SPLIT_UNITS": ("Stock Split", "Buy - Stock Split"),
    "OUTGOING": ("Sell - merge out exchange", "Sell Merge Out Exchange", "Merger"),
    "INCOMING": ("Buy - Merge In Exchange", "Buy Merge In Exchange", "Merger"),
    "CASH": ("Merger Cash",),
    "SPINOFF_CHILD": ("Spin-off",),
    "CASH_IN_LIEU": ("Cash in Lieu",),
}


def _delivery_places(session, custodian) -> tuple[int, str]:
    for row in core.setting(session, "custodian_reference", []):
        if row["custodian"] == custodian:
            return int(row["delivered_unit_places"]), row["fractional_policy"]
    return 0, "UNCONFIGURED"


def _target_price(session, security_pk, on, currency):
    prices = {p.reference_price for p in session.scalars(select(m.PriceReference).where(
        m.PriceReference.security_id == security_pk, m.PriceReference.effective_date == on,
        m.PriceReference.currency == currency, m.PriceReference.approval_status == "APPROVED"))}
    return prices.pop() if len(prices) == 1 else None


def _expected_legs(session, event, position, account):
    """Return (calculation, legs, missing_information)."""
    precision = core.precision_map(session)
    currency, missing, legs = account.currency, [], []
    places, policy = _delivery_places(session, account.custodian)
    if policy == "UNCONFIGURED":
        missing.append(f"no rounding policy configured for custodian {account.custodian}")
    held, source, target = position.units_held, event.source_security_id, event.target_security_id
    calculation: dict = {}

    def leg(kind, security, tx_type, units, price, amount, reason):
        legs.append({"leg_type": kind, "security_pk": security, "transaction_type": tx_type, "units": units,
                     "unit_price": price, "amount": amount, "reason": reason})

    def fraction_leg(fraction, security):
        if not fraction:
            return
        if event.fractional_price is None:
            missing.append("approved fractional price is missing: cash in lieu cannot be calculated")
            return
        cash = calc.cash_in_lieu(fraction, event.fractional_price, currency, precision)
        calculation["cash_in_lieu"] = cash
        leg("CASH_IN_LIEU", security, "Cash in Lieu", fraction, event.fractional_price, cash,
            f"{plain(fraction)} fractional unit(s) x {plain(event.fractional_price)}")

    if event.event_type == "STOCK_SPLIT":
        if position.price_before is None or not event.exchange_ratio:
            missing.append("split ratio and pre-split price are required")
            return calculation, legs, missing
        calculation = calc.stock_split(held, position.price_before, event.exchange_ratio, Decimal(1),
                                       currency, precision)
        extra = calculation["additional_units"]
        leg("SPLIT_UNITS", source, "Stock Split", extra, calculation["price_after"],
            calc.new_leg_amount(extra, calculation["price_after"], currency, precision),
            f"{plain(event.exchange_ratio)}:1 split of {plain(held)} units")
    elif event.event_type in ("MERGER", "FRACTIONAL"):
        calculation = calc.merger(held, event.exchange_ratio, event.cash_per_old_share, currency,
                                  precision, places)
        if event.event_type == "MERGER":
            out_price = position.price_before
            leg("OUTGOING", source, "Sell - merge out exchange", -held, out_price,
                None if out_price is None else -calc.new_leg_amount(held, out_price, currency, precision),
                "surrender of old shares")
            if out_price is None:
                missing.append("outgoing price evidence is missing")
        if calculation["whole_units"] is not None:
            price = _target_price(session, target, event.effective_date, currency) if target else None
            if price is None:
                missing.append("no approved price for the target security on the effective date")
            whole = calculation["whole_units"]
            leg("INCOMING", target, "Buy - Merge In Exchange", whole, price,
                None if price is None else calc.new_leg_amount(whole, price, currency, precision),
                f"{plain(held)} x ratio {plain(event.exchange_ratio)}, whole units delivered")
            fraction_leg(calculation["fractional_units"], target)
        if calculation.get("cash_consideration") is not None:
            leg("CASH", source, "Merger Cash", Decimal(0), event.cash_per_old_share,
                calculation["cash_consideration"],
                f"{plain(held)} x cash {plain(event.cash_per_old_share)} per old share")
    elif event.event_type == "SPIN_OFF":
        if None in (position.price_before, event.distribution_ratio, event.allocation_percentage):
            missing.append("parent price, distribution ratio and approved allocation are required")
            return calculation, legs, missing
        calculation = calc.spin_off(held, position.price_before, event.distribution_ratio,
                                    event.allocation_percentage, currency, precision, places)
        whole, price = calculation["whole_units"], calculation["child_price"]
        leg("SPINOFF_CHILD", target, "Spin-off", whole, price,
            calc.new_leg_amount(whole, price, currency, precision),
            f"{plain(held)} x {plain(event.distribution_ratio)}, allocation {plain(event.allocation_percentage)}")
        fraction_leg(calculation["fractional_units"], target)
    return calculation, legs, missing


def evaluate(session, event_pk) -> dict:
    event = core.get(session, m.CorporateAction, event_pk)
    securities = core.lookup(session, m.Security)
    positions = session.scalars(select(m.CorporateActionPosition).where(
        m.CorporateActionPosition.corporate_action_id == event.id)).all()
    accounts = []
    for position in positions:
        account = core.get(session, m.Account, position.account_id)
        calculation, legs, missing = _expected_legs(session, event, position, account)
        actual = session.scalars(select(m.Transaction).where(
            m.Transaction.corporate_action_id == event.id, m.Transaction.account_id == account.id)
            .order_by(m.Transaction.id)).all()
        proposed = session.scalars(select(m.ProposedNewTransaction).where(
            m.ProposedNewTransaction.corporate_action_id == event.id,
            m.ProposedNewTransaction.account_id == account.id).order_by(m.ProposedNewTransaction.id)).all()
        used: set[int] = set()
        for leg in legs:
            types = {normalize(t) for t in LEG_TYPES[leg["leg_type"]]}
            matches = [t for t in actual if t.id not in used and t.security_id == leg["security_pk"]
                       and normalize(t.transaction_type) in types]
            used.update(t.id for t in matches)
            cash_leg = leg["leg_type"] in ("CASH", "CASH_IN_LIEU")
            expected = leg["amount"] if cash_leg else leg["units"]
            booked = sum(((t.amount if cash_leg else t.units) or Decimal(0) for t in matches), Decimal(0))
            if not matches:
                state = "MISSING"
            elif expected is not None and abs(booked) == abs(expected):
                state = "MATCHED"
            else:
                state = "DIFFERENCE"
            leg.update(status=state, symbol=securities[leg["security_pk"]].symbol,
                       compared="amount" if cash_leg else "units", expected=expected,
                       actual=booked if matches else None,
                       difference=None if expected is None or not matches else abs(booked) - abs(expected),
                       actual_transaction_ids=[t.transaction_id for t in matches],
                       proposable=state == "MISSING" and leg["unit_price"] is not None and leg["amount"] is not None
                       and bool(leg["units"] or leg["amount"]))
        accounts.append({
            "account_id": account.id, "account_number": account.account_number, "currency": account.currency,
            "units_held": position.units_held, "price_before": position.price_before,
            "evidence": position.evidence, "calculation": calculation, "expected_legs": legs,
            "missing_information": missing, "actual": core.history_view(session, actual),
            "unexplained_actual_ids": [t.transaction_id for t in actual if t.id not in used],
            "proposed_new": [audit.snapshot(p) for p in proposed],
        })
    result = audit.snapshot(event)
    result.update(source_symbol=securities[event.source_security_id].symbol,
                  target_symbol=securities[event.target_security_id].symbol if event.target_security_id else None,
                  accounts=accounts)
    result["has_unresolved_differences"] = any(
        a["missing_information"] or a["unexplained_actual_ids"]
        or any(l["status"] != "MATCHED" for l in a["expected_legs"]) for a in accounts)
    return audit.jsonable(result)


def propose(session, event_pk, actor) -> list:
    """Create new-row proposals for legs the custodian has not booked. Never duplicates."""
    event = core.get(session, m.CorporateAction, event_pk)
    if event.approval_status == "REJECTED":
        raise core.Conflict("the event was rejected; no rows can be proposed")
    evaluation = evaluate(session, event_pk)
    created = []
    for account in evaluation["accounts"]:
        parent = next((t["transaction_id"] for t in account["actual"]), None)
        for leg in account["expected_legs"]:
            if not leg["proposable"]:
                continue
            exists = session.scalar(select(m.ProposedNewTransaction).where(
                m.ProposedNewTransaction.corporate_action_id == event.id,
                m.ProposedNewTransaction.account_id == account["account_id"],
                m.ProposedNewTransaction.security_id == leg["security_pk"],
                m.ProposedNewTransaction.leg_type == leg["leg_type"]))
            if exists:
                continue
            row = m.ProposedNewTransaction(
                proposed_transaction_id=core.next_code(session, m.ProposedNewTransaction, "NEW"),
                parent_transaction_id=parent, corporate_action_id=event.id, account_id=account["account_id"],
                security_id=leg["security_pk"], leg_type=leg["leg_type"],
                transaction_date=event.payment_date or event.effective_date, effective_date=event.effective_date,
                transaction_type=leg["transaction_type"], proposed_units=Decimal(leg["units"]),
                proposed_unit_price=Decimal(leg["unit_price"]), proposed_amount=Decimal(leg["amount"]),
                currency=account["currency"], source_reason=leg["reason"],
                evidence=f"{event.source_document} {event.source_reference}; position: {account['evidence']}")
            session.add(row)
            session.flush()
            audit.record(session, actor, "NEW_TRANSACTION_PROPOSED", "new_transaction", row.id,
                         after=audit.snapshot(row))
            created.append(audit.snapshot(row))
    return created


def decide(session, obj, entity_type, action, user, comment=None):
    """Record an Analyst's final decision on a corporate-action proposal."""
    actor, roles = user["username"], set(user["roles"])
    before = {"approval_status": obj.approval_status}
    if "ANALYST" not in roles:
        raise core.Forbidden("ANALYST role required")
    if action not in ("accept", "reject"):
        raise core.DomainError("action must be accept or reject")
    if obj.approval_status != "PENDING_ANALYST":
        raise core.Conflict("already decided")
    if action == "reject" and not (comment or "").strip():
        raise core.DomainError("a reason is required to reject")
    obj.approval_status = "APPROVED" if action == "accept" else "REJECTED"
    obj.analyst_by = actor
    stage = "ANALYST"
    audit.approval(session, entity_type, obj.id, stage, obj.approval_status, actor, comment)
    audit.record(session, actor, f"{entity_type.upper()}_{action.upper()}", entity_type, obj.id,
                 before=before, after={"approval_status": obj.approval_status}, reason=comment)
