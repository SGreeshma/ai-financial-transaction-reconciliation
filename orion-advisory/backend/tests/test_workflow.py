import io

from openpyxl import load_workbook


def test_maker_checker_and_roles(uploaded):
    ident = uploaded.rows()[2]["id"]
    for who in ("auditor", "admin", "checker"):
        assert uploaded.act(ident, "accept", who).status_code == 403
    assert uploaded.act(ident, "approve", "checker").status_code == 409
    assert uploaded.act(ident, "accept").json()["final_status"] == "PENDING_APPROVAL"
    assert uploaded.act(ident, "approve").status_code == 403
    assert uploaded.act(ident, "approve", "checker").json()["final_status"] == "APPROVED"
    assert uploaded.act(ident, "edit", reason="late", proposed_unit_price="1").status_code == 409
    stages = [a["stage"] for a in uploaded.get(f"/workbench/{ident}").json()["approvals"]]
    assert stages == ["ANALYST", "CHECKER"]
    assert uploaded.upload(who="auditor").status_code == 403
    assert uploaded.client.get("/api/workbench").status_code == 401


def test_rejection_override_and_locked_rows(uploaded):
    rows = uploaded.rows()
    assert uploaded.act(rows[3]["id"], "reject").status_code == 400  # reason required
    assert uploaded.act(rows[3]["id"], "reject", reason="wrong").json()["final_status"] == "REJECTED"
    assert uploaded.act(rows[4]["id"], "edit", proposed_unit_price="12").status_code == 400
    uploaded.act(rows[5]["id"], "accept")
    assert uploaded.act(rows[5]["id"], "checker_reject", "checker", reason="no").json()["final_status"] == "REJECTED"
    for number in (11, 12, 14, 16):  # protected, excluded, zero, reversed
        for action, who in (("accept", "analyst"), ("edit", "analyst"), ("approve", "checker")):
            assert uploaded.act(rows[number]["id"], action, who, reason="x").status_code == 409
    assert uploaded.act(rows[17]["id"], "accept", reason="x").status_code == 409  # no mapping chosen yet
    uploaded.act(rows[17]["id"], "edit", reason="custodian advice",
                 proposed_transaction_type="Sell - merge out exchange")
    assert uploaded.act(rows[17]["id"], "accept", reason="advice DEMO-7").status_code == 200
    assert uploaded.act(rows[24]["id"], "accept", reason="x").status_code == 409  # duplicate
    assert uploaded.act(rows[27]["id"], "accept", reason="x").status_code == 409  # currency mismatch


def test_import_end_to_end(uploaded):
    rows = uploaded.rows()
    assert uploaded.post("/imports", {"batch_id": 1}).status_code == 409
    for number in (2, 21):
        uploaded.approve(rows[number]["id"])
    preview = uploaded.get("/imports/preview/1").json()
    assert (len(preview["valid"]), len(preview["rejected"]), preview["total_rows"]) == (2, 31, 33)
    record = uploaded.post("/imports", {"batch_id": 1}).json()
    path = f"/imports/{record['id']}"
    assert uploaded.get(f"{path}/download/import").status_code == 403  # not yet approved
    assert uploaded.post(f"{path}/action", {"action": "approve"}).status_code == 403
    assert uploaded.post(f"{path}/action", {"action": "approve"}, "checker").status_code == 200
    book = load_workbook(io.BytesIO(uploaded.get(f"{path}/download/import").content))
    table = [list(r) for r in book.active.iter_rows(values_only=True)]
    assert table[0] == ["Transaction ID", "Transaction Type", "Unit Price", "Amount", "Units", "Description",
                        "Currency"]
    assert table[1] == ["QID-0001", "Buy - Merge In Exchange", "20", "2000.00", "100",
                        rows[2]["original_description"], "USD"]
    assert len(table) == 3
    for kind in ("rejected", "exceptions", "checklist", "summary", "all"):
        assert uploaded.get(f"{path}/download/{kind}").status_code == 200
    assert uploaded.post("/imports", {"batch_id": 1}).status_code == 409  # no double export
    assert uploaded.post(f"{path}/action", {"action": "imported"}).json()["import_status"] == "IMPORTED"
    checklist = {i["checklist_code"]: i["processing_status"] for i in uploaded.get("/checklist/1").json()}
    assert checklist["EXPORT_GENERATED"] == checklist["DOWNSTREAM_RECORDED"] == "COMPLETE"


