"""Deterministic scenario hints, restrictions and investigation checklists.

Nothing here calls a model. The review queue uses it to label proposals, and the AI panel shows its checklist,
labelled as rule-based, when no model response is available.
"""
from sqlalchemy import select

from ..corporate_actions import service as corporate
from ..financial_engine.money import parse_decimal
from ..models import entities as m
from ..offsets import service as offsets
from ..reconciliation.assess import LOCKED
from ..rules_engine.engine import normalize

EXISTING = "Existing transaction correction"
NEW = "New transaction required"
SPLIT = "Stock split"
MERGER = "Merger"
SPINOFF = "Spin-off"
CIL = "Cash in Lieu"
OFFSET = "Offset"
PRICE = "Price correction"
TYPE = "Transaction type correction"
NONE = "No change required"
MANUAL = "Manual investigation"
SCENARIOS = (EXISTING, NEW, SPLIT, MERGER, SPINOFF, CIL, OFFSET, PRICE, TYPE, NONE, MANUAL)

PROTECTED_OUTCOME = "Protected – leave unchanged"
OUTCOMES = ("No action required", "Prepare existing transaction correction", "Prepare new transaction proposal",
            "Prepare corporate-action proposal", "Prepare offset proposal", "Keep in manual investigation",
            PROTECTED_OUTCOME)

EVENT_SCENARIOS = {"STOCK_SPLIT": SPLIT, "MERGER": MERGER, "SPIN_OFF": SPINOFF, "FRACTIONAL": CIL}

STEPS = {
    EXISTING: ["Check the same economic event is not already booked.", "Compare recorded units and approved price.",
               "Review the engine's calculated amount.", "Confirm Units stay unchanged.",
               "Correct the existing record; do not add a new one."],
    NEW: ["Identify the parent transaction.", "Check a separate economic leg is really missing.",
          "Verify account, security, date and currency.", "Check for an existing proposal for the leg.",
          "Propose a new record only with evidence."],
    SPLIT: ["Find the original holding.", "Verify the approved split ratio.",
            "Review calculated adjusted units and price.", "Check value is preserved.",
            "Prepare a separate corporate-action proposal."],
    MERGER: ["Identify outgoing and incoming securities.", "Find the related account transactions.",
             "Verify the approved exchange ratio and effective date.", "Check stock, cash and fractional amounts.",
             "Do not assume missing merger terms."],
    SPINOFF: ["Identify parent and child securities.", "Verify the distribution ratio.",
              "Verify the approved allocation percentage.", "Review calculated parent and child values.",
              "Check for a duplicate child transaction."],
    CIL: ["Find the fractional entitlement.", "Check whole shares delivered.", "Verify the approved fractional price.",
          "Check cash has not already been paid.", "Avoid a duplicate Cash in Lieu proposal."],
    OFFSET: ["Review the outstanding signed balance.", "Find existing offset records.",
             "Match account, security, currency and date.", "Check for duplicates.",
             "Suggest an offset only with evidence."],
    PRICE: ["Verify the approved price source and date.", "Compare with eligible reference transactions.",
            "Review the engine's calculated amount.", "Confirm Units stay unchanged."],
    TYPE: ["Read the original note and type.", "Confirm the approved rule mapping applies.",
           "Check related transactions for the same event.", "Keep Description and Notes unchanged."],
    NONE: ["Review the validations that passed.", "No proposal is needed."],
    MANUAL: ["Review the reasons recorded for this transaction.", "Find related history for the security.",
             "Request the missing evidence.", "Keep the record unchanged until evidence is held."],
}

EVIDENCE_TEXT = {
    "MISSING_REFERENCE_PRICE": "Approved reference price for the security and date.",
    "MISSING_SECURITY_ID": "Security identifier.", "UNKNOWN_SECURITY": "A known security identifier.",
    "MISSING_UNITS": "Recorded units.", "MISSING_DATE": "Transaction or effective date.",
    "UNKNOWN_MAPPING": "Approved transaction-type mapping for the note.",
    "CURRENCY_MISMATCH": "Confirmation of the transaction currency.",
    "CALCULATED_AMOUNT": "Explanation of the differing calculated amount.",
    "DUPLICATE_TRANSACTION": "Confirmation of which record is the duplicate.",
    "MANUAL_": "Business confirmation of the mapping.",
    "HISTORY_MISMATCH": "Reason the upload differs from stored history.",
    "CORPORATE_ACTION_": "Custodian detail for the corporate-action booking.",
}


