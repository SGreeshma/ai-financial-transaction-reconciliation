"""Client region, audit event hash, reconciliation runs, AI conversations and bulk approval batches."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _id():
    return sa.Column("id", sa.Integer(), primary_key=True)


def upgrade():
    # Plain ADD COLUMN (never batch mode): a table rebuild would drop the protection triggers.
    op.add_column("households", sa.Column("region", sa.String(60)))
    op.add_column("audit_logs", sa.Column("event_hash", sa.String(64)))
    op.execute("UPDATE households SET region = 'DEMO North' WHERE household_id = 'H300101'")
    op.execute("UPDATE households SET region = 'DEMO South' WHERE household_id = 'H300102'")
    op.create_table(
        "reconciliation_runs", _id(),
        sa.Column("run_id", sa.String(40), nullable=False, unique=True),
        sa.Column("actor", sa.String(100)),
        sa.Column("household_id", sa.Integer(), sa.ForeignKey("households.id"), index=True),
        sa.Column("scope", sa.String(300)),
        sa.Column("source", sa.String(10)),
        sa.Column("records_processed", sa.Integer()),
        sa.Column("rule_matches", sa.Integer()),
        sa.Column("exceptions", sa.Integer()),
        sa.Column("created_count", sa.Integer()),
        sa.Column("updated_count", sa.Integer()),
        sa.Column("status", sa.String(20)),
        sa.Column("change_ids", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table(
        "ai_conversations", _id(),
        sa.Column("change_id", sa.Integer(), sa.ForeignKey("proposed_transaction_changes.id"), index=True),
        sa.Column("actor", sa.String(100)),
        sa.Column("question", sa.Text()),
        sa.Column("source", sa.String(12)),
        sa.Column("status", sa.String(60)),
        sa.Column("request_id", sa.String(80)),
        sa.Column("response", sa.JSON()),
        sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table(
        "approval_batches", _id(),
        sa.Column("batch_code", sa.String(40), nullable=False, unique=True),
        sa.Column("change_ids", sa.JSON()),
        sa.Column("created_by", sa.String(100)),
        sa.Column("status", sa.String(20)),
        sa.Column("decided_by", sa.String(100)),
        sa.Column("comment", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime()))


def downgrade():
    for table in ("approval_batches", "ai_conversations", "reconciliation_runs"):
        op.drop_table(table)
    op.execute("ALTER TABLE audit_logs DROP COLUMN event_hash")
    op.execute("ALTER TABLE households DROP COLUMN region")
