"""Database-level protection of source data and append-only history (SQLite and PostgreSQL)."""
from alembic import op

from app.models.entities import APPEND_ONLY, PROTECTED_COLUMNS

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _triggers():
    for table, columns in PROTECTED_COLUMNS.items():
        yield f"trg_{table}_src", table, "UPDATE OF " + ", ".join(columns), "source data is immutable"
        yield f"trg_{table}_del", table, "DELETE", "source rows cannot be deleted"
    for table in APPEND_ONLY:
        yield f"trg_{table}_upd", table, "UPDATE", "history is append-only"
        yield f"trg_{table}_del", table, "DELETE", "history is append-only"


def upgrade():
    postgres = op.get_bind().dialect.name == "postgresql"
    if postgres:
        op.execute("CREATE OR REPLACE FUNCTION reconciliation_block() RETURNS trigger AS $$ BEGIN "
                   "RAISE EXCEPTION '%', TG_ARGV[0]; END; $$ LANGUAGE plpgsql")
    for name, table, event, message in _triggers():
        if postgres:
            op.execute(f"CREATE TRIGGER {name} BEFORE {event} ON {table} FOR EACH ROW "
                       f"EXECUTE FUNCTION reconciliation_block('{message}')")
        else:
            op.execute(f"CREATE TRIGGER {name} BEFORE {event} ON {table} "
                       f"BEGIN SELECT RAISE(ABORT, '{message}'); END")


def downgrade():
    postgres = op.get_bind().dialect.name == "postgresql"
    for name, table, _event, _message in _triggers():
        op.execute(f"DROP TRIGGER IF EXISTS {name}" + (f" ON {table}" if postgres else ""))
