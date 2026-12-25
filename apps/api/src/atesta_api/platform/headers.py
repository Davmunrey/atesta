"""Headers the API sets on its own responses (web-shell spec, Security headers).

Responses carry per-user data under URLs shared by every user (`/api/v1/me`), and the web CSP
trusts everything on the origin. So the API itself forbids caching and MIME sniffing, and does
not rely on a CDN behaviour being configured for it.

It also compresses what a GET reads: CloudFront compresses only what it may cache, and nothing here
may be. The size of a compressed answer says something about its content, so an answer that shows a
key or a link once, always to a write, is never compressed.
"""

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

RESPONSE_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
SMALLEST = 1024  # bytes; below it, a response fits in one packet either way
LEVEL = 5  # near the size of level 9 for a third of its time
OFFICE = "application/vnd.openxmlformats-officedocument"  # its files are ZIP archives already
COMPRESSED = (
    *DEFAULT_EXCLUDED_CONTENT_TYPES,
    f"{OFFICE}.spreadsheetml.sheet",
    f"{OFFICE}.wordprocessingml.document",
)


class CompressedReadsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app
        self._compressed = GZipMiddleware(
            app,
            minimum_size=SMALLEST,
            compresslevel=LEVEL,
            exclude_content_types=COMPRESSED,
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        reads = scope["type"] == "http" and scope["method"] == "GET"
        # The MCP server streams its answers.
        streamed = reads and scope["path"].startswith("/mcp")
        await (self._compressed if reads and not streamed else self._app)(scope, receive, send)


class ResponseHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in RESPONSE_HEADERS.items():
                    headers[name] = value
            await send(message)

        await self._app(scope, receive, send_with_headers)


def install_response_headers(app: FastAPI) -> None:
    app.add_middleware(ResponseHeadersMiddleware)
    app.add_middleware(CompressedReadsMiddleware)
