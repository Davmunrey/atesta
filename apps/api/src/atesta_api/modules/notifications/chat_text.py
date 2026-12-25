"""What a chat message says, and how each platform writes it (chat-notices spec).

Titles, dates and links, as in an email. Customer text is escaped for Slack and written as plain
text runs in Teams, so it cannot mention anybody, add a link or change the format. An incident's
title is never written in a channel.
"""

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from atesta_api.modules.identity.api import OrganizationProfile
from atesta_api.modules.notifications.clocks import IncidentClocks
from atesta_api.modules.notifications.digest import DueItem, WeeklyFacts, item_line, weekly_lines
from atesta_api.modules.notifications.texts import day, text, when
from atesta_api.platform.i18n import Locale

SHOWN = 10  # items in one message; the rest are counted
LINE = 300  # characters of one line; Slack allows 3,000 in a section
ACK_ACTION = "atesta_ack"
OPEN_ACTION = "atesta_open"
CONNECT_VERB = "atesta_connect"
ASSIGN_ACTION = "atesta_assign"
ACK_BLOCK = "atesta_acknowledged"
CARD = "application/vnd.microsoft.card.adaptive"


@dataclass(frozen=True, slots=True)
class Line:
    text: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class ChatNotice:
    title: str
    lines: tuple[Line, ...]
    path: str  # where the main button leads
    locale: Locale
    more: int = 0


@dataclass(frozen=True, slots=True)
class AssignedMeasure:
    title_es: str
    title_en: str | None
    due_on: date | None
    path: str


def due_notice(
    items: Sequence[DueItem], profile: OrganizationProfile, org: uuid.UUID
) -> ChatNotice | None:
    if not items:
        return None
    ordered = sorted(items, key=lambda i: (i.due_on, i.kind, i.title_es))
    return ChatNotice(
        title=text(profile.locale, "chat.due", org=profile.name, count=str(len(ordered))),
        lines=tuple(Line(item_line(i, profile.locale), i.path) for i in ordered[:SHOWN]),
        more=max(0, len(ordered) - SHOWN),
        path=f"/app/my-work?org={org}",
        locale=profile.locale,
    )


def clock_notice(
    incident: IncidentClocks,
    notices: Collection[tuple[str, str]],
    profile: OrganizationProfile,
    org: uuid.UUID,
    *,
    named: bool,
) -> ChatNotice | None:
    """`notices` are (clock, milestone). `named`: with the incident's title, for one linked person
    and never for a channel."""
    locale = profile.locale
    told = sorted(
        (c.timing.due_at, c.timing.ref, milestone, c)
        for c in incident.clocks
        for ref, milestone in notices
        if c.timing.ref == ref and c.timing.due_at is not None
    )
    if not told:
        return None
    lines = []
    for due_at, _, milestone, clock in told:
        line = text(
            locale,
            "incident_clock.clock",
            clock=clock.title_en if locale == "en" and clock.title_en else clock.title_es,
            framework=clock.framework_name,
            due=when(due_at, locale),
        )
        if milestone != "start":  # the title already says that they are running
            line = f"{line} {text(locale, f'incident_clock.{milestone}')}"
        lines.append(Line(line))
    if named:
        about = text(locale, "incident_clock.incident", org=profile.name, title=incident.title)
        lines.insert(0, Line(about))
    return ChatNotice(
        title=text(locale, "chat.clock", org=profile.name),
        lines=tuple(lines[:SHOWN]),
        more=max(0, len(lines) - SHOWN),
        path=f"/app/incident?org={org}&id={incident.incident_id}",
        locale=locale,
    )


def assigned_notice(
    measures: Sequence[AssignedMeasure], profile: OrganizationProfile, org: uuid.UUID
) -> ChatNotice | None:
    if not measures:
        return None
    locale = profile.locale

    def line(m: AssignedMeasure) -> Line:
        title = m.title_en if locale == "en" and m.title_en else m.title_es
        if m.due_on is None:
            return Line(title, m.path)
        due = day(m.due_on, locale)
        return Line(text(locale, "chat.assigned_line", title=title, date=due), m.path)

    return ChatNotice(
        title=text(locale, "chat.assigned", org=profile.name, count=str(len(measures))),
        lines=tuple(line(m) for m in measures[:SHOWN]),
        more=max(0, len(measures) - SHOWN),
        path=f"/app/my-work?org={org}",
        locale=locale,
    )


