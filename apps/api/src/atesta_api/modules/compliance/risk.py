"""Risk analysis (risk-analysis spec): assets, threats, risk before and after safeguards, and the
formal acceptance of what remains.

People enter every judgement; Atesta looks the results up in the method's tables (ADR-005).
"""

import csv
import io
import uuid
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, date, datetime
from typing import Annotated, cast

from atesta_core import risk as core
from atesta_core.dates import add_months
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.asset_inventory import join_inventory
from atesta_api.modules.compliance.control_access import visible_controls
from atesta_api.modules.compliance.models import (
    Control,
    RiskAnalysis,
    RiskAssetRevision,
    RiskThreatRevision,
)
from atesta_api.modules.compliance.register import _cell
from atesta_api.modules.compliance.risk_method import (
    RiskMethod,
    ScaleTerm,
    Treatment,
    current_method,
    keys,
    methods,
)
from atesta_api.modules.compliance.text import collapse, filled
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, require_member, require_role, signer
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import message, words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

RISK_CONTROL = "ctl.risk_analysis"
MAX_ASSETS = 200
MAX_THREATS = 1000
MAX_REVIEW_MONTHS = 36
COLUMNS = (
    "asset",
    "asset_type",
    "owner",
    "value",
    "threat",
    "threat_title",
    "likelihood",
    "degradation",
    "risk",
    "safeguards",
    "controls",
    "residual_likelihood",
    "residual_degradation",
    "residual_risk",
    "treatment",
    "action",
    "responsible",
    "due_on",
)

type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type Reader = Annotated[Member, Depends(require_member)]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


# --- what goes in and out --------------------------------------------------------------------


class SafeguardControl(BaseModel):
    key: str
    title_es: str
    title_en: str


class MethodOut(RiskMethod):
    controls: list[SafeguardControl]  # common controls that a safeguard can name


class AnalysisIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    scope: str = Field(default="", max_length=2000)
    copy_from: uuid.UUID | None = None

    _title = field_validator("title")(filled)
    _scope = field_validator("scope")(collapse)


class AssetIn(BaseModel):
    asset_id: uuid.UUID | None = None  # None adds an asset
    revision: int | None = None  # the one the form was opened on; None for a new asset
    name: str = Field(min_length=1, max_length=200)
    asset_type: str = Field(max_length=20)
    owner: str = Field(default="", max_length=200)
    values: dict[str, str] = Field(default_factory=dict, max_length=20)
    depends_on: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_ASSETS)

    _name = field_validator("name")(filled)
    _owner = field_validator("owner")(collapse)


class ThreatRef(BaseModel):
    asset_id: uuid.UUID
    threat: str = Field(max_length=20)


class ThreatIn(ThreatRef):
    revision: int | None = None  # the one the form was opened on; None for a new threat
    likelihood: str = Field(max_length=20)
    degradation: dict[str, str] = Field(min_length=1, max_length=20)
    safeguards: str = Field(default="", max_length=2000)
    control_keys: list[str] = Field(default_factory=list, max_length=50)
    residual_likelihood: str | None = Field(default=None, max_length=20)
    residual_degradation: dict[str, str] | None = Field(default=None, max_length=20)
    treatment: Treatment | None = None
    action: str = Field(default="", max_length=1000)
    responsible: str = Field(default="", max_length=200)
    due_on: date | None = None

    _text = field_validator("safeguards", "action", "responsible")(collapse)

    @model_validator(mode="after")
    def complete(self) -> "ThreatIn":
        if (self.residual_likelihood is None) != (self.residual_degradation is None):
            raise ValueError("residual likelihood and degradation go together")
        if self.treatment not in (None, "accept") and not self.action:
            raise ValueError("a treatment other than accepting says what will be done")
        return self


class AcceptanceIn(BaseModel):
    approver_name: str = Field(min_length=1, max_length=200)
    accepted_on: date
    review_on: date
    version: int  # of the analysis on screen: nobody accepts what they did not see

    _name = field_validator("approver_name")(filled)

    @model_validator(mode="after")
    def dates(self) -> "AcceptanceIn":
        if self.accepted_on > local_today():
            raise ValueError("the acceptance is in the future")
        if not self.accepted_on < self.review_on <= add_months(self.accepted_on, MAX_REVIEW_MONTHS):
            raise ValueError("the next review is within 36 months of the acceptance")
        return self


