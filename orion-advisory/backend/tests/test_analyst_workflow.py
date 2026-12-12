def test_analyst_decisions_and_bulk_action_stay_in_the_workbench(uploaded):
    rows = uploaded.rows()
    accepted = uploaded.act(rows[2]["id"], "accept")
    assert accepted.status_code == 200
    assert accepted.json()["final_status"] == "APPROVED"
    assert accepted.json()["approved_amount"] is not None

    edited = uploaded.act(rows[21]["id"], "edit_accept", proposed_transaction_type="Buy - Stock Split",
                          proposed_unit_price="18", reason="Verified against the approved reference")
    assert edited.status_code == 200, edited.text
    assert edited.json()["final_status"] == "APPROVED"
    assert edited.json()["approved_unit_price"] == "18"
    detail = uploaded.get(f"/workbench/{rows[21]['id']}").json()
    assert any(item["stage"] == "ANALYST" for item in detail["approvals"])

    rejected = uploaded.act(rows[3]["id"], "reject", reason="Source record does not support this correction")
    assert rejected.status_code == 200
    assert rejected.json()["final_status"] == "REJECTED"

    result = uploaded.post("/workbench/bulk", {"ids": [rows[2]["id"], rows[11]["id"]], "action": "approve"})
    assert result.status_code == 200
    assert result.json()["done"] == []
    assert {item["id"] for item in result.json()["failed"]} == {rows[2]["id"], rows[11]["id"]}
    assert result.json()["bulk_id"].startswith("BULK-")


def test_demo_role_is_analyst_and_old_approval_page_is_gone(api):
    demo = api.get("/auth/demo").json()
    assert demo["analyst"] is True
    assert "accounts" not in demo
    assert api.get("/approvals").status_code == 404


def test_history_without_a_proposal_shows_its_assessed_result(api):
    records = api.get("/records?household_id=1").json()
    no_change = next(record for record in records if record["transaction_id"] == "HIST-E05")
    assert no_change["status"] == "NO_ACTION"
    assert no_change["reason"] == "No change required"
    queue = api.get("/queue?household_id=1").json()
    assert all(row["transaction_id"] != "HIST-E05" for row in queue)


def test_checklist_refresh_discards_saved_items_from_old_workflow(uploaded, session):
    from app.models.entities import ChecklistItem

    session.add(ChecklistItem(batch_id=uploaded.batch["id"], checklist_code="CHECKER_COMPLETED",
                              checklist_category="APPROVAL", checklist_description="old workflow item",
                              processing_status="PENDING"))
    session.commit()
    response = uploaded.get(f"/checklist/{uploaded.batch['id']}")
    assert response.status_code == 200, response.text
    assert all(item["checklist_code"] != "CHECKER_COMPLETED" for item in response.json())


def test_guardrail_access_denial_is_reported_before_model_test():
    from app.ai import health

    message = health.explain_code("GUARDRAIL_ERROR:AccessDeniedException")
    assert "bedrock:ApplyGuardrail" in message
    assert "AWS region" in message
