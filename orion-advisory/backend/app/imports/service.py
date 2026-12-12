"""Custom import preparation from approved values (layer 3). Source data is only read.

Downstream procedure preserved from the business:
1. Enter transaction ID.  2. Price Table Price goes in Unit Price.  3. Calculated Amount Price Table goes in Amount.
4. Save.  5. Click New Import in the Custom Import tab.
Step 2/3 values are the Analyst-approved values, which equal those figures unless an approved override exists.

The file balances instead of overwriting: see balanced_lines().
"""
import csv
import io
import zipfile
from decimal import Decimal

from openpyxl import Workbook
from sqlalchemy import select

from ..audit import service as audit
from ..configuration import settings
from ..financial_engine import calculations as calc
from ..financial_engine.money import parse_decimal, plain
from ..models import entities as m
from ..models.db import now
from ..reconciliation import service as reconciliation
from ..repositories import core
from ..rules_engine.engine import normalize
from ..services import checklist

# Balanced corrections: the booked transaction is never overwritten or deleted; corrections are ADDED lines.
#  * Adjustment - when the price, amount or units are wrong: ONE new line carrying only the differences
#    (units = corrected - booked units, amount = approved - booked amount), so booked + adjustment = approved
#    for amount AND units. A price-only correction therefore has units 0.
#  * Update - when the transaction type is wrong: the type is the one thing an added line cannot change, so an
#    Update line changes the type only; its units, price and amount stay as booked.
# Adjustment lines carry a temporary ID; the accounting system assigns the real one on import.
ADJUSTMENT, UPDATE = "Adjustment", "Update"
TEMP_ID_PREFIX = "ADJ-"

# source keys an administrator may map to downstream columns (values are per import line)
SOURCES = ("line_action", "transaction_id", "replaces_transaction_id", "transaction_type", "units", "unit_price",
           "amount", "description", "currency", "account_number", "security_id", "transaction_date")
# Keys used by mappings saved before balanced lines existed.
LEGACY_SOURCES = {"approved_transaction_type": "transaction_type", "approved_unit_price": "unit_price",
                  "approved_amount": "amount", "original_units": "units"}
REQUIRED_COLUMNS = [
    {"column": "Action", "source": "line_action"},
    {"column": "Transaction ID", "source": "transaction_id"},
    {"column": "Replaces Transaction ID", "source": "replaces_transaction_id"},
]
DEFAULT_MAPPING = REQUIRED_COLUMNS + [
    {"column": "Transaction Type", "source": "transaction_type"},
    {"column": "Units", "source": "units"},
    {"column": "Unit Price", "source": "unit_price"},
    {"column": "Amount", "source": "amount"},
    {"column": "Description", "source": "description"},
    {"column": "Currency", "source": "currency"},
]
ACTIVE = ("GENERATED", "APPROVED", "IMPORTED")


def mapping(session) -> list:
    """Configured columns, upgraded so every file says what each line does and which booking it adjusts."""
    columns = [{"column": c["column"], "source": LEGACY_SOURCES.get(c["source"], c["source"])}
               for c in (core.setting(session, "import_mapping", {}).get("columns") or DEFAULT_MAPPING)]
    present = {c["source"] for c in columns}
    missing = [c for c in REQUIRED_COLUMNS if c["source"] not in present]
    return missing + [c for c in columns if c["source"] in SOURCES]


def temporary_id(change) -> str:
    """Stable per proposal, so a regenerated file repeats the same temporary ID."""
    return f"{TEMP_ID_PREFIX}{change.id:06d}"


def approved_units(change, original):
    """Units after the correction: the approved corrected units, else the booked units."""
    return change.approved_units if change.approved_units is not None else parse_decimal(original["original_units"])


