"""A request is read up to a limit, whoever sends it (request-size-and-key-standing spec)."""

from collections.abc import Iterator

import pytest
from atesta_api.main import create_app
from atesta_api.platform.limits import MAX_REQUEST_BYTES, request_limit
from atesta_operator.main import create_app as create_operator_app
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
