"""The provider of AI drafts (ai-drafts spec): its configuration and its one call, no network."""

import json
import socket
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from atesta_api.modules.ai import provider as module
from atesta_api.modules.ai.provider import MAX_OUTPUT_TOKENS, Provider, ProviderError

HOST = "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1"
ENV = {
    "ATESTA_AI_URL": HOST,
    "ATESTA_AI_KEY": "not-a-real-key",
    "ATESTA_AI_MODEL": "some-model",
    "ATESTA_AI_PRICE_IN": "0.5",
    "ATESTA_AI_PRICE_OUT": "2",
    "ATESTA_AI_MONTHLY_LIMIT": "1.5",
}


def made(answer: Callable[[httpx.Request], httpx.Response], **env: str) -> Provider:
    http = httpx.Client(transport=httpx.MockTransport(answer))
    provider = Provider.from_env(http, {**ENV, **env})
    assert provider is not None
    return provider


def said(content: Any = '{"parts": []}', **over: Any) -> dict[str, Any]:
    usage = {"prompt_tokens": 10, "completion_tokens": 5}
    return {"choices": [{"message": {"content": content}}], "usage": usage, **over}


def test_off_without_settings_and_refused_with_half_of_them() -> None:
    http = httpx.Client()
    assert Provider.from_env(http, {}) is None
    for name in ENV:
        with pytest.raises(RuntimeError, match=name):
            Provider.from_env(http, {**ENV, name: ""})


@pytest.mark.parametrize(
    "url",
    [
        "http://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "https://api.example.com/v1",
        "https://oai.endpoints.kepler.ai.cloud.ovh.net.example.com/v1",
        "https://oai.endpoints.kepler.ai.cloud.ovh.net@example.com/v1",
        "https://user@oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "https://oai.endpoints.kepler.ai.cloud.ovh.net:8443/v1",
    ],
)
def test_only_an_allowed_provider_over_https(url: str) -> None:
    with pytest.raises(RuntimeError, match="ADR-007"):
        Provider.from_env(httpx.Client(), {**ENV, "ATESTA_AI_URL": url})


def test_a_provider_on_this_machine_is_for_development(monkeypatch: pytest.MonkeyPatch) -> None:
    env = {**ENV, "ATESTA_AI_URL": "http://localhost:9200/v1"}
    monkeypatch.setenv("ATESTA_ENV", "production")
    with pytest.raises(RuntimeError, match="dev-only"):
        Provider.from_env(httpx.Client(), env)
    monkeypatch.setenv("ATESTA_ENV", "local")
    assert Provider.from_env(httpx.Client(), env) is not None


@pytest.mark.parametrize("amount", ["0", "-1", "free", "nan", "inf"])
def test_an_amount_that_limits_nothing_is_refused(amount: str) -> None:
    for name in ("ATESTA_AI_PRICE_IN", "ATESTA_AI_PRICE_OUT", "ATESTA_AI_MONTHLY_LIMIT"):
        with pytest.raises(RuntimeError, match=name):
            Provider.from_env(httpx.Client(), {**ENV, name: amount})


def test_the_call_and_what_it_costs() -> None:
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=said())

    provider = made(answer)
    reply = provider.ask("rules", "texto con ñ", {"type": "object"})
    assert (reply.text, reply.tokens_in, reply.tokens_out) == ('{"parts": []}', 10, 5)
    assert str(seen[0].url) == f"{HOST}/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer not-a-real-key"
    body = json.loads(seen[0].content)
    assert body["model"] == "some-model" and body["max_tokens"] == MAX_OUTPUT_TOKENS
    assert [m["role"] for m in body["messages"]] == ["system", "user"]
    assert body["response_format"]["json_schema"]["schema"] == {"type": "object"}
    assert provider.cost_micros(10, 5) == 15
    assert provider.cost_micros(1, 0) == 1  # rounded up: a draft never costs nothing
    assert provider.limit_micros == 1_500_000
    assert provider.most_micros("ñ" * 100) > provider.cost_micros(200, MAX_OUTPUT_TOKENS)
    assert "not-a-real-key" not in repr(provider)


def failing(kind: type[httpx.HTTPError]) -> Callable[[httpx.Request], httpx.Response]:
    def answer(request: httpx.Request) -> httpx.Response:
        raise kind("secret words", request=request)  # type: ignore[call-arg]

    return answer


@pytest.mark.parametrize(
    ("answer", "unbilled"),
    [
        (lambda _: httpx.Response(429), True),
        (lambda _: httpx.Response(302, headers={"location": "https://example.com"}), False),
        (lambda _: httpx.Response(500, text="secret words"), False),
        (lambda _: httpx.Response(200, text="secret words"), False),
        (lambda _: httpx.Response(200, json=said(choices=[])), False),
        (lambda _: httpx.Response(200, json=said(usage=None)), False),
        (lambda _: httpx.Response(200, json=said(usage={"prompt_tokens": -1})), False),
        (lambda _: httpx.Response(200, content=b"x" * 300_000), False),
        (lambda _: httpx.Response(200, content=b"[" * 150_000), False),
        (failing(httpx.ReadTimeout), False),
        (failing(httpx.ConnectError), True),
    ],
)
def test_an_answer_that_is_no_answer(
    answer: Callable[[httpx.Request], httpx.Response], unbilled: bool
) -> None:
    with pytest.raises(ProviderError) as failed:
        made(answer).ask("rules", "text", {})
    assert failed.value.unbilled is unbilled
    assert "secret words" not in f"{failed.value!r}{failed.value.__cause__!r}"


def test_an_answer_that_trickles_is_cut(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 1.0, 100.0])
    monkeypatch.setattr(module.time, "monotonic", lambda: next(clock))
    provider = made(lambda _: httpx.Response(200, content=(b"{" for _ in range(3))))
    with pytest.raises(ProviderError, match="too long"):
        provider.ask("rules", "text", {})


def test_an_answer_that_stalls_halfway_does_not_wait_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Over a real socket: the headers arrive and the rest never does."""
    monkeypatch.setattr(module, "STALLED", 0.2)
    monkeypatch.setenv("ATESTA_ENV", "local")
    done = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as server:

        def answer() -> None:
            peer, _ = server.accept()
            with peer:
                peer.recv(65536)
                peer.sendall(b"HTTP/1.1 200 OK\r\ncontent-length: 900\r\n\r\n{")
                done.wait(10)

        threading.Thread(target=answer, daemon=True).start()
        url = f"http://127.0.0.1:{server.getsockname()[1]}/v1"
        provider = Provider.from_env(httpx.Client(trust_env=False), {**ENV, "ATESTA_AI_URL": url})
        assert provider is not None
        began = time.monotonic()
        with pytest.raises(ProviderError, match="ReadTimeout"):
            provider.ask("rules", "text", {})
        done.set()
    assert time.monotonic() - began < 3  # noqa: PLR2004


def test_an_empty_answer_still_says_what_it_cost() -> None:
    assert made(lambda _: httpx.Response(200, json=said(None))).ask("r", "t", {}).text == ""
