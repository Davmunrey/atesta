"""A linked person in Microsoft Teams (chat-desk spec, issue 670).

In the personal chat, whatever they write is answered with their panel: the text is not read beyond
finding the word that asks for the incident form, and it is never kept. In a channel the bot only
receives what mentions it, and answers without anybody's data. "Registrar un incidente" on a message
brings that one message, which becomes a title to correct.
"""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from atesta_api.modules.notifications.chat_config import ChatConfig
from atesta_api.modules.notifications.chat_desk import (
    INCIDENT,
    INCIDENT_SAVE,
    PANEL,
    VERBS,
    Account,
    Ask,
    Form,
    Panel,
    Refused,
    Reply,
    Unlinked,
    run,
)
from atesta_api.modules.notifications.chat_forms import (
    plain_words,
    teams_form,
    teams_panel,
    teams_values,
)
from atesta_api.modules.notifications.chat_http import mapping
from atesta_api.modules.notifications.chat_links import ChatLink, seal_link, tidy
from atesta_api.modules.notifications.chat_teams import TeamsClient
from atesta_api.modules.notifications.chat_text import CARD, teams_activity, teams_private
from atesta_api.modules.notifications.texts import text
from atesta_api.platform.i18n import Locale

FETCH, SUBMIT = "composeExtension/fetchTask", "composeExtension/submitAction"
MESSAGE_ACTIONS = frozenset({FETCH, SUBMIT})
INCIDENT_WORDS = ("incidente", "incident")


def locale_of(activity: Mapping[str, Any]) -> Locale:
    return "en" if str(activity.get("locale", "")).lower().startswith("en") else "es"


def conversation_of(activity: Mapping[str, Any]) -> tuple[str, bool]:
    """Its id without the message it was pressed in, and whether it is one person's chat."""
    found = mapping(activity.get("conversation"))
    return str(found.get("id", "")).split(";", 1)[0], found.get("conversationType") == "personal"


def teams_person(activity: Mapping[str, Any]) -> ChatLink | None:
    """Who sent it, by their object id in the customer's directory."""
    sender = mapping(activity.get("from"))
    conversation, personal = conversation_of(activity)
    # An action on a message names the chat of that message, which may be with somebody else.
    with_bot = not str(activity.get("name", "")).startswith("composeExtension/")
    tenant = mapping(mapping(activity.get("channelData")).get("tenant")).get("id")
    account = str(sender.get("aadObjectId", ""))
    if not (tenant and account):
        return None
    return ChatLink(
        platform="teams",
        scope="person",
        workspace_id=str(tenant),
        workspace_name="Microsoft Teams",
        label=tidy(sender.get("name"), account),
        conversation_id=conversation if personal and with_bot else None,
        external_user_id=account,
        external_address=str(sender.get("id", "")),
        service_url=str(activity["serviceUrl"]),
    )


def _ask(session: Session, person: ChatLink, ask: Ask, now: datetime) -> Reply:
    account = Account("teams", person.workspace_id, str(person.external_user_id))
    return run(session, account, ask, now=now)[0]


def _card(
    config: ChatConfig,
    reply: Reply,
    person: ChatLink,
    locale: Locale,
    now: datetime,
    *,
    dialog: bool = False,
) -> dict[str, Any]:
    if isinstance(reply, Unlinked):
        link = replace(person, organization_id=reply.organization_id)
        button = (text(locale, "chat.link_button"), seal_link(config, link, now=now))
        return teams_private(text(locale, "desk.link_first"), button)
    if isinstance(reply, Refused):
        return teams_private(reply.line)
    if isinstance(reply, Panel):
        return teams_panel(reply, config.web_base_url)
    return teams_form(reply, dialog=dialog)


def teams_desk_press(
    session: Session,
    config: ChatConfig,
    activity: Mapping[str, Any],
    person: ChatLink,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """The card that answers one of the desk's buttons, shown to who pressed it; None for others."""
    action = mapping(mapping(activity.get("value")).get("action"))
    verb, data = str(action.get("verb", "")), mapping(action.get("data"))
    if verb not in VERBS:
        return None
    ask = Ask(verb, str(data.get("org", "")), str(data.get("key", "")), teams_values(data))
    return _card(config, _ask(session, person, ask, now), person, locale_of(activity), now)


def teams_message(
    session: Session,
    config: ChatConfig,
    teams: TeamsClient,
    activity: Mapping[str, Any],
    tasks: BackgroundTasks,
    *,
    now: datetime,
) -> None:
    conversation, personal = conversation_of(activity)
    person, locale = teams_person(activity), locale_of(activity)
    if person is None or not conversation:
        return
    if personal:
        written = plain_words(activity.get("text")).casefold()
        verb = INCIDENT if any(w in written for w in INCIDENT_WORDS) else PANEL
        card = _card(config, _ask(session, person, Ask(verb), now), person, locale, now)
    else:
        card = teams_private(text(locale, "desk.write_me"))
    message = teams_activity(card, "Atesta")
    tasks.add_task(teams.post, str(activity["serviceUrl"]), conversation, message)


def teams_message_action(
    session: Session, config: ChatConfig, activity: Mapping[str, Any], *, now: datetime
) -> dict[str, Any]:
    """The dialog of "Registrar un incidente" on a message, and what it sends."""
    value, locale = mapping(activity.get("value")), locale_of(activity)
    person = teams_person(activity)
    if person is None:
        return {"task": {"type": "message", "value": text(locale, "desk.no_access")}}
    if activity.get("name") == SUBMIT:
        data = mapping(value.get("data"))
        ask = Ask(
            INCIDENT_SAVE, str(data.get("org", "")), str(data.get("key", "")), teams_values(data)
        )
    else:
        chosen = mapping(mapping(value.get("messagePayload")).get("body")).get("content")
        ask = Ask(INCIDENT, values={"title": plain_words(chosen)})
    reply = _ask(session, person, ask, now)
    if isinstance(reply, Panel) and reply.done is not None:
        return {"task": {"type": "message", "value": reply.done}}
    title = reply.title if isinstance(reply, Form) else "Atesta"
    card = _card(config, reply, person, locale, now, dialog=True)
    shown = {
        "title": title,
        "height": "medium",
        "width": "medium",
        "card": {"contentType": CARD, "content": card},
    }
    return {"task": {"type": "continue", "value": shown}}
