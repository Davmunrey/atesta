"""A request is read up to a limit, whoever sends it (request-size-and-key-standing spec)."""

import base64
import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
import uvicorn
from atesta_api.main import create_app
from atesta_api.modules.identity.api import SessionCrypto, request_sender
from atesta_api.modules.identity.bff import ACCESS_COOKIE
from atesta_api.platform import limits
from atesta_api.platform.errors import install_error_handlers
from atesta_api.platform.limits import (
    MAX_REQUEST_BYTES,
    UPLOADS_AT_ONCE,
    install_request_limit,
    reads_up_to,
    request_limit,
    seconds_to_arrive,
)
from atesta_operator.main import create_app as create_operator_app
from fastapi import FastAPI, Request
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

TOO_LARGE = {"detail": {"code": "request.too_large"}}
OVER = MAX_REQUEST_BYTES + 1
JSON = {"content-type": "application/json"}


def _in_parts(size: int) -> Iterator[bytes]:
    """A body with no declared length."""
    for _ in range(0, size, 64 * 1024):
        yield b"x" * 64 * 1024


@pytest.mark.parametrize(
    "path", ["/api/v1/invitations/link", "/api/v1/training/link", "/api/v1/incidents"]
)
@pytest.mark.parametrize("declared", [True, False])
def test_a_body_over_the_limit_is_refused(path: str, declared: bool) -> None:
    client = TestClient(create_app())
    response = client.post(path, content=b"x" * OVER if declared else _in_parts(OVER), headers=JSON)
    assert (response.status_code, response.json()) == (413, TOO_LARGE)


def test_a_body_at_the_limit_is_read() -> None:
    response = TestClient(create_app()).post(
        "/api/v1/invitations/link", content=b"x" * MAX_REQUEST_BYTES, headers=JSON
    )
    assert response.json()["detail"]["code"] == "request.invalid"


def test_the_operator_api_has_the_same_limit() -> None:
    app = create_operator_app()

    @app.post("/echo")
    def echo(body: dict[str, str]) -> None: ...

    response = TestClient(app).post("/echo", content=b"x" * OVER, headers=JSON)
    assert (response.status_code, response.json()) == (413, TOO_LARGE)


def test_only_a_route_that_takes_a_file_reads_more() -> None:
    """A new upload route names its limit; a new JSON route needs nothing."""
    app = create_app()
    files = {
        (path, method)
        for path, item in app.openapi()["paths"].items()
        for method, operation in item.items()
        if set(operation.get("requestBody", {}).get("content", {})) - {"application/json"}
    }
    more = {
        (context.path, method.lower())
        for context in iter_route_contexts(app.routes)
        for method in context.methods or ()
        if request_limit(context.endpoint) != MAX_REQUEST_BYTES
    }
    assert files
    assert more == files


@contextmanager
def _serving(app: FastAPI) -> Iterator[int]:
    """The real server on a real socket: a slow body cannot be tried any other way."""
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield server.servers[0].sockets[0].getsockname()[1]
    finally:
        server.should_exit = True
        thread.join()


def _begin(port: int, person: str, path: str = "/file") -> socket.socket:
    """An upload that announces ten bytes and sends one."""
    line = socket.create_connection(("127.0.0.1", port), timeout=5)
    head = f"POST {path} HTTP/1.1\r\nHost: x\r\nX-Person: {person}\r\nContent-Length: 10\r\n\r\nx"
    line.sendall(head.encode())
    return line


def _status(line: socket.socket) -> int:
    return int(line.recv(4096).split()[1])


def _app() -> FastAPI:
    app = FastAPI()
    install_error_handlers(app)
    install_request_limit(app, lambda request: request.headers["x-person"])

    @app.post("/file")
    @reads_up_to(2 * MAX_REQUEST_BYTES)
    async def file(request: Request) -> int:
        return len(await request.body())

    @app.post("/form")
    async def form(request: Request) -> int:
        return len(await request.body())

    return app


def test_one_person_sends_a_few_files_at_once_and_nobody_else_waits() -> None:
    with _serving(_app()) as port:
        slow = [_begin(port, "ana") for _ in range(UPLOADS_AT_ONCE)]
        time.sleep(0.2)
        refused = _begin(port, "ana")
        answer = refused.recv(4096)
        assert b" 429 " in answer and b"request.too_many" in answer and b"retry-after" in answer
        with _begin(port, "ana", "/form") as other:  # only files count
            other.sendall(b"x" * 9)
            assert _status(other) == 200
        with _begin(port, "luis") as other:
            other.sendall(b"x" * 9)
            assert _status(other) == 200
        slow[0].sendall(b"x" * 9)
        assert _status(slow[0]) == 200
        slow[1].close()  # one that gives up leaves its place too
        time.sleep(0.2)
        for _ in range(2):
            with _begin(port, "ana") as again:
                again.sendall(b"x" * 9)
                assert _status(again) == 200
        for line in (refused, *slow):
            line.close()


def test_a_body_that_never_ends_is_let_go(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(limits, "seconds_to_arrive", lambda _: 0.5)
    with _serving(_app()) as port, _begin(port, "ana") as line:
        started = time.monotonic()
        while time.monotonic() - started < 0.4:  # sending something now and then does not help
            time.sleep(0.1)
            line.sendall(b"x")
        answer = line.recv(4096)
        assert b" 408 " in answer and b"request.too_slow" in answer
        assert time.monotonic() - started < 2


def test_a_slow_line_can_still_send_the_largest_file() -> None:
    assert 30 < seconds_to_arrive(MAX_REQUEST_BYTES) < 60
    assert 240 < seconds_to_arrive(25 * MAX_REQUEST_BYTES) < 360


def test_a_person_is_the_same_in_every_session() -> None:
    app = create_app()
    app.state.session_crypto = crypto = SessionCrypto(b"k" * 32)

    def sender(cookie: dict[str, object] | None = None, **headers: str) -> str:
        if cookie is not None:
            headers["cookie"] = f"{ACCESS_COOKIE}={crypto.seal(ACCESS_COOKIE, json.dumps(cookie))}"
        raw = [(k.lower().replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
        return request_sender(
            Request({"type": "http", "app": app, "headers": raw, "client": ("10.0.0.9", 1)})
        )

    def token(subject: str, serial: int) -> str:
        claims = json.dumps({"sub": subject, "n": serial}).encode()
        return f"h.{base64.urlsafe_b64encode(claims).decode().rstrip('=')}.s"

    first = sender({"started": 1, "token": token("ana", 1)})
    assert first == sender({"started": 2, "token": token("ana", 2)}) == "ana"
    assert sender({"started": time.time(), "subject": "microsoft:1"}) == "microsoft:1"
    # What anyone can write is never taken as a person.
    # Nobody has checked a key yet, so an invented one opens no count of its own.
    assert sender(authorization=f"Bearer {token('ana', 1)}") == sender() == "10.0.0.9"
    assert sender(cookie=None, x_forwarded_for="1.1.1.1, 203.0.113.9") == "203.0.113.9"
    assert sender() == "10.0.0.9"
