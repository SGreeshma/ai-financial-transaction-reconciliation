"""Create/upgrade the database, write the synthetic data files and load them.

Usage (from backend/):  python -m seed.seed [--reset] [--files-only]
"""
import argparse
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from alembic import command
from alembic.config import Config
from openpyxl import Workbook
from sqlalchemy import select

from app.audit import service as audit
from app.configuration import settings
from app.imports.service import DEFAULT_MAPPING
from app.models import db
from app.models import entities as m
from app.security import auth
from app.services.rules_admin import history_entry

from . import data

BACKEND = Path(__file__).resolve().parents[1]
ROLES = {"ANALYST": "Upload, reconcile, investigate and decide proposals"}


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_xlsx(path: Path, rows: list[dict], numeric=(), title="SYNTHETIC") -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = title
    headers = list(rows[0])
    sheet.append(headers)
    for row in rows:
        sheet.append([Decimal(row[h]) if h in numeric and row[h] != "" else row[h] for h in headers])
    for index, header in enumerate(headers):
        sheet.column_dimensions[sheet.cell(1, index + 1).column_letter].width = max(14, len(header) + 2)
    book.save(path)


def write_files(root: Path) -> None:
    folders = {n: root / n for n in ("master", "sample_uploads", "expected_outputs", "import_templates", "reference")}
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    for name, rows in data.MASTER_FILES.items():
        write_csv(folders["master"] / name, rows)

    uploads = folders["sample_uploads"]
    scrub = data.scrub_rows()
    write_csv(uploads / "QID-28638_sample_scrub.csv", scrub)
    write_xlsx(uploads / "QID-28638_sample_scrub.xlsx", scrub, data.NUMERIC_COLUMNS, "QID-28638 SYNTHETIC")
    write_xlsx(uploads / "backend_transaction_history.xlsx", data.HISTORY, {"units", "unit_price", "amount"})
    write_xlsx(uploads / "corporate_actions_sample.xlsx", data.CORPORATE_ACTIONS)
    write_xlsx(uploads / "price_reference_sample.xlsx", data.PRICE_REFERENCES, {"reference_price"})
    write_xlsx(uploads / "outstanding_balances_sample.xlsx", data.OUTSTANDING, {"signed_amount"})
    columns = [c["column"] for c in DEFAULT_MAPPING]
    for folder in (folders["import_templates"], uploads):
        book = Workbook()
        book.active.title = "Custom Import"
        book.active.append(columns)
        book.save(folder / "custom_import_template.xlsx")

    out = folders["expected_outputs"]

    def expected(name, header, rows):
        write_csv(out / name, [dict(zip(header, r)) for r in rows])

    expected("expected_transaction_changes.csv",
             ["source_row", "transaction_id", "status", "proposed_type", "proposed_unit_price", "proposed_amount"],
             data.EXPECTED_CHANGES)
    expected("expected_exceptions.csv", ["source_row", "transaction_id", "status", "reason_code"],
             data.EXPECTED_EXCEPTIONS)
    expected("expected_new_transactions.csv",
             ["event_id", "account_number", "leg_type", "units", "unit_price", "amount"], data.EXPECTED_NEW)
    expected("expected_history_changes.csv",
             ["transaction_id", "status", "proposed_type", "proposed_unit_price", "proposed_amount"],
             data.EXPECTED_HISTORY)
    expected("expected_checklist.csv", ["checklist_code", "status_after_upload"], data.EXPECTED_CHECKLIST)


