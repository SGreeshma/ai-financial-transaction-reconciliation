"""Client workspace, AI investigation, bulk approvals, audit hashing and files."""
import json
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.ai import health, investigation
from app.audit import service as audit
from app.models import db
from app.models import entities as m
from app.services import scenarios as sc

from .test_ai import FakeBedrock


@pytest.fixture
def bedrock_mode(monkeypatch):
    for key, value in (("RECONCILIATION_AI_MODE", "bedrock"), ("BEDROCK_MODEL_ID", "test-model"),
                       ("BEDROCK_GUARDRAIL_ID", "gr"), ("BEDROCK_GUARDRAIL_VERSION", "1")):
        monkeypatch.setenv(key, value)
    health._last.clear()


def model_reply(**extra):
    return json.dumps({
        "possible_scenarios": [{"scenario": sc.EXISTING, "certainty": "likely"}],
        "next_steps": ["1. Compare the recorded amount with the engine amount."],
        "required_evidence": [], "suggested_outcome": "Prepare existing transaction correction",
        "confidence": "High", "confidence_reason": "Price table value is present.", **extra})


def investigate(ident, client, question=None):
    with db.SessionLocal.begin() as s:
        return investigation.investigate(s, ident, "analyst", question, client=client)


def test_demo_accounts_hide_a_chosen_password(api, monkeypatch):
    shown = api.client.get("/api/auth/demo").json()
    assert [a["username"] for a in shown["accounts"]] == ["analyst", "checker", "admin", "auditor"]
    assert shown["password"] == "ReconcileDemo!2026"
    monkeypatch.setenv("RECONCILIATION_DEV_PASSWORD", "something-private")
    assert api.client.get("/api/auth/demo").json()["password"] is None
    monkeypatch.setenv("RECONCILIATION_ENV", "production")
    assert api.client.get("/api/auth/demo").json() == {"accounts": [], "password": None}


def test_clients_overview_and_runs_do_not_duplicate(uploaded):
    first = uploaded.post("/reconciliation/run", {"household_id": 1}).json()
    count = len(uploaded.get("/queue?household_id=1").json())
    second = uploaded.post("/reconciliation/run", {"household_id": 1}).json()
    assert (second["created"], second["updated"]) == (0, 0) and second["run_id"] != first["run_id"]
    assert len(uploaded.get("/queue?household_id=1").json()) == count

    clients = uploaded.get("/clients").json()
    mine = next(c for c in clients if c["id"] == 1)
    assert (mine["persons"], mine["accounts"], mine["region"]) == (1, 2, "DEMO North")
    assert mine["uploaded_awaiting"] > 0 and mine["last_run"]
    assert next(c for c in clients if c["id"] == 2)["uploaded_awaiting"] == 0

    view = uploaded.get("/overview?household_id=1").json()
    assert view["metrics"]["uploaded_transactions"] == 33
    assert view["metrics"]["exception_reasons"] >= view["metrics"]["open_exceptions"] > 0
    assert view["runs"][0]["run_id"] == second["run_id"] and view["runs"][0]["records_processed"] == count


def test_run_sources_and_preflight(uploaded):
    check = uploaded.post("/reconciliation/preflight", {"household_id": 1, "source": "UPLOADED"}).json()
    assert check["ready"] and check["records"] == 33
    assert uploaded.post("/reconciliation/run", {"household_id": 1, "source": "UPLOADED"}).json()["assessed"] == 0
    history = uploaded.post("/reconciliation/run", {"household_id": 1, "source": "HISTORY"}).json()
    assert history["assessed"] > 0 and history["upload_batches"] == 0
    assert uploaded.post("/reconciliation/run", {"household_id": 2, "batch_id": 1}).status_code == 400
    assert uploaded.post("/reconciliation/run", {"household_id": 1, "source": "X"}).status_code == 400
    assert uploaded.post("/reconciliation/run", {"household_id": 1}, "auditor").status_code == 403


def test_records_include_both_sources_with_masked_accounts(uploaded):
    records = uploaded.get("/records?household_id=1").json()
    assert {r["source_type"] for r in records} == {"HISTORY", "UPLOADED"}
    assert all(r["account_masked"] is None or r["account_masked"].startswith("••••") for r in records)
    row = next(r for r in records if r["transaction_id"] == "QID-0001")
    assert row["description"].startswith("SYNTHETIC") and row["transaction_type"] == "Buy"
    detail = uploaded.get(f"/records/{row['key']}").json()
    assert detail["proposals"][0]["original_description"] == row["description"] and detail["related"]


