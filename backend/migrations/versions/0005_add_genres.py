"""add genres used by tools/import_tabelog.py

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

GENRES = [
    ("そば・うどん", 11),
    ("とんかつ", 12),
    ("お好み焼き", 13),
    ("うなぎ", 14),
    ("和菓子", 15),
    ("洋菓子", 16),
    ("アイス", 17),
    ("パン", 18),
    ("アジア", 19),
    ("カレー", 20),
]


def upgrade() -> None:
    # 手動で追加済みのジャンルを重複させない。削除済み(deleted_at あり)のものも復活させない
    statement = sa.text("""
        INSERT INTO masters (category, value, sort_order)
        SELECT 'genre', CAST(:value AS VARCHAR(100)), CAST(:sort_order AS INTEGER)
        WHERE NOT EXISTS (
            SELECT 1 FROM masters WHERE category = 'genre' AND value = :value
        )
    """)
    for value, sort_order in GENRES:
        op.execute(statement.bindparams(value=value, sort_order=sort_order))


def downgrade() -> None:
    # 手動で追加されたものと区別できず、店舗から参照されている可能性もあるため削除しない
    pass
