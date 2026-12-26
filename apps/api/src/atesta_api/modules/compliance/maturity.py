"""Maturity of a framework's measures, for its yearly status report (status-report-exchange spec).

The scale is pack content (rule 9). A person records each level in the measure's assessment;
Grulla computes the two indices the pack's guide defines and decides nothing (ADR-005).
"""

import csv
import io
import uuid
from typing import Annotated

from atesta_core import maturity
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.register import (
    NOT_A_CERTIFICATION,
    MaturityScaleOut,
    _assessments,
    _cell,
    _framework,
    _profile_levels,
    _proposal,
    _requirements,
    _scope,
    maturity_scale,
)
from atesta_api.modules.identity.api import Member, require_member
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import message

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)


class MaturityRow(BaseModel):
    code: str
    title_es: str
    applies: bool | None  # None: neither a decision nor a proposal
    required: bool  # the recorded scope requires it
    level: str | None
    points: int | None
    adjusted: float | None  # against what the category requires; None without a category


class IndexOut(BaseModel):
    value: float | None
    rated: int
    total: int
    target: int


class MaturityReport(BaseModel):
    framework_key: str
    framework_name: str
    framework_status: str  # `draft`: not validated
    scale: MaturityScaleOut
    category: str | None
    undecided: int
    maturity: IndexOut | None  # both need the category, which sets their targets
    compliance: IndexOut | None
    rows: list[MaturityRow]


def maturity_report(session: Session, org: uuid.UUID, framework_key: str) -> MaturityReport:
    framework = _framework(session, framework_key)
    scale = maturity_scale(framework)
    if scale is None:
        raise HTTPException(404, detail={"code": "compliance.maturity_unavailable"})
    scope = _scope(session, org, framework_key)
    profile = _profile_levels(framework, scope)
    assessments = _assessments(session, org, framework_key)
    points = {level.key: level.points for level in scale.levels}
    category = scope.axis_values.get(scale.category_axis) if scope else None
    needed = points.get(scale.required_by_category.get(category or "", ""))
    rows = []
    for requirement in _requirements(session, framework_key):
        proposal = _proposal(requirement, scope, profile)
        assessment = assessments.get(requirement.code)
        decision = assessment.applicability if assessment else proposal.decision
        level = assessment.maturity if assessment else None
        own = points.get(level) if level else None
        rows.append(
            MaturityRow(
                code=requirement.code,
                title_es=requirement.title_es,
                applies=None if decision == "undecided" else decision == "applies",
                required=proposal.decision == "applies",
                level=level if own is not None else None,
                points=own,
                adjusted=round(maturity.adjusted(own, needed), 2)
                if own is not None and needed
                else None,
            )
        )
    measures = [maturity.Measure(r.applies is True, r.required, r.points) for r in rows]
    return MaturityReport(
        framework_key=framework.key,
        framework_name=framework.name,
        framework_status=framework.status,
        scale=scale,
        category=category,
        undecided=sum(r.applies is None for r in rows),
        maturity=_out(maturity.maturity_index(measures), needed) if needed else None,
        compliance=_out(maturity.compliance_index(measures, needed), scale.compliance_target)
        if needed
        else None,
        rows=rows,
    )


def _out(index: maturity.Index, target: int) -> IndexOut:
    return IndexOut(value=index.value, rated=index.rated, total=index.total, target=target)


@router.get("/maturity")
def read_maturity(
    framework_key: str, member: Annotated[Member, Depends(require_member)], session: DbSession
) -> MaturityReport:
    return maturity_report(session, member.organization_id, framework_key)


@router.get("/maturity.csv", response_class=Response)
def maturity_csv(
    framework_key: str,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> Response:
    """The rows for typing into the report. Official titles stay
    Spanish."""
    report = maturity_report(session, member.organization_id, framework_key)

    def say(key: str) -> str:
        return message(f"maturity.{key}")

    def number(value: float | None) -> str:
        text = "" if value is None else f"{value:g}"
        return text

    def yes_no(value: bool | None) -> str:
        return "" if value is None else say("yes" if value else "no")

    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 byte order mark: Excel then reads accents correctly
    writer = csv.writer(buffer)
    writer.writerow([f"# {NOT_A_CERTIFICATION}"])
    if report.framework_status == "draft":
        writer.writerow([f"# {message('statement.not_validated')}"])
    writer.writerow([f"# {say('category')}", report.category or ""])
    for key, index in (("maturity", report.maturity), ("compliance", report.compliance)):
        if index is not None:
            counted = say("counted").format(rated=index.rated, total=index.total)
            writer.writerow([f"# {say(key)}", number(index.value), counted])
    writer.writerow(say(f"columns.{field}") for field in MaturityRow.model_fields)
    for row in report.rows:
        cells = [
            row.code,
            row.title_es,
            yes_no(row.applies),
            yes_no(row.required),
            row.level,
            number(row.points),
            number(row.adjusted),
        ]
        writer.writerow(_cell(cell) for cell in cells)
    record(
        session,
        organization_id=member.organization_id,
        action="framework.maturity_exported",
        target_type="framework",
        target_id=framework_key,
        actor_user_id=member.user_id,
        metadata={
            "rows": len(report.rows),
            "rated": sum(r.points is not None for r in report.rows),
        },
    )
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": f'attachment; filename="{framework_key}-maturity.csv"'},
    )
