"""What compliance does for a linked person in Slack or Teams (chat-desk spec, issue 670).

The same rows and rules as the register, Mi trabajo and incidents: there is no second list of what
is due and no second way to write. Each write says in the audit log which platform it came from.
"""

import uuid
from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework
from atesta_api.modules.compliance.due import _all
from atesta_api.modules.compliance.goals import followed_frameworks
from atesta_api.modules.compliance.incidents import IncidentIn, record_incident
from atesta_api.modules.compliance.readiness import awaiting_confirmation
from atesta_api.modules.compliance.register import (
    AssignmentIn,
    _assessments,
    _assign,
    _assignments,
    _lock,
    _requirements,
    _scope,
)
from atesta_api.modules.compliance.scoring import FrameworkInfo
from atesta_api.modules.identity.api import Member
from atesta_api.modules.notifications.api import (
    DeskError,
    DeskFramework,
    DeskMeasure,
    DueItem,
    due_for,
)
from atesta_api.platform.i18n import Locale

AHEAD = timedelta(days=30)
SEPARATOR = "|"  # in no framework key and no code of the catalog


def _frameworks(session: Session, org: uuid.UUID) -> list[FrameworkInfo]:
    """Those the organization follows and its plan includes, as the register's own routes ask."""
    return [f for f in followed_frameworks(session, org) if grants_framework(session, org, f.key)]


class ComplianceDesk:
    def due(self, session: Session, member: Member, today: date) -> list[DueItem]:
        """Overdue, or due in the next 30 days; a member sees their own."""
        items = [i for i in _all(session, member.organization_id) if i.due_on <= today + AHEAD]
        mine = due_for(items, member.user_id, member.role)
        return sorted(mine, key=lambda i: (i.due_on, i.kind, i.title_es))

    def frameworks(self, session: Session, member: Member) -> list[DeskFramework]:
        """Those the organization follows and has started: with a scope or an assessment."""
        org, found = member.organization_id, []
        followed = _frameworks(session, org)
        for framework in followed:
            assessed = _assessments(session, org, framework.key)
            if not assessed and _scope(session, org, framework.key) is None:
                continue
            codes = {r.code for r in _requirements(session, framework.key)}
            current = [a for code, a in assessed.items() if code in codes]
            done = [
                a
                for a in current
                if a.applicability == "applies" and a.implementation == "implemented"
            ]
            found.append(DeskFramework(framework.name, len(codes), len(current), len(done)))
        return found

    def measures(self, session: Session, member: Member, locale: Locale) -> list[DeskMeasure]:
        """What is left to do in each framework followed: not implemented yet, and not ruled out by
        an assessment or by the scope."""
        org, found = member.organization_id, []
        followed = _frameworks(session, org)
        excluded = awaiting_confirmation(session, org, followed)
        for framework in followed:
            assessed = _assessments(session, org, framework.key)
            started = assessed or _assignments(session, org, framework.key)
            if not started and _scope(session, org, framework.key) is None:
                continue
            for r in _requirements(session, framework.key):
                latest = assessed.get(r.code)
                if latest is not None and (
                    latest.applicability != "applies" or latest.implementation == "implemented"
                ):
                    continue
                if r.code in excluded.get(framework.key, ()):
                    continue
                title = r.title_en if locale == "en" and r.title_en else r.title_es
                ref = f"{framework.key}{SEPARATOR}{r.code}"
                found.append(DeskMeasure(ref, framework.name, f"{r.code} {title}"))
        return found

    def assign(  # noqa: PLR0913 - one row of the assignment form
        self,
        session: Session,
        member: Member,
        ref: str,
        owner_user_id: uuid.UUID | None,
        due_on: date | None,
        platform: str,
    ) -> None:
        """What the form leaves empty stays as it is. A date with nobody to meet it is refused."""
        framework_key, _, code = ref.partition(SEPARATOR)
        granted = grants_framework(session, member.organization_id, framework_key)
        if not granted or code not in {r.code for r in _requirements(session, framework_key)}:
            raise DeskError("measure", "unknown")
        _lock(session, member.organization_id, framework_key)  # nobody changes it meanwhile
        current = _assignments(session, member.organization_id, framework_key).get(code)
        body = AssignmentIn(
            owner_user_id=owner_user_id or (current.owner_user_id if current else None),
            due_on=due_on or (current.due_on if current else None),
        )
        if body.owner_user_id is None:
            raise DeskError("owner", "nobody")
        try:
            _assign(session, member, framework_key, [code], body, {"via": platform})
        except HTTPException as refused:
            owner = refused.status_code == 422
            raise DeskError("owner" if owner else "measure", "unknown") from None

    def report_incident(  # noqa: PLR0913 - one incident form
        self,
        session: Session,
        member: Member,
        incident_id: uuid.UUID,
        title: str,
        aware_at: datetime,
        significant: bool,
        personal_data: bool,
        platform: str,
    ) -> tuple[uuid.UUID, datetime | None]:
        body = IncidentIn(
            title=title,
            aware_at=aware_at,
            significant=significant,
            personal_data=personal_data,
        )
        out = record_incident(
            session,
            member.organization_id,
            member.user_id,
            body,
            {"via": platform},
            incident_id=incident_id,
        )
        return out.id, out.next_due_at
