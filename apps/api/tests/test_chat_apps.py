"""Slack and Teams without a database (chat-notices spec, ADR-020): who a request comes from, where
Atesta may post, what a message can and cannot contain, and what a platform's answer means."""

import json
import secrets
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from atesta_api.modules.identity.api import OrganizationProfile
from atesta_api.modules.notifications import chat_text as texts
from atesta_api.modules.notifications.chat_config import chat_config_from_env
from atesta_api.modules.notifications.chat_http import Hosts
from atesta_api.modules.notifications.chat_seal import ChatSeal, SealError
from atesta_api.modules.notifications.chat_slack import (
    HOSTS,
    SCOPES,
    SlackApp,
    SlackClient,
    SlackInstallError,
)
from atesta_api.modules.notifications.chat_teams import (
    SERVICE_HOSTS,
    TeamsApp,
    TeamsClient,
    TeamsRequestError,
    TeamsUnavailableError,
)
from atesta_api.modules.notifications.digest import DueItem
from chat_support import APP_ID, BOT_TENANT, ENV, KEY, KEYS, SIM, WEB, fake_chat, simulated
from fastapi.testclient import TestClient

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
ORG = uuid.UUID(int=7)
SERVICE = "https://smba.trafficmanager.net/emea/tenant/"


@pytest.fixture(autouse=True)
def development(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATESTA_ENV", "test")


# --- sealed values --------------------------------------------------------------------------------


def test_a_sealed_value_opens_only_under_its_name_and_in_its_time() -> None:
    seal = ChatSeal(bytes(32))
    value = seal.seal("chat-link", {"a": 1}, now=NOW, lifetime=timedelta(hours=1))
    assert seal.open("chat-link", value, now=NOW) == {"a": 1}
    refused: list[Callable[[], Any]] = [
        lambda: seal.open("slack-state", value, now=NOW),
        lambda: seal.open("chat-link", value, now=NOW + timedelta(hours=1)),
        lambda: seal.open("chat-link", value),  # its time was not checked
        lambda: seal.open("chat-link", value[:-4] + "AAAA", now=NOW),
        lambda: seal.open("chat-link", "ñ", now=NOW),
        lambda: seal.open("chat-link", "", now=NOW),
        lambda: ChatSeal(bytes([1] * 32)).open("chat-link", value, now=NOW),
    ]
    for attempt in refused:
        with pytest.raises(SealError):
            attempt()


# --- settings -------------------------------------------------------------------------------------


def test_without_the_key_chat_is_off_and_without_its_settings_a_platform_is() -> None:
    client = httpx.Client()
    assert chat_config_from_env(client, {**KEYS, "ATESTA_CHAT_KEY": ""}) is None
    only_key = {k: KEYS[k] for k in ("ATESTA_CHAT_KEY", "ATESTA_WEB_BASE_URL")}
    config = chat_config_from_env(client, only_key)
    assert config is not None and config.slack_app is None and config.teams is None
    full = chat_config_from_env(client, KEYS)
    assert full is not None and full.slack_app is not None and full.teams is not None
    shown = repr(full) + repr(full.slack_app) + repr(full.teams.app)
    for secret in ("SLACK_CLIENT_SECRET", "SLACK_SIGNING_SECRET", "CHAT_KEY", "TEAMS_CERTIFICATE"):
        assert KEYS[f"ATESTA_{secret}"] not in shown


@pytest.mark.parametrize("client", [SlackClient, TeamsClient])
def test_the_simulators_address_is_refused_outside_development(
    monkeypatch: pytest.MonkeyPatch, client: Any
) -> None:
    monkeypatch.setenv("ATESTA_ENV", "production")
    with pytest.raises(RuntimeError, match="ATESTA_CHAT_SIMULATOR is dev-only"):
        client.from_env(httpx.Client(), ENV)


def test_the_app_asks_slack_only_to_write_and_answer() -> None:
    """ADR-020: a scope that reads is a decision, not a change."""
    assert SCOPES == ("chat:write", "commands", "incoming-webhook")


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://hooks.slack.com/services/T/B/x", True),
        ("https://slack.com:443/api/x", True),
        ("http://hooks.slack.com/services/T/B/x", False),
        ("https://hooks.slack.com:8443/x", False),
        ("https://hooks.slack.com.evil.example/x", False),
        ("https://hooks.slack.com@evil.example/x", False),
        ("https://evil.example/hooks.slack.com", False),
        ("https://hooks.slack.com:port/", False),
        ("https://xn--slck-5na.com/", False),
        ("//hooks.slack.com/x", False),
    ],
)
def test_atesta_posts_only_to_the_platforms_hosts(url: str, allowed: bool) -> None:
    assert HOSTS.allows(url) is allowed


