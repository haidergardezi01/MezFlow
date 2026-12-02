"""008 category default kitchen station (category -> station mapping)

Revision ID: a7b8c9d0e1f2
Revises: f1a2b3c4d5e6
"""
import sqlalchemy as sa
from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "f1a2b3c4d5e6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "menu_categories",
        sa.Column("default_station", sa.String(50), nullable=False, server_default="hot_kitchen"),
    )
    # Start each existing category on the station most of its dishes already use
    op.execute(
        """
        UPDATE menu_categories c SET default_station = s.kitchen_station
        FROM (
            SELECT DISTINCT ON (category_id) category_id, kitchen_station
            FROM menu_items
            WHERE kitchen_station IN ('grill', 'fry', 'hot_kitchen', 'beverage')
            GROUP BY category_id, kitchen_station
            ORDER BY category_id, count(*) DESC
        ) s
        WHERE s.category_id = c.id
        """
    )


def downgrade() -> None:
    op.drop_column("menu_categories", "default_station")
