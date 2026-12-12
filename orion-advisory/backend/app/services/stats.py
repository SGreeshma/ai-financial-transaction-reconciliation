"""Evidence-backed pattern analysis for a selected reconciliation workspace."""
import json
import re
import uuid
from collections import Counter, defaultdict

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from ..ai import bedrock
from ..ai.tracing import Trace, estimate_tokens
from ..reconciliation import service as reconciliation
from ..repositories import core
from ..models import entities as m
from ..rules_engine.engine import normalize

PROMPT_VERSION = "reconciliation-patterns-1"
SYSTEM = (
    "You identify recurring operational patterns from aggregate financial transaction data. "
    "Use only the supplied candidate patterns. Do not invent counts, causes, accounts, or transaction details. "
    "Return one JSON object with insights: an array of objects containing pattern_id, observation, and suggested_check. "
    "Use only supplied pattern IDs, include at most six insights, and keep each text field under 40 words. "
    "Do not recommend approving or changing transactions."
)


class Insight(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pattern_id: str
    observation: str = Field(max_length=240)
    suggested_check: str = Field(max_length=240)


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insights: list[Insight] = Field(max_length=6)


def _reason_codes(row: dict) -> list[str]:
    reason = row.get("correction_reason") or row.get("reason") or ""
    codes = []
    for part in str(reason).split(";"):
        code = part.strip().split(":", 1)[0].strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]{2,}", code):
            codes.append(code)
    return list(dict.fromkeys(codes))


def _pattern(pattern_id: str, title: str, count: int, **evidence) -> dict:
    return {"pattern_id": pattern_id, "title": title, "count": count, "evidence": evidence}


def analyze(session, actor: str, *, household_id=None, person_id=None, account_id=None) -> dict:
    rows = reconciliation.unified(session, household_id=household_id, person_id=person_id,
                                  account_id=account_id)["rows"]
    allowed_types = {normalize(item.get("transaction_type")): item.get("transaction_type")
                     for item in core.setting(session, "transaction_types", []) if item.get("transaction_type")}
    known_symbols = {security.symbol for security in session.scalars(select(m.Security))}
    issues = Counter()
    issue_by_type = Counter()
    issue_by_security = Counter()
    types = Counter()
    rule_matches = Counter()
    statuses = Counter()
    daily = defaultdict(Counter)
    for row in rows:
        status = row.get("final_status", "NOT_EVALUATED")
        statuses[status] += 1
        codes = _reason_codes(row)
        day = str(row.get("effective_date") or row.get("date") or row.get("transaction_date") or "")[:10]
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            daily[day]["transactions"] += 1
            if codes or status in ("EXCEPTION", "MANUAL_REVIEW"):
                daily[day]["flagged"] += 1
        raw_type = row.get("original_transaction_type") or ""
        txn_type = allowed_types.get(normalize(raw_type), "Unmapped transaction type")
        types[txn_type] += 1
        if row.get("rule_id"):
            rule_matches[row["rule_id"]] += 1
        for code in codes:
            issues[code] += 1
            issue_by_type[(code, txn_type)] += 1
            symbol = row.get("symbol") if row.get("symbol") in known_symbols else None
            if symbol:
                issue_by_security[(code, symbol)] += 1

    candidates = []
    for code, count in issues.most_common(8):
        if count >= 2:
            candidates.append(_pattern(f"issue:{code}", f"Recurring issue: {code}", count,
                                       issue_code=code))
    for (code, txn_type), count in issue_by_type.most_common(8):
        if count >= 2:
            candidates.append(_pattern(f"type:{code}:{txn_type}", f"{code} on {txn_type}", count,
                                       issue_code=code, transaction_type=txn_type))
    for (code, symbol), count in issue_by_security.most_common(8):
        if count >= 2:
            candidates.append(_pattern(f"security:{code}:{symbol}", f"{code} on security {symbol}", count,
                                       issue_code=code, security=symbol))
    for code, count in rule_matches.most_common(5):
        if count >= 2:
            candidates.append(_pattern(f"rule:{code}", f"Repeated use of rule {code}", count, rule_id=code))
    candidates = candidates[:24]

    aggregates = {
        "rows_analyzed": len(rows),
        "statuses": dict(statuses.most_common()),
        "transaction_types": dict(types.most_common(10)),
        "issue_codes": dict(issues.most_common(10)),
        "rule_matches": dict(rule_matches.most_common(10)),
        "daily_trend": [{"date": day, **daily[day]} for day in sorted(daily)[-30:]],
        "candidate_patterns": candidates,
    }
    cfg = bedrock.config()
    trace = Trace()
    request_id = str(uuid.uuid4())
    prompt = json.dumps(aggregates, sort_keys=True, default=str)
    # Persist an observability record for both live and local analysis.
    log = m.AiLog(actor=actor, purpose="patterns", mode="bedrock" if cfg["mode"] == "bedrock" else "local",
                  model_id=(cfg["model_id"] or None) if cfg["mode"] == "bedrock" else "rule-based",
                  prompt_version=PROMPT_VERSION, request_id=request_id)
    insights, status, source = [], "MODE_LOCAL", "RULE_BASED"
    ai_succeeded = False
    if cfg["mode"] == "bedrock":
        try:
            reply = bedrock.invoke(SYSTEM, prompt, trace=trace)
            log.request_id = reply["request_id"] or request_id
            log.input_tokens, log.output_tokens = reply["input_tokens"], reply["output_tokens"]
            log.guardrail_outcome = reply["guardrail"]
            text = reply["text"].strip()
            start, end = text.find("{"), text.rfind("}")
            data = Reply.model_validate(json.loads(text[start:end + 1]))
            allowed = {p["pattern_id"] for p in candidates}
            insights = [i.model_dump() for i in data.insights if i.pattern_id in allowed]
            status, source = "OK", "AI"
            ai_succeeded = True
            if len(insights) != len(data.insights):
                status = "INVALID_REFERENCES_DISCARDED"
        except bedrock.AiUnavailable as exc:
            status = exc.code
            log.error_status, log.guardrail_outcome = exc.code[:60], exc.guardrail
            log.input_tokens = exc.usage.get("input_tokens", 0)
            log.output_tokens = exc.usage.get("output_tokens", 0)
        except (json.JSONDecodeError, ValidationError):
            status = "INVALID_JSON"
            log.error_status = status
        source = "AI" if ai_succeeded else "RULE_BASED"
    else:
        log.tokens_estimated = True
        log.input_tokens, log.output_tokens = estimate_tokens(prompt), 0
        log.guardrail_outcome = "NOT_APPLICABLE"
    log.latency_ms, log.trace = trace.total_ms(), trace.spans
    session.add(log)
    session.flush()
    return {"aggregates": aggregates, "insights": insights, "source": source, "ai_status": status,
            "message": "AI pattern analysis completed." if source == "AI" else
            "AI is not available in the current mode; showing database-derived pattern candidates.",
            "trace_id": log.id}
