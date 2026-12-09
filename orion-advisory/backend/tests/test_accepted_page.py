"""GET /api/accepted: every accepted transaction in a scope, read-only."""


def _accept(api, transaction_id, **body):
    row = next(r for r in api.rows().values() if r["transaction_id"] == transaction_id)
    reply = api.act(row["id"], body.pop("action", "accept"), reason=body.pop("reason", "checked"), **body)
    assert reply.status_code == 200, reply.text
    return row


def test_lists_only_accepted_corrections_with_booked_accepted_and_balancing_values(uploaded):
    assert uploaded.get("/accepted?household_id=1").json()["corrections"] == []
    row = _accept(uploaded, "QID-0001", reason="price table confirmed")
    other = next(r for r in uploaded.rows().values() if r["transaction_id"] == "QID-0002")
    assert uploaded.act(other["id"], "reject", reason="not this one").status_code == 200

    data = uploaded.get("/accepted?household_id=1").json()
    assert [r["transaction_id"] for r in data["corrections"]] == ["QID-0001"]
    item = data["corrections"][0]
    assert item["source"].startswith("Upload BATCH-")
    assert (item["units"], item["original_amount"], item["accepted_amount"]) == ("100", "1500", "2000.00")
    assert (item["original_transaction_type"], item["accepted_transaction_type"]) == ("Buy", "Buy - Merge In Exchange")
    assert item["adjustment_amount"] == "500.00" and item["balanced"] is True
    assert item["import_lines"] == ["Update", "Adjustment"] and item["adjustment_id"] == f"ADJ-{row['id']:06d}"
    assert (item["accepted_units"], item["adjustment_units"]) == ("100", "0")
    assert (item["units_changed"], item["type_changed"]) == (False, True)
    assert (item["accepted_by"], item["reason"]) == ("analyst", "price table confirmed")
    assert item["accepted_at"] and item["import_status"] == "NOT_EXPORTED"
    assert data["summary"]["adjustment_total_by_currency"] == {"USD": "500.00"}
    assert (data["summary"]["corrections"], data["summary"]["not_exported"]) == (1, 1)


def test_shows_the_import_batch_once_exported_and_respects_scope(uploaded):
    _accept(uploaded, "QID-0001")
    record = uploaded.post("/imports", {"batch_id": 1}).json()
    item = uploaded.get("/accepted?household_id=1").json()["corrections"][0]
    assert (item["import_batch"], item["import_status"]) == (record["import_batch_id"], "GENERATED")
    assert uploaded.get("/accepted?household_id=2").json()["corrections"] == []


def test_reading_the_page_changes_nothing(uploaded):
    _accept(uploaded, "QID-0001")
    before = uploaded.get("/workbench").json()["rows"]
    uploaded.get("/accepted?household_id=1")
    assert uploaded.get("/workbench").json()["rows"] == before
    assert uploaded.client.get("/api/accepted").status_code == 401
