"""import_tabelog.py の CSV の読み取りを確認する。API サーバーは使わない。"""

import re
from pathlib import Path

import pytest

import import_tabelog as tabelog

MIGRATIONS = Path(__file__).resolve().parents[2] / "backend/migrations/versions"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("3.5", 3.5), (" 4 ", 4.0), ("-", None), ("", None), ("未評価", None)],
)
def test_parse_float(value, expected):
    assert tabelog.parse_float(value) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("（新宿三丁目、新宿、代々木/つけ麺）", ("新宿三丁目", "つけ麺")),
        ("(渋谷/寿司、海鮮)", ("渋谷", "寿司")),
        ("（渋谷 / カフェ）", ("渋谷", "カフェ")),
        ("（渋谷）", ("渋谷", "")),
        ("", ("", "")),
    ],
)
def test_parse_area_genre(raw, expected):
    assert tabelog.parse_area_genre(raw) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://tabelog.com/tokyo/A1301/A130101/13000001/", "東京"),
        ("https://tabelog.com/hokkaido/A0101/", "北海道"),
        ("https://tabelog.com/unknown/A0101/", None),
        ("", None),
    ],
)
def test_parse_prefecture(url, expected):
    assert tabelog.parse_prefecture(url) == expected


def parse(**columns):
    return tabelog.parse_row({"店名": " 寿司屋 ", **columns}, {"寿司": 7, "その他": 99})


def test_parse_row():
    review = parse(
        **{
            "店舗ID": "13000001",
            "店舗URL": "https://tabelog.com/tokyo/A1301/A130101/13000001/",
            "エリア/ジャンル": "（新宿/回転寿司）",
            "評価": "3.8",
            "料理・味": "4.0",
            "酒・ドリンク": "-",
            "訪問日": "2026/05",
            "写真ローカルパス": "photos/1.jpg; photos/2.jpg;",
        }
    )
    expected = {
        "name": "寿司屋",
        "tabelog_id": "13000001",
        "prefecture": "東京",
        "nearest_station": "新宿",
        "genre_id": 7,
        "rating_overall": 3.8,
        "rating_food": 4.0,
        "rating_drinks": None,
        "visit_date": "2026/05",
        "_photo_paths": ["photos/1.jpg", "photos/2.jpg"],
    }
    assert {key: review[key] for key in expected} == expected


def test_unknown_genre_becomes_other():
    assert parse(**{"エリア/ジャンル": "（新宿/未知のジャンル）"})["genre_id"] == 99


@pytest.mark.parametrize(
    ("ratings", "expected"),
    [
        ({}, None),
        ({"料理・味": "4.0", "サービス": "3.0", "CP": "-"}, 3.5),
        ({"評価": "3.0", "料理・味": "5.0"}, 3.0),
        ({"料理・味": "3.0", "サービス": "3.5"}, 3.3),  # 画面と同じく 3.25 は切り上げる
    ],
)
def test_overall_rating(ratings, expected):
    assert parse(**ratings)["rating_overall"] == expected


@pytest.mark.parametrize(("overall", "expected"), [("3.6", True), ("-", False), ("", False)])
def test_overall_is_marked_only_when_tabelog_has_it(overall, expected):
    review = parse(**{"評価": overall, "料理・味": "4.0"})
    assert review["is_overall_from_tabelog"] is expected


@pytest.mark.parametrize(
    ("title", "comment", "expected"),
    [
        ("題", "本文", "【題】\n本文"),
        ("題", "", "【題】"),
        ("", "本文", "本文"),
        ("", "", ""),
    ],
)
def test_review_comment(title, comment, expected):
    review = parse(**{"タイトル(全文)": title, "コメント(全文)": comment})
    assert review["review_comment"] == expected


def test_every_mapped_genre_exists_in_initial_data():
    initial = (MIGRATIONS / "0001_initial.py").read_text("utf-8")
    added = (MIGRATIONS / "0005_add_genres.py").read_text("utf-8")
    genres = re.findall(r"\('genre', '(.+?)'", initial) + re.findall(r'\("(.+?)", \d+\)', added)
    assert set(tabelog.GENRE_MAP.values()) - set(genres) == set()


def test_genre_missing_from_master_becomes_other_with_warning(capsys):
    review = parse(**{"エリア/ジャンル": "（新宿/カレー）"})
    assert (review["genre_id"], review["_mapped_genre"]) == (99, "その他")
    assert "ジャンル「カレー」がマスタにありません(寿司屋)" in capsys.readouterr().out
