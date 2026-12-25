"""Tasks given to a person (work-plan spec): corrective actions of neither framework nor risk.

For whoever contributes. The external auditor reads the corrective actions of a framework in its
own page and the dossier; what the organization asks its people to do is not theirs to read.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select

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
from atesta_api.modules.compliance.models import CorrectiveAction
from atesta_api.modules.compliance.register import _clean
from atesta_api.modules.identity.api import Member, Role, require_role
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
    risks = risk_titles(session, org, [action.risk_id]) if action.risk_id else {}
    return TaskDetail(
        **state.model_dump(),
        framework_key=action.framework_key,
        framework_name=names.get(action.framework_key) if action.framework_key else None,
        risk_id=action.risk_id,
        risk_title=risks.get(action.risk_id) if action.risk_id else None,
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
