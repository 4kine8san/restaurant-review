"""import_google_takeout.py の読み取りと既存店の取得を確認する。API サーバーは使わない。"""

import json
from datetime import UTC, datetime, timedelta

import pytest
import requests

import import_google_takeout as takeout

PER_PAGE = 50


class FakeResponse:
    def __init__(self, body: dict):
        self._body = body

    def raise_for_status(self) -> None:
        pass

    def json(self) -> dict:
        return self._body


@pytest.mark.parametrize("total", [0, 1, 50, 51, 100, 120])
def test_fetch_existing_names_reads_every_page(monkeypatch, total):
    names = [f"店{i}" for i in range(total)]
    requested_pages = []

    def fake_get(url, params, timeout):
        page = params["page"]
        requested_pages.append(page)
        items = [{"name": n} for n in names[(page - 1) * PER_PAGE : page * PER_PAGE]]
        return FakeResponse({"total": total, "page": page, "per_page": PER_PAGE, "items": items})

    monkeypatch.setattr(takeout.requests, "get", fake_get)

    assert takeout.fetch_existing_names() == set(names)
    assert requested_pages == list(range(1, max(1, -(-total // PER_PAGE)) + 1))


# ── レビューの読み取り ───────────────────────────────────
def make_feature(date="2026-05-01T03:00:00Z", questions=(), **properties):
    return {
        "geometry": {"coordinates": [139.7, 35.6]},
        "properties": {
            "location": {"name": "寿司屋"},
            "date": date,
            "questions": list(questions),
            **properties,
        },
    }


def rating(question, value):
    return {"question": question, "rating": value}


def choice(question, option):
    return {"question": question, "selected_option": option}


def test_parse_review():
    review = takeout.parse_review(
        make_feature(
            questions=[
                rating("食事", 5),
                rating("サービス", 4),
                choice("食事の種類", "ディナー"),
                choice("騒音レベル", "静か"),
                {"question": "おすすめの料理", "text": "まぐろ"},
            ],
            five_star_rating_published=4,
            review_text_published="おいしい",
        )
    )
    expected = {
        "name": "寿司屋",
        "scene": "夜",
        "stars": 4,
        "rating_food": 5.0,
        "rating_atmosphere": None,
        "rating_overall": 4.5,
        "visit_date": "2026/05/01",
        "review_comment": "おいしい",
        "notes": "おすすめの料理: まぐろ\n騒音レベル: 静か",
        "_lat": 35.6,
        "_lng": 139.7,
    }
    assert {key: review[key] for key in expected} == expected


@pytest.mark.parametrize(
    ("questions", "expected"),
    [
        ([], ""),
        ([choice("注文の種類", "テイクアウト")], "持ち帰り"),
        ([choice("食事の種類", "ランチ"), choice("注文の種類", "テイクアウト")], "昼"),
        ([choice("食事の種類", "未知"), choice("注文の種類", "デリバリー")], "その他"),
    ],
)
def test_scene(questions, expected):
    assert takeout.parse_review(make_feature(questions=questions))["scene"] == expected


def test_review_of_deleted_place_is_rejected():
    feature = make_feature()
    del feature["properties"]["location"]
    with pytest.raises(ValueError, match="location"):
        takeout.parse_review(feature)


@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="RR-B6: 画面では 3.3 になる平均が 3.2"
)
def test_overall_rating_is_rounded_like_the_screen():
    questions = [rating("食事", 3), rating("サービス", 3.5)]
    assert takeout.parse_review(make_feature(questions=questions))["rating_overall"] == 3.3


def test_visit_date_is_in_japan_time():
    feature = make_feature(date="2026-05-01T20:00:00Z")  # 日本時間では 5月2日 5:00
    assert takeout.parse_review(feature)["visit_date"] == "2026/05/02"


# ── 写真の紐づけ ─────────────────────────────────────────
def test_haversine():
    assert takeout.haversine(35.0, 139.0, 35.0, 139.0) == 0
    # 緯度 1 度は約 111.2km
    assert takeout.haversine(35.0, 139.0, 36.0, 139.0) == pytest.approx(111_195, abs=1)


def test_find_matching_photos():
    reviewed_at = datetime(2026, 5, 1, tzinfo=UTC)

    def photo(name, metres=0, days_before=1):
        taken_at = reviewed_at - timedelta(days=days_before)
        return name, 35.0 + metres / 111_195, 139.0, taken_at.timestamp()

    photos = [
        photo("100m", metres=100),
        photo("遠い", metres=151),
        photo("レビューの後", days_before=-1),
        photo("古い", days_before=181),
        photo("2日前", days_before=2),
        photo("1日前", days_before=1),
    ]
    matched = takeout.find_matching_photos(35.0, 139.0, reviewed_at, photos)
    assert matched == ["1日前", "2日前", "100m"]  # 近い順、同じ距離なら新しい順



# ── 予行(--dry-run) ─────────────────────────────────────
@pytest.fixture
def dry_run(monkeypatch, tmp_path, capsys):
    """「寿司屋」の予行をして、表示した内容を返す。書き込みは、試みるだけで失敗させる。"""
    reviews = tmp_path / "reviews.json"
    reviews.write_text(json.dumps({"features": [make_feature()]}), encoding="utf-8")
    monkeypatch.setattr(takeout, "REVIEWS_JSON", reviews)
    monkeypatch.setattr(takeout.sys, "argv", ["import", "--dry-run", "--skip-photos"])
    monkeypatch.setattr(takeout.requests, "post", lambda *_, **__: pytest.fail("書き込んだ"))

    def _dry_run(fetch):
        monkeypatch.setattr(takeout, "fetch_existing_names", fetch)
        takeout.main()
        return capsys.readouterr().out

    return _dry_run


def test_dry_run_shows_existing_restaurants_as_skipped(dry_run):
    output = dry_run(lambda: {"寿司屋"})
    assert "SKIP 寿司屋" in output
    assert "成功 0件 / スキップ 1件" in output


def test_dry_run_works_without_the_api_server(dry_run):
    def refuse():
        raise requests.ConnectionError

    output = dry_run(refuse)
    assert "警告: 既存レストランを取得できない" in output
    assert "成功 1件 / スキップ 0件" in output
    many = [photo(str(i)) for i in range(11)]
    limit = takeout.MAX_PHOTOS_PER_REVIEW
    assert len(takeout.find_matching_photos(35.0, 139.0, reviewed_at, many)) == limit
