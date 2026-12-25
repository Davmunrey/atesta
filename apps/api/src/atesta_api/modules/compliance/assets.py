"""The organization's asset inventory (linked-records spec, #735): one list that every risk analysis
draws on, and that a person reviews.

Grulla never proposes an owner or a criticality (ADR-005). Nothing here changes an analysis, except
taking assets into a draft. Names, descriptions and places are customer content: returned to
members, never logged or copied into audit metadata.
"""

import uuid
from collections import defaultdict
from collections.abc import Collection, Mapping
from datetime import date, datetime
from typing import Annotated, Literal

from atesta_core import risk as core
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from atesta_api.modules.compliance import risk
from atesta_api.modules.compliance.asset_inventory import (
    add_asset,
    add_version,
    audit_asset,
    current_assets,
    in_use,
    known_names,
    lock_inventory,
)
from atesta_api.modules.compliance.models import AssetReview, AssetVersion, RiskAssetRevision
from atesta_api.modules.compliance.record_links import current_links
from atesta_api.modules.compliance.risk_method import current_method, keys, methods
from atesta_api.modules.compliance.suppliers import author
from atesta_api.modules.compliance.text import collapse, collapse_lines, filled, same_name
from atesta_api.modules.evidence.api import record_attestation
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.clock import local_today
from atesta_api.platform.db import DbSession
from atesta_api.platform.i18n import words

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["compliance"])

ASSET_CONTROL = "ctl.asset_inventory"

type AssetCriticality = Literal["low", "important", "critical"]
type Contributor = Annotated[Member, Depends(require_role(Role.MEMBER))]
type Reader = Annotated[Member, Depends(require_member)]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


def _not_future(value: date | None) -> date | None:
    if value is not None and value > local_today():
        raise ValueError("the date is in the future")
    return value


class InventoryAssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    asset_type: str = Field(max_length=20)  # one of the risk method's
    description: str = Field(default="", max_length=1000)
    owner: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=200)
    criticality: AssetCriticality | None = None
    ended_on: date | None = None

    _name = field_validator("name")(filled)
    _text = field_validator("owner", "location")(collapse)
    _lines = field_validator("description")(collapse_lines)
    _past = field_validator("ended_on")(_not_future)


class InventoryAssetChangeIn(InventoryAssetIn):
    version_id: uuid.UUID  # the one the form was opened on


class InventoryAssetValues(BaseModel):
    name: str
    asset_type: str
    description: str
    owner: str
    location: str
    criticality: AssetCriticality | None
    ended_on: date | None


class InventoryAsset(InventoryAssetValues):
    id: uuid.UUID
    version_id: uuid.UUID
    analyses: int  # that use it, without those a later one replaced


class InventoryAssetVersion(InventoryAssetValues):
    id: uuid.UUID
    recorded_at: datetime


class AssetAnalysis(BaseModel):
    id: uuid.UUID
    title: str
    accepted: bool


class InventoryAssetDetail(InventoryAsset):
    versions: list[InventoryAssetVersion]  # latest first
    used_in: list[AssetAnalysis]


class AssetReviewIn(BaseModel):
    reviewer_name: str = Field(min_length=1, max_length=200)
    reviewed_on: date
    note: str = Field(default="", max_length=2000)

    _name = field_validator("reviewer_name")(filled)
    _lines = field_validator("note")(collapse_lines)
    _past = field_validator("reviewed_on")(_not_future)


class AssetReviewOut(BaseModel):
    id: uuid.UUID
    reviewer_name: str
    reviewed_on: date
    note: str
    in_use: int
    unowned: int
    recorded_at: datetime


class AssetInventory(BaseModel):
    assets: list[InventoryAsset]  # by name
    missing: int  # assets of the analyses that the inventory does not have
    reviews: list[AssetReviewOut]  # latest first


class AssetsFromInventoryIn(BaseModel):
    asset_ids: list[uuid.UUID] = Field(min_length=1, max_length=risk.MAX_ASSETS)


_VALUES = tuple(InventoryAssetValues.model_fields)


def _values(row: AssetVersion | InventoryAssetIn) -> dict[str, object]:
    return {k: getattr(row, k) for k in _VALUES}


type _Uses = Mapping[uuid.UUID, Collection[AssetAnalysis]]


def _uses(session: Session, org: uuid.UUID, assets: Mapping[uuid.UUID, AssetVersion]) -> _Uses:
    """The analyses that use each asset: by its id or, for one typed there before, by its name."""
    by_name = known_names(session, org, assets)
    out: dict[uuid.UUID, dict[uuid.UUID, AssetAnalysis]] = defaultdict(dict)
    for analysis, rows in risk.current_uses(session, org):
        found = AssetAnalysis(
            id=analysis.id, title=analysis.title, accepted=analysis.approved_at is not None
        )
        for row in rows:
            asset = row.asset_id if row.asset_id in assets else by_name.get(same_name(row.name))
            if asset is not None:
                out[asset][analysis.id] = found
    return {i: list(found.values()) for i, found in out.items()}


