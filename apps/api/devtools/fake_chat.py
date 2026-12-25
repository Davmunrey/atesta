"""Local stand-in for Slack and Microsoft Teams (chat-notices spec). Developer machines and tests.

Run: eval "$(uv run python apps/api/devtools/fake_chat.py --env)"
     uv run python apps/api/devtools/fake_chat.py   (listens on http://localhost:9100)
Then start the API and the worker from the same shell: the first command prints throwaway keys and
sets ATESTA_CHAT_SIMULATOR, which sends both platforms' requests here.

It follows the platforms' published documentation (the spec lists the pages), not their behaviour:
what it accepts, Slack or Teams may still refuse. It signs what it sends as they do, so the API runs
its real checks. The page at / shows the messages; its buttons press what a person would press.
"""

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import sys
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlencode

import httpx
import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import NoEncryption, pkcs12
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

ORIGIN = "http://localhost:9100"
KID = "local-bot-connector"
ISSUER = "https://api.botframework.com"
SLACK_TEAM = "T0ATESTA"
TEAMS_TENANT = "7b0c5a52-3c0f-4a5e-9c0e-0d8c3f3c1a11"
SLACK_CHANNELS = {"C0CUMPLE": "#cumplimiento", "C0SISTEMAS": "#sistemas"}
TEAMS_CHANNELS = {"19:cumplimiento@thread.tacv2": "Cumplimiento"}
SCOPES = "chat:write,incoming-webhook"


@dataclass(frozen=True)
class Person:
    name: str
    slack: str
    teams: str
    entra: str  # the person's object id in their Microsoft directory


PEOPLE = {
    "ana": Person("Ana Pérez", "U0ANA", "29:ana", "0a000000-0000-4000-8000-000000000001"),
    "luis": Person("Luis Gil", "U0LUIS", "29:luis", "0a000000-0000-4000-8000-000000000002"),
}


@dataclass
class Posted:
    """A message in a conversation. `to` is who alone sees it, or None."""

    platform: str
    conversation: str
    body: dict[str, Any]
    to: str | None = None
    id: str = field(default_factory=lambda: secrets.token_hex(8))


@dataclass(frozen=True)
class Settings:
    origin: str
    api: str  # where the API answers
    slack_client_id: str
    slack_client_secret: str
    slack_signing_secret: str
    teams_app_id: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            origin=env["ATESTA_CHAT_SIMULATOR"],
            api=env.get("ATESTA_CHAT_SIMULATOR_API", "http://localhost:8000"),
            slack_client_id=env["ATESTA_SLACK_CLIENT_ID"],
            slack_client_secret=env["ATESTA_SLACK_CLIENT_SECRET"],
            slack_signing_secret=env["ATESTA_SLACK_SIGNING_SECRET"],
            teams_app_id=env["ATESTA_TEAMS_APP_ID"],
        )


