"""API を HTTP 経由で確認する。テストごとに空の SQLite を使い、外部とは通信しない。"""

import csv
import io
import json
from datetime import datetime
from urllib.error import HTTPError

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from PIL import Image
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api import messages as msg
from api import views
from database.models import Base, Master, Restaurant


@pytest.fixture
def session_factory(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(views, "SessionLocal", factory)
    yield factory
    engine.dispose()


@pytest.fixture
def client(session_factory):
    return Client(SERVER_NAME="localhost")


@pytest.fixture
def send(client):
    """JSON を送る。文字列を渡すとそのまま送る。"""

    def _send(method, path, body):
        data = body if isinstance(body, str) else json.dumps(body)
        return getattr(client, method)(f"/api/{path}", data, content_type="application/json")

    return _send


@pytest.fixture
def create(send):
    def _create(name="店", **fields):
        response = send("post", "restaurants/", {"name": name, **fields})
        assert response.status_code == 201, response.content
        return response.json()["id"]

    return _create


@pytest.fixture
def genre(session_factory):
    with session_factory() as db:
        db.add(Master(category="genre", value="寿司", sort_order=1))
        db.commit()
        return db.query(Master).one().id


def list_names(client, **params):
    return [r["name"] for r in client.get("/api/restaurants/", params).json()["items"]]


# ── 登録・更新・削除 ─────────────────────────────────────
def test_update_changes_only_sent_fields(client, send, create):
    pk = create("寿司屋", rating_overall=4.2, notes="メモ")
    assert send("put", f"restaurants/{pk}/", {"notes": "更新"}).status_code == 200
    body = client.get(f"/api/restaurants/{pk}/").json()
    assert (body["name"], body["rating_overall"], body["notes"]) == ("寿司屋", 4.2, "更新")


def test_name_cannot_be_cleared(client, send, create):
    pk = create("寿司屋")
    response = send("put", f"restaurants/{pk}/", {"name": None})
    assert response.status_code == 400
    assert list(response.json()["details"]) == ["name"]
    assert list_names(client) == ["寿司屋"]


def test_overall_from_tabelog_is_kept_unless_sent(client, send, create):
    pk = create(rating_overall=3.6, is_overall_from_tabelog=True)
    send("put", f"restaurants/{pk}/", {"rating_food": 5.0})
    assert client.get(f"/api/restaurants/{pk}/").json()["is_overall_from_tabelog"] is True
    assert client.get(f"/api/restaurants/{create()}/").json()["is_overall_from_tabelog"] is False


def test_deleted_restaurant_is_hidden(client, create):
    pk = create()
    assert client.delete(f"/api/restaurants/{pk}/").status_code == 200
    assert list_names(client) == []
    assert client.get(f"/api/restaurants/{pk}/").status_code == 404


def test_invalid_field_is_explained(send):
    response = send("post", "restaurants/", {"name": "店", "stars": 9})
    assert response.status_code == 400
    assert list(response.json()["details"]) == ["stars"]


def test_unknown_genre_is_rejected(session_factory, client, send, create, genre):
    with session_factory() as db:
        other = Master(category="scene", value="夜", sort_order=1)
        db.add(other)
        db.commit()
        other_id = other.id
    pk = create("寿司屋", genre_id=genre)
    for genre_id in (999, other_id):
        for method, path in (("post", "restaurants/"), ("put", f"restaurants/{pk}/")):
            response = send(method, path, {"name": "店", "genre_id": genre_id})
            assert response.status_code == 400
            assert response.json()["details"] == {"genre_id": "ジャンルが見つかりません"}
    assert list_names(client) == ["寿司屋"]

    assert send("put", f"restaurants/{pk}/", {"genre_id": None}).status_code == 200


def test_restaurant_with_deleted_genre_can_be_saved(session_factory, send, create, genre):
    pk = create(genre_id=genre)
    with session_factory() as db:
        db.get(Master, genre).deleted_at = datetime(2026, 1, 1)
        db.commit()
    assert send("put", f"restaurants/{pk}/", {"genre_id": genre, "stars": 5}).status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "restaurants/"),
        ("put", "photos/reorder/"),
        ("post", "masters/"),
        ("post", "restaurants/autofill/"),
    ],
)
def test_broken_json_is_bad_request(send, method, path):
    response = send(method, path, "{")
    assert response.status_code == 400
    assert list(response.json()["details"]) == ["body"]