def test_a_teams_service_url_is_one_host_and_not_everything_under_traffic_manager() -> None:
    assert SERVICE_HOSTS.allows(SERVICE)
    assert not SERVICE_HOSTS.allows("https://attacker.trafficmanager.net/emea/")


# --- Slack ----------------------------------------------------------------------------------------


def _slack_app() -> SlackApp:
    app = SlackApp.from_env(KEYS)
    assert app is not None
    return app


def test_slacks_own_example_signature_is_accepted() -> None:
    """Secret, timestamp, body and signature from "Verifying requests from Slack"."""
    app = SlackApp("1.2", "s", "8f742231b10e8888abcd99yyyzzz85a5", WEB)
    body = (
        b"token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow"
        b"&channel_id=G8PSS9T3V&channel_name=foobar&user_id=U2CERLKJA&user_name=roadrunner"
        b"&command=%2Fwebhook-collect&text=&response_url=https%3A%2F%2Fhooks.slack.com%2Fcommands"
        b"%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN"
        b"&trigger_id=398738663015.47445629121.803a0bc887a14d10d2c447fce8b6703c"
    )
    headers = {
        "x-slack-request-timestamp": "1531420618",
        "x-slack-signature": "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503",
    }
    at = datetime.fromtimestamp(1531420618, UTC)
    assert app.signed(headers, body, at)
    assert app.signed(headers, body, at + timedelta(minutes=5))
    assert not app.signed(headers, body, at + timedelta(minutes=5, seconds=1))
    assert not app.signed(headers, body, at - timedelta(minutes=6))
    assert not app.signed(headers, body + b" ", at)
    assert not app.signed({**headers, "x-slack-request-timestamp": "1531420619"}, body, at)
    for broken in ({}, {**headers, "x-slack-signature": "ñ"}, {"x-slack-signature": "v0="}):
        assert not app.signed(broken, body, at)


def _answering(status: int, body: str | dict[str, Any], **headers: str) -> httpx.Client:
    content = body if isinstance(body, str) else json.dumps(body)

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text=content, headers=headers)

    return httpx.Client(transport=httpx.MockTransport(answer))


INSTALL: dict[str, Any] = {
    "ok": True,
    "access_token": "xoxb-1",
    "team": {"id": "T1", "name": "Empresa"},
    "incoming_webhook": {
        "channel": "#c",
        "channel_id": "C1",
        "url": "https://hooks.slack.com/services/T1/B1/x",
    },
}


def test_an_install_is_read_as_slack_documents_it_and_hides_its_secrets() -> None:
    found = SlackClient(_answering(200, INSTALL)).install(_slack_app(), "code")
    assert (found.workspace_id, found.channel_id, found.token) == ("T1", "C1", "xoxb-1")
    assert "xoxb" not in repr(found) and "hooks.slack.com" not in repr(found)


@pytest.mark.parametrize(
    "change",
    [
        {"ok": False, "error": "invalid_code"},
        {"is_enterprise_install": True},
        {"team": None},
        {"incoming_webhook": {"channel": "#c", "channel_id": "C1", "url": "https://evil.example/"}},
    ],
)
def test_an_install_atesta_cannot_use_is_refused(change: dict[str, Any]) -> None:
    client = SlackClient(_answering(200, {**INSTALL, **change}))
    with pytest.raises(SlackInstallError):
        client.install(_slack_app(), "code")


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, "ok", ("sent", None)),
        (404, "no_service", ("gone", "no_service")),
        (410, "channel_is_archived", ("gone", "channel_is_archived")),
        (403, "action_prohibited", ("gone", "action_prohibited")),
        (429, "rate_limited", ("retry", "rate_limited")),
        (500, "rollup_error", ("retry", "rollup_error")),
        (302, "", ("refused", "http_302")),
        (400, "invalid_payload", ("refused", "http_400")),
        (400, "<html>something long</html>", ("refused", "http_400")),
    ],
)
def test_what_a_slack_channel_answers(
    status: int, body: str, expected: tuple[str, str | None]
) -> None:
    client = SlackClient(_answering(status, body))
    outcome = client.post_to_channel("https://hooks.slack.com/services/T/B/x", {})
    assert (outcome.result, outcome.code) == expected


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"ok": True}, "sent"),
        ({"ok": False, "error": "user_not_found"}, "gone"),
        ({"ok": False, "error": "token_revoked"}, "gone"),
        ({"ok": False, "error": "internal_error"}, "retry"),
        ({"ok": False, "error": "invalid_blocks"}, "refused"),
    ],
)
def test_what_a_direct_message_answers(body: dict[str, Any], expected: str) -> None:
    outcome = SlackClient(_answering(200, body)).post_to_person("xoxb-1", "U1", {})
    assert outcome.result == expected


