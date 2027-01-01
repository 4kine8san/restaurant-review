"""store missing optional text as NULL instead of an empty string

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-31
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

COLUMNS = [
    "nearest_station",
    "scene",
    "visit_date",
    "review_comment",
    "notes",
    "tabelog_id",
    "prefecture",
    "address",
    "phone",
    "business_hours",
    "regular_holiday",
]


def upgrade() -> None:
    for column in COLUMNS:
        op.execute(f"UPDATE restaurants SET {column} = NULL WHERE TRIM({column}) = ''")


def downgrade() -> None:
    # もとが空文字だったのか NULL だったのかは区別できないため、元に戻さない
    pass
