"""Collapse application roles and pending checker decisions into the Analyst workflow."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    role_id = conn.execute(sa.text("SELECT id FROM application_roles WHERE name = 'ANALYST'")).scalar()
    if role_id is None:
        conn.execute(sa.text("INSERT INTO application_roles (name, description) VALUES ('ANALYST', 'Upload, review and decide proposals')"))
        role_id = conn.execute(sa.text("SELECT id FROM application_roles WHERE name = 'ANALYST'")).scalar()
    # All authenticated users now have the sole Analyst role. Retire the old demo logins.
    conn.execute(sa.text("UPDATE application_users SET active = 0 WHERE username IN ('checker', 'admin', 'auditor')"))
    conn.execute(sa.text("DELETE FROM user_role_assignments"))
    conn.execute(sa.text("INSERT INTO user_role_assignments (user_id, role_id) SELECT id, :role_id FROM application_users"), {"role_id": role_id})
    conn.execute(sa.text("DELETE FROM application_roles WHERE name <> 'ANALYST'"))

    # Analyst decisions already accepted in the former first stage become final decisions.
    conn.execute(sa.text("""
        UPDATE proposed_transaction_changes
        SET final_status = 'APPROVED',
            approved_transaction_type = COALESCE(approved_transaction_type, proposed_transaction_type),
            approved_unit_price = COALESCE(approved_unit_price, proposed_unit_price),
            approved_amount = COALESCE(approved_amount, proposed_amount),
            checker_status = NULL, checker_by = NULL, checker_comment = NULL
        WHERE final_status = 'PENDING_APPROVAL' AND analyst_status = 'ACCEPTED'
    """))
    conn.execute(sa.text("UPDATE proposed_transaction_changes SET checker_status = NULL, checker_by = NULL, checker_comment = NULL"))
    conn.execute(sa.text("UPDATE approval_history SET stage = 'ANALYST' WHERE stage = 'CHECKER'"))
    conn.execute(sa.text("UPDATE corporate_actions SET approval_status = 'APPROVED', checker_by = NULL WHERE approval_status = 'PENDING_APPROVAL' AND analyst_by IS NOT NULL"))
    conn.execute(sa.text("UPDATE proposed_new_transactions SET approval_status = 'APPROVED', checker_by = NULL WHERE approval_status = 'PENDING_APPROVAL' AND analyst_by IS NOT NULL"))
    conn.execute(sa.text("UPDATE corporate_actions SET approval_status = 'PENDING_ANALYST' WHERE approval_status = 'PENDING_APPROVAL'"))
    conn.execute(sa.text("UPDATE proposed_new_transactions SET approval_status = 'PENDING_ANALYST' WHERE approval_status = 'PENDING_APPROVAL'"))
    conn.execute(sa.text("UPDATE offset_records SET approval_status = 'PENDING_ANALYST' WHERE approval_status = 'PENDING_APPROVAL'"))
    conn.execute(sa.text("DELETE FROM application_settings WHERE key = 'maker_checker'"))
    # Old no-change rows were only placeholders. They are recreated as none on the next run.
    conn.execute(sa.text("DELETE FROM ai_conversations WHERE change_id IN (SELECT id FROM proposed_transaction_changes WHERE final_status = 'NO_ACTION' AND analyst_by IS NULL)"))
    conn.execute(sa.text("DELETE FROM proposed_transaction_changes WHERE final_status = 'NO_ACTION' AND analyst_by IS NULL"))

    # Remove the superseded two-person workflow columns and batches from the active schema.
    for table, columns in (
        ("corporate_actions", ("checker_by",)),
        ("proposed_transaction_changes", ("checker_status", "checker_by", "checker_comment")),
        ("proposed_new_transactions", ("checker_by",)),
        ("offset_records", ("checker_by",)),
    ):
        with op.batch_alter_table(table) as batch:
            for column in columns:
                batch.drop_column(column)
    op.drop_table("approval_batches")


def downgrade():
    # Role consolidation cannot safely infer prior role assignments.
    pass
