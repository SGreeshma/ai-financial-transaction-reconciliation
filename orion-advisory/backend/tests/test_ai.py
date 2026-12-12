import json

import pytest
from sqlalchemy import select

from app.ai import service as ai
from app.ai.masking import Masker
from app.models import db
from app.models import entities as m


class FakeBedrock:
    def __init__(self, reply=None, guardrail="NONE", guardrail_error=None, model_error=None):
        self.reply, self.guardrail = reply, guardrail
        self.guardrail_error, self.model_error = guardrail_error, model_error
        self.sent = None

    def apply_guardrail(self, **kwargs):
        if self.guardrail_error:
            raise self.guardrail_error
        return {"action": self.guardrail, "assessments": [{"topicPolicy": {"topics": [{"action": "BLOCKED"}]}}]}

    def converse(self, **kwargs):
        if self.model_error:
            raise self.model_error
        self.sent = kwargs["messages"][0]["content"][0]["text"]
        return {"output": {"message": {"content": [{"text": self.reply}]}},
                "usage": {"inputTokens": 120, "outputTokens": 30}, "ResponseMetadata": {"RequestId": "req-1"}}


def reply(**extra):
    return json.dumps({"recommendation_status": "SUGGESTED_REVIEW", "explanation": "TXN_1 matches.", **extra})


@pytest.fixture
def bedrock_row(uploaded, monkeypatch):
    for key, value in (("RECONCILIATION_AI_MODE", "bedrock"), ("BEDROCK_MODEL_ID", "test-model"),
                       ("BEDROCK_GUARDRAIL_ID", "gr"), ("BEDROCK_GUARDRAIL_VERSION", "1")):
        monkeypatch.setenv(key, value)
    ai._cache.clear()
    return uploaded.rows()[2]["id"]


def run(ident, client):
    with db.SessionLocal.begin() as s:
        result = ai.explain(s, ident, "analyst", client=client)
    with db.SessionLocal() as s:
        return result, s.scalars(select(m.AiLog).order_by(m.AiLog.id.desc())).first()


def test_structured_output_masking_and_usage(bedrock_row):
    fake = FakeBedrock(reply(suggested_price="999", suggested_transaction_type="Invented",
                             rule_id="NOPE", evidence_transaction_ids=["FAKE-1"]))
    result, log = run(bedrock_row, fake)
    rec = result["recommendation"]
    assert (rec["suggested_price"], rec["suggested_transaction_type"], rec["rule_id"]) == (None, None, None)
    assert rec["evidence_transaction_ids"] == [] and rec["requires_manual_review"] and len(rec["warnings"]) == 4
    for secret in ("DEMO-ACC", "Household Sample", "Sample Person", "H300101", "QID-0001"):
        assert secret not in fake.sent
    assert (log.input_tokens, log.output_tokens, log.request_id, log.guardrail_outcome) == (120, 30, "req-1", "PASSED")
    with db.SessionLocal() as s:  # advisory only: financial values untouched
        change = s.get(m.ProposedChange, bedrock_row)
        assert str(change.proposed_amount) == "2000.00" and change.final_status == "NEEDS_REVIEW"


@pytest.mark.parametrize("fake,status", [
    (FakeBedrock("not json"), "INVALID_JSON"),
    (FakeBedrock(guardrail_error=RuntimeError("down")), "GUARDRAIL_ERROR:RuntimeError"),
    (FakeBedrock(guardrail="GUARDRAIL_INTERVENED"), "GUARDRAIL_BLOCKED"),
    (FakeBedrock(model_error=TimeoutError()), "MODEL_TIMEOUT:TimeoutError"),
    (FakeBedrock(model_error=ConnectionError()), "MODEL_UNAVAILABLE:ConnectionError"),
])
def test_failures_route_to_manual_review(bedrock_row, fake, status):
    result, log = run(bedrock_row, fake)
    assert result["status"] == status and result["recommendation"]["recommendation_status"] == "MANUAL_REVIEW"
    assert log.error_status
    if status.startswith("GUARDRAIL"):
        assert fake.sent is None  # the model was never called