def balanced_lines(change, original) -> tuple[list[dict], dict]:
    """Import lines for one approved correction, plus the balance proof shown to the analyst."""
    booked_amount = parse_decimal(original["original_amount"]) or 0
    booked_units = parse_decimal(original["original_units"]) or 0
    units_after = approved_units(change, original)
    amount_difference = change.approved_amount - booked_amount
    unit_difference = units_after - booked_units
    common = {"description": original["original_description"], "currency": original["currency"],
              "account_number": original["account_number"], "security_id": original["security_id"],
              "transaction_date": original["transaction_date"]}
    type_changed = normalize(change.approved_transaction_type) != normalize(original["original_transaction_type"])
    lines = []
    if type_changed:
        lines.append({**common, "line_action": UPDATE, "transaction_id": original["transaction_id"],
                      "replaces_transaction_id": "", "transaction_type": change.approved_transaction_type,
                      "units": original["original_units"], "unit_price": original["original_unit_price"],
                      "amount": original["original_amount"]})
    if amount_difference != 0 or unit_difference != 0:
        lines.append({**common, "line_action": ADJUSTMENT, "transaction_id": temporary_id(change),
                      "replaces_transaction_id": original["transaction_id"],
                      "transaction_type": change.approved_transaction_type, "units": plain(unit_difference),
                      "unit_price": "", "amount": plain(amount_difference)})
    added = [line for line in lines if line["line_action"] == ADJUSTMENT]  # an Update line moves no value
    amount_moves = sum((parse_decimal(line["amount"]) for line in added), Decimal(0))
    unit_moves = sum((parse_decimal(line["units"]) for line in added), Decimal(0))
    balance = {"type_changed": type_changed, "units_changed": unit_difference != 0,
               "booked_amount": plain(booked_amount), "adjustment_amount": plain(amount_moves),
               "adjustment_units": plain(unit_moves), "corrected_amount": plain(booked_amount + amount_moves),
               "approved_amount": plain(change.approved_amount),
               "booked_units": plain(booked_units), "units_after": plain(booked_units + unit_moves),
               "approved_units": plain(units_after),
               "balanced": booked_amount + amount_moves == change.approved_amount
               and booked_units + unit_moves == units_after}
    return lines, balance


def build(session, batch=None, account=None) -> dict:
    """Validate the proposals of one upload batch, or the history corrections of one account."""
    precision, mode = core.precision_map(session), core.rounding_mode(session)
    columns = mapping(session)
    exported = set()
    for item in session.scalars(select(m.ImportBatch).where(m.ImportBatch.import_status.in_(ACTIVE))):
        exported.update(item.change_ids or [])
    query = select(m.ProposedChange).order_by(m.ProposedChange.id)
    if batch is not None:
        query = query.where(m.ProposedChange.batch_id == batch.id)
    else:  # reference-only and linked history records are never export candidates
        query = query.where(m.ProposedChange.account_id == account.id,
                            m.ProposedChange.history_txn_id.is_not(None),
                            m.ProposedChange.final_status.not_in(reconciliation.INACTIVE))
    look = reconciliation.Lookups(session)
    valid, rejected, seen = [], [], set()
    changes = session.scalars(query).all()
    for change in changes:
        original = reconciliation.of_change(session, change, look)
        errors = []
        if change.final_status in reconciliation.LOCKED:
            errors.append(f"{change.final_status}: never exported")
        elif change.final_status != "APPROVED":
            errors.append(f"not approved (status {change.final_status})")
        else:
            if change.analyst_status != "ACCEPTED":
                errors.append("Analyst decision is required")
            for name, value in (("transaction id", original["transaction_id"]),
                                ("transaction type", change.approved_transaction_type),
                                ("unit price", change.approved_unit_price), ("amount", change.approved_amount),
                                ("currency", original["currency"])):
                if value in (None, ""):
                    errors.append(f"required field missing: {name}")
            if not errors:
                if change.approved_unit_price <= 0:
                    errors.append("unit price must be positive")
                units = approved_units(change, original)
                booked_units = parse_decimal(original["original_units"])
                if change.approved_units is not None and (units == 0 or (booked_units or 0) * units < 0):
                    errors.append("corrected units must be non-zero and keep the booking's sign")
                expected = calc.signed_amount(
                    units, change.approved_unit_price,
                    parse_decimal(original["original_amount"]), original["currency"].strip(), precision, mode)
                if expected != change.approved_amount:
                    errors.append("amount does not equal approved units x approved price (value or sign)")
            if (change.account_id, original["transaction_id"]) in seen:
                errors.append("duplicate transaction id in export")
            if change.id in exported:
                errors.append("already included in an active import batch")
        record = {"change_id": change.id, "source_row_number": original["source_row_number"],
                  "transaction_id": original["transaction_id"], "status": change.final_status}
        lines, balance = [], None
        if not errors:
            try:
                lines, balance = balanced_lines(change, original)
            except ValueError as exc:
                errors.append(f"booked amount is not a number: {exc}")
            else:
                if not balance["balanced"]:
                    errors.append("booked values + import lines do not equal the approved amount and units")
                elif not lines:
                    errors.append("approved values equal the booked values: nothing to import")
        if errors:
            rejected.append({**record, "errors": errors})
            continue
        seen.add((change.account_id, original["transaction_id"]))
        rendered = [{c["column"]: line[c["source"]] for c in columns} for line in lines]
        valid.append({**record, "lines": rendered, "values": rendered[0], "balance": balance})
    return {"columns": [c["column"] for c in columns], "valid": valid, "rejected": rejected,
            "mapping_status": core.setting(session, "import_mapping", {}).get("status", "DEMO"),
            "total_rows": len(changes), "total_lines": sum(len(v["lines"]) for v in valid)}