class Context:
    """Corporate events, entitled positions and balances, loaded once."""

    def __init__(self, session):
        self.session = session
        securities = {s.id: s.security_id for s in session.scalars(select(m.Security))}
        accounts = {a.id: a.account_number for a in session.scalars(select(m.Account))}
        symbols = {s.id: s.symbol for s in session.scalars(select(m.Security))}
        positions: dict = {}
        for p in session.scalars(select(m.CorporateActionPosition)):
            positions.setdefault(p.corporate_action_id, set()).add(accounts[p.account_id])
        self.events = [{
            "id": e.id, "event_id": e.event_id, "type": e.event_type,
            "date": e.effective_date.isoformat() if e.effective_date else None,
            "securities": {securities.get(e.source_security_id), securities.get(e.target_security_id)} - {None},
            "accounts": positions.get(e.id, set()),
        } for e in session.scalars(select(m.CorporateAction))]
        self.balances = {(g["account_number"], g["symbol"], g["currency"]): g for g in offsets.groups(session)
                         if g["residual"].strip("-0.")}
        self.symbols = {securities[i]: symbols[i] for i in securities}
        self._missing: dict = {}

    def events_for(self, row) -> list[dict]:
        return [e for e in self.events
                if row.get("security_id") in e["securities"] and e["date"] == (row.get("effective_date") or "")[:10]
                and (not e["accounts"] or row.get("account_number") in e["accounts"])]

    def balance_for(self, row):
        key = (row.get("account_number"), self.symbols.get(row.get("security_id")), row.get("currency"))
        return self.balances.get(key)

    def missing_legs(self, event, account_number) -> list[dict]:
        if event["id"] not in self._missing:
            self._missing[event["id"]] = corporate.evaluate(self.session, event["id"])
        for account in self._missing[event["id"]]["accounts"]:
            if account["account_number"] == account_number:
                return [leg for leg in account["expected_legs"] if leg["status"] == "MISSING"]
        return []


def _differs(a, b) -> bool:
    try:
        return parse_decimal(a) != parse_decimal(b)
    except (ValueError, TypeError):
        return False


def _type_changes(row) -> bool:
    key = lambda t: "".join(ch for ch in (t or "").casefold() if ch.isalnum())
    proposed = row.get("proposed_transaction_type")
    return bool(proposed) and key(proposed) != key(row.get("original_transaction_type"))


def detect(ctx: Context, row: dict) -> list[str]:
    """Evidence-supported possibilities for one proposal, most likely first."""
    status = row.get("final_status")
    if status in LOCKED or status == "NO_ACTION":
        return [NONE]
    found = [EVENT_SCENARIOS[e["type"]] for e in ctx.events_for(row) if e["type"] in EVENT_SCENARIOS]
    reasons = row.get("correction_reason") or ""
    if "MANUAL_FC_CIL" in reasons or "cash in lieu" in normalize(row.get("original_notes")):
        found.append(CIL)
    amount_changes = _differs(row.get("original_amount"), row.get("proposed_amount"))
    if amount_changes:
        found.append(EXISTING)
    if _type_changes(row):
        found.append(TYPE)
    if _differs(row.get("original_unit_price"), row.get("proposed_unit_price")):
        found.append(PRICE)
    if ctx.balance_for(row):
        found.append(OFFSET)
    if status in ("EXCEPTION", "MANUAL_REVIEW") or not found:
        found.append(MANUAL)
    return list(dict.fromkeys(found))


def restrictions(row: dict) -> list[str]:
    if row.get("final_status") in LOCKED:
        return ["Protected record: no field may be changed.", "Never include in an export."]
    return ["Transaction ID, Description and Notes stay unchanged.",
            "Original type, units, price, amount and date stay on record.",
            "Units are locked for Bad Amount corrections.",
            "An Analyst decision is required."]


def required_evidence(ctx: Context, row: dict) -> list[str]:
    reasons = row.get("correction_reason") or ""
    needed = [text for code, text in EVIDENCE_TEXT.items() if code in reasons]
    for event in ctx.events_for(row):
        evaluation = corporate.evaluate(ctx.session, event["id"])
        for account in evaluation["accounts"]:
            if account["account_number"] == row.get("account_number"):
                needed += [f"{note[:1].upper()}{note[1:]}." for note in account["missing_information"]]
    return list(dict.fromkeys(needed))[:5]


def suggested_outcome(ctx: Context, row: dict, scenarios: list[str]) -> str:
    status = row.get("final_status")
    if status in LOCKED:
        return PROTECTED_OUTCOME
    if status == "NO_ACTION":
        return "No action required"
    if status in ("EXCEPTION", "MANUAL_REVIEW", "NOT_EVALUATED"):
        return "Keep in manual investigation"
    if any(ctx.missing_legs(e, row.get("account_number")) for e in ctx.events_for(row)):
        return "Prepare corporate-action proposal"
    if row.get("proposed_amount") is not None or _type_changes(row):
        return "Prepare existing transaction correction"
    if OFFSET in scenarios:
        return "Prepare offset proposal"
    return "Keep in manual investigation"


def passed_validations(row: dict) -> list[str]:
    if row.get("final_status") != "NO_ACTION":
        return []
    return ["No exclusion or protection rule matched.", "Recorded amount agrees with units x price.",
            "No approved mapping changes the transaction type."]


def checklist(ctx: Context, row: dict) -> dict:
    """The rule-based answer. It has no confidence: that is only ever reported for a model response."""
    scenarios = detect(ctx, row)
    steps = STEPS[scenarios[0]]
    if row.get("final_status") in LOCKED:
        steps = ["Leave the record unchanged.", "Confirm the exclusion reason is recorded."]
    return {
        "possible_scenarios": [{"scenario": s, "certainty": "possible"} for s in scenarios[:3]],
        "next_steps": steps[:5],
        "required_evidence": required_evidence(ctx, row) or passed_validations(row),
        "suggested_outcome": suggested_outcome(ctx, row, scenarios),
        "confidence": None, "confidence_reason": None, "answer": None, "evidence_transaction_ids": [],
        "restrictions": restrictions(row), "warnings": [],
    }
