"""Corrective actions of a framework (requirement-register spec, "Corrective actions"), tasks of a
risk (risk-register spec) and tasks of neither (work-plan spec): one record, one set of rules.

What the reviewer of a self-assessment asks to be corrected, as tasks: an owner, a due date and
an outcome. An action is fixed once written, and each change adds a row, so the history is the
record. Nothing here changes a score (ADR-005) or names a framework (rule 9). Titles, details
and notes are customer content: returned to members, never logged or copied into audit metadata.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import ColumnElement, and_, func, select, text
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
from atesta_api.modules.notifications.api import queue_event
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
    """What an action belongs to: a framework, a risk or neither. Without either it is a task given
    to a person, or one that a failure proposed (linked-records spec): both are changed alike."""

    framework_key: str | None = None
    risk_id: uuid.UUID | None = None
    control_key: str | None = None  # what a new task corrects; `holds` finds it as a task
    continuity_test_id: uuid.UUID | None = None

    def holds(self) -> ColumnElement[bool]:
        if self.risk_id is not None:
            return CorrectiveAction.risk_id == self.risk_id
        if self.framework_key is not None:
            return CorrectiveAction.framework_key == self.framework_key
        return and_(CorrectiveAction.framework_key.is_(None), CorrectiveAction.risk_id.is_(None))


class OwnerAndDateIn(BaseModel):
    owner_user_id: uuid.UUID | None = None
    due_on: date | None = None


class ActionPlanIn(OwnerAndDateIn):
    starts_on: date | None = None


class ActionChangeIn(ActionPlanIn):
    note: str = ""  # what the next person needs to know

    @field_validator("note")
    @classmethod
    def note_text(cls, value: str) -> str:
        return _clean(value, 2000)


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
    starts_on: date | None = None  # a supplier's follow-up has none
    due_on: date | None
    note: str
    recorded_by: uuid.UUID
    recorded_at: datetime


class CorrectiveActionOut(BaseModel):
    id: uuid.UUID
    title: str
    detail: str
    requirement_code: str | None
    created_by: uuid.UUID
    created_at: datetime
    status: ActionStatus
    owner_user_id: uuid.UUID | None
    starts_on: date | None
    due_on: date | None
    history: list[ActionUpdateOut]  # newest first; the first one is the current state


class MyAction(BaseModel):
    id: uuid.UUID
    framework_key: str | None
    framework_name: str | None
    risk_id: uuid.UUID | None
    risk_title: str | None
    requirement_code: str | None
    from_failure: bool  # a failing control or a test proposed it (linked-records spec)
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
        created_by=action.created_by,
        created_at=action.created_at,
        status=history[0].status,
        owner_user_id=history[0].owner_user_id,
        starts_on=history[0].starts_on,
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
    states = actions_with_history(session, organization_id, actions)
    return {
        a.id: (a.framework_key, state)
        for a, state in zip(actions, states, strict=True)
        if a.framework_key is not None  # a risk's action belongs to no framework
    }


def actions_with_history(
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
    out = actions_with_history(session, organization_id, actions)
    still_open = [a for a in out if a.status == "open"]
    closed = [a for a in out if a.status != "open"]
    still_open.sort(key=lambda a: (a.due_on is None, a.due_on or date.max, a.created_at))
    closed.sort(key=lambda a: a.history[0].recorded_at, reverse=True)
    return still_open + closed


def usable_frameworks(
    session: Session, organization_id: uuid.UUID, keys: set[str | None]
) -> dict[str, str]:
    """The names of those of these frameworks that are published and in the organization's plan."""
    return {
        f.key: f.name
        for f in active_frameworks(session)
        if f.key in keys and grants_framework(session, organization_id, f.key)
    }


def corrects(action: CorrectiveAction) -> bool:
    """Whether it corrects something: of a framework, a risk, a failing control or a test. A
    general task does not: it is not counted with them in the report or the management review
    (work-plan spec)."""
    return any(
        origin is not None
        for origin in (
            action.framework_key,
            action.risk_id,
            action.control_key,
            action.continuity_test_id,
        )
    )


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
    usable = usable_frameworks(session, organization_id, {a.framework_key for a, _ in found})
    return [(a, s) for a, s in found if a.framework_key is None or a.framework_key in usable]