class ExposureOut(BaseModel):
    impact: str
    risk: str


class RiskOut(BaseModel):
    risk: str | None  # the worst dimension; None when the asset has no value in any of them
    dimensions: dict[str, ExposureOut]


class ThreatOut(ThreatRef):
    revision: int
    likelihood: str
    degradation: dict[str, str]
    safeguards: str
    control_keys: list[str]
    residual_likelihood: str | None
    residual_degradation: dict[str, str] | None
    treatment: Treatment | None
    action: str
    responsible: str
    due_on: date | None
    recorded_at: datetime
    potential: RiskOut
    residual: RiskOut | None
    complete: bool


class AssetOut(BaseModel):
    asset_id: uuid.UUID
    revision: int
    name: str
    asset_type: str
    owner: str
    values: dict[str, str]
    accumulated: dict[str, str]
    depends_on: list[uuid.UUID]


class AcceptanceOut(BaseModel):
    approver_name: str
    accepted_on: date
    review_on: date
    recorded_at: datetime


class AnalysisSummary(BaseModel):
    id: uuid.UUID
    title: str
    scope: str
    method: str
    method_name: str
    copied_from: uuid.UUID | None
    superseded: bool  # a copy of it has been accepted
    created_at: datetime
    acceptance: AcceptanceOut | None
    assets: int
    threats: int
    incomplete: int
    residual: dict[str, int]  # risk level -> threats


class AnalysisOut(AnalysisSummary):
    version: int  # grows with every change to its assets or threats
    asset_rows: list[AssetOut]
    threat_rows: list[ThreatOut]


# --- reading ---------------------------------------------------------------------------------


def _assets(
    session: Session, org: uuid.UUID, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[RiskAssetRevision]]:
    r = RiskAssetRevision
    rows = session.scalars(
        select(r)
        .where(r.organization_id == org, r.analysis_id.in_(ids))
        .ext(distinct_on(r.analysis_id, r.asset_id))
        .order_by(r.analysis_id, r.asset_id, r.revision.desc())
    )
    out: dict[uuid.UUID, list[RiskAssetRevision]] = {i: [] for i in ids}
    for row in rows:
        if not row.removed:
            out[row.analysis_id].append(row)
    for assets in out.values():
        assets.sort(key=lambda a: (a.name.casefold(), str(a.asset_id)))
    return out


def _threats(
    session: Session, org: uuid.UUID, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[RiskThreatRevision]]:
    r = RiskThreatRevision
    rows = session.scalars(
        select(r)
        .where(r.organization_id == org, r.analysis_id.in_(ids))
        .ext(distinct_on(r.analysis_id, r.asset_id, r.threat))
        .order_by(r.analysis_id, r.asset_id, r.threat, r.revision.desc())
    )
    out: dict[uuid.UUID, list[RiskThreatRevision]] = {i: [] for i in ids}
    for row in rows:
        if not row.removed:
            out[row.analysis_id].append(row)
    return out


def assets_ever(session: Session, org: uuid.UUID, analysis_id: uuid.UUID) -> set[uuid.UUID]:
    """The ids an analysis has used, removed ones included: a removed asset does not come back
    with the threats it had."""
    r = RiskAssetRevision
    return set(
        session.scalars(
            select(r.asset_id)
            .where(r.organization_id == org, r.analysis_id == analysis_id)
            .distinct()
        )
    )


def current_uses(
    session: Session, org: uuid.UUID
) -> list[tuple[RiskAnalysis, list[RiskAssetRevision]]]:
    """The assets of every analysis that a later one has not replaced, latest analysis first."""
    rows = session.scalars(
        select(RiskAnalysis)
        .where(
            RiskAnalysis.organization_id == org,
            RiskAnalysis.id.not_in(_superseded(session, org)),
        )
        .order_by(RiskAnalysis.created_at.desc(), RiskAnalysis.id)
    ).all()
    assets = _assets(session, org, [r.id for r in rows])
    return [(r, assets[r.id]) for r in rows]


def replaced(
    copies: Mapping[uuid.UUID, uuid.UUID | None], accepted: Iterable[uuid.UUID]
) -> set[uuid.UUID]:
    """What the accepted analyses were copied from, through any draft in between."""
    out: set[uuid.UUID] = set()
    for analysis in accepted:
        source = copies.get(analysis)
        while source is not None and source not in out:
            out.add(source)
            source = copies.get(source)
    return out


