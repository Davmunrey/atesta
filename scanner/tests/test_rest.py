"""The reader of a connector definition: pages, limits and where the credential may go."""

import gzip
import json
import zlib
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from atesta_core.connectors.definition import Definition, load_definition
from atesta_scanner import rest as rest_module
from atesta_scanner.rest import (
    Rest,
    RestDeniedError,
    RestPartialError,
    RestRevokedError,
    RestTransientError,
)
from connector_answers import as_sent

BASE: dict[str, Any] = {
    "key": "acme",
    "name": "Acme",
    "category": "code",
    "version": "acme-v1",
    "sources": ["https://acme.example/docs"],
    "setup": ["Create a token."],
    "base_url": "https://api.acme.example/v1",
    "account": [],
    "credential": [{"id": "token", "label": "Token"}],
    "auth": {"kind": "header", "headers": {"Authorization": "Bearer {token}"}},
    "read_only": {"proof": "key_type"},
    "pin": {"request": "me", "field": "id"},
    "checks": [
        {
            "id": "acme_users_mfa",
            "title": "t",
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
    client = httpx.Client(transport=as_sent(handler))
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


def test_a_cursor_that_keeps_its_name_ends_at_a_short_page() -> None:
    page = {"kind": "named", "parameter": "c", "field": "cursor.name", "size_parameter": "n"}
    of = definition({**page, "size": 2}, items="data")
    left = [[{"id": 1}, {"id": 2}], [{"id": 3}, {"id": 4}], []]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params.get("c") == ("same" if len(left) < 3 else None)
        return httpx.Response(200, json={"cursor": {"name": "same"}, "data": left.pop(0)})

    assert len(reader(of, handler).rows(of.requests["users"])) == 4


def test_the_next_page_starts_after_the_last_row() -> None:
    page = {"kind": "after", "parameter": "after", "field": "id", "size_parameter": "n", "size": 2}
    of = definition(page)
    pages = {None: [{"id": 1}, {"id": 5}], "5": [{"id": 6}]}
    rest = reader(of, lambda r: httpx.Response(200, json=pages[r.url.params.get("after")]))
    assert [row["id"] for row in rest.rows(of.requests["users"])] == [1, 5, 6]


def test_a_full_page_with_no_way_to_ask_for_more_is_not_the_list() -> None:
    of = definition({"kind": "whole", "size_parameter": "n", "size": 2})
    rows = [{"id": 1}]
    rest = reader(of, lambda _: httpx.Response(200, json=rows))
    assert rest.rows(of.requests["users"]) == rows
    rows.append({"id": 2})
    with pytest.raises(RestPartialError):
        rest.rows(of.requests["users"])


def session(url: str, seen: list[httpx.Request], status: int = 200) -> tuple[Definition, Rest]:
    of = load_definition(
        {
            **BASE,
            "auth": {
                "kind": "session",
                "token_host": "api.acme.example",
                "token_path": "/v1/sign-in",
                "username": "me",
                "password": "{token}",
                "token_field": "session",
                "url_field": "where.url",
            },
            "pin": {"request": "token", "field": "account"},
            "requests": {
                "users": {"path": "/users", "query": {"of": "{token.account}", "s": ["A", "B"]}}
            },
        }
    )

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/v1/sign-in":
            answer = {"session": "short", "account": "a1", "where": {"url": url}}
            return httpx.Response(status, json=answer)
        return httpx.Response(200, json=[])

    return of, reader(of, handler)


def test_a_session_moves_to_the_address_the_vendor_gives_under_its_own_domain() -> None:
    seen: list[httpx.Request] = []
    of, rest = session("https://api7.acme.example", seen)
    rest.rows(of.requests["users"])
    assert seen[0].headers["authorization"].startswith("Basic ")
    assert str(seen[1].url) == "https://api7.acme.example/v1/users?of=a1&s=A&s=B"
    assert seen[1].headers["authorization"] == "short"
    assert "short" not in str(rest.token_answer)
    assert of.hosts == ("*.acme.example", "api.acme.example")


@pytest.mark.parametrize(
    "url",
    [
        "https://elsewhere.example",
        "https://api7.acme.example.evil.test",
        "https://a.b.acme.example",
        "http://api7.acme.example",
        "https://api7.acme.example/other",
        "https://api7.acme.example@evil.test",
    ],
)
def test_a_session_never_takes_the_token_to_another_address(url: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(RestTransientError):
        session(url, seen)
    assert len(seen) == 1


def test_a_session_the_vendor_refuses_is_a_dead_key() -> None:
    for status in (400, 401, 403):
        with pytest.raises(RestRevokedError):
            session("https://api7.acme.example", [], status)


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


def _packed(body: bytes, name: str = "gzip") -> Callable[[httpx.Request], httpx.Response]:
    """An answer as it travels: httpx has not unpacked it."""
    return lambda _: httpx.Response(
        200, headers={"Content-Encoding": name}, stream=httpx.ByteStream(body)
    )


def test_a_packed_answer_is_unpacked_up_to_the_limit_and_no_further(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    of = definition({"kind": "none"})
    users = [{"id": 1}]
    packed = gzip.compress(json.dumps(users).encode())
    assert reader(of, _packed(packed)).rows(of.requests["users"]) == users

    monkeypatch.setattr(rest_module, "MAX_BYTES", 1000)
    asked: list[int] = []
    real = zlib.decompressobj

    class Watched:
        def __init__(self, wbits: int) -> None:
            self._real = real(wbits=wbits)
            self.eof = False

        def decompress(self, chunk: bytes, room: int) -> bytes:
            out = self._real.decompress(chunk, room)
            asked.append(len(out))
            return out

    monkeypatch.setattr(rest_module.zlib, "decompressobj", Watched)
    bomb = gzip.compress(b"0" * 5_000_000)
    with pytest.raises(RestTransientError, match="size"):
        reader(of, _packed(bomb)).rows(of.requests["users"])
    assert max(asked) <= 1001


@pytest.mark.parametrize(
    ("body", "name", "said"),
    [
        (b"not gzip", "gzip", "unpacked"),
        (gzip.compress(b'[{"id": 1}]')[:-9], "gzip", "short"),
        (b"[]", "br", "nobody asked"),
    ],
    ids=["not packed", "cut short", "another packing"],  # the bytes carry the time
)
def test_an_answer_that_cannot_be_unpacked_is_no_answer(body: bytes, name: str, said: str) -> None:
    of = definition({"kind": "none"})
    with pytest.raises(RestTransientError, match=said):
        reader(of, _packed(body, name)).rows(of.requests["users"])


def test_an_error_never_carries_the_vendors_words_or_the_address() -> None:
    of = definition({"kind": "none"})
    rest = reader(of, lambda _: httpx.Response(403, json={"error": "a@fixture.example"}))
    with pytest.raises(RestDeniedError) as caught:
        rest.rows(of.requests["users"])
    assert str(caught.value) == "the vendor answered 403"


def test_digest_answers_the_vendors_challenge_and_never_sends_the_secret() -> None:
    of = load_definition(
        {
            **BASE,
            "requests": {"me": {"path": "/me", "single": True}, "users": {"path": "/users"}},
            "auth": {"kind": "digest", "username": "public", "password": "{token}"},
        }
    )
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization", ""))
        if not seen[-1]:
            challenge = 'Digest realm="acme", nonce="abc", algorithm=MD5, qop="auth"'
            return httpx.Response(401, headers={"www-authenticate": challenge})
        return httpx.Response(200, json={"id": 1})

    assert reader(of, handler).one(of.requests["me"]) == [{"id": 1}]
    assert seen[0] == "" and seen[1].startswith('Digest username="public"')
    assert "tok" not in seen[1]


def test_a_token_exchange_at_another_host_with_the_vendors_own_grant() -> None:
    of = load_definition(
        {
            **BASE,
            "requests": {"me": {"path": "/me", "single": True}, "users": {"path": "/users"}},
            "auth": {
                "kind": "client_credentials",
                "token_host": "login.acme.example",
                "token_path": "/token",
                "client_id": "app",
                "client_secret": "{token}",
                "basic": True,
                "grant": {"grant_type": "account_credentials"},
            },
        }
    )
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"access_token": "short", "id": 1})

    reader(of, handler).one(of.requests["me"])
    exchange, read = seen
    assert str(exchange.url) == "https://login.acme.example/token"
    assert exchange.content == b"grant_type=account_credentials"
    assert exchange.headers["authorization"].startswith("Basic ")
    assert read.headers["authorization"] == "Bearer short"