# ── 絞り込み・並び順・ページ ─────────────────────────────
@pytest.mark.parametrize(
    ("keyword", "expected"), [("100%", ["100%食堂"]), ("a_b", ["A_B"]), ("/", ["1/2"])]
)
def test_keyword_treats_symbols_literally(client, create, keyword, expected):
    for name in ("100%食堂", "100点食堂", "A_B", "AxB", "1/2"):
        create(name)
    assert list_names(client, keyword=keyword) == expected


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({}, ["喫茶店", "寿司屋"]),
        ({"keyword": "寿司"}, ["寿司屋"]),
        ({"keyword": " 新宿 "}, ["寿司屋"]),
        ({"keyword": "2026/05"}, ["喫茶店"]),
        ({"keyword": "該当なし"}, []),
        ({"genre_id": "GENRE"}, ["寿司屋"]),
        ({"genre_id": "abc"}, ["喫茶店", "寿司屋"]),
        ({"genre_id": "²"}, ["喫茶店", "寿司屋"]),
        ({"keyword": "店", "genre_id": "GENRE"}, []),
        ({"scene": "昼"}, ["喫茶店"]),
        ({"scene": "持ち帰り"}, []),
        ({"scene": ""}, ["喫茶店", "寿司屋"]),
        ({"scene": "昼", "genre_id": "GENRE"}, []),
    ],
)
def test_filters_apply_to_list_and_export(client, create, genre, params, expected):
    create("寿司屋", nearest_station="新宿", genre_id=genre)
    create("喫茶店", visit_date="2026/05/01", scene="昼")
    params = {k: genre if v == "GENRE" else v for k, v in params.items()}
    assert sorted(list_names(client, **params)) == sorted(expected)

    exported = client.get("/api/restaurants/export/", {**params, "format": "json"}).json()
    assert sorted(r["name"] for r in exported) == sorted(expected)


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        ("created_at_desc", ["B", "C", "A"]),
        ("name_asc", ["A", "B", "C"]),
        ("rating_desc", ["C", "A", "B"]),
        ("visit_date_desc", ["A", "C", "B"]),
    ],
)
def test_order_puts_missing_values_last(client, create, order, expected):
    create("A", rating_overall=3.0, visit_date="2026/02/01")
    create("C", rating_overall=4.0, visit_date="2026/01/01")
    create("B")
    assert list_names(client, order=order) == expected


@pytest.mark.parametrize("order", ["created_at_desc", "name_asc", "rating_desc", "visit_date_desc"])
def test_order_of_equal_values_is_fixed(client, create, session_factory, order):
    """並べ替えの最後のキーが一意でないと、PostgreSQL ではページの間で重複や抜けが出る。"""
    ids = [create("同じ名前", rating_overall=3.0, visit_date="2026/01/01") for _ in range(3)]
    with session_factory() as db:
        db.query(Restaurant).update({"created_at": datetime(2026, 1, 1)})
        db.commit()
    body = client.get("/api/restaurants/", {"order": order}).json()
    assert [r["id"] for r in body["items"]] == ids[::-1]


def test_pages(client, create):
    for i in range(51):
        create(f"店{i:02}")
    assert len(list_names(client, order="name_asc")) == 50
    assert list_names(client, order="name_asc", page=2) == ["店50"]
    assert client.get("/api/restaurants/", {"page": 99}).json()["page"] == 2
    assert client.get("/api/restaurants/", {"page": 0}).json()["page"] == 1


def test_non_numeric_page_is_bad_request(client):
    assert client.get("/api/restaurants/", {"page": "abc"}).status_code == 400


