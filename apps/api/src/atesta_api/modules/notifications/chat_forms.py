"""The panel and the forms in each platform's format (chat-desk spec).

Slack gets views (a modal or the Home tab) and Teams gets Adaptive Cards. Everything that comes from
a customer goes into plain text elements, as in chat_text.py.
"""

import json
from collections.abc import Mapping
from datetime import UTC, date, datetime, time
from html.parser import HTMLParser
from itertools import batched, groupby
from typing import Any

from atesta_core.dates import MADRID

from atesta_api.modules.notifications.chat_desk import PANEL, Button, Field, Form, Panel
from atesta_api.modules.notifications.chat_text import (
    OPEN_ACTION,
    _card,
    _cut,
    _plain,
    _run,
    _title,
    slack_escape,
)
from atesta_api.modules.notifications.texts import text
from atesta_api.platform.i18n import Locale

SLACK_TITLE = 24  # characters of a modal's title and buttons
SLACK_OPTION = 75
SLACK_OPTIONS = 100  # in a group
TEAMS_CARD = 24_000  # bytes of a form: Teams refuses a message of more than 28 KB
TEAMS_OPTION = 90


# --- Slack ----------------------------------------------------------------------------------------


def slack_panel(panel: Panel, base_url: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = [{"type": "header", "text": _plain(_cut(panel.title, 150))}]
    if panel.done is not None:
        blocks.append({"type": "section", "text": _plain(_cut(panel.done))})
    for heading, lines in panel.sections:
        title = {"type": "text", "text": f"{heading}\n", "style": {"bold": True}}
        items = [
            {"type": "rich_text_section", "elements": [{"type": "text", "text": _cut(line)}]}
            for line in lines
        ]
        blocks.append(
            {
                "type": "rich_text",
                "elements": [
                    {"type": "rich_text_section", "elements": [title]},
                    {"type": "rich_text_list", "style": "bullet", "elements": items},
                ],
            }
        )
    blocks.append(
        {"type": "actions", "elements": [_slack_button(b, base_url) for b in panel.buttons]}
    )
    return blocks


def _slack_button(button: Button, base_url: str) -> dict[str, Any]:
    element: dict[str, Any] = {"type": "button", "text": _plain(button.label)}
    if button.path is not None:
        # action_id is unique in a block, and a link's presses are ignored whatever it says
        return {
            **element,
            "action_id": f"{OPEN_ACTION}:{button.path}"[:255],
            "url": base_url + button.path,
        }
    return {**element, "action_id": button.verb, "value": str(button.org)}


def slack_home(panel: Panel, base_url: str) -> dict[str, Any]:
    return {"type": "home", "blocks": slack_panel(panel, base_url)}


def slack_home_said(line: str) -> dict[str, Any]:
    return {"type": "home", "blocks": [{"type": "section", "text": _plain(line)}]}


def slack_panel_message(panel: Panel, base_url: str) -> dict[str, Any]:
    return {
        "response_type": "ephemeral",
        "replace_original": False,
        "text": slack_escape(panel.title),
        "blocks": slack_panel(panel, base_url),
    }


def slack_modal(form: Form) -> dict[str, Any]:
    return {
        "type": "modal",
        "callback_id": form.verb,
        "private_metadata": str(form.org),
        "title": _plain(form.title[:SLACK_TITLE]),
        "submit": _plain(form.submit[:SLACK_TITLE]),
        "close": _plain(text(form.locale, "desk.cancel")[:SLACK_TITLE]),
        "blocks": [
            {"type": "section", "text": _plain(form.intro)},
            *(_slack_input(f, form.locale) for f in form.fields),
        ],
    }


def slack_said(locale: Locale, line: str) -> dict[str, Any]:
    """A modal that only says something: Slack has no other private answer to a view."""
    return {
        "type": "modal",
        "title": _plain("Atesta"),
        "close": _plain(text(locale, "desk.close")),
        "blocks": [{"type": "section", "text": _plain(_cut(line, 2000))}],
    }


def slack_errors(form: Form) -> dict[str, str]:
    return {f.name: f.error for f in form.fields if f.error is not None}


def _slack_input(f: Field, locale: Locale) -> dict[str, Any]:
    element: dict[str, Any] = {"action_id": f.name}
    if f.kind == "text":
        element |= {"type": "plain_text_input", "max_length": 200}
        if f.value:
            element["initial_value"] = f.value[:200]
    elif f.kind == "date":
        element["type"] = "datepicker"
    elif f.kind == "moment":
        element["type"] = "datetimepicker"
        if f.value:
            element["initial_date_time"] = int(datetime.fromisoformat(f.value).timestamp())
    elif f.kind == "yes":
        yes = {"text": _plain(text(locale, "desk.yes")), "value": "true"}
        element |= {"type": "checkboxes", "options": [yes]}
    else:
        element |= {"type": "static_select", **_slack_options(f)}
    return {
        "type": "input",
        "block_id": f.name,
        "optional": not f.required,
        "label": _plain(f.label),
        "element": element,
    }


def _slack_options(f: Field) -> dict[str, Any]:
    groups = [
        {
            "label": _plain(_cut(name, SLACK_OPTION) or "·"),
            "options": [
                {"text": _plain(_cut(o.label, SLACK_OPTION)), "value": o.value} for o in part
            ],
        }
        for name, options in groupby(f.options, key=lambda o: o.group)
        for part in batched(options, SLACK_OPTIONS, strict=False)
    ]
    if len(groups) == 1 and not f.options[0].group:
        return {"options": groups[0]["options"]}
    return {"option_groups": groups[:SLACK_OPTIONS]}


def slack_values(view: Mapping[str, Any]) -> dict[str, str]:
    """What was typed in a modal, by field."""
    state = view.get("state")
    blocks = state.get("values") if isinstance(state, dict) else None
    values: dict[str, str] = {}
    for name, inputs in (blocks if isinstance(blocks, dict) else {}).items():
        answer = inputs.get(name) if isinstance(inputs, dict) else None
        if not isinstance(answer, dict):
            continue
        option, chosen = answer.get("selected_option"), answer.get("selected_options")
        moment = answer.get("selected_date_time")
        if isinstance(option, dict):
            values[name] = str(option.get("value", ""))
        elif isinstance(moment, int):
            values[name] = datetime.fromtimestamp(moment, UTC).isoformat()
        elif chosen:
            values[name] = "true"
        elif found := answer.get("value") or answer.get("selected_date"):
            values[name] = str(found)
    return values


# --- Teams ----------------------------------------------------------------------------------------


def teams_panel(panel: Panel, base_url: str) -> dict[str, Any]:
    body = [_title(_cut(panel.title, 150))]
    if panel.done is not None:
        body.append(_run(_cut(panel.done), tone="Good"))
    for heading, lines in panel.sections:
        run = {"type": "TextRun", "text": heading, "weight": "Bolder"}
        body.append({"type": "RichTextBlock", "inlines": [run], "spacing": "Medium"})
        body += [{**_run(_cut(line)), "spacing": "Small"} for line in lines]
    return _card(body, [_teams_button(b, base_url) for b in panel.buttons])


def _teams_button(button: Button, base_url: str) -> dict[str, Any]:
    if button.path is not None:
        return {"type": "Action.OpenUrl", "title": button.label, "url": base_url + button.path}
    return {
        "type": "Action.Execute",
        "verb": button.verb,
        "title": button.label,
        "associatedInputs": "none",
        "data": {"org": str(button.org)},
    }


def teams_form(form: Form, *, dialog: bool = False) -> dict[str, Any]:
    """A dialog opened from a message sends with Action.Submit; a card in a chat, with Execute.

    Long lists are shortened until the card fits, and the card says so."""
    limit = max(len(f.options) for f in form.fields)
    card = _teams_form(form, limit, dialog=dialog)
    while limit > 1 and len(json.dumps(card, ensure_ascii=False).encode()) > TEAMS_CARD:
        limit = limit * 4 // 5
        card = _teams_form(form, limit, dialog=dialog)
    return card


def _teams_form(form: Form, limit: int, *, dialog: bool) -> dict[str, Any]:
    body = [_title(form.title), _run(form.intro)]
    for f in form.fields:
        body += _teams_input(f, form.locale, limit)
    if any(len(f.options) > limit for f in form.fields):
        body.append(_run(text(form.locale, "desk.shortened")))
    data = {"verb": form.verb, "org": str(form.org), "key": form.key}
    send: dict[str, Any] = {"title": form.submit, "style": "positive", "data": data}
    if dialog:
        return _card(body, [{"type": "Action.Submit", **send}])
    cancel = {
        "type": "Action.Execute",
        "verb": PANEL,
        "title": text(form.locale, "desk.cancel"),
        "associatedInputs": "none",
        "data": {"org": str(form.org)},
    }
    return _card(body, [{"type": "Action.Execute", "verb": form.verb, **send}, cancel])


def _teams_input(f: Field, locale: Locale, limit: int) -> list[dict[str, Any]]:
    common: dict[str, Any] = {"id": f.name, "label": f.label, "isRequired": f.required}
    if f.required:
        common["errorMessage"] = text(locale, "desk.required")
    if f.kind == "moment":
        local = datetime.fromisoformat(f.value).astimezone(MADRID) if f.value else None
        inputs = [
            {**common, "type": "Input.Date", "value": f"{local:%Y-%m-%d}" if local else ""},
            {
                **common,
                "id": f"{f.name}_time",
                "label": text(locale, "desk.field.time"),
                "type": "Input.Time",
                "value": f"{local:%H:%M}" if local else "",
            },
        ]
    elif f.kind == "yes":
        toggle = {"type": "Input.Toggle", "id": f.name, "title": f.label, "wrap": True}
        inputs = [{**toggle, "value": "true" if f.value == "true" else "false"}]
    elif f.kind == "select":
        choices = [
            {"title": _cut(f"{o.group} {o.label}".strip(), TEAMS_OPTION), "value": o.value}
            for o in f.options[:limit]
        ]
        inputs = [{**common, "type": "Input.ChoiceSet", "style": "filtered", "choices": choices}]
        if f.value:
            inputs[0]["value"] = f.value
    elif f.kind == "date":
        inputs = [{**common, "type": "Input.Date", "value": f.value or ""}]
    else:
        inputs = [
            {**common, "type": "Input.Text", "maxLength": 200, "value": (f.value or "")[:200]}
        ]
    if f.error is not None:
        run = {"type": "TextRun", "text": f.error, "color": "Attention"}
        inputs.append({"type": "RichTextBlock", "inlines": [run]})
    return inputs


def teams_values(data: Mapping[str, Any]) -> dict[str, str]:
    """What was typed in a card. A date and its time, in Madrid, become one moment."""
    values = {
        k: v
        for k, v in data.items()
        if isinstance(v, str) and v and k not in ("verb", "org", "key")
    }
    clock = values.pop("aware_at_time", None)
    if "aware_at" in values and clock is not None:
        try:
            day, hour = date.fromisoformat(values["aware_at"]), time.fromisoformat(clock)
            values["aware_at"] = datetime.combine(day, hour, MADRID).isoformat()
        except ValueError:
            values["aware_at"] = ""
    return values


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def plain_words(message: object, limit: int = 200) -> str:
    """A message somebody chose, as one line of text: it is only a title to correct (rule 5)."""
    reader = _Text()
    reader.feed(str(message or "")[:20_000])
    reader.close()
    return " ".join(" ".join(reader.parts).split())[:limit].strip()


def slack_words(message: object, limit: int = 200) -> str:
    """The same for Slack, which escapes three characters and writes links between < and >."""
    raw = str(message or "")[:20_000]
    for mark in "<>":
        raw = raw.replace(mark, " ")
    for escaped, char in (("&lt;", "<"), ("&gt;", ">"), ("&amp;", "&")):
        raw = raw.replace(escaped, char)
    return " ".join(raw.split())[:limit].strip()