def write_xlsx(path, columns, rows) -> None:
    """All cells are written as text so values and descriptions arrive exactly as approved."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Custom Import"
    for r, line in enumerate([columns] + rows, start=1):
        for c, value in enumerate(line, start=1):
            cell = sheet.cell(row=r, column=c)
            cell.value = "" if value is None else str(value)
            cell.data_type = "s"  # never interpret source text as a formula
    book.save(path)


def _csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "@", "\t") else text


def _csv_bytes(header, rows) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([[_csv_safe(v) for v in row] for row in rows])
    return out.getvalue()


def _folder(import_batch_id):
    path = settings.runtime_dir() / "exports" / import_batch_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def generate(session, actor, batch_pk=None, account_pk=None):
    if (batch_pk is None) == (account_pk is None):
        raise core.DomainError("choose either an upload batch or an account's history")
    batch = core.get(session, m.UploadBatch, batch_pk) if batch_pk is not None else None
    account = core.get(session, m.Account, account_pk) if account_pk is not None else None
    result = build(session, batch, account)
    if not result["valid"]:
        raise core.Conflict("there are no approved rows ready for import")
    code = core.next_code(session, m.ImportBatch, "IMP")
    record = m.ImportBatch(
        import_batch_id=code, source_batch_id=batch.id if batch else None,
        source_account_id=account.id if account else None, export_file_name=f"{code}.xlsx",
        total_rows=result["total_rows"], valid_rows=len(result["valid"]), rejected_rows=len(result["rejected"]),
        approved_rows=len(result["valid"]), import_status="GENERATED",
        change_ids=[v["change_id"] for v in result["valid"]], generated_by=actor, generated_at=now())
    session.add(record)
    session.flush()
    for item in result["rejected"]:
        session.add(m.ImportRowError(import_batch_id=record.id, source_row_number=item["source_row_number"],
                                     transaction_id=item["transaction_id"], error="; ".join(item["errors"])))
    if batch:
        batch.import_status = "GENERATED"
    session.flush()
    items = checklist.refresh(session, batch) if batch else []
    folder = _folder(code)
    lines = [[line[c] for c in result["columns"]] for v in result["valid"] for line in v["lines"]]
    write_xlsx(folder / "approved_import.xlsx", result["columns"], lines)
    (folder / "approved_import.csv").write_text(_csv_bytes(result["columns"], lines),
                                                 encoding="utf-8-sig", newline="")
    rejected_rows = [[r["source_row_number"], r["transaction_id"], r["status"], "; ".join(r["errors"])]
                     for r in result["rejected"]]
    header = ["Source Row", "Transaction ID", "Status", "Reasons"]
    (folder / "rejected_rows.csv").write_text(_csv_bytes(header, rejected_rows), encoding="utf-8-sig", newline="")
    (folder / "exception_report.csv").write_text(
        _csv_bytes(header, [r for r in rejected_rows if r[2] != "APPROVED"]), encoding="utf-8-sig", newline="")
    (folder / "checklist.csv").write_text(_csv_bytes(
        ["Category", "Item", "Transaction ID", "Status", "Reason", "Resolved By", "Comment", "Evidence"],
        [[i.checklist_category, i.checklist_description, i.transaction_id, i.processing_status,
          i.exception_reason, i.resolved_by, i.comment, i.evidence] for i in items]),
        encoding="utf-8-sig", newline="")
    (folder / "import_summary.csv").write_text(_csv_bytes(
        ["Field", "Value"],
        [["Import batch", code],
         ["Source", batch.batch_id if batch else f"Account history {account.account_number}"],
         ["Source file SHA-256", batch.file_hash if batch else "not applicable"],
         ["Total rows", result["total_rows"]], ["Approved rows", len(result["valid"])],
         ["Import lines", result["total_lines"]],
         ["Line types", "Adjustment = new line with only the differences: units = corrected - booked "
                        f"units (0 for a price-only correction), amount = approved - booked amount (temporary ID "
                        f"{TEMP_ID_PREFIX}nnnnnn, real ID assigned by the accounting system); "
                        "Update = transaction type change only. Booked transactions are never overwritten"],
         ["Rejected rows", len(result["rejected"])], ["Mapping status", result["mapping_status"]],
         ["Generated by", actor], ["Data", "SYNTHETIC DEMONSTRATION unless replaced"]]),
        encoding="utf-8-sig", newline="")
    audit.record(session, actor, "IMPORT_GENERATED", "import_batch", record.id, after=audit.snapshot(record))
    return record


def decide(session, import_pk, action, user, comment=None):
    record = core.get(session, m.ImportBatch, import_pk)
    batch = core.get(session, m.UploadBatch, record.source_batch_id) if record.source_batch_id else None
    actor, roles = user["username"], set(user["roles"])
    before = record.import_status
    if action in ("approve", "reject"):
        if "ANALYST" not in roles:
            raise core.Forbidden("ANALYST role required")
        if record.import_status != "GENERATED":
            raise core.Conflict("import is not awaiting approval")
        if action == "approve":
            record.import_status, record.approved_by = "APPROVED", actor
        else:
            if not (comment or "").strip():
                raise core.DomainError("a reason is required to reject")
            record.import_status = "REJECTED"
        audit.approval(session, "import_batch", record.id, "ANALYST", record.import_status, actor, comment)
    elif action in ("imported", "failed"):
        if "ANALYST" not in roles:
            raise core.Forbidden("ANALYST role required")
        if record.import_status != "APPROVED":
            raise core.Conflict("record the downstream result only for an approved import")
        record.import_status = action.upper()
        record.imported_at = now() if action == "imported" else None
    else:
        raise core.DomainError(f"unknown action '{action}'")
    session.flush()
    if batch:
        batch.import_status = record.import_status
        checklist.refresh(session, batch)
    audit.record(session, actor, f"IMPORT_{action.upper()}", "import_batch", record.id,
                 before={"status": before}, after={"status": record.import_status}, reason=comment)
    return record


APPROVAL_ONLY = ("import", "import_csv")
FILES = {"import": "approved_import.xlsx", "import_csv": "approved_import.csv", "rejected": "rejected_rows.csv", "exceptions": "exception_report.csv",
         "checklist": "checklist.csv", "summary": "import_summary.csv"}


def file_path(session, import_pk, kind):
    record = core.get(session, m.ImportBatch, import_pk)
    folder = _folder(record.import_batch_id)
    approved = record.import_status in ("APPROVED", "IMPORTED", "FAILED")
    if kind == "all":
        names = [n for k, n in FILES.items() if (k not in APPROVAL_ONLY or approved) and (folder / n).exists()]
        target = folder / "package.zip"
        with zipfile.ZipFile(target, "w") as archive:
            for name in names:
                archive.write(folder / name, name)
        return target
    if kind not in FILES:
        raise core.NotFound("unknown file")
    if kind in APPROVAL_ONLY and not approved:
        raise core.Forbidden("the import file is released only after Analyst approval")
    if not (folder / FILES[kind]).exists():
        raise core.NotFound("this file was not produced for that import batch")
    return folder / FILES[kind]
