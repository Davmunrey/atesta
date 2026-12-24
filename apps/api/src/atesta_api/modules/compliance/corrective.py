"""Corrective actions of a framework (requirement-register spec, "Corrective actions") and tasks
of a risk (risk-register spec): one record, one set of rules, two parents.

What the reviewer of a self-assessment asks to be corrected, as tasks: an owner, a due date and
an outcome. An action is fixed once written, and each change adds a row, so the history is the
record. Nothing here changes a score (ADR-005) or names a framework (rule 9). Titles, details
and notes are customer content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import ColumnElement, func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import grants_framework
from atesta_api.modules.compliance.models import (
    CorrectiveAction,
    CorrectiveActionUpdate,
    RiskVersion,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.register import _clean, _framework, requirement_of
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import (
    Member,
    Role,
    can_contribute,
    require_member,
    require_role,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/corrective-actions",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)
my_router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

type ActionStatus = Literal["open", "done", "dropped"]


@dataclass(frozen=True, slots=True)
class Parent:
    """What an action belongs to: a framework or a risk, never both."""

    framework_key: str | None = None
    risk_id: uuid.UUID | None = None

    def holds(self) -> ColumnElement[bool]:
        if self.risk_id is not None:
            return CorrectiveAction.risk_id == self.risk_id
        return CorrectiveAction.framework_key == self.framework_key


class ActionPlanIn(BaseModel):
    owner_user_id: uuid.UUID | None = None
    due_on: date | None = None


class ActionIn(ActionPlanIn):
    title: str
    detail: str = ""
    requirement_code: str | None = None

    @field_validator("title")
    @classmethod
    def title_text(cls, value: str) -> str:
        return _clean(value, 200, 1)

    @field_validator("detail")
    @classmethod
    def detail_text(cls, value: str) -> str:
        return _clean(value, 2000)


class ActionNoteIn(BaseModel):
    note: str

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _clean(value, 2000, 1)


class ActionCloseIn(ActionNoteIn):
    outcome: Literal["done", "dropped"]


class ActionUpdateOut(BaseModel):
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None
    note: str
    recorded_by: uuid.UUID
    recorded_at: datetime


class CorrectiveActionOut(BaseModel):
    id: uuid.UUID
    title: str
    detail: str
    requirement_code: str | None
    created_at: datetime
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    due_on: date | None
    history: list[ActionUpdateOut]  # newest first; the first one is the current state


class MyAction(BaseModel):
    id: uuid.UUID
    framework_key: str | None
    framework_name: str | None
    risk_id: uuid.UUID | None
    risk_title: str | None
    requirement_code: str | None
    title: str
    due_on: date | None


def _out(
    action: CorrectiveAction, updates: Sequence[CorrectiveActionUpdate]
) -> CorrectiveActionOut:
    history = [ActionUpdateOut.model_validate(u, from_attributes=True) for u in updates]
    return CorrectiveActionOut(
        id=action.id,
        title=action.title,
        detail=action.detail,
        requirement_code=action.requirement_code,
        created_at=action.created_at,
        status=history[0].status,
        owner_user_id=history[0].owner_user_id,
        due_on=history[0].due_on,
        history=history,
    )


def actions_by_id(
    session: Session, organization_id: uuid.UUID, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, tuple[str, CorrectiveActionOut]]:
    """Actions with their current state and the framework each belongs to (internal audits)."""
    if not ids:
        return {}
    actions = session.scalars(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == organization_id, CorrectiveAction.id.in_(ids)
        )
    ).all()
    states = _with_history(session, organization_id, actions)
    return {
        a.id: (a.framework_key, state)
        for a, state in zip(actions, states, strict=True)
        if a.framework_key is not None  # a risk's action belongs to no framework
    }


def _with_history(
    session: Session, organization_id: uuid.UUID, actions: Sequence[CorrectiveAction]
) -> list[CorrectiveActionOut]:
    updates: dict[uuid.UUID, list[CorrectiveActionUpdate]] = {a.id: [] for a in actions}
    for row in session.scalars(
        select(CorrectiveActionUpdate)
        .where(
            CorrectiveActionUpdate.organization_id == organization_id,
            CorrectiveActionUpdate.action_id.in_(list(updates)),
        )
        .order_by(CorrectiveActionUpdate.recorded_at.desc(), CorrectiveActionUpdate.id.desc())
    ):
        updates[row.action_id].append(row)
    return [_out(a, updates[a.id]) for a in actions]


def corrective_actions(
    session: Session, organization_id: uuid.UUID, parent: Parent
) -> list[CorrectiveActionOut]:
    """Open ones first, soonest date first; then the closed ones, latest first."""
    actions = session.scalars(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == organization_id, parent.holds()
        )
    ).all()
    out = _with_history(session, organization_id, actions)
    still_open = [a for a in out if a.status == "open"]
    closed = [a for a in out if a.status != "open"]
    still_open.sort(key=lambda a: (a.due_on is None, a.due_on or date.max, a.created_at))
    closed.sort(key=lambda a: a.history[0].recorded_at, reverse=True)
    return still_open + closed


def open_actions(
    session: Session, organization_id: uuid.UUID
) -> list[tuple[CorrectiveAction, CorrectiveActionUpdate]]:
    """Every open action with its current state (Mi trabajo, due notices), of a risk or of a
    framework the organization can open: nobody is reminded of what they cannot close."""
    latest = session.scalars(
        select(CorrectiveActionUpdate)
        .where(CorrectiveActionUpdate.organization_id == organization_id)
        .ext(distinct_on(CorrectiveActionUpdate.action_id))
        .order_by(
            CorrectiveActionUpdate.action_id,
            CorrectiveActionUpdate.recorded_at.desc(),
            CorrectiveActionUpdate.id.desc(),
        )
    )
    current = {u.action_id: u for u in latest if u.status == "open"}
    actions = session.scalars(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == organization_id,
            CorrectiveAction.id.in_(list(current)),
        )
    )
    found = [(a, current[a.id]) for a in actions]
    usable = {f.key for f in active_frameworks(session)}
    usable &= {
        key
        for key in {a.framework_key for a, _ in found}
        if key is not None and grants_framework(session, organization_id, key)
    }
    return [(a, s) for a, s in found if a.framework_key is None or a.framework_key in usable]


def _get(
    session: Session, organization_id: uuid.UUID, parent: Parent, action_id: uuid.UUID
) -> tuple[CorrectiveAction, CorrectiveActionOut]:
    """An action about to change. Changes to one action run one at a time, each on the state the
    last one left: the lock is held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"corrective_action:{action_id}"},
    )
    action = session.scalar(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == organization_id,
            parent.holds(),
            CorrectiveAction.id == action_id,
        )
    )
    if action is None:
        raise HTTPException(404, detail={"code": "compliance.action_not_found"})
    return action, _with_history(session, organization_id, [action])[0]