def action_givers(
    session: Session, organization_id: uuid.UUID, action_ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, uuid.UUID]:
    """Who gave each action to the person who has it now; one that nobody has is not here."""
    rows = session.execute(
        select(
            CorrectiveActionUpdate.action_id,
            CorrectiveActionUpdate.owner_user_id,
            CorrectiveActionUpdate.recorded_by,
        )
        .where(
            CorrectiveActionUpdate.organization_id == organization_id,
            CorrectiveActionUpdate.action_id.in_(list(action_ids)),
        )
        .order_by(CorrectiveActionUpdate.recorded_at, CorrectiveActionUpdate.id)
    )
    owner: dict[uuid.UUID, uuid.UUID | None] = {}
    giver: dict[uuid.UUID, uuid.UUID] = {}
    for row in rows:
        if row.owner_user_id != owner.get(row.action_id):
            giver[row.action_id] = row.recorded_by
        owner[row.action_id] = row.owner_user_id
    return {action: who for action, who in giver.items() if owner[action] is not None}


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
    return action, actions_with_history(session, organization_id, [action])[0]


def lock_origin(session: Session, organization_id: uuid.UUID, origin: str | uuid.UUID) -> None:
    """One at a time decides on the task of a failure; held until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"task_origin:{organization_id}:{origin}"},
    )


def origin_actions(
    session: Session, organization_id: uuid.UUID
) -> dict[str | uuid.UUID, list[CorrectiveActionOut]]:
    """The actions a failure proposed, by its control's key or its test's id."""
    actions = session.scalars(
        select(CorrectiveAction).where(
            CorrectiveAction.organization_id == organization_id,
            func.num_nonnulls(CorrectiveAction.control_key, CorrectiveAction.continuity_test_id)
            > 0,
        )
    ).all()
    out: dict[str | uuid.UUID, list[CorrectiveActionOut]] = {}
    states = actions_with_history(session, organization_id, actions)
    for action, state in zip(actions, states, strict=True):
        origin = action.control_key or action.continuity_test_id
        if origin is not None:
            out.setdefault(origin, []).append(state)
    return out


def check_owner(session: Session, organization_id: uuid.UUID, owner: uuid.UUID | None) -> None:
    """An owner can close the action: an auditor only reads."""
    if owner is not None and not can_contribute(session, organization_id, owner):
        raise HTTPException(422, detail={"code": "compliance.owner_not_member"})


def manages(member: Member, action: CorrectiveAction) -> bool:
    """Whoever sets the work: an admin and, for a task of neither framework nor risk, also who
    added it. Whoever has it only closes it as done or hands it on."""
    task = action.framework_key is None and action.risk_id is None
    return member.role != Role.MEMBER or (task and action.created_by == member.user_id)


def handed_on(member: Member, body: BaseModel, now: BaseModel) -> bool:
    """Whether the body only passes the work to another person: a date it names is the date it
    has. The person who sets the work is the only one who may move it."""
    kept = body.model_fields_set & {"starts_on", "due_on"}
    return getattr(body, "owner_user_id", None) not in (None, member.user_id) and all(
        getattr(body, field) == getattr(now, field) for field in kept
    )


def _check_dates(plan: ActionPlanIn) -> None:
    if plan.starts_on and plan.due_on and plan.starts_on > plan.due_on:
        raise HTTPException(422, detail={"code": "compliance.starts_after_due"})


def _write(  # noqa: PLR0913 - one row: what changed, by whom, and its audit verb
    session: Session,
    member: Member,
    action: CorrectiveAction,
    verb: str,
    *,
    status: ActionStatus,
    plan: ActionPlanIn,
    note: str = "",
    before: uuid.UUID | None = None,
) -> CorrectiveActionOut:
    """Add the change and its audit event, and return the action as it now stands. A person who
    did not have it `before` and is given it by someone else is told (work-plan spec)."""
    session.add(
        CorrectiveActionUpdate(
            organization_id=member.organization_id,
            action_id=action.id,
            status=status,
            owner_user_id=plan.owner_user_id,
            starts_on=plan.starts_on,
            due_on=plan.due_on,
            note=note,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
        )
    )
    session.flush()
    told = plan.owner_user_id if plan.owner_user_id not in (None, before, member.user_id) else None
    event = record(
        session,
        organization_id=member.organization_id,
        action=f"corrective_action.{verb}",
        target_type="corrective_action",
        target_id=str(action.id),
        actor_user_id=member.user_id,
        metadata={
            "framework": action.framework_key,
            "risk": str(action.risk_id) if action.risk_id else None,
            **({"control": action.control_key} if action.control_key else {}),
            **({"test": str(action.continuity_test_id)} if action.continuity_test_id else {}),
            "corrects": corrects(action),
            "status": status,
            "has_owner": plan.owner_user_id is not None,
            "has_due": plan.due_on is not None,
            **({"assigned_to": str(told)} if told else {}),
        },
    )
    if told:
        queue_event(session, member.organization_id, event, f"corrective_action.{verb}")
    return actions_with_history(session, member.organization_id, [action])[0]


def add_action(
    session: Session,
    member: Member,
    parent: Parent,
    body: ActionPlanIn,
    **content: str | None,
) -> CorrectiveActionOut:
    check_owner(session, member.organization_id, body.owner_user_id)
    _check_dates(body)
    action = CorrectiveAction(
        organization_id=member.organization_id,
        framework_key=parent.framework_key,
        risk_id=parent.risk_id,
        control_key=parent.control_key,
        continuity_test_id=parent.continuity_test_id,
        created_by=member.user_id,
        **content,
    )
    session.add(action)
    session.flush()
    session.refresh(action)
    return _write(session, member, action, "created", status="open", plan=body)


def plan_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionChangeIn
) -> CorrectiveActionOut:
    """Who does it and by when; None clears either. Whoever has it may only hand it on."""
    action, now = _get(session, member.organization_id, parent, action_id)
    plan: ActionPlanIn = body
    if not manages(member, action):
        if now.owner_user_id != member.user_id or not handed_on(member, body, now):
            raise HTTPException(403, detail={"code": "compliance.action_not_yours"})
        plan = ActionPlanIn(
            owner_user_id=body.owner_user_id, starts_on=now.starts_on, due_on=now.due_on
        )
    if now.status != "open":
        raise HTTPException(409, detail={"code": "compliance.action_closed"})
    if body.owner_user_id != now.owner_user_id:  # someone who left may stay named
        check_owner(session, member.organization_id, body.owner_user_id)
    _check_dates(plan)
    return _write(
        session,
        member,
        action,
        "planned",
        status="open",
        plan=plan,
        note=body.note,
        before=now.owner_user_id,
    )


def _as_it_stands(now: CorrectiveActionOut) -> ActionPlanIn:
    return ActionPlanIn(owner_user_id=now.owner_user_id, starts_on=now.starts_on, due_on=now.due_on)


def close_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionCloseIn
) -> CorrectiveActionOut:
    """Whoever sets the work closes it either way; whoever has it, as done, never as dropped."""
    action, now = _get(session, member.organization_id, parent, action_id)
    if not manages(member, action) and (
        now.owner_user_id != member.user_id or body.outcome != "done"
    ):
        raise HTTPException(403, detail={"code": "compliance.action_not_yours"})
    if now.status != "open":
        raise HTTPException(409, detail={"code": "compliance.action_closed"})
    return _write(
        session,
        member,
        action,
        "closed",
        status=body.outcome,
        plan=_as_it_stands(now),
        note=body.note,
        before=now.owner_user_id,
    )


def reopen_action(
    session: Session, member: Member, parent: Parent, action_id: uuid.UUID, body: ActionNoteIn
) -> CorrectiveActionOut:
    action, now = _get(session, member.organization_id, parent, action_id)
    if not manages(member, action):
        raise HTTPException(403, detail={"code": "compliance.action_not_yours"})
    if now.status == "open":
        raise HTTPException(409, detail={"code": "compliance.action_open"})
    if origin := action.control_key or action.continuity_test_id:
        lock_origin(session, member.organization_id, origin)
        same = origin_actions(session, member.organization_id)[origin]
        if any(a.status == "open" for a in same):  # the failure was proposed again meanwhile
            raise HTTPException(409, detail={"code": "compliance.failure_has_task"})
    return _write(
        session,
        member,
        action,
        "reopened",
        status="open",
        plan=_as_it_stands(now),
        note=body.note,
        before=now.owner_user_id,
    )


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
    body: ActionChangeIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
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


def risk_titles(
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
    risks = risk_titles(session, member.organization_id, [a.risk_id for a, _ in found if a.risk_id])
    mine = [
        MyAction(
            id=action.id,
            framework_key=action.framework_key,
            framework_name=names.get(action.framework_key) if action.framework_key else None,
            risk_id=action.risk_id,
            risk_title=risks.get(action.risk_id) if action.risk_id else None,
            requirement_code=action.requirement_code,
            from_failure=bool(action.control_key or action.continuity_test_id),
            title=action.title,
            due_on=state.due_on,
        )
        for action, state in found
    ]
    mine.sort(key=lambda a: (a.due_on is None, a.due_on or date.max, a.title))
    return mine
