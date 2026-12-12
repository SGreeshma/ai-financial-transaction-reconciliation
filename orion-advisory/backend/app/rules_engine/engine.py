"""Deterministic rule matching. Pure: takes plain dicts, never mutates them. No fuzzy matching."""
import re
from datetime import date

# Evaluation order of rule categories (lower wins). Within a category, `priority` decides.
CATEGORY_RANK = {"PROTECTED": 1, "REVERSED": 2, "EXCLUSION": 3, "ZERO_VALUE": 4,
                 "MAPPING": 5, "MANUAL_REVIEW": 6}
MATCH_TYPES = ("EXACT", "NORMALIZED", "CASE_INSENSITIVE", "PHRASE", "REGEX", "FIELD_ZERO")


def normalize(text: str | None) -> str:
    """Comparison form only; the stored source text is never altered."""
    return re.sub(r"\s+", " ", (text or "").casefold()).strip(" .;:,!-")


def _text_matches(pattern: str, value: str, match_type: str) -> bool:
    value = value or ""
    if match_type == "EXACT":
        return value == pattern
    if match_type == "CASE_INSENSITIVE":
        return value.casefold() == pattern.casefold()
    if match_type == "NORMALIZED":
        return normalize(value) == normalize(pattern)
    if match_type == "PHRASE":
        return re.search(rf"(?<!\w){re.escape(normalize(pattern))}(?!\w)", normalize(value)) is not None
    if match_type == "REGEX":
        return re.search(pattern, value, re.IGNORECASE) is not None
    return False


def rule_effective(rule: dict, on: date | None) -> bool:
    if not rule.get("active_status", True) or rule.get("approval_status", "APPROVED") != "APPROVED":
        return False
    if on is None:
        return True
    start, end = rule.get("effective_from"), rule.get("effective_to")
    return (start is None or on >= start) and (end is None or on <= end)


def rule_matches(rule: dict, ctx: dict) -> bool:
    """ctx: notes, transaction_type, side, transaction_status, account_number, security_id,
    price_table_price, calculated_amount (Decimal or None)."""
    side = rule.get("transaction_side")
    if side and normalize(side) != normalize(ctx.get("side")):
        return False
    for key in ("account_number", "security_id"):
        if rule.get(key) and rule[key] != ctx.get(key):
            return False
    existing = rule.get("existing_transaction_type")
    if existing and normalize(existing) != normalize(ctx.get("transaction_type")):
        return False
    match_type, pattern = rule.get("match_type"), rule.get("notes_pattern") or ""
    if match_type == "FIELD_ZERO":
        value = ctx.get(rule.get("match_field"))
        return value is not None and value == 0
    if not pattern:
        return bool(existing)
    fields = [f.strip() for f in (rule.get("match_field") or "notes").split(",")]
    return any(_text_matches(pattern, ctx.get(f) or "", match_type or "NORMALIZED") for f in fields)


def evaluate(rules: list[dict], ctx: dict, on: date | None = None) -> dict:
    """Return the deciding outcome plus every matched rule (all reasons are retained)."""
    matched = sorted(
        (r for r in rules if rule_effective(r, on) and rule_matches(r, ctx)),
        key=lambda r: (CATEGORY_RANK[r["rule_category"]], r.get("priority", 100), r["rule_code"]),
    )
    blocking = [r for r in matched if r["rule_category"] in ("PROTECTED", "REVERSED", "EXCLUSION", "ZERO_VALUE")]
    mappings = [r for r in matched if r["rule_category"] == "MAPPING"]
    manual = [r for r in matched if r["rule_category"] == "MANUAL_REVIEW"]

    result = {"outcome": "MANUAL_REVIEW", "rule": None, "target_transaction_type": None,
              "matched": matched, "reasons": [f"{r['rule_code']}: {r['rule_name']}" for r in matched]}
    if blocking:
        top = blocking[0]
        result["rule"] = top
        result["outcome"] = {"PROTECTED": "PROTECTED", "REVERSED": "SKIPPED_REVERSED",
                             "EXCLUSION": "EXCLUDED", "ZERO_VALUE": "ZERO_VALUE"}[top["rule_category"]]
        return result
    if manual:
        # An explicit manual-review rule overrides a mapping: ambiguity is never auto-approved.
        result["rule"] = manual[0]
        return result
    if mappings:
        best = [r for r in mappings if r.get("priority", 100) == mappings[0].get("priority", 100)]
        targets = {r["target_transaction_type"] for r in best}
        if len(targets) > 1:
            result["reasons"].append("CONFLICTING_MAPPINGS: equal-priority rules disagree")
            return result
        top = mappings[0]
        result.update(rule=top, target_transaction_type=top["target_transaction_type"],
                      outcome="MANUAL_REVIEW" if top.get("manual_review_required") else "MAPPED")
        return result
    result["reasons"].append("UNKNOWN_MAPPING: no approved mapping")
    return result
