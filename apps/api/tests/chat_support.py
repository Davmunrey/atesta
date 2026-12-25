"""The simulator of Slack and Teams, wired to the real clients, for the chat tests."""

import base64
import importlib
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx
from atesta_api.modules.notifications.chat_config import ChatConfig, chat_config_from_env
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from test_entra import certificate, pfx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
fake_chat: Any = importlib.import_module("devtools.fake_chat")

SIM = "http://localhost:9100"
WEB = "https://app.example.com"
API = "https://testserver"  # the API's own test client
KEY = rsa.generate_private_key(public_exponent=65537, key_size=3072)
APP_ID = "5c9d1b0a-0000-4000-8000-00000000a7e5"
BOT_TENANT = "5c9d1b0a-0000-4000-8000-0000000007e4"
KEYS = {
    "ATESTA_CHAT_KEY": base64.b64encode(bytes(range(32))).decode(),
    "ATESTA_SLACK_CLIENT_ID": "1.2",
    "ATESTA_SLACK_CLIENT_SECRET": "slack-client-secret",
    "ATESTA_SLACK_SIGNING_SECRET": "slack-signing-secret",
    "ATESTA_TEAMS_APP_ID": APP_ID,
    "ATESTA_TEAMS_TENANT_ID": BOT_TENANT,
    "ATESTA_TEAMS_CERTIFICATE": pfx(KEY, certificate(KEY)),
    "ATESTA_WEB_BASE_URL": WEB,
}
ENV = {**KEYS, "ATESTA_CHAT_SIMULATOR": SIM}


def simulated(api: httpx.Client, env: Mapping[str, str] = ENV) -> tuple[Any, ChatConfig]:
    """ATESTA_ENV has to be a development one: the simulator's address is refused elsewhere."""
    settings = {**env, "ATESTA_CHAT_SIMULATOR": SIM, "ATESTA_CHAT_SIMULATOR_API": API}
    sim = fake_chat.Simulator(fake_chat.Settings.from_env(settings), api)
    http = TestClient(fake_chat.create_app(sim), base_url=SIM)
    config = chat_config_from_env(http, env)
    assert config is not None
    return sim, config


def press(sim: Any, message: Any, label: str, person: str) -> Any:
    """Press the button with that label, as that person."""
    found = [b for b in fake_chat.buttons(message) if label in _label(b)]
    assert len(found) == 1, [_label(b) for b in fake_chat.buttons(message)]
    if message.platform == "slack":
        return sim.press_slack(message, found[0], person)
    return sim.press_teams(message, found[0], person)


def link_in(message: Any) -> str:
    """The sealed value of the message's link to the confirmation page."""
    urls = [b["url"] for b in fake_chat.buttons(message) if "#link=" in b.get("url", "")]
    assert len(urls) == 1 and urls[0].startswith(f"{WEB}/app/chat#link=")
    return str(urls[0].split("#link=", 1)[1])


def _label(button: Mapping[str, Any]) -> str:
    text = button.get("text")
    return str(text["text"] if isinstance(text, dict) else button["title"])
