"""Relational schema. Business keys are strings; surrogate integer ids carry the foreign keys."""
from sqlalchemy import JSON, Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from .db import Base, Dec, now


def pk():
    return Column(Integer, primary_key=True)


def fk(target, nullable=True):
    return Column(Integer, ForeignKey(target), nullable=nullable, index=True)


def created():
    return Column(DateTime, default=now, nullable=False)


def updated():
    return Column(DateTime, default=now, onupdate=now, nullable=False)


class Household(Base):
    __tablename__ = "households"
    id = pk()
    household_id = Column(String(32), unique=True, nullable=False)
    household_name = Column(String(200), nullable=False)
    status = Column(String(20), default="ACTIVE")
    region = Column(String(60))
    created_at, updated_at = created(), updated()


class Person(Base):
    __tablename__ = "persons"
    id = pk()
    person_id = Column(String(32), unique=True, nullable=False)
    household_id = fk("households.id", False)
    first_name = Column(String(100))
    last_name = Column(String(100))
    display_name = Column(String(200))
    status = Column(String(20), default="ACTIVE")
    created_at, updated_at = created(), updated()


class Account(Base):
    __tablename__ = "accounts"
    id = pk()
    account_number = Column(String(40), unique=True, nullable=False)
    household_id = fk("households.id", False)
    person_id = fk("persons.id", False)
    account_name = Column(String(200))
    account_type = Column(String(60))
    custodian = Column(String(100))
    account_status = Column(String(20), default="OPEN")
    open_date = Column(Date)
    close_date = Column(Date)
    currency = Column(String(3), default="USD")
    created_at, updated_at = created(), updated()


class Security(Base):
    __tablename__ = "securities"
    id = pk()
    security_id = Column(String(40), unique=True, nullable=False)
    symbol = Column(String(20))
    security_name = Column(String(200))
    asset_type = Column(String(40))
    exchange = Column(String(40))
    currency = Column(String(3))
    cusip = Column("CUSIP", String(20))
    isin = Column("ISIN", String(20))
    sedol = Column("SEDOL", String(20))
    active_status = Column(Boolean, default=True)
    created_at, updated_at = created(), updated()


class UploadBatch(Base):
    __tablename__ = "upload_batches"
    id = pk()
    batch_id = Column(String(40), unique=True, nullable=False)
    file_name = Column(String(260))
    file_type = Column(String(10))
    file_hash = Column(String(64), unique=True, nullable=False)
    stored_path = Column(String(500))
    worksheet = Column(String(100))
    column_mapping = Column(JSON)
    household_id = fk("households.id")
    person_id = fk("persons.id")
    account_id = fk("accounts.id")
    upload_date = Column(Date)
    uploaded_by = Column(String(100))
    processing_status = Column(String(30))
    processing_ms = Column(Integer)
    total_rows = Column(Integer, default=0)
    valid_rows = Column(Integer, default=0)
    protected_rows = Column(Integer, default=0)
    excluded_rows = Column(Integer, default=0)
    exception_rows = Column(Integer, default=0)
    approved_rows = Column(Integer, default=0)
    summary = Column(JSON)
    import_status = Column(String(30), default="NOT_GENERATED")
    created_at = created()


class Transaction(Base):
    """Backend transaction history. Source columns are protected by database triggers."""
    __tablename__ = "transactions"
    id = pk()
    transaction_id = Column(String(60), nullable=False, index=True)
    source_transaction_id = Column(String(60))
    household_id = fk("households.id")
    person_id = fk("persons.id")
    account_id = fk("accounts.id")
    security_id = fk("securities.id")
    transaction_date = Column(Date)
    settlement_date = Column(Date)
    effective_date = Column(Date, index=True)
    transaction_type = Column(String(80))
    transaction_side = Column(String(10))
    description = Column(Text)
    notes = Column(Text)
    units = Column(Dec)
    unit_price = Column(Dec)
    amount = Column(Dec)
    currency = Column(String(3))
    custodian = Column(String(100))
    source_file_id = Column(String(260))
    source_row_number = Column(Integer)
    transaction_status = Column(String(30))
    corporate_action_id = fk("corporate_actions.id")
    parent_transaction_id = Column(String(60))
    created_at, updated_at = created(), updated()


