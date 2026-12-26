"""Reports for an authority (incident-reports spec): filled in here, returned in its workbook.

The report is catalog content and no framework is named here (rule 9). Grulla sends nothing to an
authority, decides nothing about the incident, and leaves empty what nobody recorded.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Literal

from atesta_core.reports import Answer, malformed, missing, moment, written
from atesta_core.workbook import MAX_BYTES, Column, WorkbookError, fill
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import entitlements, has_framework
from atesta_api.modules.compliance.catalog_schema import AuthorityReport as ReportDefinition
from atesta_api.modules.compliance.catalog_schema import ReportSet
from atesta_api.modules.compliance.incidents import _incident, classified_at
from atesta_api.modules.compliance.models import (
    AuthorityReport,
    AuthorityReportVersion,
    Framework,
    Incident,
)
from atesta_api.modules.compliance.plan_gate import framework_in_plan
from atesta_api.modules.compliance.scoring import active_frameworks
from atesta_api.modules.identity.api import (
    Member,
    Role,
    require_member,
    require_role,
    without_connection,
)
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession
from atesta_api.platform.limits import reads_up_to

router = APIRouter(
    prefix="/api/v1/orgs/{org_id}/frameworks/{framework_key}/reports",
    tags=["compliance"],
    dependencies=[Depends(framework_in_plan)],
)
org_router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class ReportOffer(BaseModel):
    """A report that a framework in the plan asks for."""

    framework_key: str
    framework_name: str
    report: str
    about: Literal["incident", "threat"]
    title_es: str
    title_en: str


class ReportSummary(BaseModel):
    id: uuid.UUID
    framework_key: str
    report: str
    incident_id: uuid.UUID | None
    stage: str
    missing: int  # mandatory fields of that stage without an answer
    created_at: datetime
    recorded_at: datetime


class ReportsOut(BaseModel):
    offers: list[ReportOffer]
    records: list[ReportSummary]


class NewReportIn(BaseModel):
    report: str = Field(max_length=100)
    incident_id: uuid.UUID | None = None


class AnswersIn(BaseModel):
    """Every answer of the report, by field code. A blank one clears the field."""

    version: int = Field(ge=1)  # the version these answers were typed over
    answers: dict[str, str | list[str]] = Field(max_length=200)

    @field_validator("answers")
    @classmethod
    def tidy(cls, answers: dict[str, Answer]) -> dict[str, Answer]:
        out: dict[str, Answer] = {}
        for code, answer in answers.items():
            # A browser sends the lines of a text area with CR LF.
            held = answer.replace("\r\n", "\n").strip() if isinstance(answer, str) else answer
            if held:
                out[code] = held
        return out


class ReportOut(ReportSummary):
    incident_title: str | None
    version: int
    answers: dict[str, str | list[str]]
    missing_fields: list[str]


@lru_cache(maxsize=8)
def _parsed(framework_key: str, catalog_version: str, definition: str) -> ReportSet:
    return ReportSet.model_validate_json(definition)


def _definitions(session: Session, framework_key: str) -> ReportSet:
    # As text: the cache then holds one entry for each content, not for each request.
    found = session.execute(
        select(Framework.catalog_version, Framework.attributes["reports"].astext).where(
            Framework.key == framework_key
        )
    ).one_or_none()
    if found is None or found[1] is None:
        raise _error(404, "compliance.report_not_found")
    return _parsed(framework_key, found[0] or "", found[1])


def _definition(definitions: ReportSet, code: str) -> ReportDefinition:
    found = next((r for r in definitions.reports if r.id == code), None)
    if found is None:
        raise _error(404, "compliance.report_not_found")
    return found


def _stage(definition: ReportDefinition, answers: Mapping[str, Answer]) -> str:
    held = answers.get(definition.stage_field) if definition.stage_field else None
    return held if isinstance(held, str) and held in definition.stages else definition.stages[0]


type _Current = tuple[AuthorityReport, AuthorityReportVersion]


def _current(session: Session, org: uuid.UUID) -> list[_Current]:
    """Every report with its latest version, the last one saved first."""
    latest = (
        select(AuthorityReportVersion)
        .where(AuthorityReportVersion.organization_id == org)
        .ext(distinct_on(AuthorityReportVersion.report_id))
        .order_by(AuthorityReportVersion.report_id, AuthorityReportVersion.number.desc())
    )
    versions = {v.report_id: v for v in session.scalars(latest)}
    reports = session.scalars(select(AuthorityReport).where(AuthorityReport.organization_id == org))
    return sorted(
        ((r, versions[r.id]) for r in reports), key=lambda c: c[1].recorded_at, reverse=True
    )


def _found(session: Session, org: uuid.UUID, framework_key: str, report_id: uuid.UUID) -> _Current:
    found = session.execute(
        select(AuthorityReport, AuthorityReportVersion)
        .join(AuthorityReportVersion, AuthorityReportVersion.report_id == AuthorityReport.id)
        .where(
            AuthorityReport.organization_id == org,
            AuthorityReportVersion.organization_id == org,
            AuthorityReport.framework_key == framework_key,
            AuthorityReport.id == report_id,
        )
        .order_by(AuthorityReportVersion.number.desc())
        .limit(1)
    ).one_or_none()
    if found is None:
        raise _error(404, "compliance.report_not_found")
    return found[0], found[1]


def _summary(definition: ReportDefinition, current: _Current) -> ReportSummary:
    report, version = current
    stage = _stage(definition, version.answers)
    return ReportSummary(
        id=report.id,
        framework_key=report.framework_key,
        report=report.report_code,
        incident_id=report.incident_id,
        stage=stage,
        missing=len(missing(definition.fields, version.answers, stage)),
        created_at=report.created_at,
        recorded_at=version.recorded_at,
    )


def _out(session: Session, definition: ReportDefinition, current: _Current) -> ReportOut:
    report, version = current
    summary = _summary(definition, current)
    title = None
    if report.incident_id is not None:
        title = _incident(session, report.organization_id, report.incident_id).title
    return ReportOut(
        **summary.model_dump(),
        incident_title=title,
        version=version.number,
        answers=version.answers,
        missing_fields=missing(definition.fields, version.answers, summary.stage),
    )


def _store(
    session: Session, member: Member, report_id: uuid.UUID, number: int, answers: dict[str, Answer]
) -> AuthorityReportVersion:
    version = AuthorityReportVersion(
        organization_id=member.organization_id,
        report_id=report_id,
        number=number,
        answers=answers,
        recorded_by=member.user_id,
    )
    session.add(version)
    session.flush()
    session.refresh(version)
    return version


def _audit(session: Session, member: Member, action: str, report: AuthorityReport) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="authority_report",
        target_id=str(report.id),
        actor_user_id=member.user_id,
        metadata={"framework": report.framework_key, "report": report.report_code},
    )


def _first_answers(
    session: Session,
    org: uuid.UUID,
    framework_key: str,
    definition: ReportDefinition,
    incident: Incident | None,
) -> dict[str, Answer]:
    """What is already recorded: the last report's entity and contacts, and the incident's times."""
    last = next(
        (
            v.answers
            for r, v in _current(session, org)
            if (r.framework_key, r.report_code) == (framework_key, definition.id)
        ),
        {},
    )
    answers: dict[str, Answer] = {
        f.code: last[f.code] for f in definition.fields if f.carried and f.code in last
    }
    if definition.stage_field is not None:
        answers[definition.stage_field] = definition.stages[0]
    if incident is not None:
        known: dict[str, datetime | None] = {
            "aware_at": incident.aware_at,
            "classified_at": classified_at(session, org, incident.id),
        }
        for field in definition.fields:
            if field.from_incident == "reference":
                answers[field.code] = f"INC-{incident.aware_at:%Y%m%d}-{incident.id.hex[:8]}"
            elif field.from_incident is not None:
                at = known[field.from_incident]
                if at is not None:
                    answers[field.code] = moment(at)
    return answers


# --- routes --------------------------------------------------------------------------------


@org_router.get("/authority-reports")
def list_reports(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> ReportsOut:
    """The reports the plan's frameworks ask for, and those this organization has started."""
    org = member.organization_id
    held = entitlements(session, org)
    keys = [
        f.key
        for f in active_frameworks(session)
        if has_framework(held.plan, f.key, addons=held.addons)
    ]
    rows = session.execute(
        select(
            Framework.key,
            Framework.name,
            Framework.catalog_version,
            Framework.attributes["reports"].astext,
        )
        .where(Framework.key.in_(keys), Framework.attributes["reports"].is_not(None))
        .order_by(Framework.key)
    )
    offers: list[ReportOffer] = []
    definitions: dict[tuple[str, str], ReportDefinition] = {}
    for key, name, version, content in rows:
        for report in _parsed(key, version or "", content).reports:
            definitions[key, report.id] = report
            offers.append(
                ReportOffer(
                    framework_key=key,
                    framework_name=name,
                    report=report.id,
                    about=report.about,
                    title_es=report.title_es,
                    title_en=report.title_en,
                )
            )
    return ReportsOut(
        offers=offers,
        records=[
            _summary(definitions[r.framework_key, r.report_code], (r, v))
            for r, v in _current(session, org)
            if (r.framework_key, r.report_code) in definitions
        ],
    )


