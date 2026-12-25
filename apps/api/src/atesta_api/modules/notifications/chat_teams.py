"""Microsoft Teams: the Bot Connector's tokens, both ways, and posting (chat-notices spec).

The bot holds no Microsoft Graph permission. It proves who it is with a certificate (#363), in the
tenant of its own registration. A request from Teams is accepted only as "Authenticate requests from
the Bot Connector service to your bot" says (read 2026-12-24).
"""

import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
import jwt

from atesta_api.modules.notifications.chat_http import (
    ChatOutcome,
    Hosts,
    call,
    json_body,
    retry_after,
)
from atesta_api.platform.devenv import require_dev
from atesta_api.platform.entra_certificate import (
    ASSERTION_TYPE,
    AppCertificate,
    CertificateExpiredError,
)

LOGIN = "https://login.microsoftonline.com"
KEYS_DOCUMENT = "https://login.botframework.com/v1/.well-known/openidconfiguration"
ISSUER = "https://api.botframework.com"
SCOPE = "https://api.botframework.com/.default"
CHANNEL = "msteams"
LOGIN_HOSTS = Hosts(frozenset({"login.microsoftonline.com", "login.botframework.com"}))
# trafficmanager.net is open to anyone, so the whole name is listed, never the suffix.
SERVICE_HOSTS = Hosts(frozenset({"smba.trafficmanager.net", "smba.infra.gcc.teams.microsoft.com"}))
LEEWAY_SECONDS = 300
KEYS_SECONDS = 86400  # Microsoft: refresh at least once every 24 hours
REFETCH_SECONDS = 300  # an unknown key asks again, at most this often
RETRY_SECONDS = 10
RETRIED = frozenset({401, 408, 412, 429, 500, 502, 503, 504})  # 401 is this bot's own credential
_CERTIFICATE = "ATESTA_TEAMS_CERTIFICATE"
_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class TeamsRequestError(Exception):
    """The request does not come from Teams for this bot."""


class TeamsUnavailableError(Exception):
    """Microsoft's keys or its sign-in could not be reached."""


