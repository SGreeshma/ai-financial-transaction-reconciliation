"""Reconcile stored account history alongside uploads. Upgrades existing data in place."""
import json

from alembic import op
import sqlalchemy as sa

from app.models.entities import PROTECTED_COLUMNS

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CHANGES, IMPORTS = "proposed_transaction_changes", "import_batches"


def upgrade():
    with op.batch_alter_table(CHANGES) as batch:
        batch.add_column(sa.Column("source_type", sa.String(10), nullable=False, server_default="UPLOADED"))
        batch.add_column(sa.Column("history_txn_id", sa.Integer()))
        batch.add_column(sa.Column("linked_history_id", sa.Integer()))
        batch.add_column(sa.Column("account_id", sa.Integer()))
        batch.alter_column("row_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("batch_id", existing_type=sa.Integer(), nullable=True)
        batch.create_foreign_key("fk_change_history", "transactions", ["history_txn_id"], ["id"])
        batch.create_foreign_key("fk_change_linked", "transactions", ["linked_history_id"], ["id"])
        batch.create_foreign_key("fk_change_account", "accounts", ["account_id"], ["id"])
        batch.create_unique_constraint("uq_change_history", ["history_txn_id"])
        batch.create_check_constraint("ck_change_one_source", "(row_id IS NULL) <> (history_txn_id IS NULL)")
        batch.create_index(f"ix_{CHANGES}_linked_history_id", ["linked_history_id"])
        batch.create_index(f"ix_{CHANGES}_account_id", ["account_id"])
    with op.batch_alter_table(IMPORTS) as batch:
        batch.alter_column("source_batch_id", existing_type=sa.Integer(), nullable=True)
        batch.alter_column("row_ids", new_column_name="change_ids", existing_type=sa.JSON())
        batch.add_column(sa.Column("source_account_id", sa.Integer()))
        batch.create_foreign_key("fk_import_account", "accounts", ["source_account_id"], ["id"])
        batch.create_index(f"ix_{IMPORTS}_source_account_id", ["source_account_id"])
    _backfill()
    _protect_history()


def _backfill():
    connection = op.get_bind()
    run = lambda sql, **params: connection.execute(sa.text(sql), params)
    load = lambda value: json.loads(value) if isinstance(value, str) else value
    accounts = dict(run("SELECT account_number, id FROM accounts").all())
    for change_id, raw in run(f"SELECT c.id, r.raw_row_json FROM {CHANGES} c "
                              "JOIN uploaded_transaction_rows r ON r.id = c.row_id").all():
        data = json.loads(raw)
        number = data["source"].get(data["mapping"].get("account_number") or "", "").strip()
        if number in accounts:
            run(f"UPDATE {CHANGES} SET account_id = :a WHERE id = :i", a=accounts[number], i=change_id)
    by_row = dict(run(f"SELECT row_id, id FROM {CHANGES}").all())
    for import_id, ids in run(f"SELECT id, change_ids FROM {IMPORTS}").all():
        converted = [by_row[i] for i in load(ids) or [] if i in by_row]
        run(f"UPDATE {IMPORTS} SET change_ids = :v WHERE id = :i", v=json.dumps(converted), i=import_id)
    # Price evidence may no longer cross accounts by default.
    stored = run("SELECT value FROM application_settings WHERE key = 'price_matching'").scalar()
    config = load(stored)
    if config and config.get("account_scope") in ("CUSTODIAN", "ANY"):
        config["account_scope"] = "ACCOUNT"
        run("UPDATE application_settings SET value = :v WHERE key = 'price_matching'", v=json.dumps(config))


def _protect_history():
    postgres = op.get_bind().dialect.name == "postgresql"
    name = "trg_transactions_src"
    columns = ", ".join(PROTECTED_COLUMNS["transactions"])
    op.execute(f"DROP TRIGGER IF EXISTS {name}" + (" ON transactions" if postgres else ""))
    if postgres:
        op.execute("CREATE OR REPLACE FUNCTION reconciliation_block() RETURNS trigger AS $$ BEGIN "
                   "RAISE EXCEPTION '%', TG_ARGV[0]; END; $$ LANGUAGE plpgsql")
        op.execute(f"CREATE TRIGGER {name} BEFORE UPDATE OF {columns} ON transactions FOR EACH ROW "
                   "EXECUTE FUNCTION reconciliation_block('source data is immutable')")
    else:
        op.execute(f"CREATE TRIGGER {name} BEFORE UPDATE OF {columns} ON transactions "
                   "BEGIN SELECT RAISE(ABORT, 'source data is immutable'); END")


def downgrade():
    op.execute(f"DELETE FROM {CHANGES} WHERE row_id IS NULL")
    op.execute(f"DELETE FROM {IMPORTS} WHERE source_batch_id IS NULL")
    with op.batch_alter_table(IMPORTS) as batch:
        batch.drop_index(f"ix_{IMPORTS}_source_account_id")
        batch.drop_constraint("fk_import_account", type_="foreignkey")
        batch.drop_column("source_account_id")
        batch.alter_column("change_ids", new_column_name="row_ids", existing_type=sa.JSON())
        batch.alter_column("source_batch_id", existing_type=sa.Integer(), nullable=False)
    with op.batch_alter_table(CHANGES) as batch:
        batch.drop_index(f"ix_{CHANGES}_account_id")
        batch.drop_index(f"ix_{CHANGES}_linked_history_id")
        batch.drop_constraint("ck_change_one_source", type_="check")
        batch.drop_constraint("uq_change_history", type_="unique")
        for name in ("fk_change_account", "fk_change_linked", "fk_change_history"):
            batch.drop_constraint(name, type_="foreignkey")
        for column in ("account_id", "linked_history_id", "history_txn_id", "source_type"):
            batch.drop_column(column)
        batch.alter_column("row_id", existing_type=sa.Integer(), nullable=False)
        batch.alter_column("batch_id", existing_type=sa.Integer(), nullable=False)
