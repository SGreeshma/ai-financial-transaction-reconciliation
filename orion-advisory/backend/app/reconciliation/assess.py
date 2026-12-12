"""Assessment of one source record. Uploaded and history records share the rules engine, the price
consolidation service and the calculation engine; only where the source values come from differs."""
from datetime import date

from sqlalchemy import select

from ..corporate_actions import service as corporate
from ..financial_engine import calculations as calc
from ..financial_engine.money import parse_decimal, plain
from ..models import entities as m
from ..offsets import service as offsets
from ..repositories import core
from ..rules_engine import engine as rules_engine
from . import price as price_service
from .sources import raw_values

# Statuses that can never be edited, approved or exported.
LOCKED = ("PROTECTED", "EXCLUDED", "ZERO_VALUE", "SKIPPED_REVERSED")
OUTCOME_FIELDS = {"proposed_transaction_type": None, "proposed_units": None, "proposed_unit_price": None, "proposed_amount": None,
                  "reference_price": None, "reference_transaction_ids": [], "calculation_method": None,
                  "calculation_detail": {}, "price_difference": None, "amount_difference": None,
                  "rule_id": None, "rule_version": None}


class Context:
    """Reference data loaded once per run."""

    def __init__(self, session):
        self.session = session
        self.precision, self.mode = core.precision_map(session), core.rounding_mode(session)
        self.rules = core.active_rules(session)
        self.accounts = {a.account_number: a for a in session.scalars(select(m.Account))}
        self.securities = {s.security_id: s for s in session.scalars(select(m.Security))}
        self.account_by_pk = {a.id: a for a in self.accounts.values()}
        self.security_by_pk = {s.id: s for s in self.securities.values()}
        self.consolidation_types = {rules_engine.normalize(t) for t in core.setting(session, "price_matching", {})
                                    .get("consolidation_types", ["Sell Exchange"])}
        self.events = session.scalars(select(m.CorporateAction)).all()
        self.balances = offsets.groups(session)
        self._evaluations: dict = {}

    def evaluation(self, event_pk):
        if event_pk not in self._evaluations:
            self._evaluations[event_pk] = corporate.evaluate(self.session, event_pk)
        return self._evaluations[event_pk]

    def notes_for(self, account, security, on) -> list[str]:
        """Corporate-action and offset context shown to the analyst; informational only."""
        if not account or not security:
            return []
        found = [f"Corporate action {e.event_id} on this security and date" for e in self.events
                 if e.effective_date == on and security.id in (e.source_security_id, e.target_security_id)]
        found += [f"Unresolved balance {g['residual']} {g['currency']} on this account and security"
                  for g in self.balances if g["account_number"] == account.account_number
                  and g["symbol"] == security.symbol and g["residual"].strip("-0.")]
        return found


def parse_date(text: str) -> date | None:
    text = (text or "").strip()
    return date.fromisoformat(text[:10]) if text else None


def read_row(row, accounts_by_number, securities_by_id):
    """Interpret a source row. Returns (values, problems) without modifying it."""
    raw, problems = raw_values(row), []
    values = {"raw": raw}
    for field in ("units", "unit_price", "amount", "price_table_price", "calculated_amount_price_table"):
        try:
            values[field] = parse_decimal(raw.get(field, ""))
        except ValueError:
            values[field] = None
            problems.append(f"INVALID_NUMBER: {field}")
    for field in ("transaction_date", "effective_date"):
        try:
            values[field] = parse_date(raw.get(field, ""))
        except ValueError:
            values[field] = None
            problems.append(f"INVALID_DATE: {field}")
    values["effective_date"] = values["effective_date"] or values["transaction_date"]
    values["account"] = accounts_by_number.get(raw.get("account_number", "").strip())
    values["security"] = securities_by_id.get(raw.get("security_id", "").strip())
    if not raw.get("transaction_id", "").strip():
        problems.append("MISSING_TRANSACTION_ID")
    if values["account"] is None:
        problems.append("UNKNOWN_ACCOUNT")
    if values["security"] is None:
        problems.append("MISSING_SECURITY_ID" if not raw.get("security_id", "").strip() else "UNKNOWN_SECURITY")
    if values["units"] is None and "INVALID_NUMBER: units" not in problems:
        problems.append("MISSING_UNITS")
    if values["effective_date"] is None and not any(p.startswith("INVALID_DATE") for p in problems):
        problems.append("MISSING_DATE")
    return values, problems


