"""File reading, column mapping and batch creation. The source file and every cell are preserved as text."""
import hashlib
import io
import json
import time
from datetime import date, datetime

import pandas as pd
from openpyxl import load_workbook
from sqlalchemy import select

from ..audit import service as audit
from ..configuration import settings
from ..models import entities as m
from ..reconciliation import service as reconciliation
from ..repositories import core
from ..services import checklist

# canonical field -> default (template) column header
FIELDS = {
    "transaction_id": "Transaction ID", "household_id": "Household ID", "household_name": "Household Name",
    "person_id": "Person ID", "account_number": "Account Number", "account_name": "Account Name",
    "security_id": "Security ID", "security_symbol": "Security Symbol",
    "security_description": "Security Description", "transaction_date": "Transaction Date",
    "effective_date": "Effective Date", "transaction_type": "Transaction Type",
    "transaction_side": "Transaction Side", "description": "Description", "notes": "Notes", "units": "Units",
    "unit_price": "Unit Price", "amount": "Amount", "currency": "Currency", "custodian": "Custodian",
    "price_table_price": "Price Table Price", "calculated_amount_price_table": "Calculated Amount Price Table",
    "transaction_status": "Transaction Status",
}
REQUIRED = ["transaction_id", "account_number", "security_id", "transaction_date", "transaction_type",
            "transaction_side", "description", "notes", "units", "unit_price", "amount", "currency",
            "price_table_price", "calculated_amount_price_table"]
MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 20_000


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat() if value.time().isoformat() == "00:00:00" else value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        # repr is the shortest text that round-trips the stored cell value.
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


def file_type_of(name: str) -> str:
    suffix = name.lower().rsplit(".", 1)[-1]
    if suffix not in ("csv", "xlsx"):
        raise core.DomainError("only .csv and .xlsx files are accepted")
    return suffix


def read_table(content: bytes, name: str, worksheet: str | None = None):
    """Return (sheets, sheet, headers, rows[(row_number, {header: text})])."""
    kind = file_type_of(name)
    if len(content) > MAX_BYTES:
        raise core.DomainError("file exceeds 10 MB")
    try:
        if kind == "csv":
            frame = pd.read_csv(io.BytesIO(content), dtype=str, keep_default_na=False, na_filter=False,
                                header=None, encoding="utf-8-sig", skip_blank_lines=False)
            table = frame.values.tolist()
            sheets, sheet = [], None
        else:
            book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
            sheets = book.sheetnames
            sheet = worksheet or sheets[0]
            if sheet not in sheets:
                raise core.DomainError(f"worksheet '{sheet}' not found")
            table = [[_cell_text(v) for v in line] for line in book[sheet].iter_rows(values_only=True)]
            book.close()
    except core.DomainError:
        raise
    except Exception as exc:
        raise core.DomainError(f"could not read the file: {type(exc).__name__}") from exc
    if not table:
        raise core.DomainError("the file is empty")
    headers = [str(h).strip() for h in table[0]]
    while headers and not headers[-1]:
        headers.pop()
    if len(set(headers)) != len(headers):
        raise core.DomainError("duplicate column headers in the file")
    rows = []
    for number, line in enumerate(table[1:], start=2):
        values = [str(v) for v in line[: len(headers)]]
        values += [""] * (len(headers) - len(values))
        if any(v.strip() for v in values):
            rows.append((number, dict(zip(headers, values))))
    if len(rows) > MAX_ROWS:
        raise core.DomainError(f"more than {MAX_ROWS} rows")
    return sheets, sheet, headers, rows


def suggest_mapping(headers) -> dict:
    def key(text):
        return "".join(ch for ch in text.casefold() if ch.isalnum())

    by_key = {key(h): h for h in headers}
    return {f: by_key.get(key(label)) or by_key.get(key(f)) for f, label in FIELDS.items()}


def validate_mapping(mapping: dict, headers) -> list[str]:
    problems = [f"required field '{FIELDS[f]}' is not mapped" for f in REQUIRED if not mapping.get(f)]
    problems += [f"mapped column '{c}' does not exist" for c in mapping.values() if c and c not in headers]
    problems += [f"unknown field '{f}'" for f in mapping if f not in FIELDS]
    used = [c for c in mapping.values() if c]
    problems += [f"column '{c}' is mapped twice" for c in sorted({c for c in used if used.count(c) > 1})]
    return problems