def _missing(
    session: Session, org: uuid.UUID, assets: Mapping[uuid.UUID, AssetVersion]
) -> dict[str, RiskAssetRevision]:
    """What the analyses have and the inventory does not, as the latest analysis says it."""
    known = known_names(session, org, assets)
    out: dict[str, RiskAssetRevision] = {}
    seen: set[uuid.UUID] = set()  # a copy may have renamed the asset it took from the original
    for _, rows in risk.current_uses(session, org):
        for row in rows:
            name = same_name(row.name)
            if row.asset_id in assets or row.asset_id in seen or name in known or name in out:
                continue
            out[name] = row
            seen.add(row.asset_id)
    return out


def _out(asset: AssetVersion, uses: _Uses) -> InventoryAsset:
    return InventoryAsset.model_validate(
        {
            **_values(asset),
            "id": asset.asset_id,
            "version_id": asset.id,
            "analyses": len(uses.get(asset.asset_id, ())),
        }
    )


def _inventory(session: Session, org: uuid.UUID) -> AssetInventory:
    assets = current_assets(session, org)
    uses = _uses(session, org, assets)
    reviews = session.scalars(
        select(AssetReview)
        .where(AssetReview.organization_id == org)
        .order_by(AssetReview.reviewed_on.desc(), AssetReview.recorded_at.desc())
    )
    return AssetInventory(
        assets=[_out(a, uses) for a in assets.values()],
        missing=len(_missing(session, org, assets)),
        reviews=[AssetReviewOut.model_validate(r, from_attributes=True) for r in reviews],
    )


def _detail(session: Session, org: uuid.UUID, asset_id: uuid.UUID) -> InventoryAssetDetail:
    assets = current_assets(session, org)
    if asset_id not in assets:
        raise _error(404, "compliance.asset_not_found")
    uses = _uses(session, org, assets)
    versions = session.scalars(
        select(AssetVersion)
        .where(AssetVersion.organization_id == org, AssetVersion.asset_id == asset_id)
        .order_by(AssetVersion.recorded_at.desc(), AssetVersion.id.desc())
    )
    return InventoryAssetDetail(
        **_out(assets[asset_id], uses).model_dump(),
        versions=[InventoryAssetVersion.model_validate(v, from_attributes=True) for v in versions],
        used_in=list(uses.get(asset_id, ())),
    )


@router.get("/assets")
def read_inventory(member: Reader, session: DbSession) -> AssetInventory:
    return _inventory(session, member.organization_id)


@router.get("/assets/{asset_id}")
def read_inventory_asset(
    asset_id: uuid.UUID, member: Reader, session: DbSession
) -> InventoryAssetDetail:
    return _detail(session, member.organization_id, asset_id)


def _check(
    body: InventoryAssetIn, assets: Mapping[uuid.UUID, AssetVersion], own: uuid.UUID | None = None
) -> None:
    """The type is the method's and, among the assets in use, no other has the name."""
    before = assets[own].asset_type if own else None  # one that a later method drops may stay
    if body.asset_type != before and body.asset_type not in keys(current_method().asset_types):
        raise _error(422, "compliance.risk_invalid")
    if body.ended_on is None and in_use(assets).get(same_name(body.name), own) != own:
        raise _error(409, "compliance.asset_name_taken")


@router.post("/assets", status_code=201)
def create_inventory_asset(
    body: InventoryAssetIn, member: Contributor, session: DbSession
) -> InventoryAssetDetail:
    org, asset_id = member.organization_id, uuid.uuid4()
    lock_inventory(session, org)
    _check(body, current_assets(session, org))
    add_asset(session, member, asset_id, _values(body))
    audit_asset(session, member, asset_id, "created", origin="person")
    return _detail(session, org, asset_id)


@router.put("/assets/{asset_id}")
def change_inventory_asset(
    asset_id: uuid.UUID, body: InventoryAssetChangeIn, member: Contributor, session: DbSession
) -> InventoryAssetDetail:
    """The whole asset as a new version; saving without a change records nothing."""
    org = member.organization_id
    lock_inventory(session, org)
    assets = current_assets(session, org)
    now = assets.get(asset_id)
    if now is None:
        raise _error(404, "compliance.asset_not_found")
    if body.version_id != now.id:  # saving would undo what someone else changed
        raise _error(409, "compliance.asset_changed")
    _check(body, assets, asset_id)
    changed = [k for k in _VALUES if getattr(now, k) != getattr(body, k)]
    if changed:
        add_version(session, member, asset_id, _values(body))
        audit_asset(session, member, asset_id, "updated", fields=" ".join(changed))
    return _detail(session, org, asset_id)


@router.post("/assets/bring-in", status_code=201)
def bring_in_assets(member: Contributor, session: DbSession) -> AssetInventory:
    """The assets the analyses had before the inventory existed, each with the id it has there."""
    org = member.organization_id
    lock_inventory(session, org)
    for row in _missing(session, org, current_assets(session, org)).values():
        values = {"name": row.name, "asset_type": row.asset_type, "owner": row.owner}
        add_asset(session, member, row.asset_id, values)
        audit_asset(session, member, row.asset_id, "created", origin="analysis")
    return _inventory(session, org)


