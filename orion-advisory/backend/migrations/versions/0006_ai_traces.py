"""Local traces for AI calls: timed steps, estimated-token flag and the proposal each call was about."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    # Plain ADD COLUMN (never batch mode), as in 0004. SQLite cannot add a foreign-key column in place, so
    # change_id is a plain indexed integer here; the application only ever sets it from an existing proposal.
    op.add_column("ai_interaction_logs", sa.Column("change_id", sa.Integer()))
    op.add_column("ai_interaction_logs", sa.Column("tokens_estimated", sa.Boolean(), server_default=sa.false()))
    op.add_column("ai_interaction_logs", sa.Column("trace", sa.JSON()))
    op.create_index("ix_ai_interaction_logs_change_id", "ai_interaction_logs", ["change_id"])


def downgrade():
    op.drop_index("ix_ai_interaction_logs_change_id", "ai_interaction_logs")
    with op.batch_alter_table("ai_interaction_logs") as batch:
        for column in ("trace", "tokens_estimated", "change_id"):
            batch.drop_column(column)
