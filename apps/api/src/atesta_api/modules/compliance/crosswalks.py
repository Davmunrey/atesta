"""Published relations between two packs, read next to the register (framework-crosswalk spec).

Context only: a related reference shows what the organization recorded in the other framework.
Nothing here proposes, writes or scores an assessment (ADR-005), and no framework is named (rule 9).
"""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import entitlements, has_framework
from atesta_api.modules.compliance.catalog_schema import Crosswalk
from atesta_api.modules.compliance.models import Framework, Requirement
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.register import (
    AssessmentOut,
    GuideRef,
    Implementation,
    _assessments,
)
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import Member, require_member
from atesta_api.platform.db import DbSession

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)

type RelatedState = Implementation | Literal["not_applicable"]


class RelatedReference(BaseModel):
    code: str
    main: bool
    title_es: str | None = None
    title_en: str | None = None
    state: RelatedState | None = None  # the organization's own record; None when there is none


class CrosswalkItem(BaseModel):
    code: str
    level: Literal["analogous", "partial", "none"]
    related: list[RelatedReference]
    refs: list[GuideRef]
    note_es: str | None
    note_en: str | None


class CrosswalkOut(BaseModel):
    framework_key: str
    framework_name: str
    readable: bool  # False: the plan or the catalog closes the other framework; codes only
    source: str
    limits_es: str
    limits_en: str
    reviewed_by: str | None
    reviewed_on: date | None
    items: list[CrosswalkItem]


def recorded_state(assessment: AssessmentOut | None) -> RelatedState | None:
    if assessment is None:
        return None
    if assessment.applicability == "not_applicable":
        return "not_applicable"
    return assessment.implementation


def _readable(session: Session, member: Member, framework_key: str) -> bool:
    held = entitlements(session, member.organization_id)
    return framework_key in {f.key for f in active_frameworks(session)} and has_framework(
        held.plan, framework_key, addons=held.addons
    )


def _crosswalk(session: Session, member: Member, crosswalk: Crosswalk) -> CrosswalkOut:
    other = crosswalk.framework
    framework = session.get(Framework, other)
    readable = _readable(session, member, other)
    titles: dict[str, Requirement] = {}
    recorded: dict[str, AssessmentOut] = {}
    if readable:
        rows = session.scalars(
            select(Requirement).where(
                Requirement.framework_key == other, Requirement.retired_at.is_(None)
            )
        )
        titles = {r.code: r for r in rows}
        recorded = _assessments(session, member.organization_id, other)

    def related(code: str, main: bool) -> RelatedReference:
        title = titles.get(code)
        return RelatedReference(
            code=code,
            main=main,
            title_es=title.title_es if title else None,
            title_en=title.title_en if title else None,
            state=recorded_state(recorded.get(code)),
        )

    return CrosswalkOut(
        framework_key=other,
        framework_name=framework.name if framework else other,
        readable=readable,
        source=crosswalk.source,
        limits_es=crosswalk.limits_es,
        limits_en=crosswalk.limits_en,
        reviewed_by=crosswalk.reviewed_by,
        reviewed_on=crosswalk.reviewed_on,
        items=[
            CrosswalkItem(
                code=row.requirement,
                level=row.level,
                related=[related(c, True) for c in row.main]
                + [related(c, False) for c in row.supporting],
                refs=[
                    GuideRef(
                        guide=crosswalk.guide,
                        edition=crosswalk.edition,
                        section=ref.section,
                        page=ref.page,
                    )
                    for ref in row.refs
                ],
                note_es=row.note_es,
                note_en=row.note_en,
            )
            for row in crosswalk.rows
        ],
    )


@router.get("/crosswalks")
def read_crosswalks(
    framework_key: str, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[CrosswalkOut]:
    framework = session.get(Framework, framework_key)
    raw = framework.attributes.get("crosswalks", []) if framework else []
    return [_crosswalk(session, member, Crosswalk.model_validate(c)) for c in raw]