def _superseded(session: Session, org: uuid.UUID) -> set[uuid.UUID]:
    a = RiskAnalysis
    rows = session.execute(
        select(a.id, a.copied_from, a.approved_at).where(a.organization_id == org)
    ).all()
    return replaced({r.id: r.copied_from for r in rows}, [r.id for r in rows if r.approved_at])


def _version(session: Session, org: uuid.UUID, analysis_id: uuid.UUID) -> int:
    """Every change is a new row, so their number tells one state of the analysis from the next."""
    return sum(
        session.scalar(
            select(func.count())
            .select_from(model)
            .where(model.organization_id == org, model.analysis_id == analysis_id)
        )
        or 0
        for model in (RiskAssetRevision, RiskThreatRevision)
    )


def _risk(tables: core.Tables, found: Mapping[str, core.Exposure]) -> RiskOut:
    return RiskOut(
        risk=core.worst(tables, found),
        dimensions={d: ExposureOut(impact=e.impact, risk=e.risk) for d, e in found.items()},
    )


def _threat_out(tables: core.Tables, value: core.Levels, row: RiskThreatRevision) -> ThreatOut:
    potential = _risk(tables, core.exposure(tables, value, row.likelihood, row.degradation))
    residual = None
    if row.residual_likelihood is not None and row.residual_degradation is not None:
        found = core.exposure(tables, value, row.residual_likelihood, row.residual_degradation)
        residual = _risk(tables, found)
    return ThreatOut(
        asset_id=row.asset_id,
        threat=row.threat,
        revision=row.revision,
        likelihood=row.likelihood,
        degradation=row.degradation,
        safeguards=row.safeguards,
        control_keys=row.control_keys,
        residual_likelihood=row.residual_likelihood,
        residual_degradation=row.residual_degradation,
        treatment=cast(Treatment | None, row.treatment),
        action=row.action,
        responsible=row.responsible,
        due_on=row.due_on,
        recorded_at=row.recorded_at,
        potential=potential,
        residual=residual,
        complete=residual is not None and residual.risk is not None and row.treatment is not None,
    )


def _acceptance(analysis: RiskAnalysis) -> AcceptanceOut | None:
    if analysis.approved_at is None:
        return None
    return AcceptanceOut(
        approver_name=cast(str, analysis.approver_name),
        accepted_on=cast(date, analysis.accepted_on),
        review_on=cast(date, analysis.review_on),
        recorded_at=analysis.approved_at,
    )


def _out(
    analysis: RiskAnalysis,
    assets: list[RiskAssetRevision],
    threats: list[RiskThreatRevision],
    superseded: set[uuid.UUID],
    version: int = 0,  # a list leaves it out
) -> AnalysisOut:
    method = methods()[analysis.method]
    tables = method.tables()
    live = {a.asset_id for a in assets}
    links = {a.asset_id: [i for d in a.depends_on if (i := uuid.UUID(d)) in live] for a in assets}
    value = core.accumulated(tables, {a.asset_id: a.values for a in assets}, links)
    order = {t.code: i for i, t in enumerate(method.threats)}
    position = {a.asset_id: i for i, a in enumerate(assets)}
    rows = [_threat_out(tables, value[t.asset_id], t) for t in threats if t.asset_id in live]
    rows.sort(key=lambda t: (position[t.asset_id], order.get(t.threat, len(order))))
    return AnalysisOut(
        id=analysis.id,
        title=analysis.title,
        scope=analysis.scope,
        method=method.id,
        method_name=method.name,
        copied_from=analysis.copied_from,
        superseded=analysis.id in superseded,
        created_at=analysis.created_at,
        acceptance=_acceptance(analysis),
        assets=len(assets),
        threats=len(rows),
        incomplete=sum(not t.complete for t in rows),
        residual=Counter(t.residual.risk for t in rows if t.residual and t.residual.risk),
        version=version,
        asset_rows=[
            AssetOut(
                asset_id=a.asset_id,
                revision=a.revision,
                name=a.name,
                asset_type=a.asset_type,
                owner=a.owner,
                values=a.values,
                accumulated=value[a.asset_id],
                depends_on=links[a.asset_id],
            )
            for a in assets
        ],
        threat_rows=rows,
    )


