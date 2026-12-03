"""012 at most one open dining session per table

Revision ID: e1f2a3b4c5d6
Revises: d0e1f2a3b4c5
"""
from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # If two scans ever opened two sessions for one table, keep the oldest open and close the rest
    op.execute(
        """
        UPDATE table_sessions s SET status = 'CLOSED', closed_at = now()
        WHERE s.status IN ('ACTIVE', 'SUBMITTING')
          AND EXISTS (
            SELECT 1 FROM table_sessions o
            WHERE o.table_id = s.table_id AND o.status IN ('ACTIVE', 'SUBMITTING')
              AND (o.opened_at < s.opened_at OR (o.opened_at = s.opened_at AND o.id < s.id))
          )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_table_sessions_one_open ON table_sessions (table_id) "
        "WHERE status IN ('ACTIVE', 'SUBMITTING')"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_table_sessions_one_open")
