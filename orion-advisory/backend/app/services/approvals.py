"""Eligibility checks for Analyst-controlled bulk decisions in the Review Queue."""
from ..reconciliation import service as reconciliation


def ineligible_reason(change) -> str | None:
    reasons = change.correction_reason or ""
    if change.final_status in reconciliation.LOCKED:
        return "protected or excluded record"
    if change.final_status not in ("NEEDS_REVIEW", "IN_PROGRESS"):
        return "proposal is not open for review"
    if None in (change.proposed_transaction_type, change.proposed_unit_price, change.proposed_amount):
        return "type, price or amount is missing"
    if any(code in reasons for code in reconciliation.SOURCE_BLOCKERS + ("DUPLICATE_TRANSACTION",)):
        return "source data problem"
    if "MISSING_REFERENCE_PRICE" in reasons:
        return "mandatory price evidence is missing"
    return None