def test_a_wait_the_platform_asks_for_is_kept_and_no_answer_is_tried_again() -> None:
    waiting = SlackClient(_answering(429, "rate_limited", **{"retry-after": "900"}))
    assert waiting.post_to_channel("https://hooks.slack.com/x", {}).retry_after == 900

    def broken(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("late")

    client = SlackClient(httpx.Client(transport=httpx.MockTransport(broken)))
    assert client.post_to_channel("https://hooks.slack.com/x", {}).result == "retry"
    assert client.respond("https://evil.example/answer", {}) is False


# --- Teams ----------------------------------------------------------------------------------------


@pytest.fixture
def teams() -> tuple[Any, TeamsClient]:
    sim, config = simulated(httpx.Client())
    assert config.teams is not None
    return sim, config.teams


def _activity(sim: Any, **more: Any) -> dict[str, Any]:
    return dict(sim.activity("ana", "a:ana", type="invoke", **more))


def test_a_request_signed_by_the_connector_for_this_bot_is_accepted(
    teams: tuple[Any, TeamsClient],
) -> None:
    sim, client = teams
    client.verify(f"Bearer {sim.bearer()}", _activity(sim))
    just_expired = int(time.time()) - 200  # inside the five minutes Microsoft allows
    client.verify(f"Bearer {sim.bearer(exp=just_expired)}", _activity(sim))


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "00000000-0000-4000-8000-000000000000"},
        {"iss": "https://sts.windows.net/x/"},
        {"exp": 1},
        {"nbf": int(time.time()) + 3600},
        {"serviceurl": "https://smba.trafficmanager.net/other/"},
        {"serviceurl": None},
    ],
)
def test_a_token_for_something_else_is_refused(
    teams: tuple[Any, TeamsClient], claims: dict[str, Any]
) -> None:
    sim, client = teams
    with pytest.raises(TeamsRequestError):
        client.verify(f"Bearer {sim.bearer(**claims)}", _activity(sim))


def test_a_request_without_the_connectors_signature_is_refused(
    teams: tuple[Any, TeamsClient],
) -> None:
    sim, client = teams
    good = sim.bearer()
    body = {"iss": fake_chat.ISSUER, "aud": APP_ID, "exp": time.time() + 60}
    body["serviceurl"] = sim.service_url()
    guess = secrets.token_hex(16)
    forged = [
        None,
        "",
        good,  # no scheme
        f"Basic {good}",
        "Bearer x.y.z",
        f"Bearer {jwt.encode(body, guess, algorithm='HS256', headers={'kid': fake_chat.KID})}",
        # An unsigned token must be refused.
        # nosemgrep: python.jwt.security.jwt-none-alg.jwt-python-none-alg
        f"Bearer {jwt.encode(body, None, algorithm='none', headers={'kid': fake_chat.KID})}",
        f"Bearer {jwt.encode(body, KEY, algorithm='RS256', headers={'kid': fake_chat.KID})}",
        f"Bearer {jwt.encode(body, KEY, algorithm='RS256', headers={'kid': 'other'})}",
    ]
    for authorization in forged:
        with pytest.raises(TeamsRequestError):
            client.verify(authorization, _activity(sim))
    with pytest.raises(TeamsRequestError):
        client.verify(f"Bearer {good}", {**_activity(sim), "channelId": "webchat"})