def test_bulk_reports_failures(uploaded):
    rows = uploaded.rows()
    result = uploaded.post("/workbench/bulk", {"ids": [rows[2]["id"], rows[11]["id"]], "action": "accept"}).json()
    assert result["done"] == [rows[2]["id"]] and result["failed"][0]["id"] == rows[11]["id"]
    assert uploaded.rows()[2]["final_status"] == "PENDING_APPROVAL"


def test_checklist_manual_item(uploaded):
    items = uploaded.get("/checklist/1").json()
    manual = next(i for i in items if i["checklist_code"] == "FRACTIONAL_REVIEWED")
    derived = next(i for i in items if i["checklist_code"] == "ANALYST_COMPLETED")
    path = "/checklist/items/"
    assert uploaded.post(f"{path}{derived['id']}", {"comment": "c", "complete": True}).status_code == 409
    assert uploaded.post(f"{path}{manual['id']}", {"comment": "c", "complete": True}).status_code == 400
    done = uploaded.post(f"{path}{manual['id']}", {"comment": "c", "evidence": "e", "complete": True}).json()
    assert (done["processing_status"], done["resolved_by"]) == ("COMPLETE", "analyst")
    noted = next(i for i in items if i["checklist_code"] == "PRICE_REFERENCES")
    uploaded.post(f"{path}{noted['id']}", {"comment": "chasing", "evidence": "ticket DEMO-1"})
    again = next(i for i in uploaded.get("/checklist/1").json() if i["id"] == noted["id"])
    assert (again["comment"], again["evidence"]) == ("chasing", "ticket DEMO-1")


def test_source_problems_cannot_be_overridden(uploaded):
    ident = uploaded.rows()[25]["id"]  # missing security identifier
    uploaded.act(ident, "edit", reason="try", proposed_unit_price="10")
    assert uploaded.act(ident, "accept", reason="try").status_code == 409


def test_corrected_reupload_after_rejection(uploaded):
    from .conftest import scrub_csv

    rows = uploaded.rows()
    for number in (2, 24):
        uploaded.act(rows[number]["id"], "reject", reason="replaced by corrected file")
    assert uploaded.upload("fixed.csv", scrub_csv([{}])).status_code == 200
    fresh = uploaded.get("/workbench?batch_id=2").json()["rows"][0]
    assert fresh["final_status"] == "NEEDS_REVIEW"
    assert uploaded.act(fresh["id"], "accept").status_code == 200
    uploaded.act(rows[2]["id"], "withdraw")
    assert uploaded.act(rows[2]["id"], "accept").status_code == 409  # one live approval per transaction ID


def test_audit_and_dashboard(uploaded):
    uploaded.act(uploaded.rows()[2]["id"], "accept")
    log = uploaded.get("/audit", "auditor").json()
    entry = next(a for a in log["audit"] if a["action"] == "PROPOSAL_ACCEPT")
    assert entry["before"]["final_status"] == "NEEDS_REVIEW" and entry["after"]["final_status"] == "PENDING_APPROVAL"
    metrics = uploaded.get("/dashboard").json()["metrics"]
    assert (metrics["uploaded_rows"], metrics["total_batches"], metrics["protected"]) == (33, 1, 2)
    assert metrics["pending_approvals"] == 1 and metrics["total_transactions"] >= 50
    trends = [t["code"] for t in uploaded.get("/dashboard").json()["exception_trends"]]
    assert not any(code.startswith(("BUY_", "SELL_")) for code in trends)


def test_users_and_passwords(api, session):
    from app.models import entities as m

    assert all(u.password_hash.startswith("scrypt$") for u in session.query(m.User))
    body = {"username": "both", "display_name": "b", "password": "LongPassword1", "roles": ["ANALYST", "CHECKER"]}
    assert api.post("/users", body, "admin").status_code == 400
    assert api.post("/users", {**body, "roles": ["ANALYST"]}, "analyst").status_code == 403
    assert api.client.post("/api/auth/login", json={"username": "admin", "password": "nope"}).status_code == 401
