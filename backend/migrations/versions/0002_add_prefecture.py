"""add prefecture to restaurants

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("prefecture", sa.String(50), nullable=True))


def downgrade() -> None:
    op.drop_column("restaurants", "prefecture")