def _read(session: Session, org: uuid.UUID, analysis: RiskAnalysis) -> AnalysisOut:
    ids = [analysis.id]
    version = _version(session, org, analysis.id)  # first: a write in between then answers 409
    return _out(
        analysis,
        _assets(session, org, ids)[analysis.id],
        _threats(session, org, ids)[analysis.id],
        _superseded(session, org),
        version,
    )


def _analysis(
    session: Session, org: uuid.UUID, analysis_id: uuid.UUID, *, lock: bool = False
) -> RiskAnalysis:
    query = select(RiskAnalysis).where(
        RiskAnalysis.organization_id == org, RiskAnalysis.id == analysis_id
    )
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise _error(404, "compliance.risk_analysis_not_found")
    return row


def _open(session: Session, org: uuid.UUID, analysis_id: uuid.UUID) -> RiskAnalysis:
    """The analysis, locked for this transaction, so writes are ordered and none follows the
    acceptance."""
    analysis = _analysis(session, org, analysis_id, lock=True)
    if analysis.approved_at is not None:
        raise _error(409, "compliance.risk_analysis_approved")
    return analysis


@router.get("/risk-method")
def read_method(member: Reader, session: DbSession) -> MethodOut:
    del member  # any member may read the catalog content
    controls = session.scalars(
        select(Control).where(Control.retired_at.is_(None)).order_by(Control.key)
    ).all()
    visible = visible_controls(session, [c.key for c in controls])
    return MethodOut(
        **current_method().model_dump(),
        controls=[
            SafeguardControl(key=c.key, title_es=c.title_es, title_en=c.title_en)
            for c in controls
            if c.key in visible
        ],
    )


def analyses(session: Session, org: uuid.UUID) -> list[AnalysisSummary]:
    rows = list(
        session.scalars(
            select(RiskAnalysis)
            .where(RiskAnalysis.organization_id == org)
            .order_by(RiskAnalysis.created_at.desc(), RiskAnalysis.id)
        )
    )
    ids = [r.id for r in rows]
    assets, threats = _assets(session, org, ids), _threats(session, org, ids)
    superseded = _superseded(session, org)
    return [
        AnalysisSummary(
            **_out(r, assets[r.id], threats[r.id], superseded).model_dump(
                exclude={"version", "asset_rows", "threat_rows"}
            )
        )
        for r in rows
    ]


@router.get("/risk-analyses")
def list_analyses(member: Reader, session: DbSession) -> list[AnalysisSummary]:
    return analyses(session, member.organization_id)


@router.get("/risk-analyses/{analysis_id}")
def read_analysis(analysis_id: uuid.UUID, member: Reader, session: DbSession) -> AnalysisOut:
    org = member.organization_id
    return _read(session, org, _analysis(session, org, analysis_id))


def open_drafts(session: Session, org: uuid.UUID) -> list[RiskAnalysis]:
    """The analyses nobody has accepted yet, without those a later accepted one replaced."""
    return list(
        session.scalars(
            select(RiskAnalysis).where(
                RiskAnalysis.organization_id == org,
                RiskAnalysis.approved_at.is_(None),
                RiskAnalysis.id.not_in(_superseded(session, org)),
            )
        )
    )


def current_reviews(session: Session, org: uuid.UUID) -> list[tuple[RiskAnalysis, date]]:
    """Accepted analyses and their next review, without those that a later copy replaced."""
    rows = session.scalars(
        select(RiskAnalysis)
        .where(
            RiskAnalysis.organization_id == org,
            RiskAnalysis.approved_at.is_not(None),
            RiskAnalysis.id.not_in(_superseded(session, org)),
        )
        .order_by(RiskAnalysis.review_on, RiskAnalysis.id)
    )
    return [(r, cast(date, r.review_on)) for r in rows]


# --- writing ---------------------------------------------------------------------------------


def _audit(
    session: Session,
    member: Member,
    analysis_id: uuid.UUID,
    action: str,
    **metadata: str | int | bool,
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"risk_analysis.{action}",
        target_type="risk_analysis",
        target_id=str(analysis_id),
        actor_user_id=member.user_id,
        metadata=metadata,
    )


