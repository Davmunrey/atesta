"""What a linked person can do from Slack or Teams (chat-desk spec, issue 670; ADR-020).

A platform's signed request names an account; `enter` finds the person who linked it and checks
their membership, role and the organization's standing as the web app does. `run` answers what they
asked with a neutral reply, and each platform writes it in its own format (chat_forms.py).

Seeing, assigning, changing a date and reporting an incident: nothing else. Assessing, approving
and signing stay in Atesta (ADR-005). The compliance module does the work behind `ChatDesk`, so
this module never imports it.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal, Protocol

from atesta_core.dates import local_day
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import (
    Member,
    OrganizationProfile,
    chat_account_read,
    chat_member,
    chat_reads,
    organization_profile,
    recipients,
)
from atesta_api.modules.notifications.chat import CONTRIBUTORS, MANAGERS
from atesta_api.modules.notifications.chat_links import Platform
from atesta_api.modules.notifications.digest import DueItem, item_line
from atesta_api.modules.notifications.models import ChatDestination
from atesta_api.modules.notifications.texts import text, when
from atesta_api.platform.i18n import Locale

PANEL = "atesta_panel"
ASSIGN = "atesta_assign"
ASSIGN_SAVE = "atesta_assign_save"
INCIDENT = "atesta_incident"
INCIDENT_SAVE = "atesta_incident_save"
VERBS = frozenset({PANEL, ASSIGN, ASSIGN_SAVE, INCIDENT, INCIDENT_SAVE})
SAVES = {ASSIGN: ASSIGN_SAVE, INCIDENT: INCIDENT_SAVE}
SHOWN = 10
TITLE_MAX = 200  # an incident's title, as in the web form
_REFUSALS = {
    "identity.organization_suspended": "suspended",
    "billing.trial_ended": "trial_ended",
    "identity.organization_paused": "paused",
}


# --- what compliance offers -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DeskFramework:
    name: str
    total: int
    assessed: int
    implemented: int


@dataclass(frozen=True, slots=True)
class DeskMeasure:
    ref: str
    framework: str
    title: str


class DeskError(Exception):
    """The answer to one field is not valid: `field` and the key of the text that says why."""

    def __init__(self, field_name: str, reason: str) -> None:
        super().__init__(reason)
        self.field, self.reason = field_name, reason


class ChatDesk(Protocol):
    def due(self, session: Session, member: Member, today: date) -> list[DueItem]: ...

    def frameworks(self, session: Session, member: Member) -> list[DeskFramework]: ...

    def measures(self, session: Session, member: Member, locale: Locale) -> list[DeskMeasure]: ...

    def assign(  # noqa: PLR0913 - one row of the assignment form
        self,
        session: Session,
        member: Member,
        ref: str,
        owner_user_id: uuid.UUID | None,
        due_on: date | None,
        platform: Platform,
    ) -> None: ...

    def report_incident(  # noqa: PLR0913 - one incident form
        self,
        session: Session,
        member: Member,
        incident_id: uuid.UUID,
        title: str,
        aware_at: datetime,
        significant: bool,
        personal_data: bool,
        platform: Platform,
    ) -> tuple[uuid.UUID, datetime | None]:
        """Its id and its first reporting deadline, if any. The same id twice is one incident."""


_desk: ChatDesk | None = None


def set_chat_desk(desk: ChatDesk) -> None:
    global _desk  # noqa: PLW0603 - one process-wide setting, set at start-up
    _desk = desk


# --- what is answered -----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Option:
    value: str
    label: str
    group: str = ""


@dataclass(frozen=True, slots=True)
class Field:
    name: str
    label: str
    kind: Literal["text", "select", "date", "moment", "yes"]
    required: bool = True
    value: str | None = None
    options: tuple[Option, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class Button:
    label: str
    verb: str | None = None
    org: uuid.UUID | None = None
    path: str | None = None


@dataclass(frozen=True, slots=True)
class Unlinked:
    """Nobody in Atesta linked this account, or not to the organization a button named."""

    organization_id: str | None = None


@dataclass(frozen=True, slots=True)
class Refused:
    locale: Locale
    line: str


@dataclass(frozen=True, slots=True)
class Panel:
    locale: Locale
    title: str
    sections: tuple[tuple[str, tuple[str, ...]], ...]  # a heading and its lines
    buttons: tuple[Button, ...]
    done: str | None = None  # what the person has just done


@dataclass(frozen=True, slots=True)
class Form:
    locale: Locale
    verb: str  # what sends it
    org: uuid.UUID
    title: str
    intro: str
    submit: str
    fields: tuple[Field, ...]
    key: str = ""  # goes back with what the form sends


type Reply = Unlinked | Refused | Panel | Form


@dataclass(frozen=True, slots=True)
class Account:
    """Who the platform says is asking."""

    platform: Platform
    workspace_id: str
    external_user_id: str

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.workspace_id}:{self.external_user_id}"


@dataclass(frozen=True, slots=True)
class Ask:
    verb: str
    org: str = ""  # from a button; it only chooses among the person's own organizations
    key: str = ""  # the form this comes from: sent twice, it is one incident
    values: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Visit:
    member: Member
    profile: OrganizationProfile
    destination: ChatDestination
    others: tuple[uuid.UUID, ...]

    @property
    def manager(self) -> bool:
        return self.member.role in MANAGERS


def enter(
    session: Session, account: Account, org: str, *, writing: bool
) -> tuple[Visit | Refused | Unlinked, ChatDestination | None]:
    """The person behind an account, in one of their organizations, and the link it came through.

    With `org`, that organization or none: what somebody writes for one never lands in another.
    Without it, the one linked last among those that still let them in. Several organizations of
    the same consultancy can share a workspace."""
    # Read in transactions of their own, one after another, before `session` holds a connection.
    linked = [
        (organization_id, user_id)
        for organization_id, user_id in chat_account_read(
            account.key,
            select(ChatDestination.organization_id, ChatDestination.user_id)
            .where(
                ChatDestination.scope == "person",
                ChatDestination.platform == account.platform,
                ChatDestination.workspace_id == account.workspace_id,
                ChatDestination.external_user_id == account.external_user_id,
                ChatDestination.removed_at.is_(None),
            )
            .order_by(ChatDestination.created_at.desc(), ChatDestination.id),
        )
        if user_id is not None  # the table's own check forbids it
    ]
    usable = linked if len(linked) < 2 else [r for r in linked if chat_reads(*r)]
    asked = [r for r in linked if str(r[0]) == org] if org else [*usable, *linked]
    if not asked:
        return Unlinked(_organization(org)), None
    organization_id, user_id = asked[0]
    refusal: HTTPException | None = None
    try:
        member = chat_member(session, organization_id, user_id, writing=writing)
    except HTTPException as error:
        refusal = error
    destination = session.scalars(
        select(ChatDestination).where(
            ChatDestination.organization_id == organization_id,
            ChatDestination.scope == "person",
            ChatDestination.platform == account.platform,
            ChatDestination.user_id == user_id,
            ChatDestination.removed_at.is_(None),
        )
    ).one()
    if refusal is not None:
        code = refusal.detail["code"] if isinstance(refusal.detail, dict) else ""
        if code not in _REFUSALS:  # whoever linked it has left: somebody else can link it now
            return Unlinked(), destination
        locale = organization_profile(session, organization_id).locale
        return Refused(locale, text(locale, f"desk.{_REFUSALS[code]}")), destination
    ids = [r[0] for r in usable]
    after = ids.index(organization_id) + 1 if organization_id in ids else 0
    others = [*ids[after:], *ids[: max(after - 1, 0)]]
    profile = organization_profile(session, organization_id)
    return Visit(member, profile, destination, tuple(others)), destination


def _organization(named: str) -> str | None:
    try:
        return str(uuid.UUID(named))
    except ValueError:
        return None


def run(
    session: Session, account: Account, ask: Ask, *, now: datetime
) -> tuple[Reply, ChatDestination | None]:
    """The answer, and the person's link when there is one: its workspace's token writes it."""
    writing = ask.verb in SAVES.values()
    visit, destination = enter(session, account, ask.org, writing=writing)
    if not isinstance(visit, Visit):
        return visit, destination
    if _desk is None:
        raise RuntimeError("no chat desk")
    return _answer(session, _desk, visit, ask, now), destination


def _answer(session: Session, desk: ChatDesk, visit: Visit, ask: Ask, now: datetime) -> Reply:
    locale = visit.profile.locale
    if ask.verb in (ASSIGN, ASSIGN_SAVE) and not visit.manager:
        return Refused(locale, text(locale, "desk.managers_only"))
    if ask.verb == ASSIGN:
        return _assign_form(session, desk, visit, {})
    if ask.verb == INCIDENT:
        return _incident_form(visit, uuid.uuid4().hex, {"aware_at": now.isoformat(), **ask.values})
    try:
        if ask.verb == ASSIGN_SAVE:
            return _assigned(session, desk, visit, ask.values, now)
        if ask.verb == INCIDENT_SAVE:
            return _reported(session, desk, visit, ask, now)
    except DeskError as wrong:
        said = {wrong.field: text(locale, f"desk.wrong.{wrong.reason}")}
        if ask.verb == ASSIGN_SAVE:
            return _assign_form(session, desk, visit, ask.values, said)
        return _incident_form(visit, ask.key, ask.values, said)
    return _panel(session, desk, visit, now)


# --- the panel ------------------------------------------------------------------------------------


def _panel(
    session: Session, desk: ChatDesk, visit: Visit, now: datetime, done: str | None = None
) -> Panel:
    locale, org = visit.profile.locale, visit.member.organization_id
    due = desk.due(session, visit.member, local_day(now))
    lines = [item_line(i, locale) for i in due[:SHOWN]]
    if len(due) > SHOWN:
        lines.append(text(locale, "chat.more", count=str(len(due) - SHOWN)))
    standing = [
        text(
            locale,
            "desk.framework",
            name=f.name,
            assessed=str(f.assessed),
            implemented=str(f.implemented),
            total=str(f.total),
        )
        for f in desk.frameworks(session, visit.member)
    ]
    heading = "desk.due_all" if visit.manager else "desk.due_mine"
    buttons = [
        *([Button(text(locale, "desk.assign"), ASSIGN, org)] if visit.manager else []),
        Button(text(locale, "desk.incident"), INCIDENT, org),
        Button(text(locale, "desk.evidence"), path=f"/app/frameworks?org={org}"),
        Button(text(locale, "chat.open"), path=f"/app/my-work?org={org}"),
    ]
    if visit.others:
        buttons.append(Button(text(locale, "desk.other_org"), PANEL, visit.others[0]))
    return Panel(
        locale=locale,
        title=visit.profile.name,
        sections=(
            (text(locale, heading), tuple(lines) or (text(locale, "desk.nothing_due"),)),
            (text(locale, "desk.frameworks"), tuple(standing) or (text(locale, "desk.unscoped"),)),
        ),
        buttons=tuple(buttons),
        done=done,
    )


# --- assigning ------------------------------------------------------------------------------------


def _assign_form(
    session: Session,
    desk: ChatDesk,
    visit: Visit,
    values: Mapping[str, str],
    wrong: Mapping[str, str] | None = None,
) -> Reply:
    locale, org, said = visit.profile.locale, visit.member.organization_id, wrong or {}
    measures = desk.measures(session, visit.member, locale)
    if not measures:
        return Refused(locale, text(locale, "desk.no_measures"))
    people = [Option(str(p.user_id), str(p.email)) for p in recipients(session, org, CONTRIBUTORS)]

    def one(name: str, kind: Literal["select", "date"], options: Sequence[Option] = ()) -> Field:
        return Field(
            name,
            text(locale, f"desk.field.{name}"),
            kind,
            required=name == "measure",
            value=values.get(name),
            options=tuple(options),
            error=said.get(name),
        )

    return Form(
        locale=locale,
        verb=ASSIGN_SAVE,
        org=org,
        title=text(locale, "desk.assign_title"),
        intro=text(locale, "desk.assign_intro", org=visit.profile.name),
        submit=text(locale, "desk.save"),
        fields=(
            one("measure", "select", [Option(m.ref, m.title, m.framework) for m in measures]),
            one("owner", "select", people),
            one("due_on", "date"),
        ),
    )


def _assigned(
    session: Session, desk: ChatDesk, visit: Visit, values: Mapping[str, str], now: datetime
) -> Panel:
    if not (values.get("owner") or values.get("due_on")):
        raise DeskError("owner", "nothing")
    try:
        owner = uuid.UUID(values["owner"]) if values.get("owner") else None
    except ValueError:
        raise DeskError("owner", "unknown") from None
    try:
        due_on = date.fromisoformat(values["due_on"]) if values.get("due_on") else None
    except ValueError:
        raise DeskError("due_on", "date") from None
    platform = _platform(visit)
    desk.assign(session, visit.member, values.get("measure", ""), owner, due_on, platform)
    done = text(visit.profile.locale, "desk.assigned")
    return _panel(session, desk, visit, now, done)


# --- incidents ------------------------------------------------------------------------------------


def _incident_form(
    visit: Visit, key: str, values: Mapping[str, str], wrong: Mapping[str, str] | None = None
) -> Form:
    locale, said = visit.profile.locale, wrong or {}

    def one(name: str, kind: Literal["text", "moment", "yes"]) -> Field:
        return Field(
            name,
            text(locale, f"desk.field.{name}"),
            kind,
            required=kind != "yes",
            value=values.get(name),
            error=said.get(name),
        )

    return Form(
        locale=locale,
        verb=INCIDENT_SAVE,
        org=visit.member.organization_id,
        title=text(locale, "desk.incident_title"),
        intro=text(locale, "desk.incident_intro", org=visit.profile.name),
        submit=text(locale, "desk.report"),
        fields=(
            one("title", "text"),
            one("aware_at", "moment"),
            one("significant", "yes"),
            one("personal_data", "yes"),
        ),
        key=key,
    )


def _reported(session: Session, desk: ChatDesk, visit: Visit, ask: Ask, now: datetime) -> Panel:
    values = ask.values
    title = " ".join(values.get("title", "").split())
    if not title or len(title) > TITLE_MAX:
        raise DeskError("title", "title")
    try:
        aware_at = datetime.fromisoformat(values.get("aware_at", ""))
    except ValueError:
        raise DeskError("aware_at", "date") from None
    if aware_at.tzinfo is None or aware_at > now:
        raise DeskError("aware_at", "future")
    significant, personal_data = (
        values.get(name) == "true" for name in ("significant", "personal_data")
    )
    # The same form with the same answers is one incident; with others, it is another.
    answers = f"{title}:{aware_at.isoformat()}:{significant}:{personal_data}"
    sent = f"{visit.destination.id}:{ask.key or uuid.uuid4().hex}:{answers}"
    _, first = desk.report_incident(
        session,
        visit.member,
        uuid.uuid5(visit.member.organization_id, sent),
        title,
        aware_at,
        significant,
        personal_data,
        _platform(visit),
    )
    locale = visit.profile.locale
    done = text(locale, "desk.reported")
    if first is not None:
        done = text(locale, "desk.reported_due", due=when(first, locale))
    return _panel(session, desk, visit, now, done)


def _platform(visit: Visit) -> Platform:
    return "slack" if visit.destination.platform == "slack" else "teams"
