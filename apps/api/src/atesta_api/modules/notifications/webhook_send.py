"""Sign one webhook notice and post it to an address a customer typed (api-integrators spec).

Standard Webhooks headers and signature. The address is untrusted: its name is resolved here, any
answer that is not a public address refuses the attempt, and the connection goes to the address
that was checked, so DNS cannot change it in between. No redirect is followed, no body is read,
and the whole exchange has one deadline. Nothing here logs an address (rule 2).
"""

import base64
import contextlib
import hashlib
import hmac
import http.client
import ipaddress
import os
import re
import socket
import ssl
import threading
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

import httpx

SECRET_PREFIX = "whsec_"  # noqa: S105 - the format's public marker, not a secret
DEADLINE_SECONDS = 10.0
PORT = 443
USER_AGENT = "Atesta-Webhooks/1"
# A DNS name whose last label starts with a letter: never an IP address in any notation.
_HOST = re.compile(
    r"(?=.{4,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])"
)
# Blocks that carry an IPv4 address inside, which could be an internal one: NAT64 and 6to4.
_TRANSLATED = tuple(
    ipaddress.ip_network(n) for n in ("64:ff9b::/96", "64:ff9b:1::/48", "2002::/16")
)


class WebhookKeys:
    """The signing secrets, derived from ATESTA_WEBHOOK_KEY and never stored (ADR-018)."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the webhook key must be 32 bytes")
        self._key = key

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "WebhookKeys | None":
        raw = env.get("ATESTA_WEBHOOK_KEY")
        return cls(base64.b64decode(raw)) if raw else None

    def _raw(self, endpoint_id: uuid.UUID, version: int) -> bytes:
        name = f"atesta-webhook:{endpoint_id}:{version}".encode()
        return hmac.digest(self._key, name, hashlib.sha256)

    def secret(self, endpoint_id: uuid.UUID, version: int) -> str:
        return SECRET_PREFIX + base64.b64encode(self._raw(endpoint_id, version)).decode()

    def sign(self, endpoint_id: uuid.UUID, version: int, signed: bytes) -> str:
        digest = hmac.digest(self._raw(endpoint_id, version), signed, hashlib.sha256)
        return "v1," + base64.b64encode(digest).decode()


@dataclass(frozen=True, slots=True)
class WebhookRequest:
    url: str
    body: bytes
    headers: dict[str, str]


@dataclass(frozen=True, slots=True)
class WebhookOutcome:
    """`error` is None on a 2xx; else address, connection, tls, timeout or http_status."""

    status_code: int | None
    error: str | None


def signed_request(  # noqa: PLR0913 - one notice: where, what and under which secrets
    keys: WebhookKeys,
    endpoint_id: uuid.UUID,
    versions: tuple[int, ...],
    *,
    url: str,
    message_id: uuid.UUID,
    body: bytes,
    now: datetime,
) -> WebhookRequest:
    stamp = str(int(now.timestamp()))
    signed = f"{message_id}.{stamp}.".encode() + body
    return WebhookRequest(
        url=url,
        body=body,
        headers={
            "content-type": "application/json",
            "user-agent": USER_AGENT,
            "webhook-id": str(message_id),
            "webhook-timestamp": stamp,
            "webhook-signature": " ".join(keys.sign(endpoint_id, v, signed) for v in versions),
        },
    )


def checked_url(value: str) -> str:
    """The address as it will be stored, or ValueError. Whether its name leads to a public
    address is checked on each attempt, not here: DNS can change."""
    if not value.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in value):
        raise ValueError("use plain characters, without spaces")
    parts = urlsplit(value)
    if parts.scheme != "https":
        raise ValueError("the address must use https")
    if "@" in parts.netloc or "#" in value:
        raise ValueError("no user, password or fragment")
    if parts.port not in (None, PORT) or not _HOST.fullmatch(parts.hostname or ""):
        raise ValueError("use a public host name on port 443")
    return value


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif any(ip in network for network in _TRANSLATED):
            return False
    return ip.is_global and not ip.is_multicast


def _resolve(host: str) -> list[str]:
    found = socket.getaddrinfo(host, PORT, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    return [str(entry[4][0]) for entry in found]


def public_address(host: str) -> str | None:
    """One address to connect to, IPv4 first, or None unless every answer is public."""
    try:
        found = _resolve(host)
        if not found or not all(_is_public(a) for a in found):
            return None
    except (OSError, ValueError):  # ValueError: a label the codec refuses, or a scoped address
        return None
    return min(found, key=lambda a: ":" in a)


def _connect(address: str) -> socket.socket:
    return socket.create_connection((address, PORT), timeout=DEADLINE_SECONDS)


def _tls_context() -> ssl.SSLContext:
    return httpx.create_ssl_context()


@contextlib.contextmanager
def _deadline(connection: socket.socket) -> Iterator[threading.Event]:
    """Cut the connection when time is up. Socket timeouts alone restart with each byte, so a
    receiver that answers one byte at a time would hold the worker."""
    expired = threading.Event()

    def cut() -> None:
        expired.set()
        with contextlib.suppress(OSError):
            # The plain socket's: SSLSocket.shutdown drops the TLS state another thread is using.
            socket.socket.shutdown(connection, socket.SHUT_RDWR)

    timer = threading.Timer(DEADLINE_SECONDS, cut)
    timer.daemon = True
    timer.start()
    try:
        yield expired
    finally:
        timer.cancel()


def _exchange(request: WebhookRequest, host: str, secured: ssl.SSLSocket) -> int:
    parts = urlsplit(request.url)
    target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    secured.do_handshake()
    connection = http.client.HTTPConnection(host)
    connection.sock = secured
    connection.request("POST", target, body=request.body, headers=request.headers)
    return connection.getresponse().status


def send_webhook(request: WebhookRequest) -> WebhookOutcome:
    host = (urlsplit(request.url).hostname or "").lower()
    address = public_address(host)
    if address is None:  # one code for unknown and internal names: no map of what is inside
        return WebhookOutcome(None, "address")
    try:
        raw = _connect(address)
    except TimeoutError:
        return WebhookOutcome(None, "timeout")
    except OSError:
        return WebhookOutcome(None, "connection")
    # The handshake runs under the deadline too, so it is not done while wrapping.
    with _tls_context().wrap_socket(
        raw, server_hostname=host, do_handshake_on_connect=False
    ) as secured:
        return _attempt(request, host, secured)


def _attempt(request: WebhookRequest, host: str, secured: ssl.SSLSocket) -> WebhookOutcome:
    status: int | None = None
    error: str | None = None
    with _deadline(secured) as expired:
        try:
            status = _exchange(request, host, secured)
        except TimeoutError:
            error = "timeout"
        except ssl.SSLError:
            error = "tls"
        except (OSError, http.client.HTTPException, ValueError):
            error = "connection"
    if expired.is_set():  # whatever was read by then, a cut answer can look complete
        return WebhookOutcome(None, "timeout")
    if status is not None and not 200 <= status < 300:
        error = "http_status"
    return WebhookOutcome(status, error)
