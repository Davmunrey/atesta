"""The only code that enters an org context (ADR-012)."""

import uuid
from enum import StrEnum

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from atesta_api.platform.context import TenantContext
from atesta_api.platform.devenv import require_dev
from atesta_api.platform.tenancy import Organization, set_tenant_context


class ContextReason(StrEnum):
    MEMBERSHIP = "membership"
    INVITATION = "invitation"
    ORG_CREATION = "org_creation"
    JOB = "job"
    TRAINING_LINK = "training_link"  # ADR-012 amendment 4: a valid training link, no account
    ASSESSMENT_LINK = "assessment_link"  # ADR-012 amendment 15: a supplier's valid link
    EVIDENCE_REQUEST_LINK = "evidence_request_link"  # ADR-012 amendment 18: a valid link
    TRUST_PAGE = "trust_page"  # ADR-012 amendment 18: a page its organization published
    REPORT_LINK = "report_link"  # ADR-012 amendment 20: an employee's report, no account
    API_TOKEN = "api_token"  # noqa: S105 - a context reason, not a secret (ADR-012 amendment 5)
    UNSUBSCRIBE_LINK = "unsubscribe_link"  # ADR-012 amendment 7: one-click unsubscribe, no session
    CHAT_ACTION = "chat_action"  # ADR-012 amendment 14: a signed Slack or Teams request


def enter_user_context(session: Session, subject: str, user_id: uuid.UUID | None = None) -> None:
    set_tenant_context(session, TenantContext(subject=subject, user_id=user_id))


def enter_invitation_context(session: Session, token_sha256: str) -> None:
    set_tenant_context(session, TenantContext(invitation_token_sha256=token_sha256))


def enter_training_link_context(session: Session, token_sha256: str) -> None:
    """Read one training campaign by its token's SHA-256 (policy training_token_read), before
    the organization is known. Writes still need enter_org_context(TRAINING_LINK)."""
    set_tenant_context(session, TenantContext(training_token_sha256=token_sha256))


def enter_assessment_link_context(session: Session, token_sha256: str) -> None:
    """Read one supplier assessment by its token's SHA-256 (policy assessment_token_read), before
    the organization is known. Writes still need enter_org_context(ASSESSMENT_LINK)."""
    set_tenant_context(session, TenantContext(assessment_token_sha256=token_sha256))


def enter_evidence_request_context(session: Session, token_sha256: str) -> None:
    """Read one evidence request by its token's SHA-256 (policy evidence_request_token_read),
    before the organization is known. Writes still need enter_org_context(EVIDENCE_REQUEST_LINK)."""
    set_tenant_context(session, TenantContext(evidence_request_token_sha256=token_sha256))


def enter_trust_address_context(session: Session, address: str) -> None:
    """Read one published trust page by its address (policy trust_page_read), before the
    organization is known. The rest is read after enter_org_context(TRUST_PAGE)."""
    set_tenant_context(session, TenantContext(trust_address=address))


def enter_api_token_context(session: Session, token_sha256: str) -> None:
    """Read one API token by its SHA-256 (policy api_token_read), before the organization is
    known. Writes still need enter_org_context(API_TOKEN)."""
    set_tenant_context(session, TenantContext(api_token_sha256=token_sha256))


def enter_chat_account_context(session: Session, account: str) -> None:
    """Read the links of one Slack or Teams account (policy chat_account_read), before the
    organization is known. The platform's signature has already said whose request it is."""
    set_tenant_context(session, TenantContext(chat_account=account))


def ensure_dev_organization(session: Session, org_id: uuid.UUID, name: str) -> None:
    """Dev tooling only: the bare org row of a fixed dev org, created once, in its own context."""
    require_dev("ensure_dev_organization")
    enter_org_context(session, org_id, ContextReason.JOB)
    statement = insert(Organization).values(id=org_id, name=name)
    session.execute(statement.on_conflict_do_nothing(index_elements=["id"]))


def enter_org_context(session: Session, org_id: uuid.UUID, reason: ContextReason) -> None:
    """Enter an org context once per transaction; switching orgs mid-transaction is refused."""
    current = session.execute(text("SELECT current_setting('app.organization_id', true)"))
    value = current.scalar()
    if value not in (None, "", str(org_id)):
        raise RuntimeError(f"transaction already in another org context ({reason})")
    set_tenant_context(session, TenantContext(organization_id=org_id))
