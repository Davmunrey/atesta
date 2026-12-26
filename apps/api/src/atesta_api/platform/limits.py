"""How much an API reads of one request (request-size-and-key-standing spec).

Every route reads up to `MAX_REQUEST_BYTES`. One that takes a file says how much more with
`reads_up_to`, and one open to people without an account, how much less. The limit holds for the
declared length and for the bytes that arrive, before a body is parsed, so it needs no session and
no route has to remember it.

The body also has a time to arrive, and one person sends a few files at once and no more: a request
that never ends would hold its place for everyone else.
"""

import asyncio
from collections import Counter
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST_BYTES = 1024 * 1024
SLOWEST_BYTES_PER_SECOND = 100_000  # 0.8 Mbit/s, a poor mobile line
UPLOADS_AT_ONCE = 3
REFUSED = frozenset({408, 413, 429})  # what this raises while a route reads its body
PUBLIC_BODY_BYTES = 64 * 1024  # text typed by someone without an account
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


def seconds_to_arrive(limit: int) -> float:
    """What a slow line needs for the largest body the route takes: 40 seconds for a form and about
    five minutes for a file of 25 MB."""
    return 30 + limit / SLOWEST_BYTES_PER_SECOND


class RequestLimitMiddleware:
    def __init__(self, app: ASGIApp, who: Callable[[Request], str]) -> None:
        self._app = app
        self._who = who
        self._uploading: Counter[str] = Counter()  # in this process, which serves everyone

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        declared = Headers(scope=scope).get("content-length", "")
        arrived = 0
        whole = False
        ends: float | None = None
        person: str | None = None

        async def limited() -> Message:
            nonlocal arrived, whole, ends, person
            if whole:  # what comes next is the end of the connection, whenever that is
                return await receive()
            limit = request_limit(scope.get("endpoint"))  # the router has chosen it by now
            if declared.isdigit() and int(declared) > limit:
                raise HTTPException(413)
            if ends is None:
                ends = asyncio.get_running_loop().time() + seconds_to_arrive(limit)
                if limit > MAX_REQUEST_BYTES:
                    asking = self._who(Request(scope))
                    if self._uploading[asking] >= UPLOADS_AT_ONCE:
                        raise HTTPException(429, headers={"Retry-After": "10"})
                    person = asking
                    self._uploading[person] += 1
            try:
                async with asyncio.timeout_at(ends):
                    message = await receive()
            except TimeoutError:
                raise HTTPException(408) from None
            arrived += len(message.get("body", b""))
            if arrived > limit:
                raise HTTPException(413)
            whole = not message.get("more_body", False)
            return message

        try:
            await self._app(scope, limited, send)
        finally:
            if person is not None:
                self._uploading[person] -= 1
                if not self._uploading[person]:
                    del self._uploading[person]


def sender_address(request: Request) -> str:
    """Who sends a request with no session: the address our own web server saw, which is the last
    one it adds, whatever the sender wrote before it."""
    passed = request.headers.get("x-forwarded-for", "").rpartition(",")[2].strip()
    return passed or (request.client.host if request.client else "")


def install_request_limit(app: FastAPI, who: Callable[[Request], str] = sender_address) -> None:
    app.add_middleware(RequestLimitMiddleware, who=who)
