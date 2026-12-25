"""How much an API reads of one request (request-size-and-key-standing spec).

Every route reads up to `MAX_REQUEST_BYTES`. One that takes a file says how much more with
`reads_up_to`. The limit holds for the declared length and for the bytes that arrive, before a
body is parsed, so it needs no session and no route has to remember it.
"""

from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST_BYTES = 1024 * 1024
_LIMIT = "atesta_reads_up_to"


def reads_up_to[F: Callable[..., Any]](limit: int) -> Callable[[F], F]:
    """Goes under the route's decorator, on the function that handles the upload."""

    def mark(endpoint: F) -> F:
        setattr(endpoint, _LIMIT, limit)
        return endpoint

    return mark


def request_limit(endpoint: object) -> int:
    limit: int = getattr(endpoint, _LIMIT, MAX_REQUEST_BYTES)
    return limit


class RequestLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        arrived = 0

        async def limited() -> Message:
            nonlocal arrived
            limit = request_limit(scope.get("endpoint"))  # the router has chosen it by now
            if declared.isdigit() and int(declared) > limit:
                raise HTTPException(413)
            message = await receive()
            arrived += len(message.get("body", b""))
            if arrived > limit:
                raise HTTPException(413)
            return message

        await self._app(scope, limited, send)


def install_request_limit(app: FastAPI) -> None:
    app.add_middleware(RequestLimitMiddleware)