def test_a_key_not_endorsed_for_teams_and_a_strange_service_are_refused(
    teams: tuple[Any, TeamsClient], monkeypatch: pytest.MonkeyPatch
) -> None:
    sim, client = teams
    strange = "https://attacker.example/teams/"
    with pytest.raises(TeamsRequestError):
        client.verify(
            f"Bearer {sim.bearer(serviceurl=strange)}", {**_activity(sim), "serviceUrl": strange}
        )
    keys = sim.keys()
    keys["keys"][0]["endorsements"] = ["webchat"]
    sim, fresh = teams[0], simulated(httpx.Client())[1].teams
    assert fresh is not None
    monkeypatch.setattr(sim, "keys", lambda: keys)
    http = TestClient(fake_chat.create_app(sim), base_url=SIM)
    other = TeamsClient.from_env(http, ENV)
    assert other is not None
    with pytest.raises(TeamsRequestError):
        other.verify(f"Bearer {sim.bearer()}", _activity(sim))


def test_unknown_keys_do_not_make_the_api_call_microsoft_for_each_request() -> None:
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(503)

    app = TeamsApp.from_env(KEYS)
    assert app is not None
    clock = [1000.0]
    http = httpx.Client(transport=httpx.MockTransport(answer))
    client = TeamsClient(app, http, now=lambda: clock[0])
    token = jwt.encode({"a": 1}, KEY, algorithm="RS256", headers={"kid": "x"})
    for _ in range(5):
        with pytest.raises(TeamsUnavailableError):
            client.verify(f"Bearer {token}", {"channelId": "msteams"})
    assert len(calls) == 1
    clock[0] += 11
    with pytest.raises(TeamsUnavailableError):
        client.verify(f"Bearer {token}", {"channelId": "msteams"})
    assert len(calls) == 2


def test_the_bot_signs_in_with_its_certificate_in_its_own_tenant_and_keeps_the_token() -> None:
    asked: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        if request.url.host == "login.microsoftonline.com":
            return httpx.Response(200, json={"access_token": "t1", "expires_in": 3599})
        return httpx.Response(201, json={"id": "m1"})

    app = TeamsApp.from_env(KEYS)
    assert app is not None
    client = TeamsClient(app, httpx.Client(transport=httpx.MockTransport(answer)))
    for _ in range(2):
        assert client.post(SERVICE, "19:a@thread.tacv2;x", {"type": "message"}).result == "sent"
    sign_in, first, second = asked
    endpoint = f"https://login.microsoftonline.com/{BOT_TENANT}/oauth2/v2.0/token"
    assert str(sign_in.url) == endpoint
    form = dict(httpx.QueryParams(sign_in.content.decode()))
    assert form["scope"] == "https://api.botframework.com/.default"
    claims = jwt.decode(
        form["client_assertion"], KEY.public_key(), algorithms=["PS256"], audience=endpoint
    )
    assert claims["iss"] == claims["sub"] == APP_ID and "client_secret" not in form
    assert first.headers["authorization"] == second.headers["authorization"] == "Bearer t1"
    path = "/emea/tenant/v3/conversations/19%3Aa%40thread.tacv2%3Bx/activities"
    assert first.url.raw_path.decode() == path


@pytest.mark.parametrize(
    ("status", "result"),
    [
        (403, "gone"),
        (404, "gone"),
        (429, "retry"),
        (502, "retry"),
        (401, "retry"),
        (400, "refused"),
    ],
)
def test_what_teams_answers(teams: tuple[Any, TeamsClient], status: int, result: str) -> None:
    sim, client = teams
    sim.fail["teams"] = (status, "error")
    assert client.post(sim.service_url(), "a:ana", {}).result == result
    sim.fail.clear()
    assert client.post(sim.service_url(), "a:ana", {}).result == "sent"
    assert sim.sign_ins == (2 if status == 401 else 1)  # a refused token is asked for again


def test_a_personal_chat_is_opened_by_the_id_teams_gave(teams: tuple[Any, TeamsClient]) -> None:
    sim, client = teams
    opened = client.open_chat(sim.service_url(), fake_chat.TEAMS_TENANT, "29:luis")
    assert opened.conversation_id == "a:luis"
    assert client.open_chat(sim.service_url(), fake_chat.TEAMS_TENANT, "29:x").result == "gone"


# --- what a message says --------------------------------------------------------------------------

