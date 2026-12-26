"""Whether an organization uses AI drafts, and how much of its month is used (ai-drafts spec)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from atesta_api.modules.ai.models import AiSetting
from atesta_api.modules.ai.provider import current_provider
from atesta_api.modules.ai.service import in_plan, turned_on, used_micros
from atesta_api.modules.identity.api import Member, Role, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/ai", tags=["ai"])


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status, detail={"code": code})


class AiStatus(BaseModel):
    available: bool  # False: this installation has no provider, and nothing else here counts
    needs_plan: bool = False  # a trial cannot turn it on
    enabled: bool = False
    enabled_at: datetime | None = None
    provider: str | None = None
    model: str | None = None
    used_percent: int = 0  # of the month's limit


class AiSettingIn(BaseModel):
    enabled: bool
    provider: str = ""  # the one the person read about; needed to turn it on


def _status(session: Session, member: Member) -> AiStatus:
    provider = current_provider()
    if provider is None:
        return AiStatus(available=False)
    allowed = in_plan(session, member.organization_id, provider)
    on = turned_on(session, member.organization_id, provider) if allowed else None
    used = used_micros(session, member.organization_id) * 100 // provider.limit_micros
    return AiStatus(
        available=True,
        needs_plan=not allowed,
        enabled=on is not None,
        enabled_at=on.set_at if on else None,
        provider=provider.name,
        model=provider.model,
        used_percent=min(used, 100),
    )


@router.get("")
def read_ai_status(
    member: Annotated[Member, Depends(require_role(Role.MEMBER))], session: DbSession
) -> AiStatus:
    return _status(session, member)


@router.put("")
def set_ai(
    body: AiSettingIn,
    member: Annotated[Member, Depends(require_role(Role.OWNER))],
    session: DbSession,
) -> AiStatus:
    """Only an owner decides that the organization's texts go to a provider."""
    provider = current_provider()
    if provider is None:
        raise _error(409, "ai.unavailable")
    if body.enabled and not in_plan(session, member.organization_id, provider):
        raise _error(409, "ai.needs_plan")
    if body.enabled and body.provider != provider.name:
        raise _error(409, "ai.provider_changed")
    if body.enabled != (turned_on(session, member.organization_id, provider) is not None):
        session.add(
            AiSetting(
                organization_id=member.organization_id,
                enabled=body.enabled,
                provider=provider.name,
                set_by=member.user_id,
            )
        )
        session.flush()
        record(
            session,
            organization_id=member.organization_id,
            action="ai.enabled" if body.enabled else "ai.disabled",
            target_type="organization",
            target_id=str(member.organization_id),
            actor_user_id=member.user_id,
        )
    return _status(session, member)