@dataclass(frozen=True, slots=True)
class TeamsApp:
    app_id: str
    tenant_id: str  # where the bot is registered, not a customer's
    certificate: AppCertificate = field(repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "TeamsApp | None":
        app_id, tenant = env.get("ATESTA_TEAMS_APP_ID"), env.get("ATESTA_TEAMS_TENANT_ID")
        pfx = env.get(_CERTIFICATE)
        if not (app_id and tenant and pfx):
            return None
        if not (_GUID.fullmatch(app_id) and _GUID.fullmatch(tenant)):
            raise ValueError("ATESTA_TEAMS_APP_ID and ATESTA_TEAMS_TENANT_ID are lowercase GUIDs")
        return cls(app_id, tenant, AppCertificate.from_pfx_base64(pfx, _CERTIFICATE))


@dataclass(frozen=True, slots=True)
class _Key:
    key: Any
    endorsements: frozenset[str]


class TeamsClient:
    def __init__(  # noqa: PLR0913 - the addresses exist for the simulator, the clocks for tests
        self,
        app: TeamsApp,
        http: httpx.Client,
        *,
        login: str = LOGIN,
        keys_document: str = KEYS_DOCUMENT,
        login_hosts: Hosts = LOGIN_HOSTS,
        service_hosts: Hosts = SERVICE_HOSTS,
        now: Callable[[], float] = time.time,
    ) -> None:
        self.app = app
        self._http = http
        self._login = login
        self._keys_document = keys_document
        self._login_hosts = login_hosts
        self.service_hosts = service_hosts
        self._now = now
        self._lock = threading.Lock()
        self._token: tuple[str, float] | None = None
        self._keys: dict[str, _Key] = {}
        self._fetched_at = self._failed_at = float("-inf")

    @classmethod
    def from_env(
        cls, http: httpx.Client, env: Mapping[str, str] = os.environ
    ) -> "TeamsClient | None":
        app = TeamsApp.from_env(env)
        if app is None:
            return None
        origin = env.get("ATESTA_CHAT_SIMULATOR")
        if not origin:
            return cls(app, http)
        require_dev("ATESTA_CHAT_SIMULATOR")
        hosts = Hosts(frozenset({urlsplit(origin).netloc}), insecure=True)
        document = f"{origin}/v1/.well-known/openidconfiguration"
        return cls(
            app,
            http,
            login=origin,
            keys_document=document,
            login_hosts=hosts,
            service_hosts=hosts,
        )

    # --- requests from Teams -------------------------------------------------------------------

    def verify(self, authorization: str | None, activity: Mapping[str, Any]) -> None:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or activity.get("channelId") != CHANNEL:
            raise TeamsRequestError
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256":
                raise TeamsRequestError
            found = self._key(str(header.get("kid", "")))
            claims: dict[str, Any] = jwt.decode(
                token,
                found.key,
                algorithms=["RS256"],
                audience=self.app.app_id,
                issuer=ISSUER,
                leeway=LEEWAY_SECONDS,
                options={"require": ["exp", "iss", "aud"]},
            )
        except jwt.PyJWTError:
            raise TeamsRequestError from None
        service = activity.get("serviceUrl")
        claimed = claims.get("serviceurl", claims.get("serviceUrl"))
        if not isinstance(service, str) or claimed != service or CHANNEL not in found.endorsements:
            raise TeamsRequestError
        if not self.service_hosts.allows(service):
            raise TeamsRequestError

    def _key(self, kid: str) -> _Key:
        with self._lock:
            age = self._now() - self._fetched_at
            if kid in self._keys and age < KEYS_SECONDS:
                return self._keys[kid]
            if kid not in self._keys and age < REFETCH_SECONDS:
                raise TeamsRequestError
            if self._now() - self._failed_at < RETRY_SECONDS:
                raise TeamsUnavailableError  # requests anybody can send do not each call Microsoft
            try:
                self._keys = self._fetch_keys()
            except TeamsUnavailableError:
                self._failed_at = self._now()
                raise
            self._fetched_at = self._now()
            if kid not in self._keys:
                raise TeamsRequestError
            return self._keys[kid]

    def _fetch_keys(self) -> dict[str, _Key]:
        try:
            document = call(self._http, self._login_hosts, "GET", self._keys_document)
            address = str(json_body(document)["jwks_uri"]) if document is not None else ""
            answer = call(self._http, self._login_hosts, "GET", address)
            if answer is None or answer.status_code != 200:
                raise TeamsUnavailableError
            return {
                str(k["kid"]): _Key(jwt.PyJWK(k).key, frozenset(k.get("endorsements", ())))
                for k in json_body(answer)["keys"]
                if k.get("kty") == "RSA"
            }
        except (KeyError, TypeError, ValueError, jwt.PyJWTError):
            raise TeamsUnavailableError from None

    # --- requests to Teams ---------------------------------------------------------------------

    def _bearer(self) -> str:
        with self._lock:
            if self._token is not None and self._now() < self._token[1]:
                return self._token[0]
            endpoint = f"{self._login}/{self.app.tenant_id}/oauth2/v2.0/token"
            try:
                assertion = self.app.certificate.assertion(
                    client_id=self.app.app_id, audience=endpoint, now=self._now()
                )
            except CertificateExpiredError:
                raise TeamsUnavailableError from None
            form = {
                "grant_type": "client_credentials",
                "client_id": self.app.app_id,
                "client_assertion_type": ASSERTION_TYPE,
                "client_assertion": assertion,
                "scope": SCOPE,
            }
            response = call(self._http, self._login_hosts, "POST", endpoint, form=form)
            body = json_body(response) if response is not None else {}
            if response is None or response.status_code != 200 or "access_token" not in body:
                raise TeamsUnavailableError
            lifetime = int(body.get("expires_in", 0))
            self._token = (str(body["access_token"]), self._now() + max(0, lifetime - 300))
            return self._token[0]

    def _send(
        self, method: str, service_url: str, path: str, body: Mapping[str, Any]
    ) -> httpx.Response | ChatOutcome:
        try:
            token = self._bearer()
        except TeamsUnavailableError:
            return ChatOutcome("retry", "sign_in")
        url = f"{service_url.rstrip('/')}/v3/conversations{path}"
        response = call(self._http, self.service_hosts, method, url, json=body, bearer=token)
        if response is None:
            return ChatOutcome("retry", "no_answer")
        if 200 <= response.status_code < 300:
            return response
        code = f"http_{response.status_code}"
        if response.status_code in RETRIED:
            if response.status_code == 401:
                with self._lock:
                    self._token = None
            return ChatOutcome("retry", code, retry_after(response))
        # 403: blocked, uninstalled or not installed there. 404: the conversation is no longer.
        return ChatOutcome("gone" if response.status_code in (403, 404) else "refused", code)

    def post(
        self, service_url: str, conversation_id: str, activity: Mapping[str, Any]
    ) -> ChatOutcome:
        path = f"/{quote(conversation_id, safe='')}/activities"
        answer = self._send("POST", service_url, path, activity)
        return answer if isinstance(answer, ChatOutcome) else ChatOutcome("sent")

    def update(
        self, service_url: str, conversation_id: str, activity_id: str, activity: Mapping[str, Any]
    ) -> None:
        path = f"/{quote(conversation_id, safe='')}/activities/{quote(activity_id, safe='')}"
        self._send("PUT", service_url, path, {**activity, "id": activity_id})

    def open_chat(self, service_url: str, tenant_id: str, user_id: str) -> ChatOutcome:
        """The one-to-one conversation with a person, by the id Teams gave this bot for them."""
        body = {
            "bot": {"id": f"28:{self.app.app_id}"},
            "members": [{"id": user_id}],
            "tenantId": tenant_id,
            "channelData": {"tenant": {"id": tenant_id}},
            "isGroup": False,
        }
        answer = self._send("POST", service_url, "", body)
        if isinstance(answer, ChatOutcome):
            return answer
        found = json_body(answer).get("id")
        if not isinstance(found, str) or not found:
            return ChatOutcome("retry", "no_conversation")
        return ChatOutcome("sent", conversation_id=found)