def test_unavailable_ai_is_labelled_rule_based_without_confidence(uploaded):
    ident = uploaded.rows()[2]["id"]
    result = uploaded.post(f"/ai/investigate/{ident}", {}).json()
    assert (result["source"], result["status"], result["connection"]) == ("RULE_BASED", "MODE_LOCAL", "UNAVAILABLE")
    assert result["response"]["confidence"] is None and result["response"]["next_steps"]
    assert result["response"]["suggested_outcome"] == "Prepare existing transaction correction"
    queue = {r["id"]: r for r in uploaded.get("/queue?household_id=1").json()}
    assert (queue[ident]["ai_status"], queue[ident]["ai_confidence"]) == ("UNAVAILABLE", None)
    assert uploaded.get(f"/ai/investigations/{ident}").json()[0]["actor"] == "analyst"
    assert uploaded.post(f"/ai/investigate/{ident}", {}, "auditor").status_code == 403
    assert uploaded.get("/ai/health").json()["status"] == "UNAVAILABLE"


def test_scenarios_for_locked_and_unchanged_records(uploaded):
    rows = uploaded.rows()
    locked = uploaded.post(f"/ai/investigate/{rows[11]['id']}", {}).json()["response"]
    assert locked["suggested_outcome"] == sc.PROTECTED_OUTCOME
    assert locked["possible_scenarios"][0]["scenario"] == sc.NONE
    unchanged = uploaded.history("account_id=2")["HIST-E05"]
    answer = uploaded.post(f"/ai/investigate/{unchanged['id']}", {}).json()["response"]
    assert answer["suggested_outcome"] == "No action required" and answer["confidence"] is None
    assert "No exclusion or protection rule matched." in answer["required_evidence"]


def test_model_answer_is_structured_masked_and_stored(uploaded, bedrock_mode):
    ident = uploaded.rows()[2]["id"]
    fake = FakeBedrock(model_reply(answer="Check the price table.", evidence_transaction_ids=["TXN_99"]))
    result = investigate(ident, fake, "What next for DEMO-ACC-0001?")
    assert (result["source"], result["status"]) == ("AI", "OK")
    response = result["response"]
    assert response["next_steps"] == ["Compare the recorded amount with the engine amount."]
    assert response["confidence"] == "High" and response["answer"] == "Check the price table."
    assert response["evidence_transaction_ids"] == [] and response["restrictions"]
    for secret in ("DEMO-ACC", "Household Sample", "QID-0001"):
        assert secret not in fake.sent
    with db.SessionLocal() as s:
        change = s.get(m.ProposedChange, ident)
        assert str(change.proposed_amount) == "2000.00" and change.final_status == "NEEDS_REVIEW"
        assert health.status_of("OK") == "CONNECTED"


def test_invented_values_and_unsupported_outcomes_are_removed(uploaded, bedrock_mode):
    ident = uploaded.rows()[2]["id"]
    fake = FakeBedrock(model_reply(
        next_steps=["Use an exchange ratio of 1.37.", "Verify the price source.", "Match it to TXN_404."],
        suggested_outcome="Prepare new transaction proposal"))
    response = investigate(ident, fake)["response"]
    assert response["next_steps"] == ["Verify the price source."]
    assert response["suggested_outcome"] == "Keep in manual investigation" and response["warnings"]
    protected = investigate(uploaded.rows()[11]["id"], FakeBedrock(model_reply()))["response"]
    assert protected["suggested_outcome"] == sc.PROTECTED_OUTCOME


@pytest.mark.parametrize("fake,status,connection", [
    (FakeBedrock("not json"), "INVALID_JSON", "REQUEST_FAILED"),
    (FakeBedrock(guardrail_error=RuntimeError("down")), "GUARDRAIL_ERROR:RuntimeError", "GUARDRAILS_UNAVAILABLE"),
    (FakeBedrock(model_error=TimeoutError()), "MODEL_TIMEOUT:TimeoutError", "REQUEST_FAILED"),
])
def test_ai_failures_fall_back_without_confidence(uploaded, bedrock_mode, fake, status, connection):
    result = investigate(uploaded.rows()[2]["id"], fake)
    assert (result["source"], result["status"], result["connection"]) == ("RULE_BASED", status, connection)
    assert result["response"]["confidence"] is None and result["message"]
    if connection == "GUARDRAILS_UNAVAILABLE":
        assert fake.sent is None


def test_health_is_connected_only_after_a_real_request(env, bedrock_mode):
    with db.SessionLocal.begin() as s:
        assert health.check(s, "admin", client=FakeBedrock("OK"))["status"] == "CONNECTED"
    with db.SessionLocal.begin() as s:
        broken = FakeBedrock(model_error=ConnectionError())
        assert health.check(s, "admin", force=True, client=broken)["status"] == "REQUEST_FAILED"