@router.post("/risk-analyses", status_code=201)
def create_analysis(body: AnalysisIn, member: Contributor, session: DbSession) -> AnalysisOut:
    org = member.organization_id
    source = _analysis(session, org, body.copy_from) if body.copy_from else None
    analysis = RiskAnalysis(
        organization_id=org,
        title=body.title,
        scope=body.scope,
        method=source.method if source else current_method().id,
        copied_from=source.id if source else None,
        created_by=member.user_id,
    )
    session.add(analysis)
    session.flush()
    session.refresh(analysis)
    if source:
        _copy(session, member, source, analysis)
    _audit(session, member, analysis.id, "created", copied=source is not None)
    return _read(session, org, analysis)


def _copy(session: Session, member: Member, source: RiskAnalysis, target: RiskAnalysis) -> None:
    org, ids = member.organization_id, [source.id]
    assets = _assets(session, org, ids)[source.id]
    live = {a.asset_id for a in assets}
    threats = [t for t in _threats(session, org, ids)[source.id] if t.asset_id in live]
    own = {"id", "analysis_id", "revision", "recorded_by", "recorded_at"}
    for row in [*assets, *threats]:
        model = type(row)
        kept = {c.key: getattr(row, c.key) for c in model.__table__.columns if c.key not in own}
        session.add(model(**kept, analysis_id=target.id, revision=1, recorded_by=member.user_id))
    session.flush()


def _known(scale: list[ScaleTerm], *found: str | None) -> bool:
    return all(f is None or f in keys(scale) for f in found)


def write_asset(
    session: Session,
    member: Member,
    analysis_id: uuid.UUID,
    asset_id: uuid.UUID,
    body: AssetIn,
    previous: RiskAssetRevision | None,
) -> None:
    """A checked asset as its next revision, and its audit event; the import uses it too. One that
    is new to the analysis also joins the inventory (linked-records spec)."""
    session.add(
        RiskAssetRevision(
            organization_id=member.organization_id,
            analysis_id=analysis_id,
            asset_id=asset_id,
            revision=previous.revision + 1 if previous else 1,
            name=body.name,
            asset_type=body.asset_type,
            owner=body.owner,
            values=body.values,
            depends_on=sorted({str(d) for d in body.depends_on}),
            recorded_by=member.user_id,
        )
    )
    session.flush()
    if previous is None:
        join_inventory(
            session,
            member,
            asset_id,
            name=body.name,
            asset_type=body.asset_type,
            owner=body.owner,
        )
    _audit(session, member, analysis_id, "asset_recorded", asset=str(asset_id))


@router.post("/risk-analyses/{analysis_id}/assets", status_code=201)
def record_asset(
    analysis_id: uuid.UUID, body: AssetIn, member: Contributor, session: DbSession
) -> AnalysisOut:
    org = member.organization_id
    analysis = _open(session, org, analysis_id)
    method = methods()[analysis.method]
    if not (
        _known(method.asset_types, body.asset_type)
        and _known(method.dimensions, *body.values)
        and _known(method.levels, *body.values.values())
    ):
        raise _error(422, "compliance.risk_invalid")
    assets = {a.asset_id: a for a in _assets(session, org, [analysis_id])[analysis_id]}
    if body.asset_id is not None and body.asset_id not in assets:
        raise _error(404, "compliance.risk_asset_not_found")
    if body.asset_id is not None and body.revision != assets[body.asset_id].revision:
        raise _error(409, "compliance.risk_analysis_changed")
    if body.asset_id is None and len(assets) >= MAX_ASSETS:
        raise _error(409, "compliance.risk_limit")
    asset_id = body.asset_id or uuid.uuid4()
    if not set(body.depends_on) <= {*assets, asset_id}:
        raise _error(404, "compliance.risk_asset_not_found")
    links = {i: [uuid.UUID(d) for d in a.depends_on] for i, a in assets.items()}
    if core.has_cycle({**links, asset_id: body.depends_on}):
        raise _error(422, "compliance.risk_dependency_cycle")
    write_asset(session, member, analysis_id, asset_id, body, assets.get(asset_id))
    return _read(session, org, analysis)


@router.post("/risk-analyses/{analysis_id}/assets/{asset_id}/remove", status_code=201)
def remove_asset(
    analysis_id: uuid.UUID, asset_id: uuid.UUID, member: Contributor, session: DbSession
) -> AnalysisOut:
    """Its threats leave the analysis with it."""
    org = member.organization_id
    analysis = _open(session, org, analysis_id)
    assets = _assets(session, org, [analysis_id])[analysis_id]
    row = next((a for a in assets if a.asset_id == asset_id), None)
    if row is None:
        raise _error(404, "compliance.risk_asset_not_found")
    session.add(
        RiskAssetRevision(
            organization_id=org,
            analysis_id=analysis_id,
            asset_id=asset_id,
            revision=row.revision + 1,
            removed=True,
            name=row.name,
            asset_type=row.asset_type,
            owner=row.owner,
            values=row.values,
            depends_on=row.depends_on,
            recorded_by=member.user_id,
        )
    )
    session.flush()
    _audit(session, member, analysis_id, "asset_removed", asset=str(asset_id))
    return _read(session, org, analysis)