class UploadedRow(Base):
    """Layer 1: immutable source data. Only processing_status and exception_reason may change."""
    __tablename__ = "uploaded_transaction_rows"
    __table_args__ = (UniqueConstraint("batch_id", "source_row_number"),)
    id = pk()
    batch_id = fk("upload_batches.id", False)
    source_row_number = Column(Integer, nullable=False)
    raw_row_json = Column(Text, nullable=False)
    original_transaction_id = Column(Text)
    original_description = Column(Text)
    original_transaction_type = Column(Text)
    original_notes = Column(Text)
    original_units = Column(Text)
    original_unit_price = Column(Text)
    original_amount = Column(Text)
    price_table_price = Column(Text)
    calculated_amount_price_table = Column(Text)
    processing_status = Column(String(30))
    exception_reason = Column(Text)
    created_at = created()


class Rule(Base):
    __tablename__ = "reconciliation_rules"
    __table_args__ = (UniqueConstraint("rule_code", "version"),)
    id = pk()
    rule_code = Column(String(60), nullable=False, index=True)
    rule_name = Column(String(200), nullable=False)
    rule_category = Column(String(20), nullable=False)
    transaction_side = Column(String(10))
    notes_pattern = Column(String(300))
    match_type = Column(String(20), default="NORMALIZED")
    match_field = Column(String(100), default="notes")
    existing_transaction_type = Column(String(80))
    account_number = Column(String(40))
    security_id = Column(String(40))
    target_transaction_type = Column(String(80))
    priority = Column(Integer, default=100)
    exclusion_flag = Column(Boolean, default=False)
    manual_review_required = Column(Boolean, default=False)
    effective_from = Column(Date)
    effective_to = Column(Date)
    version = Column(Integer, default=1, nullable=False)
    active_status = Column(Boolean, default=True)
    approval_status = Column(String(20), default="DRAFT")
    description = Column(Text)
    created_by = Column(String(100))
    approved_by = Column(String(100))
    created_at, updated_at = created(), updated()


class RuleVersionHistory(Base):
    __tablename__ = "rule_version_history"
    id = pk()
    rule_id = fk("reconciliation_rules.id", False)
    rule_code = Column(String(60), index=True)
    version = Column(Integer)
    action = Column(String(30))
    snapshot = Column(JSON)
    changed_by = Column(String(100))
    changed_at = created()


class PriceReference(Base):
    __tablename__ = "price_references"
    id = pk()
    security_id = fk("securities.id", False)
    account_id = fk("accounts.id")
    effective_date = Column(Date)
    reference_price = Column(Dec)
    currency = Column(String(3))
    reference_source = Column(String(200))
    methodology = Column(String(40))
    source_transaction_id = Column(String(60))
    approval_status = Column(String(20))
    created_at = created()


class CorporateAction(Base):
    __tablename__ = "corporate_actions"
    id = pk()
    event_id = Column(String(40), unique=True, nullable=False)
    event_type = Column(String(30), nullable=False)
    source_security_id = fk("securities.id", False)
    target_security_id = fk("securities.id")
    effective_date = Column(Date)
    record_date = Column(Date)
    payment_date = Column(Date)
    exchange_ratio = Column(Dec)
    distribution_ratio = Column(Dec)
    cash_per_old_share = Column(Dec)
    allocation_percentage = Column(Dec)
    fractional_price = Column(Dec)
    source_document = Column(String(260))
    source_reference = Column(String(200))
    event_status = Column(String(30), default="OPEN")
    approval_status = Column(String(30), default="PENDING_ANALYST")
    analyst_by = Column(String(100))
    created_at = created()


class CorporateActionPosition(Base):
    """Evidence of holdings entitled to an event; calculation input."""
    __tablename__ = "corporate_action_positions"
    __table_args__ = (UniqueConstraint("corporate_action_id", "account_id"),)
    id = pk()
    corporate_action_id = fk("corporate_actions.id", False)
    account_id = fk("accounts.id", False)
    units_held = Column(Dec, nullable=False)
    price_before = Column(Dec)
    evidence = Column(Text)


