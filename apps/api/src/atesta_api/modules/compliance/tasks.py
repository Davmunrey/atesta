"""Tasks given to a person (work-plan spec): corrective actions of neither framework nor risk.

For whoever contributes. The external auditor reads the corrective actions of a framework in its
own page and the dossier; what the organization asks its people to do is not theirs to read.
"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select

from atesta_api.modules.compliance.continuity import tested_service
from atesta_api.modules.compliance.corrective import (
    ActionChangeIn,
    ActionCloseIn,
    ActionNoteIn,
    ActionPlanIn,
    CorrectiveActionOut,
    Parent,
    actions_with_history,
    add_action,
    close_action,
    corrective_actions,
    plan_action,
    reopen_action,
    risk_titles,
    usable_frameworks,
)
from atesta_api.modules.compliance.models import Control, CorrectiveAction
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.compliance.worsened import control_places
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.modules.scanning.api import measured_controls
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/tasks", tags=["compliance"])
Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]


class NewTaskIn(ActionPlanIn):
    title: str
    detail: str = ""

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(value, 2000)


class TaskParent(BaseModel):
    framework_key: str | None
    framework_name: str | None
    risk_id: uuid.UUID | None
    risk_title: str | None
    control_key: str | None = None  # the failing control that proposed it (linked-records spec)
    control_title_es: str | None = None
    control_title_en: str | None = None
    control_now: Literal["fails", "passes"] | None = None  # None when no scan says
    control_framework_key: str | None = None  # a measure it supports, where its checks are read
    control_requirement_code: str | None = None
    service_id: uuid.UUID | None = None  # the service whose test did not work
    service_name: str | None = None


class TaskDetail(CorrectiveActionOut, TaskParent):
    """A task or an action, with what it belongs to: the plan opens any of them."""


@router.get("")
def list_tasks(member: Contributor, session: DbSession) -> list[CorrectiveActionOut]:
    """Open ones first, soonest first; then the closed ones, latest first."""
    return corrective_actions(session, member.organization_id, Parent())


@router.post("", status_code=201)
def create_task(body: NewTaskIn, member: Contributor, session: DbSession) -> CorrectiveActionOut:
    return add_action(session, member, Parent(), body, title=body.title, detail=body.detail)


@router.get("/{task_id}")
def read_task(task_id: uuid.UUID, member: Contributor, session: DbSession) -> TaskDetail:
    org = member.organization_id
    action = session.scalar(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == org, CorrectiveAction.id == task_id
        )
    )
    names = usable_frameworks(session, org, {action.framework_key}) if action else {}
    if action is None or (action.framework_key and action.framework_key not in names):
        raise HTTPException(404, detail={"code": "compliance.action_not_found"})
    [state] = actions_with_history(session, org, [action])
    control = session.get(Control, action.control_key) if action.control_key else None
    measured = measured_controls(session, org).get(control.key) if control else None
    places = control_places(session, org, [control.key]) if control else {}
    place = places.get(control.key, (None, None)) if control else (None, None)
    service = (
        tested_service(session, org, action.continuity_test_id)
        if action.continuity_test_id
        else (None, None)
    )
    risks = risk_titles(session, org, [action.risk_id]) if action.risk_id else {}
    return TaskDetail(
        **state.model_dump(),
        framework_key=action.framework_key,
        framework_name=names.get(action.framework_key) if action.framework_key else None,
        risk_id=action.risk_id,
        risk_title=risks.get(action.risk_id) if action.risk_id else None,
        control_key=action.control_key,
        control_title_es=control.title_es if control else None,
        control_title_en=control.title_en if control else None,
        control_now=None if measured is None else "fails" if measured.fails else "passes",
        control_framework_key=place[0],
        control_requirement_code=place[1],
        service_id=service[0],
        service_name=service[1],
    )


@router.post("/{task_id}/plan", status_code=201)
def plan_task(
    task_id: uuid.UUID, body: ActionChangeIn, member: Contributor, session: DbSession
) -> CorrectiveActionOut:
    return plan_action(session, member, Parent(), task_id, body)


@router.post("/{task_id}/close", status_code=201)
def close_task(
    task_id: uuid.UUID, body: ActionCloseIn, member: Contributor, session: DbSession
) -> CorrectiveActionOut:
    return close_action(session, member, Parent(), task_id, body)


@router.post("/{task_id}/reopen", status_code=201)
def reopen_task(
    task_id: uuid.UUID, body: ActionNoteIn, member: Contributor, session: DbSession
) -> CorrectiveActionOut:
    return reopen_action(session, member, Parent(), task_id, body)