@router.post("/assets/reviews", status_code=201)
def review_inventory(
    body: AssetReviewIn, member: Contributor, session: DbSession
) -> AssetInventory:
    """A person says the inventory is right; Grulla writes down how many assets it had."""
    org = member.organization_id
    lock_inventory(session, org)
    assets = [a for a in current_assets(session, org).values() if a.ended_on is None]
    if not assets:
        raise _error(409, "compliance.asset_inventory_empty")
    unowned = sum(not a.owner for a in assets)
    review = AssetReview(
        organization_id=org,
        in_use=len(assets),
        unowned=unowned,
        recorded_by=member.user_id,
        recorded_at=func.clock_timestamp(),
        **body.model_dump(),
    )
    session.add(review)
    session.flush()
    email, lang = author(session, member)
    statement = words(lang, "assets.reviewed").format(
        reviewer=body.reviewer_name,
        date=body.reviewed_on.isoformat(),
        in_use=len(assets),
        unowned=unowned,
        email=email,
    )
    record_attestation(
        session,
        organization_id=org,
        author=member.user_id,
        control_key=ASSET_CONTROL,
        title=words(lang, "assets.title"),
        statement=" ".join([statement, body.note]).strip(),
    )
    record(
        session,
        organization_id=org,
        action="asset_inventory.reviewed",
        target_type="asset_review",
        target_id=str(review.id),
        actor_user_id=member.user_id,
        metadata={"in_use": len(assets), "unowned": unowned},
    )
    return _inventory(session, org)


# --- a draft analysis takes assets from the inventory ----------------------------------------


type _Elsewhere = dict[uuid.UUID | str, tuple[dict[str, str], list[str]]]


def _elsewhere(session: Session, org: uuid.UUID, method: str) -> _Elsewhere:
    """By id and by name, the values each asset has in the latest analysis of the method that has
    it, and the names of what it depends on there."""
    out: _Elsewhere = {}
    for analysis, rows in risk.current_uses(session, org):
        if analysis.method != method:
            continue
        names = {str(r.asset_id): same_name(r.name) for r in rows}
        for row in rows:
            found = (row.values, [names[d] for d in row.depends_on if d in names])
            out.setdefault(row.asset_id, found)
            out.setdefault(same_name(row.name), found)
    return out


@router.post("/risk-analyses/{analysis_id}/assets/from-inventory", status_code=201)
def take_from_inventory(
    analysis_id: uuid.UUID, body: AssetsFromInventoryIn, member: Contributor, session: DbSession
) -> risk.AnalysisOut:
    """Each with the values it was last given elsewhere, for the person to confirm. One that is
    already there, by its id or its name, stays as it is."""
    org = member.organization_id
    analysis = risk._open(session, org, analysis_id)
    inventory = current_assets(session, org)
    if any(i not in inventory or inventory[i].ended_on for i in body.asset_ids):
        raise _error(404, "compliance.asset_not_found")
    method = methods()[analysis.method]
    rows = {r.asset_id: r for r in risk._assets(session, org, [analysis_id])[analysis_id]}
    here = {same_name(r.name): i for i, r in rows.items()}  # by name, the id in this analysis
    used = risk.assets_ever(session, org, analysis_id)
    new = {
        i: uuid.uuid4() if i in used else i
        for i in dict.fromkeys(body.asset_ids)
        if i not in rows and same_name(inventory[i].name) not in here
    }
    if len(rows) + len(new) > risk.MAX_ASSETS:
        raise _error(409, "compliance.risk_limit")
    if any(inventory[i].asset_type not in keys(method.asset_types) for i in new):
        raise _error(422, "compliance.risk_invalid")
    here |= {same_name(inventory[i].name): own for i, own in new.items()}
    graph = {i: [uuid.UUID(d) for d in r.depends_on] for i, r in rows.items()}
    elsewhere = _elsewhere(session, org, analysis.method)
    links = current_links(session, org)
    for i, own in new.items():
        asset = inventory[i]
        values, lower = elsewhere.get(i) or elsewhere.get(same_name(asset.name)) or ({}, [])
        graph[own] = []
        linked_to = [
            same_name(inventory[t].name)
            for kind, t in links.get(("asset", i), [])
            if kind == "asset"
        ]
        for name in dict.fromkeys([*lower, *linked_to]):
            if (target := here.get(name)) not in (None, own):
                linked = {**graph, own: [*graph[own], target]}
                if not core.has_cycle(linked):  # two analyses may link a pair both ways
                    graph = linked
        taken = risk.AssetIn(
            name=asset.name,
            asset_type=asset.asset_type,
            owner=asset.owner,
            values=values,
            depends_on=graph[own],
        )
        risk.write_asset(session, member, analysis_id, own, taken, None)
    return risk._read(session, org, analysis)
