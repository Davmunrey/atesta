"""The monthly report by email (management-report spec, amendment 1; #607).

Sent on the first of the month about the month that ended, to owners and administrators. Compliance
supplies the figures through its api.py. Counts and a link only: never a title or a name.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from atesta_core.dates import local_day
from sqlalchemy.orm import Session

from atesta_api.modules.identity.api import Role, organization_profile, recipients
from atesta_api.modules.notifications.digest import app_url, report_key
from atesta_api.modules.notifications.kinds import Kind
from atesta_api.modules.notifications.send import deliver
from atesta_api.modules.notifications.texts import month_name, text
from atesta_api.platform.i18n import Locale

SEND_DAYS = 3  # a job that could not run on the first, or a mail outage, is made up for until then


@dataclass(frozen=True, slots=True)
class FrameworkMonth:
    name: str
    total: int
    assessed: int
    implemented: int
    change: int  # implemented, against the end of the month before


@dataclass(frozen=True, slots=True)
class MonthlyFacts:
    month: date  # its first day
    frameworks: Sequence[FrameworkMonth] = field(default_factory=tuple)
    done: int = 0
    done_before: int = 0
    actions: tuple[int, int, int] | None = None  # open, overdue, closed in the month
    risks: tuple[int, int] | None = None  # in force, with an overdue review
    register: tuple[int, int] | None = None  # open risks, above the limit
    objectives: tuple[int, int] | None = None  # on target, open
    due_soon: int = 0
    undated: int = 0  # pending with no date, as a policy to approve
    overdue: int = 0


def is_report_day(today: date) -> bool:
    return today.day <= SEND_DAYS


def _change(change: int, locale: Locale) -> str:
    key = "same" if change == 0 else "more" if change > 0 else "fewer"
    return text(locale, f"monthly.{key}", count=str(abs(change)))


def _lines(facts: MonthlyFacts, organization_id: uuid.UUID, name: str, locale: Locale) -> list[str]:
    def say(key: str, **values: int | str) -> str:
        return text(locale, f"monthly.{key}", **{k: str(v) for k, v in values.items()})

    month = f"{facts.month:%Y-%m}"
    lines = [say("intro", org=name, month=month_name(facts.month, locale)), ""]
    lines += [
        say(
            "framework",
            name=f.name,
            implemented=f.implemented,
            total=f.total,
            change=_change(f.change, locale),
            assessed=f.assessed,
        )
        for f in facts.frameworks
    ]
    lines.append(say("done", count=facts.done, previous=facts.done_before))
    if facts.actions:
        still_open, overdue, closed = facts.actions
        lines.append(say("actions", open=still_open, overdue=overdue, closed=closed))
    if facts.register:
        lines.append(say("register", open=facts.register[0], above=facts.register[1]))
    if facts.risks:
        lines.append(say("risks", current=facts.risks[0], overdue=facts.risks[1]))
    if facts.objectives:
        lines.append(say("objectives", on=facts.objectives[0], total=facts.objectives[1]))
    lines.append(say("due", soon=facts.due_soon, overdue=facts.overdue, undated=facts.undated))
    url = app_url(f"/app/report?org={organization_id}&month={month}")
    return [*lines, say("not_an_assessment"), "", say("open", url=url)]


def send_monthly_report(
    session: Session, organization_id: uuid.UUID, facts: MonthlyFacts, *, now: datetime
) -> None:
    """Owners and administrators, once per month reported."""
    profile = organization_profile(session, organization_id)
    locale = profile.locale
    lines = _lines(facts, organization_id, profile.name, locale)
    for person in recipients(session, organization_id, frozenset({Role.OWNER, Role.ADMIN})):
        deliver(
            session,
            organization_id,
            person,
            Kind.MONTHLY_REPORT,
            report_key(f"{facts.month:%Y-%m}"),
            profile=profile,
            subject=text(locale, "monthly.subject", month=month_name(facts.month, locale)),
            lines=lines,
            today=local_day(now),
        )
