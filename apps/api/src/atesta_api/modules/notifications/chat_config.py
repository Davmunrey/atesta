"""What a process needs to speak with Slack and Teams (chat-notices spec, Keys).

Without ATESTA_CHAT_KEY both are off. Slack installs need its three settings, which only the API
has; Slack's own credentials for sending are stored sealed. Teams needs the bot's certificate in
the API, to answer a press, and in the worker, to post.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

import httpx

from atesta_api.modules.notifications.chat_seal import ChatSeal
from atesta_api.modules.notifications.chat_slack import SlackApp, SlackClient
from atesta_api.modules.notifications.chat_teams import TeamsClient


@dataclass(frozen=True, slots=True)
class ChatConfig:
    seal: ChatSeal = field(repr=False)
    web_base_url: str
    slack: SlackClient
    slack_app: SlackApp | None = None
    teams: TeamsClient | None = None
    teams_install_url: str | None = None  # the app's page in Microsoft's store, once published


_config: ChatConfig | None = None


def chat_config_from_env(
    http: httpx.Client, env: Mapping[str, str] = os.environ
) -> ChatConfig | None:
    seal, base = ChatSeal.from_env(env), env.get("ATESTA_WEB_BASE_URL", "").rstrip("/")
    if seal is None or not base:
        return None
    return ChatConfig(
        seal=seal,
        web_base_url=base,
        slack=SlackClient.from_env(http, env),
        slack_app=SlackApp.from_env(env),
        teams=TeamsClient.from_env(http, env),
        teams_install_url=env.get("ATESTA_TEAMS_INSTALL_URL") or None,
    )


def set_chat_config(config: ChatConfig | None) -> None:
    global _config  # noqa: PLW0603 - one process-wide setting, set at start-up
    _config = config


def chat_config() -> ChatConfig | None:
    return _config