def preview(session, content: bytes, name: str, worksheet=None) -> dict:
    sheets, sheet, headers, rows = read_table(content, name, worksheet)
    digest = hashlib.sha256(content).hexdigest()
    existing = session.scalar(select(m.UploadBatch).where(m.UploadBatch.file_hash == digest))
    mapping = suggest_mapping(headers)
    return {"worksheets": sheets, "worksheet": sheet, "headers": headers, "total_rows": len(rows),
            "preview": [r for _, r in rows[:10]], "suggested_mapping": mapping,
            "fields": [{"field": f, "label": l, "required": f in REQUIRED} for f, l in FIELDS.items()],
            "problems": validate_mapping(mapping, headers),
            "duplicate_of": existing.batch_id if existing else None}


def create_batch(session, content: bytes, name: str, *, mapping: dict, household_pk: int, person_pk: int,
                 account_pk: int | None, worksheet: str | None, actor: str) -> m.UploadBatch:
    started = time.perf_counter()
    household = core.get(session, m.Household, household_pk)
    person = core.get(session, m.Person, person_pk)
    if person.household_id != household.id:
        raise core.DomainError("person does not belong to the household")
    if account_pk is not None and core.get(session, m.Account, account_pk).person_id != person.id:
        raise core.DomainError("account does not belong to the person")
    sheets, sheet, headers, rows = read_table(content, name, worksheet)
    problems = validate_mapping(mapping, headers)
    if problems:
        raise core.DomainError("; ".join(problems))
    if not rows:
        raise core.DomainError("the file has no data rows")
    digest = hashlib.sha256(content).hexdigest()
    existing = session.scalar(select(m.UploadBatch).where(m.UploadBatch.file_hash == digest))
    if existing:
        raise core.Conflict(f"duplicate file: already uploaded as {existing.batch_id}")

    folder = settings.runtime_dir() / "uploads"
    folder.mkdir(exist_ok=True)
    stored = folder / f"{digest}.{file_type_of(name)}"
    stored.write_bytes(content)
    batch = m.UploadBatch(
        batch_id=core.next_code(session, m.UploadBatch, "BATCH"), file_name=name.replace("\\", "/").split("/")[-1],
        file_type=file_type_of(name), file_hash=digest, stored_path=str(stored), worksheet=sheet,
        column_mapping=mapping, household_id=household.id, person_id=person.id, account_id=account_pk,
        upload_date=date.today(), uploaded_by=actor, processing_status="RECEIVED")
    session.add(batch)
    session.flush()

    def source(values, field):
        column = mapping.get(field)
        return values.get(column, "") if column else ""

    for number, values in rows:
        session.add(m.UploadedRow(
            batch_id=batch.id, source_row_number=number,
            raw_row_json=json.dumps({"source": values, "mapping": mapping}, ensure_ascii=False),
            original_transaction_id=source(values, "transaction_id"),
            original_description=source(values, "description"),
            original_transaction_type=source(values, "transaction_type"),
            original_notes=source(values, "notes"), original_units=source(values, "units"),
            original_unit_price=source(values, "unit_price"), original_amount=source(values, "amount"),
            price_table_price=source(values, "price_table_price"),
            calculated_amount_price_table=source(values, "calculated_amount_price_table"),
            processing_status="RECEIVED"))
    session.flush()
    audit.record(session, actor, "FILE_UPLOADED", "upload_batch", batch.id,
                 after={"file": batch.file_name, "sha256": digest, "rows": len(rows)})
    reconciliation.run_batch(session, batch, actor)
    # The upload is reconciled together with the stored history of the selected scope.
    accounts = reconciliation.scope_accounts(session, household.id, person.id, account_pk)
    reconciliation.run_history(session, [a.id for a in accounts], actor)
    checklist.create_for_batch(session, batch, actor)
    batch.processing_ms = int((time.perf_counter() - started) * 1000)
    return batch