class Simulator:
    """What both platforms know. `fail` makes the next requests of one kind answer an error."""

    def __init__(self, settings: Settings, api: httpx.Client) -> None:
        self.settings = settings
        self._api = api
        self._key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        self.posted: list[Posted] = []
        self.codes: dict[str, str] = {}
        self.slack_token = f"xoxb-{secrets.token_hex(12)}"
        self.teams_token = secrets.token_hex(24)
        self.hooks: dict[str, str] = {}
        self.responses: dict[str, tuple[Posted, str]] = {}
        self.fail: dict[str, tuple[int, str]] = {}
        self.sign_ins = 0  # how many times the bot asked Microsoft for a token

    def messages(self, platform: str, conversation: str, person: str | None = None) -> list[Posted]:
        return [
            m
            for m in self.posted
            if m.platform == platform and m.conversation == conversation and m.to in (None, person)
        ]

    # --- what Slack sends ----------------------------------------------------------------------

    def slack_code(self, channel: str) -> str:
        code = secrets.token_hex(8)
        self.codes[code] = channel
        return code

    def sign_slack(self, body: bytes, stamp: int | None = None) -> dict[str, str]:
        at = str(stamp if stamp is not None else int(time.time()))
        key = self.settings.slack_signing_secret.encode()
        digest = hmac.new(key, b"v0:" + at.encode() + b":" + body, hashlib.sha256).hexdigest()
        return {
            "content-type": "application/x-www-form-urlencoded",
            "x-slack-request-timestamp": at,
            "x-slack-signature": f"v0={digest}",
        }

    def press_slack(self, message: Posted, action: Mapping[str, Any], person: str) -> int:
        who = PEOPLE[person]
        answer = secrets.token_hex(8)
        self.responses[answer] = (message, person)
        payload = {
            "type": "block_actions",
            "user": {"id": who.slack, "username": person, "name": who.name},
            "team": {"id": SLACK_TEAM, "domain": "empresa-demo"},
            "channel": {"id": message.conversation, "name": "directmessage"},
            "message": {"type": "message", "ts": message.id, **message.body},
            "actions": [{**action, "action_ts": str(time.time())}],
            "response_url": f"{self.settings.origin}/slack/response/{answer}",
        }
        body = urlencode({"payload": json.dumps(payload)}).encode()
        response = self._api.post(
            f"{self.settings.api}/api/v1/chat/slack/actions",
            content=body,
            headers=self.sign_slack(body),
        )
        return response.status_code

    # --- what Teams sends ----------------------------------------------------------------------

    def service_url(self) -> str:
        return f"{self.settings.origin}/teams/"

    def bearer(self, **claims: Any) -> str:
        now = int(time.time())
        body = {
            "iss": ISSUER,
            "aud": self.settings.teams_app_id,
            "nbf": now,
            "exp": now + 3600,
            "serviceurl": self.service_url(),
            **claims,
        }
        return jwt.encode(body, self._key, algorithm="RS256", headers={"kid": KID})

    def keys(self) -> dict[str, Any]:
        key = jwt.algorithms.RSAAlgorithm.to_jwk(self._key.public_key(), as_dict=True)
        return {"keys": [{**key, "kid": KID, "use": "sig", "endorsements": ["msteams"]}]}

    def activity(self, person: str, conversation: str, **more: Any) -> dict[str, Any]:
        who, personal = PEOPLE[person], conversation not in TEAMS_CHANNELS
        data: dict[str, Any] = {"tenant": {"id": TEAMS_TENANT}}
        if not personal:
            data["team"] = {"id": conversation, "name": "Dirección"}
            data["channel"] = {"id": conversation, "name": TEAMS_CHANNELS[conversation]}
        return {
            "id": secrets.token_hex(6),
            "channelId": "msteams",
            "serviceUrl": self.service_url(),
            "locale": "es-ES",
            "from": {"id": who.teams, "aadObjectId": who.entra, "name": who.name},
            "recipient": {"id": f"28:{self.settings.teams_app_id}"},
            "conversation": {
                "id": conversation,
                "tenantId": TEAMS_TENANT,
                "conversationType": "personal" if personal else "channel",
            },
            "channelData": data,
            **more,
        }

    def send_teams(self, activity: Mapping[str, Any], token: str | None = None) -> httpx.Response:
        return self._api.post(
            f"{self.settings.api}/api/v1/chat/teams/activities",
            json=activity,
            headers={"authorization": f"Bearer {token or self.bearer()}"},
        )

    def add_teams(self, person: str, conversation: str | None = None) -> None:
        """The app is added to a channel, or by a person for themselves."""
        where = conversation or f"a:{person}"
        self.send_teams(self.activity(person, where, type="installationUpdate", action="add"))

    def press_teams(
        self, message: Posted, action: Mapping[str, Any], person: str
    ) -> dict[str, Any]:
        """The card that answers is shown to who pressed; the bot updates it for the rest."""
        place = message.conversation
        activity = self.activity(
            person,
            place,
            type="invoke",
            name="adaptiveCard/action",
            replyToId=message.id,
            value={"action": dict(action), "trigger": "manual"},
        )
        if place in TEAMS_CHANNELS:
            activity["conversation"]["id"] = f"{place};messageid={message.id}"
        answer = self.send_teams(activity)
        found: dict[str, Any] = answer.json() if answer.status_code == 200 else {}
        if found.get("value"):
            card = {"attachments": [{"content": found["value"]}]}
            self.posted.append(Posted("teams", place, card, to=person))
        return found

    # --- what they receive -----------------------------------------------------------------------

    def failure(self, kind: str) -> tuple[int, str] | None:
        return self.fail.get(kind)

    def respond(self, answer: str, body: dict[str, Any]) -> None:
        message, person = self.responses[answer]
        if body.get("replace_original"):
            message.body = {k: v for k, v in body.items() if k != "replace_original"}
        else:
            self.posted.append(Posted("slack", message.conversation, body, to=person))


