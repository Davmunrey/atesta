"""A linked person in Slack (chat-desk spec, issue 670): `/atesta`, the Home tab, the forms and
"Registrar un incidente" on a message.

Slack sends what a person typed after the command, or the one message they chose, and nothing else.
Its text becomes a title to correct and is not kept unless they send the form.
"""

import logging
import time
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session

from atesta_api.modules.notifications.chat import workspace_token
from atesta_api.modules.notifications.chat_config import ChatConfig
from atesta_api.modules.notifications.chat_desk import (
    INCIDENT,
    PANEL,
    SAVES,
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
    slack_errors,
    slack_home,
    slack_home_said,
    slack_modal,
    slack_panel_message,
    slack_said,
    slack_values,
    slack_words,
)
from atesta_api.modules.notifications.chat_http import mapping
from atesta_api.modules.notifications.chat_links import ChatLink, seal_link, tidy
from atesta_api.modules.notifications.chat_text import slack_private
from atesta_api.modules.notifications.models import ChatDestination
from atesta_api.modules.notifications.texts import text
from atesta_api.platform.i18n import Locale

logger = logging.getLogger(__name__)

FORGET_WAITS = (0, 2, 10)  # seconds before each try to empty a Home tab
INCIDENT_WORDS = ("incidente", "incident")


def slack_link_button(
    config: ChatConfig,
    payload: Mapping[str, Any],
    locale: Locale,
    *,
    now: datetime,
    organization_id: str | None = None,
) -> tuple[str, str]:
    """The button that opens Atesta to link this account."""
    user, team = mapping(payload.get("user")), mapping(payload.get("team"))
    account = str(user.get("id", ""))
    link = ChatLink(
        platform="slack",
        scope="person",
        workspace_id=str(team.get("id", "")),
        workspace_name=tidy(team.get("domain"), "Slack"),
        label=tidy(user.get("name") or user.get("username"), account),
        external_user_id=account,
        organization_id=organization_id,
    )
    return text(locale, "chat.link_button"), seal_link(config, link, now=now)


def _run(
    session: Session, payload: Mapping[str, Any], ask: Ask, now: datetime
) -> tuple[Reply, ChatDestination | None]:
    team = str(mapping(payload.get("team")).get("id", ""))
    user = str(mapping(payload.get("user")).get("id", ""))
    return run(session, Account("slack", team, user), ask, now=now)


def _message(
    config: ChatConfig, reply: Reply, payload: Mapping[str, Any], now: datetime
) -> dict[str, Any]:
    """An answer only this person sees, wherever they are."""
    if isinstance(reply, Panel):
        return slack_panel_message(reply, config.web_base_url)
    if isinstance(reply, Refused):
        return slack_private(reply.line)
    org = reply.organization_id if isinstance(reply, Unlinked) else None
    button = slack_link_button(config, payload, "es", now=now, organization_id=org)
    return slack_private(text("es", "desk.link_first"), button)


def _show(
    session: Session,
    config: ChatConfig,
    link: ChatDestination | None,
    tasks: BackgroundTasks,
    method: str,
    body: dict[str, Any],
) -> None:
    """With the workspace's own token, kept by a channel of the same organization."""
    token = workspace_token(session, config, link) if link is not None else None
    if token is not None:
        tasks.add_task(config.slack.show, token, method, body)


def slack_command(
    session: Session,
    config: ChatConfig,
    form: Mapping[str, str],
    tasks: BackgroundTasks,
    *,
    now: datetime,
) -> dict[str, Any] | None:
    """None when the answer is a form that opens by itself."""
    payload = {
        "team": {"id": form.get("team_id", ""), "domain": form.get("team_domain")},
        "user": {"id": form.get("user_id", ""), "username": form.get("user_name")},
    }
    typed = form.get("text", "").strip().casefold()
    ask = Ask(INCIDENT if typed.startswith(INCIDENT_WORDS) else PANEL)
    reply, link = _run(session, payload, ask, now)
    if not isinstance(reply, Form):
        return _message(config, reply, payload, now)
    body = {"trigger_id": form.get("trigger_id", ""), "view": slack_modal(reply)}
    _show(session, config, link, tasks, "views.open", body)
    return None


def slack_home_opened(
    session: Session,
    config: ChatConfig,
    payload: Mapping[str, Any],
    tasks: BackgroundTasks,
    *,
    now: datetime,
) -> None:
    event = mapping(payload.get("event"))
    if event.get("type") != "app_home_opened" or event.get("tab") != "home":
        return
    who = {"team": {"id": payload.get("team_id")}, "user": {"id": event.get("user")}}
    _home(session, config, who, "", tasks, now)


