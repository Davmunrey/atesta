"""The one list of the organization's assets (linked-records spec, #735): what a risk analysis and
the inventory's own page both read and write. It knows no analysis, so both may import it.
"""

import uuid
from collections.abc import Mapping
from typing import cast

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from atesta_api.modules.compliance.models import Asset, AssetVersion
from atesta_api.modules.compliance.text import same_name
from atesta_api.modules.identity.api import Member
from atesta_api.platform.audit import record


def lock_inventory(session: Session, org: uuid.UUID) -> None:
    """Names are unique among the assets in use, so the changes to the inventory take turns; held
    until this transaction ends."""
    session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"asset_inventory:{org}"},
    )


def current_assets(session: Session, org: uuid.UUID) -> dict[uuid.UUID, AssetVersion]:
    """The current version of every asset, those no longer in use included, by name."""
    rows = session.scalars(
        select(AssetVersion)
        .where(AssetVersion.organization_id == org)
        .ext(distinct_on(AssetVersion.asset_id))
        .order_by(AssetVersion.asset_id, AssetVersion.recorded_at.desc(), AssetVersion.id.desc())
    )
    found = sorted(rows, key=lambda v: (same_name(v.name), str(v.asset_id)))
    return {v.asset_id: v for v in found}


def in_use(assets: Mapping[uuid.UUID, AssetVersion]) -> dict[str, uuid.UUID]:
    """The assets in use by what identifies their name."""
    return {same_name(v.name): i for i, v in assets.items() if v.ended_on is None}


def known_names(
    session: Session, org: uuid.UUID, assets: Mapping[uuid.UUID, AssetVersion]
) -> dict[str, uuid.UUID]:
    """The assets by every name they have had, so that one typed in an analysis is still found after
    the inventory renames it. A name in use now is that of the asset that has it."""
    rows = session.execute(
        select(AssetVersion.asset_id, AssetVersion.name)
        .where(AssetVersion.organization_id == org)
        .order_by(AssetVersion.recorded_at, AssetVersion.id)
    )
    return {same_name(name): i for i, name in rows} | in_use(assets)


def add_version(
    session: Session, member: Member, asset_id: uuid.UUID, values: Mapping[str, object]
) -> None:
    session.add(
        AssetVersion(
            organization_id=member.organization_id,
            asset_id=asset_id,
            recorded_by=member.user_id,
            recorded_at=func.clock_timestamp(),  # after the lock, so the last change is the latest
            **cast(dict[str, str], dict(values)),
        )
    )
    session.flush()


def audit_asset(
    session: Session, member: Member, asset_id: uuid.UUID, verb: str, **metadata: str
) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=f"asset.{verb}",
        target_type="asset",
        target_id=str(asset_id),
        actor_user_id=member.user_id,
        metadata=dict(metadata),
    )


def add_asset(
    session: Session, member: Member, asset_id: uuid.UUID, values: Mapping[str, object]
) -> None:
    """The caller holds the lock and has checked the name."""
    org = member.organization_id
    session.add(Asset(id=asset_id, organization_id=org, created_by=member.user_id))
    session.flush()
    add_version(session, member, asset_id, values)


def join_inventory(  # noqa: PLR0913 - what an analysis says of an asset
    session: Session, member: Member, asset_id: uuid.UUID, *, name: str, asset_type: str, owner: str
) -> None:
    """An asset new to an analysis joins the inventory with the same id, unless it came from it or
    one in use has its name."""
    org = member.organization_id
    lock_inventory(session, org)
    assets = current_assets(session, org)
    if asset_id in assets or same_name(name) in in_use(assets):
        return
    add_asset(session, member, asset_id, {"name": name, "asset_type": asset_type, "owner": owner})
    audit_asset(session, member, asset_id, "created", origin="analysis")
