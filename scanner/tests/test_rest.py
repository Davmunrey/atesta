"""The reader of a connector definition: pages, limits and where the credential may go."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from atesta_core.connectors.definition import Definition, load_definition
from atesta_scanner import rest as rest_module
from atesta_scanner.rest import Rest, RestDeniedError, RestTransientError

BASE: dict[str, Any] = {
    "key": "acme",
    "name": "Acme",
    "category": "code",
    "version": "acme-v1",
    "sources": ["https://acme.example/docs"],
    "setup_es": ["Crea un token."],
    "setup_en": ["Create a token."],
    "base_url": "https://api.acme.example/v1",
    "account": [],
    "credential": [{"id": "token", "label_es": "Token", "label_en": "Token"}],
    "auth": {"kind": "header", "headers": {"Authorization": "Bearer {token}"}},
    "read_only": {"proof": "key_type"},
    "pin": {"request": "me", "field": "id"},
    "checks": [
        {
            "id": "acme_users_mfa",
            "title_es": "t",
            "title_en": "t",
            "severity": "high",
            "control": "ctl.app_mfa",
            "request": "users",
            "mode": "each",
            "passes": [{"field": "mfa", "is": True}],
            "resource": {"type": "User", "id": "id"},
        }
    ],
}


def definition(pagination: dict[str, Any], **users: Any) -> Definition:
    requests = {
        "me": {"path": "/me", "single": True},
        "users": {"path": "/users", "pagination": pagination, **users},
    }
    return load_definition({**BASE, "requests": requests})


def reader(of: Definition, handler: Callable[[httpx.Request], httpx.Response]) -> Rest:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Rest(of, {}, {"token": "tok"}, client, sleep=lambda _: None)


def test_numbered_pages_end_at_the_first_short_one() -> None:
    pages = {"0": [{"id": 1}, {"id": 2}], "1": [{"id": 3}]}
    of = definition(
        {"kind": "page", "parameter": "p", "size_parameter": "n", "size": 2, "first": 0}
    )
    rest = reader(of, lambda r: httpx.Response(200, json=pages[r.url.params["p"]]))
    assert [row["id"] for row in rest.rows(of.requests["users"])] == [1, 2, 3]


def test_offsets_move_by_the_page_size() -> None:
    of = definition(
        {"kind": "offset", "parameter": "o", "size_parameter": "n", "size": 2}, items="data"
    )
    rows = [{"id": n} for n in range(5)]

    def handler(request: httpx.Request) -> httpx.Response:
        start = int(request.url.params["o"])
        return httpx.Response(200, json={"data": rows[start : start + 2]})

    assert reader(of, handler).rows(of.requests["users"]) == rows


def test_a_cursor_is_sent_back_until_there_is_none() -> None:
    of = definition({"kind": "cursor", "parameter": "after", "field": "next"}, items="data")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("after") == "c2":
            return httpx.Response(200, json={"data": [{"id": 2}], "next": None})
        return httpx.Response(200, json={"data": [{"id": 1}], "next": "c2"})

    assert len(reader(of, handler).rows(of.requests["users"])) == 2


def test_links_are_followed_under_the_same_address_only() -> None:
    of = definition({"kind": "link"})
    first = "https://api.acme.example/v1/users?c=2"

    def pages(target: str, results: str = "true") -> Callable[[httpx.Request], httpx.Response]:
        def handler(request: httpx.Request) -> httpx.Response:
            if "c" in request.url.params:
                return httpx.Response(200, json=[{"id": 2}])
            link = f'<{target}>; rel="next"; results="{results}"'
            return httpx.Response(200, json=[{"id": 1}], headers={"Link": link})

        return handler

    assert len(reader(of, pages(first)).rows(of.requests["users"])) == 2
    assert len(reader(of, pages(first, "false")).rows(of.requests["users"])) == 1
    for elsewhere in (
        "https://evil.example/v1/users",
        "https://api.acme.example.evil.example/v1/users",
        "https://api.acme.example/v10/users",
        "http://api.acme.example/v1/users",
    ):
        with pytest.raises(RestTransientError):
            reader(of, pages(elsewhere)).rows(of.requests["users"])


def test_pages_that_repeat_or_never_end_are_not_a_list(monkeypatch: pytest.MonkeyPatch) -> None:
    of = definition({"kind": "cursor", "parameter": "after", "field": "next"}, items="data")
    same = reader(of, lambda _: httpx.Response(200, json={"data": [], "next": "again"}))
    with pytest.raises(RestTransientError, match="repeat"):
        same.rows(of.requests["users"])
    monkeypatch.setattr(rest_module, "MAX_PAGES", 3)
    count = iter(range(100))
    endless = reader(of, lambda _: httpx.Response(200, json={"data": [], "next": next(count) + 1}))
    with pytest.raises(RestTransientError, match="too many"):
        endless.rows(of.requests["users"])


def test_a_busy_vendor_is_asked_again_and_a_denied_read_is_not() -> None:
    of = definition({"kind": "none"})
    answers = iter([429, 503, 200, 403])
    sent: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        sent.append(next(answers))
        return httpx.Response(sent[-1], json=[], headers={"Retry-After": "1"})

    rest = reader(of, handler)
    assert rest.rows(of.requests["users"]) == [] and sent == [429, 503, 200]
    with pytest.raises(RestDeniedError):
        rest.rows(of.requests["users"])
    assert sent[-1] == 403


def test_a_long_wait_ends_the_attempt_and_a_huge_answer_too(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    of = definition({"kind": "none"})
    busy = reader(of, lambda _: httpx.Response(429, headers={"Retry-After": "3600"}))
    with pytest.raises(RestTransientError):
        busy.rows(of.requests["users"])
    monkeypatch.setattr(rest_module, "MAX_BYTES", 10)
    with pytest.raises(RestTransientError, match="size"):
        reader(of, lambda _: httpx.Response(200, json=["x" * 50])).rows(of.requests["users"])


def test_an_error_never_carries_the_vendors_words_or_the_address() -> None:
    of = definition({"kind": "none"})
    rest = reader(of, lambda _: httpx.Response(403, json={"error": "a@fixture.example"}))
    with pytest.raises(RestDeniedError) as caught:
        rest.rows(of.requests["users"])
    assert str(caught.value) == "the vendor answered 403"
