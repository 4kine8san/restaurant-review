"""PostgreSQL の接続ドライバーが requirements.txt に含まれていることを確認する。

他のテストは SQLite を使うため、ドライバーが無くても成功してしまう。
"""

from sqlalchemy import create_engine


def test_driver_for_postgresql_url_is_installed():
    # create_engine はドライバーを import するが、DB には接続しない
    create_engine("postgresql://user:password@localhost:5432/example")
