"""007 normalize kitchen station names to grill/fry/hot_kitchen/beverage

Revision ID: f1a2b3c4d5e6
Revises: e5a1c7b3d9f2
"""
from alembic import op

revision = "f1a2b3c4d5e6"
down_revision = "e5a1c7b3d9f2"
branch_labels = None
depends_on = None

_MAP = {"fryer": "fry", "drinks": "beverage", "bar": "beverage", "dessert": "beverage", "desserts": "beverage"}


def upgrade() -> None:
    for table in ("menu_items", "order_items"):
        for old, new in _MAP.items():
            op.execute(f"UPDATE {table} SET kitchen_station = '{new}' WHERE lower(kitchen_station) = '{old}'")


def downgrade() -> None:
    # Names are merged on the way up (several old names -> one), so there is nothing safe to undo.
    pass
