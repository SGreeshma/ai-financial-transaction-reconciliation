"""Local traces of AI calls: timed steps, total ms, real or estimated tokens, and the /ai/traces endpoint."""
import json

from sqlalchemy import select

from app.ai import investigation
from app.ai.tracing import Trace, estimate_tokens
from app.models import db
from app.models import entities as m

from .test_ai import FakeBedrock, bedrock_row, reply, run  # noqa: F401  (bedrock_row is a fixture)


def names(log):
    return [step["name"] for step in log.trace]


def test_trace_times_steps_and_records_failures():
    trace = Trace()
    with trace.span("ok") as step:
        step["input_tokens"] = 5
    try:
        with trace.span("broken"):
            raise ValueError("x")
    except ValueError:
        pass
    ok, broken = trace.spans
    assert (ok["status"], ok["input_tokens"], broken["status"]) == ("OK", 5, "ValueError")
    assert all(isinstance(s["ms"], float) and s["ms"] >= 0 for s in trace.spans)
    assert estimate_tokens("abcd" * 10) == 10 and estimate_tokens("") == 0


def test_local_investigation_is_traced_with_estimated_tokens(uploaded):
    ident = uploaded.rows()[2]["id"]
    result = uploaded.post(f"/ai/investigate/{ident}", {"question": "why?"}).json()
    with db.SessionLocal() as s:
        log = s.scalars(select(m.AiLog).order_by(m.AiLog.id.desc())).first()
    assert (log.mode, log.purpose, log.change_id, log.tokens_estimated) == ("local", "investigate", ident, True)
    assert names(log) == ["Load proposal", "Gather evidence", "Mask and build prompt"]
    assert log.input_tokens > 0 and log.output_tokens == 0 and log.latency_ms >= 0
    timing = result["timing"]
    assert timing["tokens_estimated"] and timing["input_tokens"] == log.input_tokens and timing["trace_id"] == log.id
    # the conversation history carries the same timing
    assert uploaded.get(f"/ai/investigations/{ident}").json()[-1]["timing"]["trace_id"] == log.id
    # estimates never count as real usage or cost
    assert uploaded.get("/ai/status").json()["usage"]["input_tokens"] == 0


def test_bedrock_explain_traces_each_step_with_real_tokens(bedrock_row):  # noqa: F811
    _, log = run(bedrock_row, FakeBedrock(reply()))
    assert (log.mode, log.tokens_estimated, log.change_id) == ("bedrock", False, bedrock_row)
    assert names(log) == ["Load proposal", "Mask and build prompt", "Connect to Bedrock", "Guardrail (input)",
                          "Model", "Guardrail (output)", "Validate reply"]
    model = next(s for s in log.trace if s["name"] == "Model")
    assert (model["input_tokens"], model["output_tokens"]) == (120, 30)
    assert (log.input_tokens, log.output_tokens) == (120, 30)


def test_bedrock_failure_marks_the_failing_step(bedrock_row):  # noqa: F811
    _, log = run(bedrock_row, FakeBedrock(model_error=TimeoutError()))
    model = next(s for s in log.trace if s["name"] == "Model")
    assert model["status"].startswith("MODEL_TIMEOUT") and "Guardrail (output)" not in names(log)


def test_bedrock_investigation_validates_reply_in_its_own_step(bedrock_row, monkeypatch):  # noqa: F811
    fake = FakeBedrock(json.dumps({"possible_scenarios": [{"scenario": "Price correction"}],
                                   "next_steps": ["Check the price table."], "suggested_outcome": "No action required",
                                   "confidence": "Low"}))
    with db.SessionLocal.begin() as s:
        investigation.investigate(s, bedrock_row, "analyst", client=fake)
    with db.SessionLocal() as s:
        log = s.scalars(select(m.AiLog).order_by(m.AiLog.id.desc())).first()
    assert names(log)[-1] == "Validate reply" and log.input_tokens == 120


def test_traces_endpoint_lists_newest_first_with_transaction(uploaded):
    first, second = uploaded.rows()[2], uploaded.rows()[3]
    uploaded.post(f"/ai/investigate/{first['id']}", {})
    uploaded.post(f"/ai/explain/{second['id']}")
    traces = uploaded.get("/ai/traces").json()
    assert [t["purpose"] for t in traces[:2]] == ["explain", "investigate"]
    assert traces[0]["transaction_id"] == second["transaction_id"] and traces[0]["trace"]
    assert traces[1]["tokens_estimated"] is True
