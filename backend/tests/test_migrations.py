"""空の DB にマイグレーションを最初から適用できることを確認する。"""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from database.models import Base

BACKEND_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture
def engine(tmp_path, monkeypatch):
    url = f"sqlite+pysqlite:///{(tmp_path / 'empty.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    engine = create_engine(url)
    yield engine
    engine.dispose()


def upgrade(revision):
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, revision)


def test_upgrade_from_empty_database_matches_models(engine):
    upgrade("head")
    inspector = inspect(engine)
    for table in Base.metadata.sorted_tables:
        migrated = {column["name"] for column in inspector.get_columns(table.name)}
        assert migrated == set(table.columns.keys()), table.name


def test_genres_added_by_hand_are_not_duplicated(engine):
    upgrade("0004")
    with engine.begin() as connection:
        connection.execute(
            text("INSERT INTO masters (category, value, sort_order) VALUES ('genre', 'カレー', 50)")
        )
    upgrade("head")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT value, sort_order FROM masters")).all()
    genres = dict(rows)
    assert len(rows) == len(genres) == 21
    assert genres["カレー"] == 50
    assert genres["そば・うどん"] == 11


def test_existing_tabelog_ratings_are_marked(engine):
    upgrade("0005")
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO restaurants (id, name, tabelog_id, rating_overall)
                VALUES (1, '食べログ', '13000001', 3.6), (2, '評価なし', '13000002', NULL),
                       (3, '手入力', NULL, 4.0)
            """)
        )
    upgrade("head")
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT id FROM restaurants WHERE is_overall_from_tabelog"))
        assert rows.scalars().all() == [1]


def test_blank_text_becomes_null(engine):
    upgrade("0006")
    with engine.begin() as connection:
        connection.execute(
            text("""
                INSERT INTO restaurants (id, name, scene, visit_date, notes)
                VALUES (1, '店', '', ' ', 'メモ')
            """)
        )
    upgrade("head")
    with engine.connect() as connection:
        row = connection.execute(text("SELECT scene, visit_date, notes, phone FROM restaurants"))
        assert row.one() == (None, None, "メモ", None)
