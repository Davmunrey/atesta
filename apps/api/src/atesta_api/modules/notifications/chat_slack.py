"""Slack: installing, signed requests and posting (chat-notices spec; sources listed there).

The app asks for `chat:write` (direct messages of its own) and `incoming-webhook` (the one channel
the admin picks). Nothing that reads (ADR-020).
"""

import hashlib
import hmac
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx

from atesta_api.modules.notifications.chat_http import (
    ChatOutcome,
    Hosts,
    call,
    json_body,
    retry_after,
)
from atesta_api.platform.devenv import require_dev

SCOPES = ("chat:write", "commands", "incoming-webhook")
STAMP_DIGITS = 12  # seconds since 1970: longer is no date
TOLERANCE_SECONDS = 300
ORIGIN = "https://slack.com"
HOSTS = Hosts(frozenset({"slack.com", "hooks.slack.com"}))
RETURN_PATH = "/app/chat"
# Slack's error codes, from the chat.postMessage and incoming webhook pages.
GONE = frozenset(
    {
        "account_inactive",
        "action_prohibited",
        "channel_is_archived",
        "channel_not_found",
        "invalid_auth",
        "invalid_token",
        "is_archived",
        "missing_scope",
        "no_active_hooks",
        "no_service",
        "no_service_id",
        "no_team",
        "not_authed",
        "not_in_channel",
        "posting_to_general_channel_denied",
        "team_disabled",
        "token_expired",
        "token_revoked",
        "user_not_found",
    }
)
TRANSIENT = frozenset(
    {"fatal_error", "internal_error", "rate_limited", "ratelimited", "request_timeout"}
    | {"service_unavailable", "team_added_to_org", "rollup_error"}
)


class SlackInstallError(Exception):
    """Slack refused the code, or what it answered is not an install Grulla can use."""


class SlackUnavailableError(Exception):
    """Slack did not answer."""


@dataclass(frozen=True, slots=True)
class SlackInstall:
    workspace_id: str
    workspace_name: str
    channel_id: str
    channel_name: str
    webhook_url: str = field(repr=False)
    token: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SlackApp:
    """What only the API needs: installing and checking requests."""

    client_id: str
    client_secret: str = field(repr=False)
    signing_secret: str = field(repr=False)
    return_url: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "SlackApp | None":
        names = ("ATESTA_SLACK_CLIENT_ID", "ATESTA_SLACK_CLIENT_SECRET")
        values = [env.get(n) for n in (*names, "ATESTA_SLACK_SIGNING_SECRET")]
        base = env.get("ATESTA_WEB_BASE_URL", "").rstrip("/")
        if not all(values) or not base:
            return None
        client_id, client_secret, signing_secret = (str(v) for v in values)
        return cls(client_id, client_secret, signing_secret, base + RETURN_PATH)

    def signed(self, headers: Mapping[str, str], body: bytes, now: datetime) -> bool:
        stamp = headers.get("x-slack-request-timestamp", "")
        given = headers.get("x-slack-signature", "")
        if not (stamp.isascii() and stamp.isdigit() and given.isascii()):
            return False
        if len(stamp) > STAMP_DIGITS or abs(now.timestamp() - int(stamp)) > TOLERANCE_SECONDS:
            return False
        base = b"v0:" + stamp.encode() + b":" + body
        expected = "v0=" + hmac.digest(self.signing_secret.encode(), base, hashlib.sha256).hex()
        return hmac.compare_digest(expected, given)


@dataclass(frozen=True, slots=True)
class SlackClient:
    http: httpx.Client
    origin: str = ORIGIN
    hosts: Hosts = HOSTS

    @classmethod
    def from_env(cls, http: httpx.Client, env: Mapping[str, str] = os.environ) -> "SlackClient":
        origin = env.get("ATESTA_CHAT_SIMULATOR")
        if not origin:
            return cls(http)
        require_dev("ATESTA_CHAT_SIMULATOR")
        return cls(http, origin, Hosts(frozenset({urlsplit(origin).netloc}), insecure=True))

    def authorize_url(self, app: SlackApp, state: str) -> str:
        query = {
            "client_id": app.client_id,
            "scope": ",".join(SCOPES),
            "redirect_uri": app.return_url,
            "state": state,
        }
        return f"{self.origin}/oauth/v2/authorize?{urlencode(query)}"

    def install(self, app: SlackApp, code: str) -> SlackInstall:
        form = {
            "client_id": app.client_id,
            "client_secret": app.client_secret,
            "code": code,
            "redirect_uri": app.return_url,
        }
        response = call(
            self.http, self.hosts, "POST", f"{self.origin}/api/oauth.v2.access", form=form
        )
        if response is None or response.status_code >= 500 or response.status_code == 429:
            raise SlackUnavailableError
        body = json_body(response)
        if body.get("ok") is not True or body.get("is_enterprise_install"):
            raise SlackInstallError
        try:
            team, hook = body["team"], body["incoming_webhook"]
            found = SlackInstall(
                workspace_id=str(team["id"]),
                workspace_name=str(team["name"]),
                channel_id=str(hook["channel_id"]),
                channel_name=str(hook["channel"]),
                webhook_url=str(hook["url"]),
                token=str(body["access_token"]),
            )
        except (KeyError, TypeError):
            raise SlackInstallError from None
        if not self.hosts.allows(found.webhook_url):
            raise SlackInstallError
        return found

    def post_to_channel(self, webhook_url: str, message: Mapping[str, Any]) -> ChatOutcome:
        """An incoming webhook answers `ok`, or an error code as plain text."""
        response = call(self.http, self.hosts, "POST", webhook_url, json=message)
        if response is None:
            return ChatOutcome("retry", "no_answer")
        if response.status_code == 200:
            return ChatOutcome("sent")
        return _failed(response, response.text.strip())

    def post_to_person(self, token: str, user_id: str, message: Mapping[str, Any]) -> ChatOutcome:
        response = call(
            self.http,
            self.hosts,
            "POST",
            f"{self.origin}/api/chat.postMessage",
            json={**message, "channel": user_id},
            bearer=token,
        )
        if response is None:
            return ChatOutcome("retry", "no_answer")
        body = json_body(response)
        if response.status_code == 200 and body.get("ok") is True:
            return ChatOutcome("sent")
        return _failed(response, str(body.get("error", "")))

    def show(self, token: str, method: str, body: Mapping[str, Any]) -> bool:
        """Open a form (`views.open`) or write the Home tab (`views.publish`). A form that arrives
        after its three seconds is lost, and the person presses again."""
        url = f"{self.origin}/api/{method}"
        response = call(self.http, self.hosts, "POST", url, json=body, bearer=token)
        return response is not None and json_body(response).get("ok") is True

    def respond(self, response_url: str, message: Mapping[str, Any]) -> bool:
        """Answer a press through the address Slack gave with it; False when it was not taken."""
        if not self.hosts.allows(response_url):
            return False
        response = call(self.http, self.hosts, "POST", response_url, json=message)
        return response is not None and response.status_code == 200


def _failed(response: httpx.Response, code: str) -> ChatOutcome:
    known = code if code in GONE | TRANSIENT else f"http_{response.status_code}"
    wait = retry_after(response)
    if code in GONE or response.status_code in (404, 410):
        return ChatOutcome("gone", known)
    if code in TRANSIENT or response.status_code == 429 or response.status_code >= 500:
        return ChatOutcome("retry", known, wait)
    return ChatOutcome("refused", known)