def rule_context(values) -> dict:
    raw = values["raw"]
    return {"notes": raw.get("notes", ""), "transaction_type": raw.get("transaction_type", ""),
            "side": raw.get("transaction_side", ""), "transaction_status": raw.get("transaction_status", ""),
            "account_number": raw.get("account_number", ""), "security_id": raw.get("security_id", ""),
            "price_table_price": values["price_table_price"],
            "calculated_amount_price_table": values["calculated_amount_price_table"]}


def _consolidate(ctx, values, fields):
    raw = values["raw"]
    outcome = price_service.consolidate(
        ctx.session, security_pk=values["security"].id, effective_date=values["effective_date"],
        currency=(raw.get("currency") or "").strip(), account=values["account"],
        exclude_transaction_id=raw.get("transaction_id"))
    fields["calculation_detail"]["consolidation"] = {**outcome, "price": plain(outcome["price"])}
    fields["reference_transaction_ids"] = [r["transaction_id"] for r in outcome["references"]]
    fields["calculation_method"] = outcome["methodology"]
    return outcome


def _apply_price(ctx, values, fields, price):
    """The single place a proposal is calculated. Booked units are an input; corrected units, when the
    assessment proposed them (fields["proposed_units"]), replace them in the calculation only."""
    currency = (values["raw"].get("currency") or "").strip()
    result = calc.correct_existing(values["units"], values["unit_price"], values["amount"], price,
                                   currency, ctx.precision, ctx.mode, new_units=fields.get("proposed_units"))
    fields.update(proposed_unit_price=price, reference_price=price,
                  proposed_amount=result["proposed_amount"], price_difference=result["price_difference"],
                  amount_difference=result["amount_difference"])
    fields["calculation_detail"]["inputs"] = {
        "units": plain(result["units"]), "booked_units": plain(values["units"]), "price": plain(price),
        "original_amount": plain(values["amount"]),
        "currency": currency, "rounding": ctx.mode}
    fields["calculation_detail"]["outputs"] = {"amount": plain(result["proposed_amount"])}
    return result


def _upload_price(ctx, values, fields) -> list[str]:
    raw, table_price, problems = values["raw"], values["price_table_price"], []
    if rules_engine.normalize(raw.get("transaction_type")) in ctx.consolidation_types:
        outcome = _consolidate(ctx, values, fields)
        price = outcome["price"]
        if price is None:
            return [f"MISSING_REFERENCE_PRICE: {outcome['error']}"]
        if table_price is not None and table_price != price:
            problems.append("PRICE_TABLE_DIFFERS_FROM_CONSOLIDATED_PRICE")
    else:
        fields["calculation_method"] = "PRICE_TABLE_PRICE"
        price = table_price
        if price is None:
            return ["MISSING_REFERENCE_PRICE: Price Table Price is blank"]
    if price < 0:
        return ["NEGATIVE_PRICE"]
    result = _apply_price(ctx, values, fields, price)
    table_amount = values["calculated_amount_price_table"]
    if fields["calculation_method"] == "PRICE_TABLE_PRICE":
        if table_amount is None:
            problems.append("MISSING_CALCULATED_AMOUNT")
        elif abs(table_amount) != abs(result["proposed_amount"]):
            problems.append("CALCULATED_AMOUNT_MISMATCH: Calculated Amount Price Table differs from "
                            "Units x Price Table Price")
        elif (table_amount < 0) != (result["proposed_amount"] < 0) and table_amount != 0:
            problems.append("SIGN_MISMATCH: calculated amount sign differs from the original amount")
    return problems