def weekly_notice(facts: WeeklyFacts, profile: OrganizationProfile, org: uuid.UUID) -> ChatNotice:
    lines = weekly_lines(facts, profile.locale)
    return ChatNotice(
        title=text(profile.locale, "chat.weekly", org=profile.name),
        lines=tuple(Line(line.removeprefix("- ")) for line in lines),
        path=f"/app/org?org={org}",
        locale=profile.locale,
    )


def sample_notice(profile: OrganizationProfile, org: uuid.UUID, *, channel: bool) -> ChatNotice:
    page = "integrations" if channel else "notifications"
    return ChatNotice(
        title=text(profile.locale, "chat.test", org=profile.name),
        lines=(Line(text(profile.locale, "chat.test_body")),),
        path=f"/app/{page}?org={org}",
        locale=profile.locale,
    )


def _cut(value: str, limit: int = LINE) -> str:
    flat = " ".join(value.split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def _more(notice: ChatNotice) -> str | None:
    return text(notice.locale, "chat.more", count=str(notice.more)) if notice.more else None


def acknowledged_line(locale: Locale, names: Sequence[str]) -> str:
    return _cut(text(locale, "chat.acknowledged", names=", ".join(names)), 1000)


# --- Slack: Block Kit ------------------------------------------------------------------------


def slack_escape(value: str) -> str:
    """The three characters Slack gives a meaning to; escaped, no mention or link can start."""
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _plain(value: str) -> dict[str, Any]:
    return {"type": "plain_text", "text": value, "emoji": False}


def _rich(value: str, url: str | None = None) -> dict[str, Any]:
    """Rich text elements are literal: `*`, `_` and `<` in a title stay as typed."""
    if url is None:
        return {"type": "text", "text": value}
    return {"type": "link", "url": url, "text": value}


def slack_message(
    notice: ChatNotice, base_url: str, ack: str | None, assign: uuid.UUID | None = None
) -> dict[str, Any]:
    sections = [
        {
            "type": "rich_text_section",
            "elements": [_rich(_cut(n.text), base_url + n.path if n.path else None)],
        }
        for n in notice.lines
    ]
    if len(sections) > 1 and notice.lines[0].path:
        body: list[dict[str, Any]] = [
            {"type": "rich_text_list", "style": "bullet", "elements": sections}
        ]
    else:
        body = [
            {"type": "rich_text_section", "elements": [*s["elements"], _rich("\n")]}
            for s in sections
        ]
    if more := _more(notice):
        body.append({"type": "rich_text_section", "elements": [_rich(more)]})
    buttons: list[dict[str, Any]] = [
        {
            "type": "button",
            "action_id": OPEN_ACTION,
            "text": _plain(text(notice.locale, "chat.open")),
            "url": base_url + notice.path,
        }
    ]
    if assign is not None:
        buttons.append(
            {
                "type": "button",
                "action_id": ASSIGN_ACTION,
                "text": _plain(text(notice.locale, "desk.assign")),
                "value": str(assign),
            }
        )
    if ack is not None:
        buttons.append(
            {
                "type": "button",
                "action_id": ACK_ACTION,
                "text": _plain(text(notice.locale, "chat.ack")),
                "value": ack,
            }
        )
    lines = "\n".join(slack_escape(_cut(n.text)) for n in notice.lines)
    return {
        "text": f"{slack_escape(_cut(notice.title, 150))}\n{lines}",  # screen readers
        "blocks": [
            {"type": "header", "text": _plain(_cut(notice.title, 150))},
            {"type": "rich_text", "elements": body},
            {"type": "actions", "elements": buttons},
        ],
        "unfurl_links": False,
        "unfurl_media": False,
    }


def slack_acknowledged(blocks: Sequence[dict[str, Any]], line: str) -> list[dict[str, Any]]:
    """The message as Slack sent it back, with who acknowledged it in its own block."""
    kept = [b for b in blocks if b.get("block_id") != ACK_BLOCK]
    return [*kept, {"type": "context", "block_id": ACK_BLOCK, "elements": [_plain(line)]}]


def slack_private(line: str, button: tuple[str, str] | None = None) -> dict[str, Any]:
    """An answer only the person who pressed sees."""
    blocks: list[dict[str, Any]] = [{"type": "section", "text": _plain(line)}]
    if button is not None:
        label, url = button
        element = {"type": "button", "action_id": OPEN_ACTION, "text": _plain(label), "url": url}
        blocks.append({"type": "actions", "elements": [element]})
    return {
        "response_type": "ephemeral",
        "replace_original": False,
        "text": slack_escape(line),
        "blocks": blocks,
    }


# --- Teams: Adaptive Cards ----------------------------------------------------------------------

type Tone = Literal["Default", "Good"]


def _run(value: str, url: str | None = None, *, tone: Tone = "Default") -> dict[str, Any]:
    """A RichTextBlock is plain text: Markdown in a title is shown as typed."""
    run: dict[str, Any] = {"type": "TextRun", "text": value}
    if url is not None:
        run["selectAction"] = {"type": "Action.OpenUrl", "url": url}
        run["color"] = "Accent"
    elif tone != "Default":
        run["color"] = tone
    return {"type": "RichTextBlock", "inlines": [run]}


def _title(value: str) -> dict[str, Any]:
    run = {"type": "TextRun", "text": value, "weight": "Bolder", "size": "Medium"}
    return {"type": "RichTextBlock", "inlines": [run]}


def _card(body: list[dict[str, Any]], actions: list[dict[str, Any]]) -> dict[str, Any]:
    card: dict[str, Any] = {
        "type": "AdaptiveCard",
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "version": "1.4",  # the first with Action.Execute
        "body": body,
    }
    if actions:
        card["actions"] = actions
    return card


def teams_card(notice: ChatNotice, base_url: str) -> dict[str, Any]:
    """The card without its "Enterado" button, whose value has to hold the card itself."""
    body = [_title(_cut(notice.title, 150))]
    body += [_run(_cut(n.text), base_url + n.path if n.path else None) for n in notice.lines]
    if more := _more(notice):
        body.append(_run(more))
    opens = {
        "type": "Action.OpenUrl",
        "title": text(notice.locale, "chat.open"),
        "url": base_url + notice.path,
    }
    return _card(body, [opens])


def teams_with_ack(card: dict[str, Any], label: str, value: str) -> dict[str, Any]:
    button = {
        "type": "Action.Execute",
        "verb": ACK_ACTION,
        "title": label,
        "data": {"ack": value},
    }
    return {**card, "actions": [*card.get("actions", []), button]}


def teams_with_assign(card: dict[str, Any], locale: Locale, org: uuid.UUID) -> dict[str, Any]:
    button = {
        "type": "Action.Execute",
        "verb": ASSIGN_ACTION,
        "title": text(locale, "desk.assign"),
        "associatedInputs": "none",
        "data": {"org": str(org)},
    }
    return {**card, "actions": [*card.get("actions", []), button]}


def teams_acknowledged(card: dict[str, Any], line: str) -> dict[str, Any]:
    return {**card, "body": [*card["body"], _run(line, tone="Good")]}


def teams_private(line: str, button: tuple[str, str] | None = None) -> dict[str, Any]:
    actions = []
    if button is not None:
        actions = [{"type": "Action.OpenUrl", "title": button[0], "url": button[1]}]
    return _card([_run(line)], actions)


def teams_welcome(locale: Locale, *, personal: bool, names: dict[str, str]) -> dict[str, Any]:
    """`names` travel in the button to be shown when confirming; nothing is decided by them."""
    scope = "personal" if personal else "channel"
    connect = {
        "type": "Action.Execute",
        "verb": CONNECT_VERB,
        "title": text(locale, "chat.connect"),
        "data": names,
    }
    return _card(
        [
            _title(text(locale, "chat.welcome.title")),
            _run(text(locale, f"chat.welcome.{scope}")),
            _run(text(locale, "chat.welcome.limits")),
        ],
        [connect],
    )


def teams_activity(card: dict[str, Any], summary: str) -> dict[str, Any]:
    return {
        "type": "message",
        "summary": summary,
        "attachments": [{"contentType": CARD, "content": card}],
    }