def buttons(message: Posted) -> list[dict[str, Any]]:
    """The message's actions as its platform would send them back, or their links."""
    if message.platform == "slack":
        blocks = [b for b in message.body.get("blocks", []) if b["type"] == "actions"]
        return [e for b in blocks for e in b["elements"]]
    actions: list[dict[str, Any]] = _teams_content(message).get("actions", [])
    return actions


def words(message: Posted) -> str:
    """Everything the message shows, for a test or the page."""
    if message.platform == "slack":
        return "\n".join(_texts(message.body.get("blocks", [])))
    return "\n".join(_texts(_teams_content(message)))


def _teams_content(message: Posted) -> dict[str, Any]:
    content: dict[str, Any] = message.body["attachments"][0]["content"]
    return content


def _texts(value: Any) -> list[str]:
    if isinstance(value, list):
        return [t for item in value for t in _texts(item)]
    if not isinstance(value, dict):
        return []
    own = [value["text"]] if isinstance(value.get("text"), str) else []
    if isinstance(value.get("title"), str):
        own.append(value["title"])
    return own + [t for v in value.values() for t in _texts(v)]


def create_app(sim: Simulator) -> FastAPI:
    app = FastAPI(title="Fake Slack and Teams (local only)")
    _slack(app, sim)
    _teams(app, sim)
    _page(app, sim)
    return app


