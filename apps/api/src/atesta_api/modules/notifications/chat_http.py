"""One request to a chat platform and what its answer means (chat-notices spec, Delivery).

Only to hosts on the platform's closed list, over HTTPS, following no redirect. Nothing here logs
an address, a token or a body (rule 2).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx

TIMEOUT = 10.0
type Result = Literal["sent", "retry", "gone", "refused"]


@dataclass(frozen=True, slots=True)
class ChatOutcome:
    """`gone`: the channel or the app is no longer there. `refused`: this message, for good."""

    result: Result
    code: str | None = None  # the platform's own error code, never its text
    retry_after: int | None = None
    conversation_id: str | None = None  # a personal chat opened on the way


@dataclass(frozen=True, slots=True)
class Hosts:
    """Where a platform may be. `insecure` only for the simulator of a development machine."""

    names: frozenset[str]
    insecure: bool = False

    def allows(self, url: str) -> bool:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return False
        if "@" in parts.netloc or not url.isascii():
            return False
        if self.insecure:
            return parts.netloc in self.names
        return parts.scheme == "https" and port in (None, 443) and parts.hostname in self.names


def retry_after(response: httpx.Response) -> int | None:
    value = response.headers.get("retry-after", "")
    return min(int(value), 86400) if value.isascii() and value.isdigit() else None


def call(  # noqa: PLR0913 - one request: where, how, and with what
    client: httpx.Client,
    hosts: Hosts,
    method: str,
    url: str,
    *,
    json: Mapping[str, Any] | None = None,
    form: Mapping[str, str] | None = None,
    bearer: str | None = None,
) -> httpx.Response | None:
    """None when there was no answer. A URL off the list is a bug or an attack: it raises."""
    if not hosts.allows(url):
        raise ValueError("not an address of this platform")
    headers = {"authorization": f"Bearer {bearer}"} if bearer else {}
    try:
        return client.request(
            method,
            url,
            json=json,
            data=form,
            headers=headers,
            timeout=TIMEOUT,
            follow_redirects=False,
        )
    except httpx.HTTPError:
        return None


def json_body(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def mapping(value: object) -> Mapping[str, Any]:
    """A part of a request, or nothing when it is not what the platform documents."""
    return value if isinstance(value, dict) else {}


def json_object(raw: str | bytes) -> Mapping[str, Any]:
    try:
        return mapping(json.loads(raw))
    except ValueError:
        return {}
