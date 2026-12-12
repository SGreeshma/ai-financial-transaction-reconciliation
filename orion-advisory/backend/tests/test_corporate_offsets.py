from decimal import Decimal as D

from seed import data


def events(api):
    return {e["event_id"]: e for e in api.get("/corporate-actions").json()}


def test_expected_new_rows_and_no_duplicates(api):
    for event in events(api).values():
        api.post(f"/corporate-actions/{event['id']}/propose")
    rows = api.get("/new-transactions").json()
    got = {(r["event_id"], r["account_number"], r["leg_type"]):
           (D(r["proposed_units"]), D(r["proposed_unit_price"]), D(r["proposed_amount"])) for r in rows}
    assert got == {(e, a, leg): (D(u), D(p), D(v)) for e, a, leg, u, p, v in data.EXPECTED_NEW}
    for event in events(api).values():
        assert api.post(f"/corporate-actions/{event['id']}/propose").json()["created"] == []
    assert len(api.get("/new-transactions").json()) == len(data.EXPECTED_NEW)


def test_differences_and_paid_cash_in_lieu(api):
    found = events(api)
    second = found["CA-DEMO-MERGER"]["accounts"][1]
    incoming = next(l for l in second["expected_legs"] if l["leg_type"] == "INCOMING")
    assert (incoming["status"], D(incoming["difference"]), incoming["proposable"]) == ("DIFFERENCE", -1, False)
    paid = found["CA-DEMO-FRAC"]["accounts"][0]["expected_legs"]
    assert [l["status"] for l in paid] == ["MATCHED", "MATCHED"]
    assert found["CA-DEMO-MERGER"]["has_unresolved_differences"]


def test_new_row_approval(api):
    api.post(f"/corporate-actions/{events(api)['CA-DEMO-SPLIT']['id']}/propose")
    path = "/new-transactions/1/action"
    assert api.post(path, {"action": "approve"}, "checker").status_code == 409  # analyst first
    assert api.post(path, {"action": "accept"}, "checker").status_code == 403
    assert api.post(path, {"action": "accept"}).status_code == 200
    assert api.post(path, {"action": "approve"}).status_code == 403
    assert api.post(path, {"action": "approve"}, "checker").json()["approval_status"] == "APPROVED"


def test_offsets_require_evidence_and_block_duplicates(api):
    group = next(g for g in api.get("/offsets").json() if g["total_outstanding"] == "120.00")
    body = {"group_key": group["group_key"], "reason": "net suspense", "evidence": "ledger p1",
            "transaction_ids": ["OUT-0001", "OUT-0002"]}
    assert api.post("/offsets", {**body, "evidence": " "}).status_code == 400
    assert api.post("/offsets", {**body, "transaction_ids": ["MADE-UP"]}).status_code == 400
    assert api.post("/offsets", {**body, "amount": "-500.00"}).status_code == 400
    partial = api.post("/offsets", {**body, "amount": "-20.00"}).json()
    assert (partial["proposed_offset_amount"], partial["residual_amount"]) == ("-20.00", "100.00")
    assert api.post("/offsets", body).status_code == 409
    assert api.post(f"/offsets/{partial['id']}/action", {"action": "approve"}).status_code == 403
    assert api.post(f"/offsets/{partial['id']}/action", {"action": "approve"}, "checker").status_code == 200
    full = api.post("/offsets", body).json()
    assert (full["proposed_offset_amount"], full["residual_amount"]) == ("-100.00", "0.00")
    api.post(f"/offsets/{full['id']}/action", {"action": "approve"}, "checker")
    assert api.post("/offsets", body).status_code == 400  # nothing outstanding