def test_health_without_guardrail(env, bedrock_mode, monkeypatch):
    monkeypatch.setenv("BEDROCK_GUARDRAIL_ID", "")
    with db.SessionLocal.begin() as s:
        assert health.check(s, "admin")["status"] == "GUARDRAILS_UNAVAILABLE"


def test_bulk_approval_batches(uploaded):
    rows = uploaded.rows()
    for number in (2, 3):
        uploaded.act(rows[number]["id"], "accept")
    ids = [rows[2]["id"], rows[3]["id"]]
    assert uploaded.get("/approvals").status_code == 403
    assert uploaded.post("/approvals/batches", {"ids": ids}).status_code == 403
    pending = uploaded.get("/approvals", "checker").json()["proposals"]
    assert {p["id"] for p in pending if p["eligible"]} == set(ids)
    bad = uploaded.post("/approvals/batches", {"ids": ids + [rows[11]["id"]]}, "checker")
    assert bad.status_code == 409 and "protected" in bad.json()["detail"]
    batch = uploaded.post("/approvals/batches", {"ids": ids}, "checker").json()
    assert (batch["proposal_count"], batch["affected_accounts"], batch["status"]) == (2, 1, "PENDING")
    assert uploaded.post("/approvals/batches", {"ids": ids}, "checker").status_code == 409  # already batched
    done = uploaded.post(f"/approvals/batches/{batch['id']}/action", {"action": "approve"}, "checker").json()
    assert done["status"] == "APPROVED"
    assert {uploaded.rows()[n]["final_status"] for n in (2, 3)} == {"APPROVED"}


def test_missing_price_evidence_is_never_bulk_approved(uploaded):
    ident = uploaded.rows()[26]["id"]  # MISSING_REFERENCE_PRICE
    uploaded.act(ident, "edit", reason="advice", proposed_unit_price="9")
    assert uploaded.act(ident, "accept", reason="advice").status_code == 200
    assert uploaded.post("/approvals/batches", {"ids": [ident]}, "checker").status_code == 409
    result = uploaded.post("/workbench/bulk", {"ids": [ident], "action": "approve"}, "checker").json()
    assert result["done"] == [] and "evidence" in result["failed"][0]["error"]


def test_audit_events_are_hashed_and_append_only(uploaded):
    ident = uploaded.rows()[2]["id"]
    uploaded.act(ident, "accept")
    events = uploaded.get("/audit/events", "auditor").json()
    entry = next(e for e in events if e["event"] == "PROPOSAL_ACCEPT")
    assert (entry["transaction_id"], entry["role"], entry["proposal_id"]) == ("QID-0001", "ANALYST", ident)
    assert entry["rule_version"] and len(entry["event_hash"]) == 64
    with db.SessionLocal() as s:
        stored = s.get(m.AuditLog, entry["event_id"])
        content = {k: getattr(stored, k) for k in ("actor", "action", "entity_type", "entity_id", "before", "after",
                                                   "reason")}
        assert audit.event_hash(content, stored.created_at) == stored.event_hash
        with pytest.raises(Exception):
            s.execute(text("UPDATE audit_logs SET actor = 'x'"))


def test_files_templates_and_exports(uploaded):
    assert uploaded.get("/files/template?fmt=csv").text.lstrip("﻿").startswith("Transaction ID,")
    assert uploaded.get("/files/template?fmt=xlsx").status_code == 200
    report = uploaded.get("/files/batches/1/exceptions.csv").text
    assert "QID-0010" in report and "Description" in report
    assert "Source file uploaded" in uploaded.get("/files/batches/1/checklist.csv").text
    uploaded.approve(uploaded.rows()[2]["id"])
    record = uploaded.post("/imports", {"batch_id": 1}).json()
    path = f"/imports/{record['id']}/download/import_csv"
    assert uploaded.get(path).status_code == 403
    uploaded.post(f"/imports/{record['id']}/action", {"action": "approve"}, "checker")
    exported = uploaded.get(path).text
    assert uploaded.rows()[2]["original_description"] in exported and "QID-0011" not in exported


def test_security_reference_and_no_strikethrough():
    source = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for file in source.rglob("*.ts*"):
        body = file.read_text(encoding="utf-8")
        assert "line-through" not in body and "<s>" not in body and "<del>" not in body, file.name


def test_analyst_comment_changes_nothing_else(uploaded):
    before = uploaded.rows()[2]
    assert uploaded.act(before["id"], "comment", reason="checked statement").status_code == 200
    assert uploaded.act(before["id"], "comment", "checker", reason="x").status_code == 403
    after = uploaded.get(f"/workbench/{before['id']}").json()
    assert (after["final_status"], after["analyst_by"]) == (before["final_status"], None)
    assert after["approvals"][-1]["decision"] == "COMMENT"
