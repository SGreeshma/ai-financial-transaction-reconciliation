import csv
import io
import json
from decimal import Decimal

from sqlalchemy import select

from app.models import entities as m
from seed import data

from .conftest import scrub_csv


def test_xlsx_upload_matches_expected_outputs(uploaded):
    rows = uploaded.rows()
    assert uploaded.batch["total_rows"] == len(data.SCRUB) == len(rows)  # nothing is dropped
    for row, txn, status, kind, price, amount in data.EXPECTED_CHANGES:
        r = rows[row]
        assert (r["transaction_id"], r["final_status"], r["proposed_transaction_type"]) == (txn, status, kind), row
        assert (Decimal(r["proposed_unit_price"]), Decimal(r["proposed_amount"])) == (Decimal(price), Decimal(amount))
    for row, txn, status, code in data.EXPECTED_EXCEPTIONS:
        r = rows[row]
        assert (r["transaction_id"], r["final_status"]) == (txn, status), row
        assert code in r["correction_reason"], row
    summary = uploaded.batch["summary"]
    assert (summary["protected"], summary["excluded"], summary["reversed"], summary["duplicate"]) == (1, 2, 1, 1)
    assert (summary["zero_price"], summary["zero_calculated_amount"], summary["unmapped"]) == (1, 1, 1)
    checklist = {i["checklist_code"]: i["processing_status"] for i in uploaded.get("/checklist/1").json()}
    assert all(checklist[code] == status for code, status in data.EXPECTED_CHECKLIST)


def test_csv_upload_preserves_source_exactly(api, session):
    name = "QID-28638_sample_scrub.csv"
    assert api.upload(name).status_code == 200
    source = list(csv.DictReader(io.StringIO((api.data_dir / "sample_uploads" / name).read_text("utf-8"))))
    stored = session.scalars(select(m.UploadedRow).order_by(m.UploadedRow.id)).all()
    assert [json.loads(r.raw_row_json)["source"] for r in stored] == source
    assert stored[0].original_unit_price == "15.00" and stored[0].original_amount == "1500.00"


def test_awkward_text_is_not_altered(api):
    text = "  Mixed Case,  spaces - \u00fcn\u00efcode =SUM(A1) \nsecond line  "
    assert api.upload("odd.csv", scrub_csv([{"Description": text, "Notes": "  ADJUSTMENTS "}])).status_code == 200
    row = api.rows()[2]
    assert row["original_description"] == text and row["original_notes"] == "  ADJUSTMENTS "
    assert row["proposed_transaction_type"] == "Buy - Merge In Exchange"


def test_column_mapping(api):
    content = scrub_csv([{}]).replace(b"Transaction ID,", b"Ref No,", 1)
    preview = api.client.post("/api/uploads/preview", headers=api.headers("analyst"),
                              files={"file": ("m.csv", content)}).json()
    assert preview["suggested_mapping"]["transaction_id"] is None and preview["problems"]
    assert api.upload("m.csv", content).status_code == 400  # required column unmapped
    mapping = {**preview["suggested_mapping"], "transaction_id": "Ref No"}
    assert api.upload("m.csv", content, mapping=mapping).status_code == 200
    assert api.rows()[2]["transaction_id"] == "QID-0001"


def test_duplicate_file_and_transaction(uploaded):
    assert uploaded.upload().status_code == 409
    assert uploaded.upload("again.csv", scrub_csv([{}])).status_code == 200
    again = uploaded.get("/workbench?batch_id=2").json()["rows"][0]
    assert again["final_status"] == "EXCEPTION" and "already uploaded" in again["correction_reason"]


def test_invalid_values(api):
    rows = [{"Transaction ID": "A", "Transaction Date": "31/13/2026"}, {"Transaction ID": "B", "Units": "ten"},
            {"Transaction ID": "C", "Security ID": "NOPE"}, {"Transaction ID": "", "Units": "NaN"}]
    assert api.upload("bad.csv", scrub_csv(rows)).status_code == 200
    result = api.rows()
    for number, code in ((2, "INVALID_DATE"), (3, "INVALID_NUMBER"), (4, "UNKNOWN_SECURITY"),
                         (5, "MISSING_TRANSACTION_ID")):
        assert result[number]["final_status"] == "EXCEPTION"
        assert code in result[number]["correction_reason"]
    assert result[3]["original_units"] == "ten" and result[3]["proposed_amount"] is None


def test_rejects_bad_files(api):
    assert api.upload("x.txt", b"abc", mapping={}).status_code == 400
    assert api.upload("x.xlsx", b"not a workbook", mapping={}).status_code == 400


def test_samples_downloadable(api):
    names = api.get("/uploads/samples").json()
    assert "QID-28638_sample_scrub.xlsx" in names and "custom_import_template.xlsx" in names
    assert api.get("/uploads/samples/custom_import_template.xlsx").status_code == 200
    assert api.get("/uploads/samples/..%2F..%2F.env").status_code == 404
