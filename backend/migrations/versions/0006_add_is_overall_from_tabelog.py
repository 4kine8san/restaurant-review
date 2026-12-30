"""add is_overall_from_tabelog to restaurants

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "restaurants",
        sa.Column(
            "is_overall_from_tabelog", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    # 既存の行は食べログの値か平均かを記録していないため、これまでの画面の判定を引き継ぐ
    op.execute("""
        UPDATE restaurants SET is_overall_from_tabelog = TRUE
        WHERE tabelog_id IS NOT NULL AND rating_overall IS NOT NULL
    """)


def downgrade() -> None:
    op.drop_column("restaurants", "is_overall_from_tabelog")