def test_csv_export_can_be_opened_in_excel(client, create, genre):
    create('寿司,"屋"', genre_id=genre, rating_overall=4.2)
    content = client.get("/api/restaurants/export/").content
    assert content.startswith(b"\xef\xbb\xbf")  # BOM
    row = next(csv.DictReader(io.StringIO(content.decode("utf-8-sig"))))
    assert (row["名前"], row["ジャンル"], row["総合"]) == ('寿司,"屋"', "寿司", "4.2")


@pytest.mark.parametrize(
    ("created_at", "expected"),
    [
        (datetime(2026, 4, 30, 14, 59), "2026-04-30"),
        (datetime(2026, 4, 30, 15, 0), "2026-05-01"),  # 日本時間の 0 時
    ],
)
def test_csv_created_date_is_in_japan_time(client, create, session_factory, created_at, expected):
    create()
    with session_factory() as db:
        db.query(Restaurant).update({"created_at": created_at})
        db.commit()
    content = client.get("/api/restaurants/export/").content.decode("utf-8-sig")
    assert next(csv.DictReader(io.StringIO(content)))["登録日"] == expected


# ── 集計 ─────────────────────────────────────────────────
@pytest.fixture
def stats(client):
    def _stats(x_axis, y_axis="count"):
        response = client.get("/api/stats/", {"x_axis": x_axis, "y_axis": y_axis})
        assert response.status_code == 200
        return [(d["label"], d["value"]) for d in response.json()["data"]]

    return _stats


def test_stats_group_by_each_axis(stats, create, genre):
    for _ in range(2):
        create(genre_id=genre, scene="夜", stars=5, visit_date="2026/03/01", prefecture="東京")
    create()
    assert stats("genre") == [("寿司", 2), ("未設定", 1)]
    assert stats("scene") == [("夜", 2), ("未設定", 1)]
    assert stats("stars") == [("5", 2), ("未設定", 1)]
    assert stats("visit_year") == [("2026", 2), ("未設定", 1)]
    assert stats("visit_month") == [("3月", 2), ("未設定", 1)]
    assert stats("prefecture") == [("東京", 2), ("その他", 1)]


def test_stats_sort_stars_in_ascending_order(stats, create):
    for stars in (5, 5, 3, None):
        create(stars=stars)
    assert [label for label, _ in stats("stars")] == ["3", "5", "未設定"]


def test_stats_ratings_ignore_unrated(stats, create):
    create(scene="夜", rating_overall=4.0)
    create(scene="夜", rating_overall=3.5)
    create(scene="夜")
    create(scene="昼")
    assert stats("scene", "rating_avg") == [("夜", 3.75)]
    assert stats("scene", "rating_sum") == [("夜", 7.5), ("昼", 0.0)]


@pytest.mark.parametrize("params", [{"x_axis": "name"}, {"y_axis": "max"}])
def test_stats_reject_unknown_axis(client, params):
    assert client.get("/api/stats/", params).status_code == 400


def test_stats_sort_months_as_numbers(stats, create):
    create()
    for month in ("10", "02", "01"):
        create(visit_date=f"2026/{month}/01")
    assert [label for label, _ in stats("visit_month")] == ["1月", "2月", "10月", "未設定"]


@pytest.mark.parametrize("visit_date", ["2026", "2026/", "2026/春", "2026/13/01"])
def test_stats_accept_visit_date_without_month(stats, create, visit_date):
    create(visit_date=visit_date)
    assert stats("visit_month") == [("未設定", 1)]


# ── 写真 ─────────────────────────────────────────────────
def make_photo(size=(40, 20), orientation=None):
    image = Image.new("RGB", size)
    exif = image.getexif()
    if orientation:
        exif[0x0112] = orientation
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", exif=exif)
    return SimpleUploadedFile("a.jpg", buffer.getvalue(), "image/jpeg")


@pytest.fixture
def upload(client, create):
    restaurant_id = create()

    def _upload(photo=None):
        data = {"restaurant_id": restaurant_id, "photo": photo or make_photo()}
        return client.post("/api/photos/", data)

    _upload.restaurant_id = restaurant_id
    return _upload