def test_cache_never_returns_another_rows_ids(bedrock_row, monkeypatch):
    from app.ai import bedrock

    calls = []
    monkeypatch.setattr(bedrock, "invoke", lambda *a, **k: calls.append(1) or {
        "text": reply(), "guardrail": "PASSED", "input_tokens": 1, "output_tokens": 1, "request_id": "r"})
    with db.SessionLocal.begin() as s:
        first = ai.explain(s, bedrock_row, "analyst")
    with db.SessionLocal.begin() as s:
        second = ai.explain(s, bedrock_row, "analyst")
    assert len(calls) == 1 and second["status"] == "CACHED"
    assert first["recommendation"]["explanation"] == second["recommendation"]["explanation"]


def test_no_guardrail_no_call(bedrock_row, monkeypatch):
    monkeypatch.setenv("BEDROCK_GUARDRAIL_ID", "")
    fake = FakeBedrock(reply())
    result, _ = run(bedrock_row, fake)
    assert result["status"] == "GUARDRAIL_NOT_CONFIGURED" and fake.sent is None


def test_no_guardrail_allowed_in_development(bedrock_row, monkeypatch):
    monkeypatch.setenv("BEDROCK_GUARDRAIL_ID", "")
    monkeypatch.setenv("BEDROCK_ALLOW_NO_GUARDRAIL", "true")
    monkeypatch.setenv("RECONCILIATION_ENV", "development")
    fake = FakeBedrock(reply(), guardrail_error=AssertionError("guardrail must not be called"))
    result, log = run(bedrock_row, fake)
    assert result["status"] != "GUARDRAIL_NOT_CONFIGURED" and fake.sent is not None
    assert "DEMO-ACC" not in fake.sent  # masking still applies without a guardrail
    assert log.guardrail_outcome == "SKIPPED"


def test_no_guardrail_switch_ignored_outside_development(bedrock_row, monkeypatch):
    monkeypatch.setenv("BEDROCK_GUARDRAIL_ID", "")
    monkeypatch.setenv("BEDROCK_ALLOW_NO_GUARDRAIL", "true")
    monkeypatch.setenv("RECONCILIATION_ENV", "production")
    fake = FakeBedrock(reply())
    result, _ = run(bedrock_row, fake)
    assert result["status"] == "GUARDRAIL_NOT_CONFIGURED" and fake.sent is None


def test_local_mode_and_missing_evidence(uploaded):
    result = uploaded.post(f"/ai/explain/{uploaded.rows()[26]['id']}").json()
    assert result["mode"] == "local"
    assert any("MISSING_REFERENCE_PRICE" in x for x in result["recommendation"]["missing_information"])
    unknown = uploaded.post(f"/ai/explain/{uploaded.rows()[34]['id']}").json()["recommendation"]
    assert unknown["suggested_transaction_type"] is None and unknown["recommendation_status"] == "MANUAL_REVIEW"
    answer = uploaded.post("/ai/query", {"batch_id": 1, "question": "show exception rows"}).json()
    assert "33 rows" in answer["answer"]


def test_masker_round_trip():
    masker = Masker({"ACCT": ["DEMO-ACC-0001"]})
    masked = masker.mask("DEMO-ACC-0001 a@b.com 123456789")
    assert masked == "ACCT_1 EMAIL_1 NUMBER_1"
    assert masker.unmask(masked) == "DEMO-ACC-0001 a@b.com 123456789"


def test_cost_estimate(api):
    api.client.put("/api/settings/ai_pricing", headers=api.headers("admin"), json={"value": {
        "input_per_1k_tokens": "0.003", "output_per_1k_tokens": "0.015", "guardrail_per_1k_text_units": "0"}})
    body = {"monthly_transactions": 10000, "percent_to_ai": "10", "input_tokens": 1000, "output_tokens": 200}
    r = api.post("/ai/cost-estimate", body).json()
    assert (r["input_cost"], r["output_cost"], r["total_monthly_cost"]) == ("3.00", "3.00", "6.00")
