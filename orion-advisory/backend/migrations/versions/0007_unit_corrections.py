"""Unit corrections: a proposal may carry corrected units. NULL means "units stay as booked".

Booked records are still never changed: a unit correction is exported as an Adjustment line carrying the unit
and amount differences (see app.imports.service.balanced_lines).
"""
from alembic import op
import sqlalchemy as sa
import app.models.db

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    # Plain ADD COLUMN (never batch mode), as in 0004 and 0006.
    op.add_column("proposed_transaction_changes", sa.Column("proposed_units", app.models.db.Dec(length=48)))
    op.add_column("proposed_transaction_changes", sa.Column("approved_units", app.models.db.Dec(length=48)))


def downgrade():
    with op.batch_alter_table("proposed_transaction_changes") as batch:
        for column in ("approved_units", "proposed_units"):
            batch.drop_column(column)