@router.get("")
def read_reports(framework_key: str, session: DbSession) -> ReportSet:
    """The fields, stages and options: the same for every organization."""
    return _definitions(session, framework_key)


@router.post("/records", status_code=201)
def start_report(
    framework_key: str,
    body: NewReportIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ReportOut:
    org = member.organization_id
    definition = _definition(_definitions(session, framework_key), body.report)
    if (definition.about == "incident") != (body.incident_id is not None):
        raise _error(422, "compliance.report_incident")
    incident = _incident(session, org, body.incident_id) if body.incident_id else None
    answers = _first_answers(session, org, framework_key, definition, incident)
    report = AuthorityReport(
        organization_id=org,
        framework_key=framework_key,
        report_code=definition.id,
        incident_id=body.incident_id,
        created_by=member.user_id,
    )
    try:
        with session.begin_nested():
            session.add(report)
            session.flush()
    except IntegrityError:
        raise _error(409, "compliance.report_exists") from None
    session.refresh(report)
    version = _store(session, member, report.id, 1, answers)
    _audit(session, member, "authority_report.started", report)
    return _out(session, definition, (report, version))


@router.get("/records/{report_id}")
def read_report(
    framework_key: str,
    report_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> ReportOut:
    definitions = _definitions(session, framework_key)
    current = _found(session, member.organization_id, framework_key, report_id)
    return _out(session, _definition(definitions, current[0].report_code), current)


@router.put("/records/{report_id}")
def save_report(
    framework_key: str,
    report_id: uuid.UUID,
    body: AnswersIn,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> ReportOut:
    """Every answer, as a new version; saving without a change records nothing."""
    definitions = _definitions(session, framework_key)
    report, version = _found(session, member.organization_id, framework_key, report_id)
    definition = _definition(definitions, report.report_code)
    if body.version != version.number:
        raise _error(409, "compliance.report_changed")
    options = {
        name: frozenset(o.code for o in items) for name, items in definitions.options.items()
    }
    bad = malformed(definition.fields, body.answers, options)
    if bad:
        raise HTTPException(422, detail={"code": "compliance.report_answers", "columns": bad})
    if body.answers != version.answers:
        try:
            with session.begin_nested():
                version = _store(session, member, report.id, version.number + 1, body.answers)
        except IntegrityError:  # somebody saved between the read and this write
            raise _error(409, "compliance.report_changed") from None
        _audit(session, member, "authority_report.saved", report)
    return _out(session, definition, (report, version))


def _filled(
    session: Session, member: Member, framework_key: str, report_id: uuid.UUID, content: bytes
) -> bytes:
    definitions = _definitions(session, framework_key)
    report, version = _found(session, member.organization_id, framework_key, report_id)
    definition = _definition(definitions, report.report_code)
    texts = {
        name: {o.code: o.written or o.en or o.code for o in items}
        for name, items in definitions.options.items()
    }
    columns = [
        Column(
            field.sheet,
            field.column,
            field.code,
            tuple(written(field, version.answers[field.code], texts))
            if field.code in version.answers
            else (),
        )
        for field in definition.fields
    ]
    book = definition.workbook
    try:
        filled = fill(content, columns, code_row=book.code_row, first_row=book.first_row)
    except WorkbookError:
        raise _error(422, "compliance.report_workbook") from None
    _audit(session, member, "authority_report.filled", report)
    return filled


@router.post(
    "/records/{report_id}/workbook",
    response_class=Response,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {XLSX: {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
@reads_up_to(MAX_BYTES)
async def fill_workbook(
    framework_key: str,
    report_id: uuid.UUID,
    request: Request,
    member: Annotated[Member, Depends(require_role(Role.MEMBER))],
    session: DbSession,
) -> Response:
    """The authority's workbook, chosen by the person, with the saved answers in it. The file is
    neither stored nor logged, and Grulla sends it to nobody."""
    declared = request.headers.get("content-length", "")
    if not declared.isdigit() or int(declared) > MAX_BYTES:
        raise _error(413, "compliance.report_workbook_size")
    async with without_connection(request):
        content = await request.body()
    filled = await run_in_threadpool(_filled, session, member, framework_key, report_id, content)
    return Response(filled, media_type=XLSX)