PROFILE = OrganizationProfile("Empresa Demo", "es")
HOSTILE = "<!channel> <https://evil.example|aquí> *a* @here & [x](https://evil.example)\nfin"


def _items(count: int) -> list[DueItem]:
    return [
        DueItem(
            kind="policy_review",
            title_es=HOSTILE if n == 0 else f"Política {n}",
            title_en=None,
            due_on=date(2027, 1, n + 1),
            owner_user_id=None,
            path=f"/app/policies?org={ORG}",
        )
        for n in range(count)
    ]


def test_a_title_cannot_mention_anybody_or_add_a_link_or_formatting() -> None:
    notice = texts.due_notice(_items(2), PROFILE, ORG)
    assert notice is not None
    slack = texts.slack_message(notice, WEB, "v")
    assert "<" not in slack["text"] and "&lt;!channel&gt;" in slack["text"]
    kinds = {t for b in slack["blocks"] for t in _types(b)}
    assert "mrkdwn" not in kinds and "user" not in kinds and "broadcast" not in kinds
    card = texts.teams_card(notice, WEB)
    assert "TextBlock" not in _types(card)  # the one element that reads Markdown
    for message in (slack, card):
        links = set(_links(message))
        assert links and all(u.startswith(f"{WEB}/app/") for u in links)


def test_a_long_list_shows_ten_and_counts_the_rest() -> None:
    notice = texts.due_notice(_items(14), PROFILE, ORG)
    assert notice is not None and (len(notice.lines), notice.more) == (10, 4)
    for message in (texts.slack_message(notice, WEB, "v"), texts.teams_card(notice, WEB)):
        assert "Y 4 más en Atesta." in json.dumps(message, ensure_ascii=False)
    assert notice.title == "Empresa Demo: vencimientos próximos (14)"
    assert texts.due_notice([], PROFILE, ORG) is None
    assert texts.assigned_notice([], PROFILE, ORG) is None


def test_a_message_stays_inside_the_platforms_limits() -> None:
    """Slack: 150 characters in a header, 2,000 in a button's value. Teams: about 28 KB a card."""
    config = chat_config_from_env(httpx.Client(), KEYS)
    assert config is not None
    org = OrganizationProfile("Ñ" * 200, "es")
    long = [
        texts.AssignedMeasure(
            "Medida " + "ñ" * 900, None, date(2027, 1, 1), "/app/framework?" + "x" * 200
        )
        for _ in range(30)
    ]
    notice = texts.assigned_notice(long, org, ORG)
    assert notice is not None
    ids = {"o": str(uuid.uuid4()), "d": str(uuid.uuid4())}
    slack = texts.slack_message(notice, WEB, config.seal.seal(texts.ACK_ACTION, ids))
    assert len(slack["blocks"][0]["text"]["text"]) <= 150
    assert all(len(str(b.get("value", ""))) <= 2000 for b in slack["blocks"][-1]["elements"])
    card = texts.teams_card(notice, WEB)
    value = config.seal.seal(texts.ACK_ACTION, {**ids, "card": card})
    sent = texts.teams_activity(texts.teams_with_ack(card, "Enterado", value), notice.title)
    assert len(json.dumps(sent, ensure_ascii=False).encode()) < 28_000


def test_acknowledging_adds_one_line_with_every_name() -> None:
    notice = texts.sample_notice(PROFILE, ORG, channel=True)
    blocks = texts.slack_message(notice, WEB, "v")["blocks"]
    once = texts.slack_acknowledged(blocks, "Enterado: Ana")
    twice = texts.slack_acknowledged(once, "Enterado: Ana, Luis")
    assert len(once) == len(twice) == len(blocks) + 1
    assert "Ana, Luis" in json.dumps(twice[-1], ensure_ascii=False)


def _walk(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        return [value, *(d for v in value.values() for d in _walk(v))]
    return [d for v in value for d in _walk(v)] if isinstance(value, list) else []


def _types(value: Any) -> set[str]:
    return {str(d["type"]) for d in _walk(value) if "type" in d}


def _links(value: Any) -> list[str]:
    return [str(d["url"]) for d in _walk(value) if "url" in d]


def test_hosts_of_a_simulator_are_one_address() -> None:
    hosts = Hosts(frozenset({"localhost:9100"}), insecure=True)
    assert hosts.allows("http://localhost:9100/x") and not hosts.allows("http://localhost:9101/x")
