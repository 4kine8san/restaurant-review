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
