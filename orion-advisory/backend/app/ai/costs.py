"""AI cost estimation from configurable prices. No AWS prices are built in."""
from decimal import Decimal

from sqlalchemy import func, select

from ..financial_engine.money import parse_decimal, plain, round_places
from ..models import entities as m
from ..repositories import core

PRICE_KEYS = ("input_per_1k_tokens", "output_per_1k_tokens", "guardrail_per_1k_text_units")


def prices(session) -> dict:
    stored = core.setting(session, "ai_pricing", {})
    return {k: parse_decimal(stored.get(k) or "0") for k in PRICE_KEYS}


def cost_of(session, input_tokens, output_tokens) -> Decimal:
    p = prices(session)
    return (Decimal(input_tokens) * p["input_per_1k_tokens"]
            + Decimal(output_tokens) * p["output_per_1k_tokens"]) / 1000


def recorded_usage(session) -> dict:
    requests = session.scalar(select(func.count()).select_from(m.AiLog))
    # Only tokens a model really consumed count; local-mode estimates are excluded from usage and cost.
    row = session.execute(select(func.count(), func.coalesce(func.sum(m.AiLog.input_tokens), 0),
                                 func.coalesce(func.sum(m.AiLog.output_tokens), 0))
                          .where(m.AiLog.mode == "bedrock")).one()
    return {"requests": requests, "bedrock_requests": row[0], "input_tokens": row[1], "output_tokens": row[2],
            "estimated_cost": plain(round_places(cost_of(session, row[1], row[2]), 4)),
            "pricing_configured": any(prices(session).values())}


def estimate(session, *, monthly_transactions: int, percent_to_ai: Decimal, input_tokens: int, output_tokens: int,
             guardrails: bool, rows_per_batch: int = 100, model_id: str = "", region: str = "") -> dict:
    if min(monthly_transactions, input_tokens, output_tokens) < 0 or not 0 <= percent_to_ai <= 100:
        raise core.DomainError("volumes must be non-negative and percentage between 0 and 100")
    p = prices(session)
    requests = Decimal(monthly_transactions) * percent_to_ai / 100
    input_cost = requests * input_tokens / 1000 * p["input_per_1k_tokens"]
    output_cost = requests * output_tokens / 1000 * p["output_per_1k_tokens"]
    # Assumption: one text unit per 1,000 characters, about 4 characters per token, input and output assessed.
    text_units = requests * (Decimal(input_tokens * 4) / 1000 + Decimal(output_tokens * 4) / 1000)
    guardrail_cost = text_units / 1000 * p["guardrail_per_1k_text_units"] if guardrails else Decimal(0)
    total = input_cost + output_cost + guardrail_cost
    per_txn = total / monthly_transactions if monthly_transactions else Decimal(0)
    money = lambda v, places=2: plain(round_places(v, places))
    return {"model_id": model_id, "region": region, "ai_requests": money(requests, 0),
            "input_cost": money(input_cost), "output_cost": money(output_cost),
            "guardrail_cost": money(guardrail_cost), "total_monthly_cost": money(total),
            "cost_per_transaction": money(per_txn, 6), "cost_per_batch": money(per_txn * rows_per_batch, 4),
            "pricing_configured": any(p.values()), "recorded": recorded_usage(session),
            "disclaimer": "Estimate from administrator-entered prices; not an AWS bill. "
                          "Check current AWS published pricing for the chosen model and region."}