class ProposedChange(Base):
    """Layer 2/3. The booked record is never changed. proposed_units / approved_units are NULL when units stay
    as booked; when set, the import adds an adjustment line carrying the unit difference."""
    __tablename__ = "proposed_transaction_changes"
    __table_args__ = (
        UniqueConstraint("row_id"),
        UniqueConstraint("history_txn_id", name="uq_change_history"),
        CheckConstraint("(row_id IS NULL) <> (history_txn_id IS NULL)", name="ck_change_one_source"),
    )
    id = pk()
    source_type = Column(String(10), nullable=False, default="UPLOADED")
    row_id = Column(Integer, ForeignKey("uploaded_transaction_rows.id"))
    history_txn_id = Column(Integer, ForeignKey("transactions.id"))
    linked_history_id = fk("transactions.id")  # stored record an uploaded row refers to
    account_id = fk("accounts.id")
    transaction_id = Column(Text)
    batch_id = fk("upload_batches.id")
    proposed_transaction_type = Column(String(80))
    proposed_units = Column(Dec)
    proposed_unit_price = Column(Dec)
    proposed_amount = Column(Dec)
    reference_price = Column(Dec)
    reference_transaction_ids = Column(JSON)
    calculation_method = Column(String(60))
    calculation_detail = Column(JSON)
    price_difference = Column(Dec)
    amount_difference = Column(Dec)
    rule_id = Column(String(60))
    rule_version = Column(Integer)
    correction_reason = Column(Text)
    ai_explanation = Column(Text)
    analyst_status = Column(String(30), default="PENDING")
    analyst_by = Column(String(100))
    analyst_comment = Column(Text)
    final_status = Column(String(30), index=True)
    approved_transaction_type = Column(String(80))
    approved_units = Column(Dec)
    approved_unit_price = Column(Dec)
    approved_amount = Column(Dec)
    created_at, updated_at = created(), updated()


class ProposedNewTransaction(Base):
    """A separate economic leg. Always tied to a corporate action; unique per event/account/leg."""
    __tablename__ = "proposed_new_transactions"
    __table_args__ = (UniqueConstraint("corporate_action_id", "account_id", "security_id", "leg_type"),)
    id = pk()
    proposed_transaction_id = Column(String(60), unique=True, nullable=False)
    parent_transaction_id = Column(String(60))
    corporate_action_id = fk("corporate_actions.id", False)
    account_id = fk("accounts.id", False)
    security_id = fk("securities.id", False)
    leg_type = Column(String(30), nullable=False)
    transaction_date = Column(Date)
    effective_date = Column(Date)
    transaction_type = Column(String(80))
    proposed_units = Column(Dec)
    proposed_unit_price = Column(Dec)
    proposed_amount = Column(Dec)
    currency = Column(String(3))
    source_reason = Column(Text)
    evidence = Column(Text)
    approval_status = Column(String(30), default="PENDING_ANALYST")
    analyst_by = Column(String(100))
    import_status = Column(String(30), default="NOT_EXPORTED")
    created_at = created()


class OutstandingItem(Base):
    __tablename__ = "outstanding_items"
    id = pk()
    account_id = fk("accounts.id", False)
    security_id = fk("securities.id", False)
    corporate_action_id = fk("corporate_actions.id")
    effective_date = Column(Date)
    signed_amount = Column(Dec, nullable=False)
    currency = Column(String(3))
    source_transaction_id = Column(String(60))
    source = Column(String(200))
    created_at = created()


class OffsetRecord(Base):
    __tablename__ = "offset_records"
    id = pk()
    offset_id = Column(String(40), unique=True, nullable=False)
    account_id = fk("accounts.id", False)
    security_id = fk("securities.id", False)
    corporate_action_id = fk("corporate_actions.id")
    effective_date = Column(Date)
    outstanding_amount = Column(Dec)
    proposed_offset_amount = Column(Dec)
    residual_amount = Column(Dec)
    currency = Column(String(3))
    supporting_evidence = Column(Text)
    supporting_transaction_ids = Column(JSON)
    reason = Column(Text)
    approval_status = Column(String(30), default="PENDING_ANALYST")
    created_by = Column(String(100))
    created_at = created()


class ChecklistItem(Base):
    __tablename__ = "processing_checklist"
    id = pk()
    batch_id = fk("upload_batches.id", False)
    transaction_id = Column(Text)
    checklist_code = Column(String(60))
    checklist_category = Column(String(40))
    checklist_description = Column(Text)
    processing_status = Column(String(30))
    exception_reason = Column(Text)
    assigned_to = Column(String(100))
    comment = Column(Text)
    evidence = Column(Text)
    resolved_by = Column(String(100))
    resolved_at = Column(DateTime)
    created_at = created()


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id = pk()
    import_batch_id = Column(String(40), unique=True, nullable=False)
    source_batch_id = fk("upload_batches.id")
    source_account_id = fk("accounts.id")  # set for imports of history corrections
    export_file_name = Column(String(260))
    total_rows = Column(Integer)
    valid_rows = Column(Integer)
    rejected_rows = Column(Integer)
    approved_rows = Column(Integer)
    import_status = Column(String(30))
    change_ids = Column(JSON)
    generated_by = Column(String(100))
    approved_by = Column(String(100))
    generated_at = Column(DateTime)
    imported_at = Column(DateTime)