def _verdict_fields(verdict) -> dict:
    rule = verdict["rule"]
    return {**OUTCOME_FIELDS, "proposed_transaction_type": verdict["target_transaction_type"],
            "reference_transaction_ids": [], "calculation_detail": {},
            "rule_id": rule["rule_code"] if rule else None, "rule_version": rule["version"] if rule else None}


def assess_upload(ctx, values, problems):
    """Returns (status, proposal fields, reasons, matched rule codes)."""
    problems = list(problems)
    verdict = rules_engine.evaluate(ctx.rules, rule_context(values), values["effective_date"])
    fields = _verdict_fields(verdict)
    if verdict["outcome"] in LOCKED:
        status = verdict["outcome"]
        fields["proposed_transaction_type"] = None
    else:
        unusable = ("INVALID", "MISSING_UNITS", "MISSING_SECURITY", "UNKNOWN_", "MISSING_DATE")
        if not any(p.startswith(unusable) for p in problems):
            try:
                problems += _upload_price(ctx, values, fields)
            except ValueError as exc:
                problems.append(f"CALCULATION_ERROR: {exc}")
        status = "EXCEPTION" if problems else \
            "MANUAL_REVIEW" if verdict["outcome"] == "MANUAL_REVIEW" else "NEEDS_REVIEW"
    notes = ctx.notes_for(values["account"], values["security"], values["effective_date"])
    if notes:
        fields["calculation_detail"]["context"] = notes
    return status, fields, list(verdict["reasons"]) + problems, {r["rule_code"] for r in verdict["matched"]}


def _approved_reference(ctx, txn):
    prices = {p.reference_price for p in ctx.session.scalars(select(m.PriceReference).where(
        m.PriceReference.security_id == txn.security_id, m.PriceReference.effective_date == txn.effective_date,
        m.PriceReference.currency == txn.currency, m.PriceReference.approval_status == "APPROVED"))
        if p.account_id in (None, txn.account_id)}
    return prices.pop() if len(prices) == 1 else None


def _same_type(a, b) -> bool:
    key = lambda t: "".join(ch for ch in (t or "").casefold() if ch.isalnum())
    return key(a) == key(b)


