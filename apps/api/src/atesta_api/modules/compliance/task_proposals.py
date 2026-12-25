"""A failure proposes its task (linked-records spec, #734).

What fails is read each time from the scans and the continuity tests, and proposes work; nothing is
stored until a person accepts it, or says why not. Accepted, it is a corrective action that keeps
its origin, and the task routes change it. Atesta never closes it (ADR-005).
"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from atesta_core.dates import local_day
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.continuity import continuity_failures
from atesta_api.modules.compliance.corrective import (
    ActionCloseIn,
    ActionPlanIn,
    CorrectiveActionOut,
    Parent,
    add_action,
    close_action,
    lock_origin,
    origin_actions,
)
from atesta_api.modules.compliance.models import Control
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.tasks import NewTaskIn
from atesta_api.modules.compliance.worsened import control_places
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.modules.scanning.api import measured_controls, open_regressions
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/task-proposals", tags=["compliance"])
Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


class Failure(BaseModel):
    """What failed: a common control or a test of a service. Exactly one."""

    control_key: str | None = None
    continuity_test_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> Self:
        if (self.control_key is None) == (self.continuity_test_id is None):
            raise ValueError("name one failure")
        return self

    @property
    def origin(self) -> str | uuid.UUID:
        origin = self.control_key or self.continuity_test_id
        if origin is None:
            raise HTTPException(409, detail={"code": "compliance.failure_not_proposed"})
        return origin


class TaskProposal(BaseModel):
    kind: Literal["control", "continuity_test"]
    control_key: str | None = None
    continuity_test_id: uuid.UUID | None = None
    title_es: str  # the control's, or the name of the service
    title_en: str | None = None
    since: date  # when it got worse, else the scan that last saw it fail, or the day of the test
    worsened: bool = False  # it passed before
    again: bool = False  # it already had a task, and fails still
    framework_key: str | None = None  # a measure the control supports, in a followed framework
    requirement_code: str | None = None
    service_id: uuid.UUID | None = None
    outcome: Literal["with_problems", "failed"] | None = None
    improvements: str = ""  # what the person who tested it wrote


class AcceptIn(Failure, NewTaskIn):
    """The task as the person leaves it."""


class DismissIn(Failure):
    title: str
    note: str  # why there is nothing to do

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _clean(value, 2000, 1)


def _due_again(
    before: list[CorrectiveActionOut], failed_at: datetime | None, worsened_at: datetime | None
) -> bool:
    """Whether a control with earlier tasks is proposed again: never while one is open. After one
    closed as done, when a later scan still fails it; after one dropped, when it gets worse."""
    if any(a.status == "open" for a in before):
        return False
    last = max((a.history[0] for a in before), key=lambda h: h.recorded_at, default=None)
    if last is None:
        return True
    seen = failed_at if last.status == "done" else worsened_at
    return seen is not None and seen > last.recorded_at


def task_proposals(session: Session, org: uuid.UUID) -> list[TaskProposal]:
    """What got worse first, then the tests, then the other controls; the latest of each first."""
    before = origin_actions(session, org)
    worse = {r.control_key: r.detected_at for r in open_regressions(session, org)}
    failing = {k: m.failed_at for k, m in measured_controls(session, org).items() if m.fails}
    keys = worse.keys() | failing.keys()
    places = control_places(session, org, keys, applicable=True)
    titles = {c.key: c for c in session.scalars(select(Control).where(Control.key.in_(keys)))}
    out = []
    for key in keys:
        failed_at, worsened_at = failing.get(key), worse.get(key)
        since = worsened_at or failed_at
        asked = key in worse or key in places
        if since is None or not asked or key not in titles:
            continue
        if not _due_again(before.get(key, []), failed_at, worsened_at):
            continue
        framework, code = places.get(key, (None, None))
        out.append(
            TaskProposal(
                kind="control",
                control_key=key,
                title_es=titles[key].title_es,
                title_en=titles[key].title_en,
                since=local_day(since),
                worsened=key in worse,
                again=key in before,
                framework_key=framework,
                requirement_code=code,
            )
        )
    out += [
        TaskProposal(
            kind="continuity_test",
            continuity_test_id=f.test_id,
            title_es=f.name,
            since=f.tested_on,
            service_id=f.service_id,
            outcome="failed" if f.outcome == "failed" else "with_problems",
            improvements=f.improvements,
        )
        for f in continuity_failures(session, org)
        if f.test_id not in before
    ]
    out.sort(key=lambda p: (p.title_es.casefold(), p.control_key or ""))
    out.sort(key=lambda p: p.since, reverse=True)
    out.sort(key=lambda p: 0 if p.worsened else 1 if p.kind == "continuity_test" else 2)
    return out


def _parent(session: Session, org: uuid.UUID, failure: Failure) -> Parent:
    """The origin, once it is this person's turn to decide on it and it is still proposed."""
    lock_origin(session, org, failure.origin)
    proposed = {p.control_key or p.continuity_test_id for p in task_proposals(session, org)}
    if failure.origin not in proposed:
        raise HTTPException(409, detail={"code": "compliance.failure_not_proposed"})
    return Parent(control_key=failure.control_key, continuity_test_id=failure.continuity_test_id)


@router.get("")
def list_task_proposals(member: Contributor, session: DbSession) -> list[TaskProposal]:
    return task_proposals(session, member.organization_id)


@router.post("", status_code=201)
def accept_task_proposal(
    body: AcceptIn, member: Contributor, session: DbSession
) -> CorrectiveActionOut:
    parent = _parent(session, member.organization_id, body)
    return add_action(session, member, parent, body, title=body.title, detail=body.detail)


@router.post("/dismissals", status_code=201)
def dismiss_task_proposal(
    body: DismissIn, member: Contributor, session: DbSession
) -> CorrectiveActionOut:
    """There is nothing to do about it: an action closed as dropped keeps the reason."""
    parent = _parent(session, member.organization_id, body)
    action = add_action(session, member, parent, ActionPlanIn(), title=body.title, detail="")
    reason = ActionCloseIn(outcome="dropped", note=body.note)
    return close_action(session, member, Parent(), action.id, reason)