def image_size(client, path):
    return Image.open(io.BytesIO(client.get(f"/api/photos/{path}/").content)).size


def test_photos_are_reordered_and_deleted(client, send, upload):
    first, second = upload().json()["id"], upload().json()["id"]
    send("put", "photos/reorder/", {"photo_ids": [second, first]})
    detail = f"/api/restaurants/{upload.restaurant_id}/"
    assert [p["id"] for p in client.get(detail).json()["photos"]] == [second, first]

    client.delete(f"/api/photos/{second}/")
    body = client.get(detail).json()
    assert [p["id"] for p in body["photos"]] == [first]
    assert body["thumbnail_photo_id"] == first


@pytest.mark.parametrize(
    ("image_format", "mime_type"),
    [("JPEG", "image/jpeg"), ("MPO", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")],
)
def test_photo_is_served_as_its_own_format(client, upload, image_format, mime_type):
    buffer = io.BytesIO()
    options = {"save_all": True, "append_images": [Image.new("RGB", (8, 8))]}
    Image.new("RGB", (40, 20)).save(
        buffer, image_format, **(options if image_format == "MPO" else {})
    )
    pk = upload(SimpleUploadedFile("photo", buffer.getvalue())).json()["id"]
    assert client.get(f"/api/photos/{pk}/")["Content-Type"] == mime_type
    assert client.get(f"/api/photos/{pk}/thumb/")["Content-Type"] == "image/jpeg"


def test_rotate_turns_photo_and_thumbnail(client, upload):
    pk = upload().json()["id"]
    for rotation, size in [(90, (20, 40)), (180, (40, 20)), (270, (20, 40)), (0, (40, 20))]:
        assert client.put(f"/api/photos/{pk}/rotate/").json()["rotation"] == rotation
        assert image_size(client, pk) == image_size(client, f"{pk}/thumb") == size
        [item] = client.get("/api/restaurants/").json()["items"]
        assert item["thumbnail_rotation"] == rotation


def test_list_and_export_do_not_read_images(client, upload, session_factory):
    upload()
    statements = []

    @event.listens_for(session_factory.kw["bind"], "before_cursor_execute")
    def record(conn, cursor, statement, *args):
        statements.append(statement)

    [item] = client.get("/api/restaurants/").json()["items"]
    client.get("/api/restaurants/export/", {"format": "json"})
    assert item["photo_count"] == 1
    assert any("FROM photos" in s for s in statements)
    assert not any("image_data" in s or "thumbnail_data" in s for s in statements)


@pytest.mark.parametrize("restaurant_id", ["", "abc", "²"])
def test_photo_needs_numeric_restaurant_id(client, restaurant_id):
    data = {"restaurant_id": restaurant_id, "photo": make_photo()}
    response = client.post("/api/photos/", data)
    assert response.status_code == 400
    assert response.json()["error"] == msg.ERR_PHOTO_RESTAURANT_ID


def test_truncated_photo_is_rejected(upload):
    content = make_photo(size=(400, 200)).read()
    response = upload(SimpleUploadedFile("a.jpg", content[:-100]))
    assert response.status_code == 400
    assert response.json()["error"] == msg.ERR_PHOTO_INVALID_FILE


def test_broken_photo_is_rejected(upload):
    response = upload(SimpleUploadedFile("a.jpg", b"not an image"))
    assert response.status_code == 400
    assert response.json()["error"] == msg.ERR_PHOTO_INVALID_FILE


def test_thumbnail_keeps_exif_orientation(client, upload):
    pk = upload(make_photo(size=(40, 20), orientation=6)).json()["id"]  # 6 = 90° 回して表示
    assert image_size(client, f"{pk}/thumb") == (20, 40)


def test_rotate_starts_from_the_displayed_orientation(client, upload):
    pk = upload(make_photo(size=(40, 20), orientation=6)).json()["id"]  # 縦長に見えている
    client.put(f"/api/photos/{pk}/rotate/")
    assert image_size(client, pk) == image_size(client, f"{pk}/thumb") == (40, 20)


# ── 管理者の確認 ─────────────────────────────────────────
@pytest.mark.parametrize(("password", "status"), [("pw", 200), ("wrong", 401)])
def test_admin_password(send, monkeypatch, password, status):
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    assert send("post", "admin/verify/", {"password": password}).status_code == status


def test_admin_password_must_be_configured(send, monkeypatch):
    monkeypatch.delenv("ADMIN_PASSWORD", raising=False)
    assert send("post", "admin/verify/", {"password": "pw"}).status_code == 500


def test_admin_password_with_japanese(send, monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    assert send("post", "admin/verify/", {"password": "ひみつ"}).status_code == 401


# ── 自動補完 ─────────────────────────────────────────────
@pytest.fixture
def autofill(send, monkeypatch):
    """外部の検索と Gemini の代わりに、result を返す(例外なら送出する)。"""
    monkeypatch.setenv("BRAVE_API_KEY", "x")
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setattr(views, "_brave_search", lambda query, api_key: "検索結果")

    def _autofill(result):
        def extract(search_text, name, api_key):
            if isinstance(result, Exception):
                raise result
            return result

        monkeypatch.setattr(views, "_extract_store_info", extract)
        return send("post", "restaurants/autofill/", {"name": "寿司屋"})

    return _autofill


def test_autofill_returns_store_info(autofill):
    assert autofill({"address": "東京都"}).json() == {"address": "東京都"}


@pytest.mark.parametrize(
    ("error", "message"),
    [
        ("429 Too Many Requests", msg.ERR_AUTOFILL_RATE_LIMIT),
        ("429 quota exceeded: requests per day", msg.ERR_AUTOFILL_DAILY_QUOTA),
        ("接続できません", msg.ERR_AUTOFILL_FAILED),
        ("Rate limit exceeded", msg.ERR_AUTOFILL_RATE_LIMIT),
        ("404 model does not support generateContent", msg.ERR_AUTOFILL_FAILED),
    ],
)
def test_autofill_error_message(autofill, error, message):
    assert autofill(RuntimeError(error)).json()["error"] == message


@pytest.mark.parametrize(
    ("status", "message"),
    [(429, msg.ERR_AUTOFILL_SEARCH_RATE_LIMIT), (500, msg.ERR_AUTOFILL_FAILED)],
)
def test_autofill_search_error_message(autofill, monkeypatch, status, message):
    def search(query, api_key):
        raise HTTPError("https://api.search.brave.com", status, "error", None, None)

    monkeypatch.setattr(views, "_brave_search", search)
    assert autofill({}).json()["error"] == message


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ([], msg.ERR_INVALID_INPUT),
        ({"name": 1}, msg.ERR_INVALID_INPUT),
        ({"name": "あ" * 201}, msg.ERR_INVALID_INPUT),
        ({"name": "寿司屋", "nearest_station": ["新宿"]}, msg.ERR_INVALID_INPUT),
        ({}, msg.ERR_RESTAURANT_NAME_REQUIRED),
        ({"name": None}, msg.ERR_RESTAURANT_NAME_REQUIRED),
        ({"name": "  "}, msg.ERR_RESTAURANT_NAME_REQUIRED),
    ],
)
def test_autofill_rejects_invalid_input(send, body, message):
    response = send("post", "restaurants/autofill/", body)
    assert (response.status_code, response.json()["error"]) == (400, message)


@pytest.mark.parametrize(
    ("key", "message"),
    [
        ("BRAVE_API_KEY", msg.ERR_AUTOFILL_BRAVE_KEY_NOT_SET),
        ("GEMINI_API_KEY", msg.ERR_AUTOFILL_GEMINI_KEY_NOT_SET),
    ],
)
def test_autofill_requires_api_keys(autofill, monkeypatch, key, message):
    monkeypatch.delenv(key)
    assert autofill({}).json()["error"] == message