def assess_history(ctx, txn, *, duplicate: bool):
    """Not every stored transaction needs correction: only those with a trigger are eligible."""
    account, security = ctx.account_by_pk.get(txn.account_id), ctx.security_by_pk.get(txn.security_id)
    reference = _approved_reference(ctx, txn) if account and security else None
    units, price, amount, currency = txn.units, txn.unit_price, txn.amount, (txn.currency or "")
    calculated = None
    if reference is not None and units:
        calculated = calc.new_leg_amount(abs(units), reference, currency, ctx.precision, ctx.mode)
    values = {
        "raw": {"transaction_id": txn.transaction_id, "transaction_type": txn.transaction_type or "",
                "transaction_side": txn.transaction_side or "", "notes": txn.notes or "", "currency": currency,
                "transaction_status": txn.transaction_status or "",
                "account_number": account.account_number if account else "",
                "security_id": security.security_id if security else ""},
        "units": units, "unit_price": price, "amount": amount, "price_table_price": reference,
        "calculated_amount_price_table": calculated, "effective_date": txn.effective_date,
        "account": account, "security": security}
    verdict = rules_engine.evaluate(ctx.rules, rule_context(values), txn.effective_date)
    codes = {r["rule_code"] for r in verdict["matched"]}
    fields = _verdict_fields(verdict)
    reasons = [f"{r['rule_code']}: {r['rule_name']}" for r in verdict["matched"]]
    notes = ctx.notes_for(account, security, txn.effective_date)
    if notes:
        fields["calculation_detail"]["context"] = notes
    if verdict["outcome"] in LOCKED:
        fields["proposed_transaction_type"] = None
        return verdict["outcome"], fields, reasons, codes

    problems, findings, unit_notes = [], [], []
    if duplicate:
        problems.append("DUPLICATE_TRANSACTION: repeated in account history")
    if not account or not security:
        problems.append("MISSING_SECURITY_ID")
    if txn.corporate_action_id:
        for entry in ctx.evaluation(txn.corporate_action_id)["accounts"]:
            if entry["account_id"] != txn.account_id:
                continue
            if txn.transaction_id in entry["unexplained_actual_ids"]:
                problems.append("CORPORATE_ACTION_UNEXPLAINED: booking matches no expected leg")
            for leg in entry["expected_legs"]:
                if leg["status"] != "DIFFERENCE" or txn.transaction_id not in leg["actual_transaction_ids"]:
                    continue
                expected = parse_decimal(leg["expected"]) if isinstance(leg["expected"], str) else leg["expected"]
                # A unit leg booked on this one transaction only: the event says what the units should be, so
                # propose them (an adjustment line adds the difference). Anything else stays a source exception.
                if leg["compared"] == "units" and leg["actual_transaction_ids"] == [txn.transaction_id]                         and expected and units:
                    fields["proposed_units"] = abs(expected) if units > 0 else -abs(expected)
                    unit_notes.append(f"UNITS_CORRECTION: {leg['leg_type']} expected {plain(expected)} units, "
                                      f"booked {plain(units)}; adjust by "
                                      f"{plain(fields['proposed_units'] - units)} units")
                else:
                    problems.append(f"CORPORATE_ACTION_DIFFERENCE: {leg['leg_type']} expected {expected}, "
                                    f"booked {leg['actual']}")
    if units is None:
        problems.append("MISSING_UNITS")
    # Cash legs and event bookings are validated against the event, not as units x price.
    elif not txn.corporate_action_id and units != 0:
        if price is None or amount is None:
            findings.append("MISSING_RECORDED_VALUE: price or amount is blank")
        elif price == 0 or amount == 0:
            problems.append("ZERO_RECORDED_VALUE: recorded price or amount is zero")
        elif abs(amount) != calc.new_leg_amount(abs(units), price, currency, ctx.precision, ctx.mode):
            findings.append("AMOUNT_VALIDATION_FAILED: amount differs from units x unit price")
    consolidation = rules_engine.normalize(txn.transaction_type) in ctx.consolidation_types
    target = verdict["target_transaction_type"]
    type_change = bool(target) and not _same_type(target, txn.transaction_type)
    manual = verdict["outcome"] == "MANUAL_REVIEW" and any(
        r["rule_category"] == "MANUAL_REVIEW" for r in verdict["matched"]) or bool(unit_notes)

    bad_value = findings or any(p.startswith("ZERO_RECORDED") for p in problems)
    if not (problems or findings or consolidation or type_change or manual):
        fields["proposed_transaction_type"] = None
        fields["proposed_units"] = None
        return "NO_ACTION", fields, reasons, codes

    if type_change is False and target:
        fields["proposed_transaction_type"] = txn.transaction_type
    elif target is None and not manual:
        fields["proposed_transaction_type"] = txn.transaction_type
    if unit_notes and not fields["proposed_transaction_type"]:
        fields["proposed_transaction_type"] = txn.transaction_type
    if units is not None and account and security:
        chosen = None
        try:
            if consolidation:
                outcome = _consolidate(ctx, values, fields)
                chosen = outcome["price"]
                if chosen is None:
                    problems.append(f"MISSING_REFERENCE_PRICE: {outcome['error']}")
            elif bad_value:
                chosen, fields["calculation_method"] = reference, "APPROVED_REFERENCE_PRICE"
                if chosen is None:
                    problems.append("MISSING_REFERENCE_PRICE: no approved reference price for this record")
            elif price is not None and price > 0 and amount is not None and units != 0:
                chosen, fields["calculation_method"] = price, "RECORDED_PRICE_RETAINED"
            if chosen is not None:
                _apply_price(ctx, values, fields, chosen)
        except ValueError as exc:
            problems.append(f"CALCULATION_ERROR: {exc}")
    status = "EXCEPTION" if problems else "MANUAL_REVIEW" if manual else "NEEDS_REVIEW"
    return status, fields, reasons + unit_notes + findings + problems, codes
