"""011 e-mailed sign-in codes: purpose column on password_reset_codes

Revision ID: d0e1f2a3b4c5
Revises: c9d0e1f2a3b4
"""
import sqlalchemy as sa
from alembic import op

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("password_reset_codes", sa.Column("purpose", sa.String(10), nullable=False, server_default="reset"))
    op.create_index("ix_password_reset_codes_purpose", "password_reset_codes", ["purpose"])


def downgrade() -> None:
    op.execute("DELETE FROM password_reset_codes WHERE purpose <> 'reset'")
    op.drop_index("ix_password_reset_codes_purpose", table_name="password_reset_codes")
    op.drop_column("password_reset_codes", "purpose")