class ImportRowError(Base):
    __tablename__ = "import_row_errors"
    id = pk()
    import_batch_id = fk("import_batches.id", False)
    source_row_number = Column(Integer)
    transaction_id = Column(Text)
    error = Column(Text)


class User(Base):
    __tablename__ = "application_users"
    id = pk()
    username = Column(String(100), unique=True, nullable=False)
    display_name = Column(String(200))
    password_hash = Column(String(300), nullable=False)
    active = Column(Boolean, default=True)
    created_at = created()


class Role(Base):
    __tablename__ = "application_roles"
    id = pk()
    name = Column(String(30), unique=True, nullable=False)
    description = Column(String(300))


class UserRole(Base):
    __tablename__ = "user_role_assignments"
    __table_args__ = (UniqueConstraint("user_id", "role_id"),)
    id = pk()
    user_id = fk("application_users.id", False)
    role_id = fk("application_roles.id", False)


class ApprovalHistory(Base):
    __tablename__ = "approval_history"
    id = pk()
    entity_type = Column(String(40), index=True)
    entity_id = Column(Integer, index=True)
    stage = Column(String(20))
    decision = Column(String(30))
    comment = Column(Text)
    actor = Column(String(100))
    created_at = created()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = pk()
    actor = Column(String(100))
    action = Column(String(60), index=True)
    entity_type = Column(String(40), index=True)
    entity_id = Column(String(60))
    before = Column(JSON)
    after = Column(JSON)
    reason = Column(Text)
    event_hash = Column(String(64))  # SHA-256 of the event content, for tamper evidence
    created_at = created()


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"
    id = pk()
    run_id = Column(String(40), unique=True, nullable=False)
    actor = Column(String(100))
    household_id = fk("households.id")
    scope = Column(String(300))
    source = Column(String(10))
    records_processed = Column(Integer)
    rule_matches = Column(Integer)
    exceptions = Column(Integer)
    created_count = Column(Integer)
    updated_count = Column(Integer)
    status = Column(String(20))
    change_ids = Column(JSON)
    created_at = created()


class AiConversation(Base):
    """One question and answer about a proposal. `source` says whether a model produced it."""
    __tablename__ = "ai_conversations"
    id = pk()
    change_id = fk("proposed_transaction_changes.id")
    actor = Column(String(100))
    question = Column(Text)
    source = Column(String(12))  # AI | RULE_BASED
    status = Column(String(60))
    request_id = Column(String(80))
    response = Column(JSON)
    created_at = created()


class AiLog(Base):
    __tablename__ = "ai_interaction_logs"
    id = pk()
    request_id = Column(String(80))
    actor = Column(String(100))
    purpose = Column(String(30))
    mode = Column(String(10))
    model_id = Column(String(200))
    prompt_version = Column(String(20))
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    latency_ms = Column(Integer)
    guardrail_outcome = Column(String(30))
    error_status = Column(String(60))
    change_id = fk("proposed_transaction_changes.id")  # the proposal the call was about, if any
    tokens_estimated = Column(Boolean, default=False)  # True when no model ran (local mode)
    trace = Column(JSON)  # timed steps: [{name, offset_ms, ms, status, input_tokens?, output_tokens?}]
    created_at = created()


class Setting(Base):
    __tablename__ = "application_settings"
    key = Column(String(60), primary_key=True)
    value = Column(JSON)
    updated_by = Column(String(100))
    updated_at = updated()


# ---- database protection -------------------------------------------------
PROTECTED_COLUMNS = {
    "uploaded_transaction_rows": [
        "batch_id", "source_row_number", "raw_row_json", "original_transaction_id", "original_description",
        "original_transaction_type", "original_notes", "original_units", "original_unit_price",
        "original_amount", "price_table_price", "calculated_amount_price_table"],
    "transactions": [
        "transaction_id", "source_transaction_id", "account_id", "security_id", "transaction_date",
        "effective_date", "transaction_type", "description", "notes", "units", "unit_price", "amount", "currency",
        "household_id", "person_id", "settlement_date", "transaction_side", "custodian", "transaction_status",
        "source_file_id", "source_row_number", "corporate_action_id", "parent_transaction_id"],
}
APPEND_ONLY = ["audit_logs", "approval_history", "rule_version_history"]
