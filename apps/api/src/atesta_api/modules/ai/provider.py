"""The model that writes drafts, behind one HTTPS call (ai-drafts spec, ADR-007 and ADR-010).

The chat-completions format is the one that EU providers share, so changing provider is a change
of configuration plus its line in PLACES. Nothing sent or received reaches a log (rule 2).
"""

import json
import math
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

import httpx

from atesta_api.platform.devenv import require_dev

# Who may process a customer's text: only providers listed in ADR-007, by their exact host.
PLACES = {"oai.endpoints.kepler.ai.cloud.ovh.net": "OVHcloud"}
_LOCAL = frozenset({"localhost", "127.0.0.1"})
_SETTINGS = (
    "ATESTA_AI_URL",
    "ATESTA_AI_KEY",
    "ATESTA_AI_MODEL",
    "ATESTA_AI_PRICE_IN",
    "ATESTA_AI_PRICE_OUT",
    "ATESTA_AI_MONTHLY_LIMIT",
)

MAX_OUTPUT_TOKENS = 2000
DEADLINE = 25.0  # seconds for the whole answer; a load balancer gives up at 30 or more
STALLED = 2.0  # seconds between two pieces, once the answer has begun
MAX_ANSWER_BYTES = 200_000
_FORMAT_TOKENS = 500  # what the format adds around the messages, by excess


class ProviderError(Exception):
    """It did not answer, or not in the format. Its text never carries what was sent or received."""

    def __init__(self, reason: str, *, unbilled: bool = False) -> None:
        super().__init__(reason)
        self.unbilled = unbilled  # it certainly refused before writing anything


@dataclass(frozen=True, slots=True)
class Reply:
    text: str
    tokens_in: int
    tokens_out: int


def _amount(env: Mapping[str, str], name: str) -> Decimal:
    try:
        value = Decimal(env[name])
    except InvalidOperation:
        raise RuntimeError(f"{name} is not a number") from None
    if not value.is_finite() or value <= 0:
        raise RuntimeError(f"{name} must be more than zero")
    return value


@dataclass(frozen=True, slots=True)
class Provider:
    name: str
    model: str
    url: str
    key: str = field(repr=False)
    price_in: Decimal  # per million tokens, so also millionths per token
    price_out: Decimal
    monthly_limit: Decimal  # per organization, in the prices' currency
    http: httpx.Client = field(repr=False)
    free: bool = False  # a stand-in on this machine: a trial may use it too

    @classmethod
    def from_env(cls, http: httpx.Client, env: Mapping[str, str] = os.environ) -> "Provider | None":
        """None without configuration: the feature is off. Half a configuration, or an address
        outside the closed list, stops the start."""
        missing = [name for name in _SETTINGS if not env.get(name)]
        if len(missing) == len(_SETTINGS):
            return None
        if missing:
            raise RuntimeError(f"AI drafts need all their settings; missing: {', '.join(missing)}")
        url = env["ATESTA_AI_URL"].rstrip("/")
        parts = urlsplit(url)
        host = parts.hostname or ""
        if host in _LOCAL:
            require_dev("an AI provider on this machine")
            name = "Local test"
        elif (
            parts.scheme == "https"
            and host in PLACES
            and parts.port in (None, 443)
            and not parts.username
        ):
            name = PLACES[host]
        else:
            raise RuntimeError("ATESTA_AI_URL is not one of the allowed EU providers (ADR-007)")
        return cls(
            name=name,
            model=env["ATESTA_AI_MODEL"],
            url=f"{url}/chat/completions",
            key=env["ATESTA_AI_KEY"],
            price_in=_amount(env, "ATESTA_AI_PRICE_IN"),
            price_out=_amount(env, "ATESTA_AI_PRICE_OUT"),
            monthly_limit=_amount(env, "ATESTA_AI_MONTHLY_LIMIT"),
            http=http,
            free=host in _LOCAL,
        )

    @property
    def limit_micros(self) -> int:
        return int(self.monthly_limit * 1_000_000)

    def cost_micros(self, tokens_in: int, tokens_out: int) -> int:
        return math.ceil(tokens_in * self.price_in + tokens_out * self.price_out)

    def most_micros(self, *sent: str) -> int:
        """The most a call can cost: a token is never shorter than a byte."""
        size = sum(len(text.encode()) for text in sent) + _FORMAT_TOKENS
        return self.cost_micros(size, MAX_OUTPUT_TOKENS)

    def ask(self, system: str, user: str, schema: dict[str, Any]) -> Reply:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "draft", "schema": schema, "strict": True},
            },
        }
        return _reply(self._post(body))

    def _post(self, body: dict[str, Any]) -> bytes:
        ends = time.monotonic() + DEADLINE
        received = bytearray()
        try:
            with self.http.stream(
                "POST",
                self.url,
                json=body,
                headers={"Authorization": f"Bearer {self.key}"},
                timeout=httpx.Timeout(DEADLINE, connect=5.0),
                follow_redirects=False,
            ) as response:
                if response.status_code != 200:  # noqa: PLR2004 - the one good answer
                    refused = 400 <= response.status_code < 500  # noqa: PLR2004 - our fault
                    raise ProviderError(f"status {response.status_code}", unbilled=refused)
                # It writes first and answers at once: the wait was for the headers. The transport
                # reads this limit again for the body: without it a stall would wait twice.
                response.request.extensions["timeout"]["read"] = STALLED
                for chunk in response.iter_bytes():
                    received += chunk
                    if len(received) > MAX_ANSWER_BYTES or time.monotonic() > ends:
                        raise ProviderError("too long")
        except (httpx.ConnectError, httpx.ConnectTimeout) as failed:
            raise ProviderError(type(failed).__name__, unbilled=True) from None
        except httpx.HTTPError as failed:
            raise ProviderError(type(failed).__name__) from None
        return bytes(received)


def _reply(answer: bytes) -> Reply:
    try:
        data = json.loads(answer)
        text = data["choices"][0]["message"]["content"]
        tokens_in, tokens_out = data["usage"]["prompt_tokens"], data["usage"]["completion_tokens"]
    except (ValueError, KeyError, IndexError, TypeError, RecursionError):
        raise ProviderError("not in the format") from None
    counted = all(type(n) is int and n >= 0 for n in (tokens_in, tokens_out))
    if not counted:
        raise ProviderError("not in the format")
    # An answer cut at the limit was billed: it is settled, and then rejected for not being whole.
    return Reply(text if isinstance(text, str) else "", tokens_in, tokens_out)


_provider: Provider | None = None


def set_provider(provider: Provider | None) -> None:
    global _provider  # noqa: PLW0603 - one process-wide setting, set at start-up
    _provider = provider


def current_provider() -> Provider | None:
    return _provider
