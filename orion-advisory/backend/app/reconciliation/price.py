"""Reference-transaction eligibility and price consolidation. The method comes from settings only."""
from sqlalchemy import select

from ..financial_engine import calculations as calc
from ..financial_engine.money import plain, round_money
from ..models import entities as m
from ..repositories.core import precision_map, setting
from ..rules_engine.engine import normalize


def eligible_references(session, *, security_pk, effective_date, currency, account, corporate_action_pk=None,
                        exclude_transaction_id=None):
    """Return (eligible, rejected[(txn, why)], criteria)."""
    config = setting(session, "price_matching", {})
    types = {normalize(t) for t in config.get("comparable_types", ["Sell", "Sell Exchange"])}
    scope = config.get("account_scope", "ACCOUNT")
    criteria = {"security": security_pk, "effective_date": effective_date.isoformat(), "currency": currency,
                "account_scope": scope, "custodian": account.custodian if account else None,
                "transaction_types": config.get("comparable_types", ["Sell", "Sell Exchange"])}
    query = select(m.Transaction).where(m.Transaction.security_id == security_pk,
                                        m.Transaction.effective_date == effective_date).order_by(m.Transaction.id)
    eligible, rejected, seen = [], [], set()
    precision = precision_map(session)
    # Records of other households are not considered at all, not even listed as rejected candidates.
    household = set(session.scalars(select(m.Account.id).where(m.Account.household_id == account.household_id)))
    for t in session.scalars(query):
        if t.account_id not in household:
            continue
        reason = None
        if t.transaction_id == exclude_transaction_id:
            reason = "target transaction itself"
        elif t.currency != currency:
            reason = "different currency"
        elif scope != "HOUSEHOLD" and t.account_id != account.id:
            reason = "different account"
        elif scope == "HOUSEHOLD" and t.custodian != account.custodian:
            reason = "different custodian"
        elif normalize(t.transaction_type) not in types:
            reason = "transaction type not approved for comparison"
        elif t.corporate_action_id != corporate_action_pk:
            reason = "different corporate-action context"
        elif normalize(t.transaction_status) in ("reversed", "duplicate"):
            reason = f"status {t.transaction_status}"
        elif t.unit_price is None or t.unit_price <= 0:
            reason = "zero or missing price"
        elif t.units is None or t.units == 0:
            reason = "zero or missing units"
        elif t.amount is not None and t.amount != 0 and abs(t.amount) != round_money(
                abs(t.units) * t.unit_price, currency, precision):
            reason = "recorded amount does not match units x price"
        elif t.transaction_id in seen:
            reason = "duplicate transaction id"
        if reason:
            rejected.append((t, reason))
        else:
            seen.add(t.transaction_id)
            eligible.append(t)
    return eligible, rejected, criteria


def consolidate(session, **kwargs) -> dict:
    methodology = setting(session, "pricing_methodology", {}).get("method")
    eligible, rejected, criteria = eligible_references(session, **kwargs)
    approved = session.scalars(select(m.PriceReference).where(
        m.PriceReference.security_id == kwargs["security_pk"],
        m.PriceReference.effective_date == kwargs["effective_date"],
        m.PriceReference.currency == kwargs["currency"],
        m.PriceReference.approval_status == "APPROVED")).all()
    approved = [p for p in approved if p.account_id in (None, kwargs["account"].id)]
    result = {
        "methodology": methodology, "criteria": criteria, "price": None, "error": None,
        "references": [{"transaction_id": t.transaction_id, "units": plain(t.units),
                        "unit_price": plain(t.unit_price), "currency": t.currency} for t in eligible],
        "rejected": [{"transaction_id": t.transaction_id, "reason": why} for t, why in rejected],
    }
    if not methodology:
        result["error"] = "no approved pricing methodology is configured"
        return result
    source_price = None
    if methodology == "APPROVED_REFERENCE_SOURCE":
        prices = {p.reference_price for p in approved}
        if len(prices) > 1:
            result["error"] = "conflicting approved reference prices"
            return result
        source_price = prices.pop() if prices else None
    try:
        result["price"] = calc.consolidate_price(methodology, [(t.units, t.unit_price) for t in eligible], source_price)
    except ValueError as exc:
        result["error"] = str(exc)
    return result
