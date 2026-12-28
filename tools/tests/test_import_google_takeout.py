"""import_google_takeout.py の既存店の取得を確認する。API サーバーは使わない。"""

import pytest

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