def _read(root: Path, name: str) -> list[dict]:
    with (root / "master" / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def load(session, root: Path) -> None:
    d = lambda v: Decimal(v) if v not in (None, "") else None
    when = lambda v: date.fromisoformat(v) if v else None

    households = {}
    for r in _read(root, "households.csv"):
        households[r["household_id"]] = obj = m.Household(**r)
        session.add(obj)
    session.flush()
    persons = {}
    for r in _read(root, "persons.csv"):
        r["household_id"] = households[r["household_id"]].id
        persons[r["person_id"]] = obj = m.Person(**r)
        session.add(obj)
    session.flush()
    accounts = {}
    for r in _read(root, "accounts.csv"):
        r.update(household_id=households[r["household_id"]].id, person_id=persons[r["person_id"]].id,
                 open_date=when(r["open_date"]))
        accounts[r["account_number"]] = obj = m.Account(**r)
        session.add(obj)
    securities = {}
    for r in _read(root, "securities.csv"):
        r.update(cusip=r.pop("CUSIP"), isin=r.pop("ISIN"), sedol=r.pop("SEDOL"))
        securities[r["symbol"]] = obj = m.Security(**r)
        session.add(obj)
    session.flush()

    events = {}
    for r in data.CORPORATE_ACTIONS:
        obj = m.CorporateAction(
            event_id=r["event_id"], event_type=r["event_type"], source_security_id=securities[r["source_symbol"]].id,
            target_security_id=securities[r["target_symbol"]].id if r["target_symbol"] else None,
            effective_date=when(r["effective_date"]), record_date=when(r["record_date"]),
            payment_date=when(r["payment_date"]), source_document=r["source_document"],
            source_reference=r["source_reference"],
            **{k: d(r[k]) for k in ("exchange_ratio", "distribution_ratio", "cash_per_old_share",
                                    "allocation_percentage", "fractional_price")})
        session.add(obj)
        events[r["event_id"]] = obj
    session.flush()
    for r in data.POSITIONS:
        session.add(m.CorporateActionPosition(
            corporate_action_id=events[r["event_id"]].id, account_id=accounts[r["account_number"]].id,
            units_held=d(r["units_held"]), price_before=d(r["price_before"]), evidence=r["evidence"]))

    for number, r in enumerate(data.HISTORY, start=2):
        account = accounts[r["account_number"]]
        session.add(m.Transaction(
            transaction_id=r["transaction_id"], source_transaction_id=r["transaction_id"],
            household_id=account.household_id, person_id=account.person_id, account_id=account.id,
            security_id=securities[r["security_symbol"]].id, transaction_date=when(r["effective_date"]),
            effective_date=when(r["effective_date"]), transaction_type=r["transaction_type"],
            transaction_side=r["transaction_side"], description=f"SYNTHETIC {r['transaction_type']}",
            notes=r["notes"], units=d(r["units"]), unit_price=d(r["unit_price"]), amount=d(r["amount"]),
            currency=r["currency"], custodian=account.custodian, source_file_id="backend_transaction_history.xlsx",
            source_row_number=number, transaction_status=r["transaction_status"],
            corporate_action_id=events[r["event_id"]].id if r["event_id"] else None))

    for r in data.PRICE_REFERENCES:
        session.add(m.PriceReference(
            security_id=securities[r["security_symbol"]].id, effective_date=when(r["effective_date"]),
            reference_price=d(r["reference_price"]), currency=r["currency"], reference_source=r["reference_source"],
            methodology="APPROVED_REFERENCE_SOURCE", approval_status=r["approval_status"]))
    for r in data.OUTSTANDING:
        session.add(m.OutstandingItem(
            account_id=accounts[r["account_number"]].id, security_id=securities[r["security_symbol"]].id,
            corporate_action_id=events[r["event_id"]].id if r["event_id"] else None,
            effective_date=when(r["effective_date"]), signed_amount=d(r["signed_amount"]), currency=r["currency"],
            source_transaction_id=r["source_transaction_id"], source=r["source"]))

    for r in _read(root, "reconciliation_rules.csv"):
        rule = m.Rule(**{**r, "priority": int(r["priority"]),
                         "manual_review_required": r["manual_review_required"] == "true",
                         "transaction_side": r["transaction_side"] or None,
                         "target_transaction_type": r["target_transaction_type"] or None,
                         "exclusion_flag": r["rule_category"] in ("PROTECTED", "REVERSED", "EXCLUSION", "ZERO_VALUE")},
                      effective_from=date(2020, 1, 1), version=1, active_status=True, approval_status="APPROVED",
                      created_by="seed", approved_by="SEED (source brief; unconfirmed items go to manual review)")
        session.add(rule)
        session.flush()
        history_entry(session, rule, "SEEDED", "seed")

    for key, value in {
        "transaction_types": _read(root, "transaction_types.csv"),
        "custodian_reference": _read(root, "custodian_reference.csv"),
        "currency_precision": _read(root, "currency_precision.csv"),
        "price_methodologies": _read(root, "price_methodologies.csv"),
        "rounding_mode": "ROUND_HALF_UP",
        "pricing_methodology": {"method": "ARITHMETIC_AVERAGE",
                                "status": "DEMO - pending approval"},
        "price_matching": {"comparable_types": ["Sell", "Sell Exchange"], "consolidation_types": ["Sell Exchange"],
                           "account_scope": "ACCOUNT", "status": "DEMO - pending approval"},
        "import_mapping": {"columns": DEFAULT_MAPPING,
                           "status": "DEMO - downstream import specification not provided"},
        "ai_pricing": {"input_per_1k_tokens": "0", "output_per_1k_tokens": "0", "guardrail_per_1k_text_units": "0"},
    }.items():
        session.add(m.Setting(key=key, value=value, updated_by="seed"))

    roles = {}
    for name, text in ROLES.items():
        role = session.scalar(select(m.Role).where(m.Role.name == name))
        if role is None:
            role = m.Role(name=name, description=text)
            session.add(role)
        roles[name] = role
    session.flush()
    if settings.is_development():
        password = settings.env("RECONCILIATION_DEV_PASSWORD", "ReconcileDemo!2026")
        for username, role in (("analyst", "ANALYST"),):
            user = m.User(username=username, display_name="Demo Analyst",
                          password_hash=auth.hash_password(password))
            session.add(user)
            session.flush()
            session.add(m.UserRole(user_id=user.id, role_id=roles[role].id))
    audit.record(session, "seed", "DATABASE_SEEDED", "system", "-", after={"synthetic": True})


def migrate(url: str) -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(config, "head")


def initialise(url: str | None = None, data_root: Path | None = None) -> bool:
    """Migrate, then seed only an empty database. Returns True if data was loaded."""
    url = url or settings.database_url()
    data_root = data_root or settings.data_dir()
    write_files(data_root)
    migrate(url)
    db.configure(url)
    with db.SessionLocal.begin() as session:
        if session.scalar(select(m.Household.id).limit(1)):
            return False
        load(session, data_root)
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="delete the local SQLite database first")
    parser.add_argument("--files-only", action="store_true")
    args = parser.parse_args()
    if args.files_only:
        write_files(settings.data_dir())
        return
    url = settings.database_url()
    if args.reset:
        if not url.startswith("sqlite:///"):
            raise SystemExit("--reset only works with a local SQLite database")
        if not settings.is_development():
            raise SystemExit("--reset is disabled outside development")
        Path(url.removeprefix("sqlite:///")).unlink(missing_ok=True)
    print("database seeded" if initialise(url) else "database migrated; existing data left as is")


if __name__ == "__main__":
    main()