def _last_revision(session: Session, org: uuid.UUID, analysis: uuid.UUID, ref: ThreatRef) -> int:
    """The highest revision, removed ones included, so a threat can come back."""
    found = session.scalar(
        select(RiskThreatRevision.revision)
        .where(
            RiskThreatRevision.organization_id == org,
            RiskThreatRevision.analysis_id == analysis,
            RiskThreatRevision.asset_id == ref.asset_id,
            RiskThreatRevision.threat == ref.threat,
        )
        .order_by(RiskThreatRevision.revision.desc())
        .limit(1)
    )
    return found or 0


def _residual_fits(method: RiskMethod, body: ThreatIn) -> bool:
    """A safeguard never raises likelihood or degradation, and is judged on the same dimensions."""
    if body.residual_likelihood is None or body.residual_degradation is None:
        return True
    likelihoods, degradations = keys(method.likelihoods), keys(method.degradations)
    return (
        body.residual_degradation.keys() == body.degradation.keys()
        and likelihoods.index(body.residual_likelihood) <= likelihoods.index(body.likelihood)
        and all(
            degradations.index(after) <= degradations.index(body.degradation[d])
            for d, after in body.residual_degradation.items()
        )
    )


@router.post("/risk-analyses/{analysis_id}/threats", status_code=201)
def record_threat(
    analysis_id: uuid.UUID, body: ThreatIn, member: Contributor, session: DbSession
) -> AnalysisOut:
    org = member.organization_id
    analysis = _open(session, org, analysis_id)
    method = methods()[analysis.method]
    after = body.residual_degradation or {}
    if not (
        body.threat in {t.code for t in method.threats}
        and _known(method.dimensions, *body.degradation)
        and _known(method.degradations, *body.degradation.values(), *after.values())
        and _known(method.likelihoods, body.likelihood, body.residual_likelihood)
    ):
        raise _error(422, "compliance.risk_invalid")
    if not _residual_fits(method, body):
        raise _error(422, "compliance.risk_residual_higher")
    live = {a.asset_id for a in _assets(session, org, [analysis_id])[analysis_id]}
    if body.asset_id not in live:
        raise _error(404, "compliance.risk_asset_not_found")
    threats = [t for t in _threats(session, org, [analysis_id])[analysis_id] if t.asset_id in live]
    ref = (body.asset_id, body.threat)
    now = next((t for t in threats if (t.asset_id, t.threat) == ref), None)
    if body.revision != (now.revision if now else None):  # saving would undo another's change
        raise _error(409, "compliance.risk_analysis_changed")
    added = set(body.control_keys) - set(now.control_keys if now else [])
    if visible_controls(session, added) != set(added):  # one since retired may stay named
        raise _error(422, "compliance.risk_invalid")
    if now is None and len(threats) >= MAX_THREATS:
        raise _error(409, "compliance.risk_limit")
    session.add(
        RiskThreatRevision(
            organization_id=org,
            analysis_id=analysis_id,
            revision=_last_revision(session, org, analysis_id, body) + 1,
            recorded_by=member.user_id,
            **{
                **body.model_dump(exclude={"revision"}),
                "control_keys": sorted(set(body.control_keys)),
            },
        )
    )
    session.flush()
    _audit(
        session,
        member,
        analysis_id,
        "threat_recorded",
        asset=str(body.asset_id),
        threat=body.threat,
    )
    return _read(session, org, analysis)