def _slack(app: FastAPI, sim: Simulator) -> None:
    @app.get("/oauth/v2/authorize", response_class=HTMLResponse)
    def authorize(client_id: str, scope: str, redirect_uri: str, state: str) -> str:
        if client_id != sim.settings.slack_client_id or scope != SCOPES:
            raise HTTPException(400, "invalid_scope")
        options = "".join(
            f'<option value="{c}">{html.escape(name)}</option>'
            for c, name in SLACK_CHANNELS.items()
        )
        hidden = "".join(
            f'<input type="hidden" name="{n}" value="{html.escape(v)}">'
            for n, v in (("redirect_uri", redirect_uri), ("state", state))
        )
        return (
            "<!doctype html><title>Slack (simulador)</title><h1>Slack (simulador)</h1>"
            f"<p>Atesta pide: {html.escape(scope)}</p>"
            f'<form method="post" action="/slack/allow">{hidden}'
            f"<label>¿Dónde debe publicar Atesta? <select name=channel>{options}</select></label>"
            "<button>Permitir</button></form>"
        )

    @app.post("/slack/allow")
    def allow(
        channel: Annotated[str, Form()],
        redirect_uri: Annotated[str, Form()],
        state: Annotated[str, Form()],
    ) -> RedirectResponse:
        query = urlencode({"code": sim.slack_code(channel), "state": state})
        return RedirectResponse(f"{redirect_uri}?{query}", 302)

    @app.post("/api/oauth.v2.access")
    def access(
        client_id: Annotated[str, Form()],
        client_secret: Annotated[str, Form()],
        code: Annotated[str, Form()],
    ) -> dict[str, Any]:
        expected = (sim.settings.slack_client_id, sim.settings.slack_client_secret)
        if (client_id, client_secret) != expected:
            return {"ok": False, "error": "invalid_client_id"}
        channel = sim.codes.pop(code, None)
        if channel is None:
            return {"ok": False, "error": "invalid_code"}
        hook = secrets.token_hex(12)
        sim.hooks[hook] = channel
        return {
            "ok": True,
            "access_token": sim.slack_token,
            "token_type": "bot",
            "scope": SCOPES,
            "bot_user_id": "U0ATESTA",
            "team": {"id": SLACK_TEAM, "name": "Empresa Demo"},
            "enterprise": None,
            "is_enterprise_install": False,
            "incoming_webhook": {
                "channel": SLACK_CHANNELS[channel],
                "channel_id": channel,
                "configuration_url": f"{sim.settings.origin}/",
                "url": f"{sim.settings.origin}/services/{hook}",
            },
        }

    @app.post("/services/{hook}")
    async def webhook(hook: str, request: Request) -> PlainTextResponse:
        if hook not in sim.hooks:
            return PlainTextResponse("no_service", 404)
        if failed := sim.failure("slack_channel"):
            return PlainTextResponse(failed[1], failed[0])
        sim.posted.append(Posted("slack", sim.hooks[hook], await request.json()))
        return PlainTextResponse("ok")

    @app.post("/api/chat.postMessage")
    async def post_message(
        request: Request, authorization: Annotated[str, Header()] = ""
    ) -> dict[str, Any]:
        if authorization != f"Bearer {sim.slack_token}":
            return {"ok": False, "error": "invalid_auth"}
        if failed := sim.failure("slack_person"):
            return {"ok": False, "error": failed[1]}
        body = await request.json()
        to = body.pop("channel")
        if to not in {p.slack for p in PEOPLE.values()}:
            return {"ok": False, "error": "channel_not_found"}
        sim.posted.append(Posted("slack", f"D{to}", body))
        return {"ok": True, "channel": f"D{to}", "ts": str(time.time())}

    @app.post("/slack/response/{answer}")
    async def respond(answer: str, request: Request) -> PlainTextResponse:
        if answer not in sim.responses:
            return PlainTextResponse("used_url", 404)
        sim.respond(answer, await request.json())
        return PlainTextResponse("ok")


