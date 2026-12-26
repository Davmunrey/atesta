"""An organization's standing: suspension and the ended trial (operator-portal spec; owner
answer 1).

`enforce` is the one enforcement point, like ADR-009's entitlements gate: `require_member` and the
API-key check call it after entering the organization's context, so no route can forget it.
- **Suspended:** every route answers 403 `identity.organization_suspended`, except leaving, which
  anyone may always do (`deps.require_member_to_remove`), and what owners keep (GDPR
  art. 20): both exports, their own closure, the billing details, and writing to Atesta.
- **Paused by its owner (#719):** read-only, as after the trial: every other write answers 403
  `identity.organization_paused`. An owner can also end the pause, whatever else holds.
- **Trial ended without a plan:** the organization is read-only. Every write answers 403
  `billing.trial_ended`; owners can still close or ask for 7 more days (#720), and anyone keeps
  their notification choices and can write to Atesta.
While read-only, by either rule, an administrator can still disconnect a service, which deletes
its key, and an owner decides who may enter (#846): or nobody could, once a provider is off.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from atesta_api.modules.billing.api import has_plan
from atesta_api.platform.i18n import message
from atesta_api.platform.tenancy import Organization, trial_end

ORG = "/api/v1/orgs/{org_id}"
CLOSURE = (("POST", f"{ORG}/closure"), ("DELETE", f"{ORG}/closure"))
SUPPORT_WRITES = (  # writing to the Atesta team
    ("POST", f"{ORG}/support"),
    ("POST", f"{ORG}/support/{{thread_id}}/messages"),
    ("POST", f"{ORG}/support/{{thread_id}}/solution"),
)
OWNERS_WHILE_SUSPENDED = frozenset(
    {
        ("GET", f"{ORG}/export"),
        ("GET", f"{ORG}/export/files"),
        *CLOSURE,
        ("GET", f"{ORG}/billing-profile"),
        ("GET", f"{ORG}/support"),
        *SUPPORT_WRITES,
    }
)
END_PAUSE = ("DELETE", f"{ORG}/pause")
EXTEND_TRIAL = ("POST", f"{ORG}/trial/extension")
COMPANY_SIGN_IN = ("PUT", f"{ORG}/company-sign-in")  # who may enter is never read-only
OWNER_WRITES_WHEN_READ_ONLY = frozenset({*CLOSURE, END_PAUSE, EXTEND_TRIAL, COMPANY_SIGN_IN})
DESTINATION = "/chat/{destination_id}"  # notices in Slack or Teams
WRITES_WHEN_READ_ONLY = frozenset(  # what each person is told, and where
    {
        ("PUT", f"{ORG}/notifications/preferences"),
        ("PUT", ORG + DESTINATION),
        ("DELETE", ORG + DESTINATION),
        ("DELETE", f"{ORG}/connections/{{connection_id}}"),  # taking back a key is never refused
        *SUPPORT_WRITES,
    }
)
_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_NAMED = (  # the ids these paths may carry, in the only place each may appear
    (re.compile(rf"^({re.escape(ORG)}/chat)/{_ID}$"), r"\1/{destination_id}"),
    (re.compile(rf"^({re.escape(ORG)}/support)/{_ID}/"), r"\1/{thread_id}/"),
    (re.compile(rf"^({re.escape(ORG)}/connections)/{_ID}$"), r"\1/{connection_id}"),
)
WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True, slots=True)
class Standing:
    suspended: bool
    trial_ends_at: datetime
    paused: bool
    trial_ended: bool  # the date has passed and the operator has set no plan


def standing(session: Session, org_id: uuid.UUID) -> Standing:
    """In the organization's own context: one primary-key read, and the plan only once the
    trial date has passed."""
    row = session.execute(
        select(
            Organization.suspended_at, trial_end().label("trial_ends_at"), Organization.paused_at
        ).where(Organization.id == org_id)
    ).one()
    ended = row.trial_ends_at <= datetime.now(UTC) and not has_plan(session, org_id)
    return Standing(
        row.suspended_at is not None, row.trial_ends_at, row.paused_at is not None, ended
    )


def is_suspended(session: Session, org_id: uuid.UUID) -> bool:
    """In the organization's context."""
    since = session.scalar(select(Organization.suspended_at).where(Organization.id == org_id))
    return since is not None


def is_stopped(session: Session, org_id: uuid.UUID) -> bool:
    """For jobs and public links, in the organization's context: no scan, notice or answer
    through a link while the organization is suspended or paused."""
    row = session.execute(
        select(Organization.suspended_at, Organization.paused_at).where(Organization.id == org_id)
    ).one_or_none()
    return row is not None and (row.suspended_at is not None or row.paused_at is not None)


def may_write_to_outsiders(session: Session, org_id: uuid.UUID) -> bool:
    """For jobs that email people without an account, in the organization's context: only while it
    can still write here and has not asked to close."""
    state = standing(session, org_id)
    closing = session.scalar(
        select(Organization.closure_requested_at).where(Organization.id == org_id)
    )
    return not (state.suspended or state.paused or state.trial_ended) and closing is None


def enforce(
    session: Session,
    org_id: uuid.UUID,
    *,
    method: str,
    path: str,
    owner: bool,
    explained: bool = False,
) -> None:
    """Refuse what the organization's standing does not allow. `path` is the request's own path,
    matched exactly against the allowlists filled with this organization: anything else is
    refused. `explained` adds the message an API key's caller reads (api-keys-v2 spec)."""
    state = standing(session, org_id)
    named = path.replace(str(org_id), "{org_id}")
    for pattern, template in _NAMED:
        named = pattern.sub(template, named)
    call = (method, named)
    if state.suspended and not (owner and call in OWNERS_WHILE_SUSPENDED):
        raise _refused({"code": "identity.organization_suspended"}, explained)
    if (
        method not in WRITES
        or call in WRITES_WHEN_READ_ONLY
        or (owner and call in OWNER_WRITES_WHEN_READ_ONLY)
    ):
        return
    if state.trial_ended:
        raise _refused({"code": "billing.trial_ended"}, explained)
    if state.paused:
        raise _refused({"code": "identity.organization_paused"}, explained)


def _refused(detail: dict[str, str], explained: bool) -> HTTPException:
    if explained:
        detail["message"] = message(f"standing.{detail['code'].split('.')[1]}")
    return HTTPException(status_code=403, detail=detail)