@router.post("/risk-analyses/{analysis_id}/threats/remove", status_code=201)
def remove_threat(
    analysis_id: uuid.UUID, body: ThreatRef, member: Contributor, session: DbSession
) -> AnalysisOut:
    org = member.organization_id
    analysis = _open(session, org, analysis_id)
    threats = _threats(session, org, [analysis_id])[analysis_id]
    row = next((t for t in threats if (t.asset_id, t.threat) == (body.asset_id, body.threat)), None)
    if row is None:
        raise _error(404, "compliance.risk_threat_not_found")
    session.add(
        RiskThreatRevision(
            organization_id=org,
            analysis_id=analysis_id,
            asset_id=row.asset_id,
            threat=row.threat,
            revision=row.revision + 1,
            removed=True,
            likelihood=row.likelihood,
            degradation=row.degradation,
            control_keys=row.control_keys,
            recorded_by=member.user_id,
        )
    )
    session.flush()
    _audit(
        session, member, analysis_id, "threat_removed", asset=str(body.asset_id), threat=body.threat
    )
    return _read(session, org, analysis)


@router.post("/risk-analyses/{analysis_id}/acceptance", status_code=201)
def accept_residual_risk(
    analysis_id: uuid.UUID,
    body: AcceptanceIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> AnalysisOut:
    org = member.organization_id
    analysis = _open(session, org, analysis_id)
    before = _read(session, org, analysis)
    if body.version != before.version:
        raise _error(409, "compliance.risk_analysis_changed")
    if before.threats == 0 or before.incomplete:
        raise _error(409, "compliance.risk_incomplete")
    analysis.approver_name = body.approver_name
    analysis.accepted_on = body.accepted_on
    analysis.review_on = body.review_on
    analysis.approved_by = member.user_id
    analysis.approved_at = datetime.now(UTC)
    session.flush()
    email, lang = signer(session, member.organization_id, member.user_id)
    method = methods()[analysis.method]
    levels = ", ".join(
        f"{(term.en if lang == 'en' else term.es).lower()} {before.residual[term.key]}"
        for term in reversed(method.risks)
        if before.residual.get(term.key)
    )
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=RISK_CONTROL,
        title=words(lang, "risk.title").format(title=analysis.title),
        statement=words(lang, "risk.accepted").format(
            title=analysis.title,
            method=method.name,
            assets=before.assets,
            threats=before.threats,
            levels=levels,
            approver=body.approver_name,
            date=body.accepted_on.isoformat(),
            review=body.review_on.isoformat(),
            email=email,
        ),
    )
    _audit(session, member, analysis_id, "accepted", threats=before.threats)
    return _read(session, org, analysis)


# --- export ----------------------------------------------------------------------------------


@router.get("/risk-analyses/{analysis_id}/export.csv", response_class=Response)
def export_analysis(analysis_id: uuid.UUID, member: Reader, session: DbSession) -> Response:
    org = member.organization_id
    found = _read(session, org, _analysis(session, org, analysis_id))
    method = methods()[found.method]
    assets = {a.asset_id: a for a in found.asset_rows}
    threats = {t.code: t.title_es for t in method.threats}

    def label(scale: list[ScaleTerm], key: str | None) -> str:
        term = next((t for t in scale if t.key == key), None)
        return "" if term is None else term.en

    def by_dimension(scale: list[ScaleTerm], levels: Mapping[str, str] | None) -> str:
        cells = (f"{d.key}: {label(scale, levels[d.key])}" for d in method.dimensions
                 if levels and d.key in levels)  # fmt: skip
        return "; ".join(cells)

    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 byte order mark: Excel then reads accents correctly
    writer = csv.writer(buffer)
    writer.writerow(message(f"risk.columns.{c}") for c in COLUMNS)
    for row in found.threat_rows:
        asset = assets[row.asset_id]
        cells = [
            asset.name,
            label(method.asset_types, asset.asset_type),
            asset.owner,
            by_dimension(method.levels, asset.accumulated),
            row.threat,
            threats.get(row.threat, ""),
            label(method.likelihoods, row.likelihood),
            by_dimension(method.degradations, row.degradation),
            label(method.risks, row.potential.risk),
            row.safeguards,
            "; ".join(row.control_keys),
            label(method.likelihoods, row.residual_likelihood),
            by_dimension(method.degradations, row.residual_degradation),
            label(method.risks, row.residual.risk if row.residual else None),
            message(f"risk.treatments.{row.treatment}") if row.treatment else "",
            row.action,
            row.responsible,
            row.due_on.isoformat() if row.due_on else "",
        ]
        writer.writerow(_cell(cell) for cell in cells)
    _audit(session, member, analysis_id, "exported", threats=found.threats)
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"content-disposition": f'attachment; filename="risk-analysis-{analysis_id}.csv"'},
    )