def _teams(app: FastAPI, sim: Simulator) -> None:
    @app.post("/{tenant}/oauth2/v2.0/token")
    def token(
        tenant: str,
        client_id: Annotated[str, Form()],
        client_assertion: Annotated[str, Form()],
        scope: Annotated[str, Form()],
    ) -> dict[str, Any]:
        """The assertion's shape is checked here; its signature, in test_chat_teams.py."""
        # nosemgrep: python.jwt.security.unverified-jwt-decode.unverified-jwt-decode
        claims = jwt.decode(client_assertion, options={"verify_signature": False})
        audience = f"{sim.settings.origin}/{tenant}/oauth2/v2.0/token"
        if (claims["iss"], claims["aud"]) != (client_id, audience) or scope != f"{ISSUER}/.default":
            raise HTTPException(401, "invalid_client")
        sim.sign_ins += 1
        return {"token_type": "Bearer", "expires_in": 3599, "access_token": sim.teams_token}

    @app.get("/v1/.well-known/openidconfiguration")
    def configuration() -> dict[str, Any]:
        return {"issuer": ISSUER, "jwks_uri": f"{sim.settings.origin}/v1/.well-known/keys"}

    @app.get("/v1/.well-known/keys")
    def keys() -> dict[str, Any]:
        return sim.keys()

    def allowed(authorization: str) -> None:
        if authorization != f"Bearer {sim.teams_token}":
            raise HTTPException(401, "Unauthorized")
        if failed := sim.failure("teams"):
            raise HTTPException(*failed)

    @app.post("/teams/v3/conversations", status_code=201)
    async def open_chat(
        request: Request, authorization: Annotated[str, Header()] = ""
    ) -> dict[str, str]:
        allowed(authorization)
        member = (await request.json())["members"][0]["id"]
        found = next((k for k, p in PEOPLE.items() if p.teams == member), None)
        if found is None:
            raise HTTPException(403, "BotNotInConversationRoster")
        return {"id": f"a:{found}"}

    @app.post("/teams/v3/conversations/{conversation}/activities", status_code=201)
    async def post(
        conversation: str, request: Request, authorization: Annotated[str, Header()] = ""
    ) -> dict[str, str]:
        allowed(authorization)
        message = Posted("teams", conversation, await request.json())
        sim.posted.append(message)
        return {"id": message.id}

    @app.put("/teams/v3/conversations/{conversation}/activities/{activity}")
    async def update(
        conversation: str,
        activity: str,
        request: Request,
        authorization: Annotated[str, Header()] = "",
    ) -> dict[str, str]:
        allowed(authorization)
        message = next((m for m in sim.posted if m.id == activity), None)
        if message is None or message.conversation != conversation:
            raise HTTPException(404, "ActivityNotFoundInConversation")
        message.body = await request.json()
        return {"id": activity}


# --- the page -------------------------------------------------------------------------------------

STYLE = """body{font:15px/1.45 system-ui;margin:24px;max-width:760px;color:#1d1c1d;background:#fff}
h1{font-size:20px}h2{font-size:16px;margin-top:28px}article{border:1px solid #ddd;border-radius:8px;
padding:12px 16px;margin:10px 0}article.only{border-style:dashed}.b,button{display:inline-block;
border:1px solid #bbb;border-radius:4px;background:#fff;padding:4px 12px;margin:8px 8px 0 0;
font:inherit;font-weight:600;color:inherit;text-decoration:none;cursor:pointer}form{display:inline}
p{margin:4px 0}small{color:#616061}"""


def _page(app: FastAPI, sim: Simulator) -> None:
    def home(person: str) -> RedirectResponse:
        return RedirectResponse(f"/?person={person}", 303)

    @app.get("/", response_class=HTMLResponse)
    def index(person: str = "ana") -> str:
        who = PEOPLE[person]
        others = " · ".join(f'<a href="/?person={k}">{p.name}</a>' for k, p in PEOPLE.items())
        places = [
            *(("slack", c, f"Slack {name}") for c, name in SLACK_CHANNELS.items()),
            ("slack", f"D{who.slack}", f"Slack, mensajes de Atesta a {who.name}"),
            *(("teams", c, f"Teams, canal {name}") for c, name in TEAMS_CHANNELS.items()),
            ("teams", f"a:{person}", f"Teams, chat de Atesta con {who.name}"),
        ]
        body = "".join(_place(sim, *place, person) for place in places)
        return (
            f"<!doctype html><html lang=es><title>Slack y Teams (simulador)</title>"
            f"<style>{STYLE}</style><h1>Slack y Teams (simulador)</h1>"
            f"<p>Eres <b>{who.name}</b>. Cambiar: {others}</p>{body}</html>"
        )

    @app.post("/add")
    def add(person: Annotated[str, Form()], conversation: Annotated[str, Form()]) -> Response:
        sim.add_teams(person, conversation)
        return home(person)

    @app.post("/press")
    def press(
        person: Annotated[str, Form()], message: Annotated[str, Form()], n: Annotated[int, Form()]
    ) -> Response:
        found = next(m for m in sim.posted if m.id == message)
        action = buttons(found)[n]
        if found.platform == "slack":
            sim.press_slack(found, action, person)
        else:
            sim.press_teams(found, action, person)
        return home(person)