def _home(
    session: Session,
    config: ChatConfig,
    payload: Mapping[str, Any],
    org: str,
    tasks: BackgroundTasks,
    now: datetime,
) -> None:
    """Who never linked has an empty tab: without an organization there is no token to write it.
    Who no longer has access sees that, never what the tab said before."""
    reply, link = _run(session, payload, Ask(PANEL, org), now)
    if link is not None:
        _publish(session, config, link, reply, tasks)


def _publish(
    session: Session,
    config: ChatConfig,
    link: ChatDestination,
    reply: Reply,
    tasks: BackgroundTasks,
) -> None:
    user = link.external_user_id
    if isinstance(reply, Panel):
        view = slack_home(reply, config.web_base_url)
    else:
        view = slack_home_said(_line(reply))
    _show(session, config, link, tasks, "views.publish", {"user_id": user, "view": view})


def slack_interaction(
    session: Session,
    config: ChatConfig,
    payload: Mapping[str, Any],
    tasks: BackgroundTasks,
    *,
    now: datetime,
) -> dict[str, Any]:
    """Everything but "Enterado". A press on a link needs no answer."""
    kind = payload.get("type")
    if kind == "view_submission":
        return _submitted(session, config, payload, tasks, now)
    if kind in ("message_action", "shortcut") and payload.get("callback_id") == INCIDENT:
        chosen = slack_words(mapping(payload.get("message")).get("text"))
        _open(session, config, payload, Ask(INCIDENT, values={"title": chosen}), tasks, now)
    elif kind == "block_actions":
        actions = payload.get("actions")
        pressed = mapping(actions[0] if isinstance(actions, list) and actions else None)
        if pressed.get("action_id") in VERBS - set(SAVES.values()):
            ask = Ask(str(pressed["action_id"]), str(pressed.get("value", "")))
            _open(session, config, payload, ask, tasks, now)
    return {}


def _open(  # noqa: PLR0913 - one press: what it asks and what answers it
    session: Session,
    config: ChatConfig,
    payload: Mapping[str, Any],
    ask: Ask,
    tasks: BackgroundTasks,
    now: datetime,
) -> None:
    reply, link = _run(session, payload, ask, now)
    answer_to = str(payload.get("response_url") or "")
    if isinstance(reply, Panel) and link is not None and not answer_to:
        _publish(session, config, link, reply, tasks)  # another organization, in the Home tab
    elif isinstance(reply, Form) or (link is not None and not answer_to):
        view = slack_modal(reply) if isinstance(reply, Form) else _said(reply)
        body = {"trigger_id": str(payload.get("trigger_id", "")), "view": view}
        _show(session, config, link, tasks, "views.open", body)
    elif answer_to:
        tasks.add_task(config.slack.respond, answer_to, _message(config, reply, payload, now))


def _line(reply: Reply) -> str:
    return reply.line if isinstance(reply, Refused) else text("es", "desk.no_access")


def _said(reply: Reply) -> dict[str, Any]:
    return slack_said(reply.locale if isinstance(reply, Refused) else "es", _line(reply))


def slack_forget(
    session: Session, config: ChatConfig, people: Sequence[ChatDestination], tasks: BackgroundTasks
) -> None:
    """Empty the Home tab of whoever is about to be unlinked: later there is no token for it."""
    for person in people:
        if person.platform != "slack" or person.scope != "person":
            continue
        token = workspace_token(session, config, person)
        if token is not None:
            view = slack_home_said(_line(Unlinked()))
            body = {"user_id": person.external_user_id, "view": view}
            tasks.add_task(_empty, config, token, body)


def _empty(config: ChatConfig, token: str, body: dict[str, Any]) -> None:
    """Tried again: what stays on the tab can be read by somebody who no longer has access."""
    for wait in FORGET_WAITS:
        time.sleep(wait)
        if config.slack.show(token, "views.publish", body):
            return
    logger.warning("a Slack Home tab could not be emptied after its account was unlinked")


def _submitted(
    session: Session,
    config: ChatConfig,
    payload: Mapping[str, Any],
    tasks: BackgroundTasks,
    now: datetime,
) -> dict[str, Any]:
    view = mapping(payload.get("view"))
    verb = str(view.get("callback_id", ""))
    if verb not in SAVES.values():
        return {}
    ask = Ask(
        verb, str(view.get("private_metadata", "")), str(view.get("id", "")), slack_values(view)
    )
    reply, link = _run(session, payload, ask, now)
    if isinstance(reply, Form):
        return {"response_action": "errors", "errors": slack_errors(reply)}
    if isinstance(reply, Panel) and link is not None:
        _publish(session, config, link, reply, tasks)
        said = slack_said(reply.locale, reply.done or "")
        return {"response_action": "update", "view": said}
    return {"response_action": "update", "view": _said(reply)}
