"""Hand over the work of a person who leaves (customer-experience spec, #715).

What they have in their name goes to whoever an administrator chooses for each kind, or to nobody,
in the same transaction as the removal. Each kind keeps its own writer, so every change has its
history and its audit event, and what the person recorded keeps its author.
"""

import uuid
from collections import defaultdict
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.corrective import (
    ActionChangeIn,
    OwnerAndDateIn,
    Parent,
    check_owner,
    open_actions,
    plan_action,
)
from atesta_api.modules.compliance.models import CorrectiveAction, RequirementAssignment
from atesta_api.modules.compliance.objectives import hand_over_objective, owned_objectives
from atesta_api.modules.compliance.record_owners import (
    RecordOwnerIn,
    RecordRef,
    record_owners,
    set_record_owner,
)
from atesta_api.modules.compliance.register import (
    AssignmentIn,
    _assign,
    _assignments,
    _requirements,
)
from atesta_api.modules.compliance.risk_register import hand_over_risk, owned_risks
from atesta_api.modules.compliance.supplier_followups import plan_followup
from atesta_api.modules.compliance.supplier_state import open_followups
from atesta_api.modules.identity.api import Member, Role, detach_member, is_member, require_role
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/members/{user_id}", tags=["compliance"])
WorkKind = Literal["measures", "tasks", "records", "risks", "objectives", "followups"]
Admin = Annotated[Member, Depends(require_role(Role.ADMIN))]


class MemberWork(BaseModel):
    """How many pieces of each kind are in the person's name."""

    measures: int
    tasks: int  # corrective actions of a framework or a risk included
    records: int
    risks: int
    objectives: int
    followups: int


class DepartureIn(BaseModel):
    """Who takes each kind; a kind that is not named, or is null, is left without an owner."""

    hand_to: dict[WorkKind, uuid.UUID | None] = {}


def _measures(
    session: Session, org: uuid.UUID, user_id: uuid.UUID
) -> dict[tuple[str, date | None], list[str]]:
    """Their measures, by framework and date: an assignment names both."""
    keys = session.scalars(
        select(RequirementAssignment.framework_key)
        .where(
            RequirementAssignment.organization_id == org,
            RequirementAssignment.owner_user_id == user_id,
        )
        .distinct()
    ).all()
    found: dict[tuple[str, date | None], list[str]] = defaultdict(list)
    for key in sorted(keys):
        still = {r.code for r in _requirements(session, key)}
        for code, given in _assignments(session, org, key).items():
            if given.owner_user_id == user_id and code in still:
                found[(key, given.due_on)].append(code)
    return found


def _actions(session: Session, org: uuid.UUID, user_id: uuid.UUID) -> list[CorrectiveAction]:
    return [a for a, now in open_actions(session, org) if now.owner_user_id == user_id]


def _records(session: Session, org: uuid.UUID, user_id: uuid.UUID) -> list[RecordRef]:
    return [ref for ref, owner in record_owners(session, org).items() if owner == user_id]


@router.get("/work")
def read_member_work(user_id: uuid.UUID, member: Admin, session: DbSession) -> MemberWork:
    org = member.organization_id
    if not is_member(session, org, user_id):
        raise HTTPException(404, detail={"code": "identity.not_found"})
    return MemberWork(
        measures=sum(len(codes) for codes in _measures(session, org, user_id).values()),
        tasks=len(_actions(session, org, user_id)),
        records=len(_records(session, org, user_id)),
        risks=len(owned_risks(session, org, user_id)),
        objectives=len(owned_objectives(session, org, user_id)),
        followups=sum(now.owner_user_id == user_id for _, now in open_followups(session, org)),
    )


def _hand_over(session: Session, member: Member, user_id: uuid.UUID, body: DepartureIn) -> None:
    org = member.organization_id
    to = body.hand_to.get
    for (key, due), codes in _measures(session, org, user_id).items():
        _assign(session, member, key, codes, AssignmentIn(owner_user_id=to("measures"), due_on=due))
    for action, now in open_actions(session, org):
        if now.owner_user_id == user_id:
            plan_action(
                session,
                member,
                Parent(framework_key=action.framework_key, risk_id=action.risk_id),
                action.id,
                ActionChangeIn(
                    owner_user_id=to("tasks"), starts_on=now.starts_on, due_on=now.due_on
                ),
            )
    for kind, record_id in _records(session, org, user_id):
        set_record_owner(
            RecordOwnerIn(kind=kind, record_id=record_id, owner_user_id=to("records")),
            member,
            session,
        )
    for risk_id in owned_risks(session, org, user_id):
        hand_over_risk(session, member, risk_id, to("risks"))
    for objective_id in owned_objectives(session, org, user_id):
        hand_over_objective(session, member, objective_id, to("objectives"))
    for followup, chased in open_followups(session, org):
        if chased.owner_user_id == user_id:
            plan_followup(
                followup.supplier_id,
                followup.id,
                OwnerAndDateIn(owner_user_id=to("followups"), due_on=chased.due_on),
                member,
                session,
            )


@router.post("/departure", status_code=204)
def record_departure(
    user_id: uuid.UUID, body: DepartureIn, member: Admin, session: DbSession
) -> Response:
    """Hand over and remove, or neither: the removal comes last, since only the work of a member
    counts as somebody's, and a removal that is refused undoes the rest."""
    for heir in {h for h in body.hand_to.values() if h is not None}:
        if heir == user_id:
            raise HTTPException(422, detail={"code": "compliance.owner_not_member"})
        check_owner(session, member.organization_id, heir)
    _hand_over(session, member, user_id, body)
    detach_member(session, member, user_id)
    return Response(status_code=204)