def check_owner(session: Session, organization_id: uuid.UUID, owner: uuid.UUID | None) -> None:
    """An owner can close the action: an auditor only reads."""
    if owner is not None and not can_contribute(session, organization_id, owner):
        raise HTTPException(422, detail={"code": "compliance.owner_not_member"})


def _write(  # noqa: PLR0913 - one row: what changed, by whom, and its audit verb
    session: Session,
    member: Member,
    action: CorrectiveAction,
    verb: str,
    *,
    status: ActionStatus,
    plan: ActionPlanIn,
    note: str = "",
) -> CorrectiveActionOut:
    """Add the change and its audit event, and return the action as it now stands."""
    session.add(
        CorrectiveActionUpdate(
            organization_id=member.organization_id,
            action_id=action.id,
            status=status,
            owner_user_id=plan.owner_user_id,
            due_on=plan.due_on,
            note=note,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
        )
    )
    session.flush()
    record(
        session,
        organization_id=member.organization_id,
        action=f"corrective_action.{verb}",
        target_type="corrective_action",
        target_id=str(action.id),
        actor_user_id=member.user_id,
        metadata={
            "framework": action.framework_key,
            "risk": str(action.risk_id) if action.risk_id else None,
            "status": status,
            "has_owner": plan.owner_user_id is not None,
            "has_due": plan.due_on is not None,
        },
    )
    return _with_history(session, member.organization_id, [action])[0]


def add_action(
    session: Session, member: Member, parent: Parent, body: ActionPlanIn, **content: str | None
) -> CorrectiveActionOut:
    check_owner(session, member.organization_id, body.owner_user_id)
    action = CorrectiveAction(
        organization_id=member.organization_id,
        framework_key=parent.framework_key,
        risk_id=parent.risk_id,
        created_by=member.user_id,
        **content,
    )
    session.add(action)
    session.flush()
    session.refresh(action)
    return _write(session, member, action, "created", status="open", plan=body)


def plan_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionPlanIn
) -> CorrectiveActionOut:
    """Who does it and by when; None clears either."""
    action, now = _get(session, member.organization_id, parent, action_id)
    if now.status != "open":
        raise HTTPException(409, detail={"code": "compliance.action_closed"})
    if body.owner_user_id != now.owner_user_id:  # someone who left may stay named
        check_owner(session, member.organization_id, body.owner_user_id)
    return _write(session, member, action, "planned", status="open", plan=body)