def _place(sim: Simulator, platform: str, conversation: str, name: str, person: str) -> str:
    shown = "".join(_message(m, person) for m in sim.messages(platform, conversation, person))
    add = ""
    if platform == "teams":
        add = _form("/add", "Añadir Atesta aquí", person=person, conversation=conversation)
    shown = shown or "<p><small>Vacío</small></p>"
    return f"<section><h2>{html.escape(name)}</h2>{add}{shown}</section>"


def _form(action: str, label: str, **values: object) -> str:
    fields = "".join(
        f'<input type="hidden" name="{k}" value="{html.escape(str(v))}">' for k, v in values.items()
    )
    button = f"<button>{html.escape(label)}</button>"
    return f'<form method="post" action="{action}">{fields}{button}</form>'


def _message(message: Posted, person: str) -> str:
    only = "<small>Solo tú ves esto</small>" if message.to else ""
    out = []
    for n, b in enumerate(buttons(message)):
        label = b["text"]["text"] if message.platform == "slack" else b["title"]
        if url := b.get("url"):
            link = (
                f'<a class="b" target="_blank" href="{html.escape(url)}">{html.escape(label)}</a>'
            )
            out.append(link)
        else:
            out.append(_form("/press", label, person=person, message=message.id, n=n))
    lines = _shown(message)
    kind = "only" if message.to else ""
    return f'<article class="{kind}">{only}{lines}{"".join(out)}</article>'


def _shown(message: Posted) -> str:
    if message.platform == "slack":
        parts = [b for b in message.body.get("blocks", []) if b["type"] != "actions"]
    else:
        parts = _teams_content(message)["body"]
    first, *rest = [_inline(p) for p in parts]
    return f"<p><b>{first}</b></p>" + "".join(f"<div>{r}</div>" for r in rest)


def _inline(value: Any) -> str:
    """Text and links, in order; a list item or a text run each on its own line where it was."""
    if isinstance(value, list):
        return "".join(_inline(v) for v in value)
    if not isinstance(value, dict):
        return ""
    if isinstance(value.get("text"), str):
        shown = html.escape(value["text"]).replace("\n", "<br>")
        url = value.get("url") or value.get("selectAction", {}).get("url")
        return f'<a href="{html.escape(url)}">{shown}</a>' if url else shown
    if value.get("type") == "rich_text_list":
        return "<ul>" + "".join(f"<li>{_inline(e)}</li>" for e in value["elements"]) + "</ul>"
    return "".join(_inline(value.get(k)) for k in ("text", "elements", "inlines"))


def throwaway_env(origin: str) -> dict[str, str]:
    """Settings for one development session. Nothing here opens anything real."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "atesta-chat-simulator")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    pfx = pkcs12.serialize_key_and_certificates(b"bot", key, certificate, None, NoEncryption())
    return {
        "ATESTA_CHAT_SIMULATOR": origin,
        "ATESTA_CHAT_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
        "ATESTA_SLACK_CLIENT_ID": "simulator",
        "ATESTA_SLACK_CLIENT_SECRET": secrets.token_hex(16),
        "ATESTA_SLACK_SIGNING_SECRET": secrets.token_hex(16),
        "ATESTA_TEAMS_APP_ID": str(uuid.uuid4()),
        "ATESTA_TEAMS_TENANT_ID": str(uuid.uuid4()),
        "ATESTA_TEAMS_CERTIFICATE": base64.b64encode(pfx).decode(),
    }


if __name__ == "__main__":
    if "--env" in sys.argv:
        print("\n".join(f"export {k}='{v}'" for k, v in throwaway_env(ORIGIN).items()))
        sys.exit()
    import uvicorn

    simulator = Simulator(Settings.from_env(), httpx.Client(timeout=15))
    uvicorn.run(create_app(simulator), host="127.0.0.1", port=9100, log_level="warning")