def close_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionCloseIn
) -> CorrectiveActionOut:
    """An admin closes any action; its owner closes it as done, never as dropped."""
    action, now = _get(session, member.organization_id, parent, action_id)
    if member.role == Role.MEMBER and (
        now.owner_user_id != member.user_id or body.outcome != "done"
    ):
        raise HTTPException(403, detail={"code": "compliance.action_not_yours"})
    if now.status != "open":
        raise HTTPException(409, detail={"code": "compliance.action_closed"})
    plan = ActionPlanIn(owner_user_id=now.owner_user_id, due_on=now.due_on)
    return _write(session, member, action, "closed", status=body.outcome, plan=plan, note=body.note)


def reopen_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionNoteIn
) -> CorrectiveActionOut:
    action, now = _get(session, member.organization_id, parent, action_id)
    if now.status == "open":
        raise HTTPException(409, detail={"code": "compliance.action_open"})
    plan = ActionPlanIn(owner_user_id=now.owner_user_id, due_on=now.due_on)
    return _write(session, member, action, "reopened", status="open", plan=plan, note=body.note)


@router.get("")
def list_corrective_actions(
    framework_key: str, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[CorrectiveActionOut]:
    _framework(session, framework_key)
    return corrective_actions(session, member.organization_id, Parent(framework_key))


def open_corrective_action(
    session: Session, member: Member, framework_key: str, body: ActionIn
) -> CorrectiveActionOut:
    """The caller has checked that the member is an admin and the plan grants the framework."""
    _framework(session, framework_key)
    if body.requirement_code is not None:
        requirement_of(session, framework_key, body.requirement_code)
    return add_action(
        session,
        member,
        Parent(framework_key),
        body,
        title=body.title,
        detail=body.detail,
        requirement_code=body.requirement_code,
    )


@router.post("", status_code=201)
def create_corrective_action(
    framework_key: str,
    body: ActionIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CorrectiveActionOut:
    return open_corrective_action(session, member, framework_key, body)


@router.post("/{action_id}/plan", status_code=201)
def plan_corrective_action(
    framework_key: str,
    action_id: uuid.UUID,
    body: ActionPlanIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CorrectiveActionOut:
    _framework(session, framework_key)
    return plan_action(session, member, Parent(framework_key), action_id, body)


@router.post("/{action_id}/close", status_code=201)
def close_corrective_action(
    framework_key: str,
    action_id: uuid.UUID,
    body: ActionCloseIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> CorrectiveActionOut:
    _framework(session, framework_key)
    return close_action(session, member, Parent(framework_key), action_id, body)


@router.post("/{action_id}/reopen", status_code=201)
def reopen_corrective_action(
    framework_key: str,
    action_id: uuid.UUID,
    body: ActionNoteIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> CorrectiveActionOut:
    _framework(session, framework_key)
    return reopen_action(session, member, Parent(framework_key), action_id, body)


def _risk_titles(
    session: Session, organization_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    rows = session.scalars(
        select(RiskVersion)
        .where(RiskVersion.organization_id == organization_id, RiskVersion.risk_id.in_(ids))
        .ext(distinct_on(RiskVersion.risk_id))
        .order_by(RiskVersion.risk_id, RiskVersion.recorded_at.desc(), RiskVersion.id)
    )
    return {row.risk_id: row.title for row in rows}


@my_router.get("/my-work/corrective-actions")
def my_corrective_actions(
    member: Annotated[Member, Depends(require_role(Role.MEMBER))], session: DbSession
) -> list[MyAction]:
    """The open actions the signed-in person owns, soonest first: those of risks and of the
    frameworks in use."""
    names = {f.key: f.name for f in active_frameworks(session)}
    found = [
        (action, state)
        for action, state in open_actions(session, member.organization_id)
        if state.owner_user_id == member.user_id
    ]
    risks = _risk_titles(
        session, member.organization_id, [a.risk_id for a, _ in found if a.risk_id]
    )
    mine = [
        MyAction(
            id=action.id,
            framework_key=action.framework_key,
            framework_name=names.get(action.framework_key) if action.framework_key else None,
            risk_id=action.risk_id,
            risk_title=risks.get(action.risk_id) if action.risk_id else None,
            requirement_code=action.requirement_code,
            title=action.title,
            due_on=state.due_on,
        )
        for action, state in found
    ]
    mine.sort(key=lambda a: (a.due_on is None, a.due_on or date.max, a.title))
    return mine
