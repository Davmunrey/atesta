"""Public interface of the identity module."""

import base64
import os
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Request
from starlette.types import ASGIApp

from atesta_api.modules.identity.accounts import (
    AccountEnd,
    accounts_to_delete,
    finish_account_deletion,
    sign_in_accounts_from_env,
)
from atesta_api.modules.identity.activity import (
    can_contribute,
    contributors,
    current_emails,
    is_member,
    signer,
)
from atesta_api.modules.identity.activity_feed import feed_router
from atesta_api.modules.identity.agent_oauth import (
    METADATA_PATH,
    AgentOAuth,
    AgentToken,
    grant_digest,
)
from atesta_api.modules.identity.api_tokens import (
    USAGE_RETENTION,
    ApiCaller,
    ApiTokenCaller,
    agent_oauth,
    annotate_scopes,
    as_agent,
    expire_key_usage,
    key_router,
    require_scope,
    token_labels,
    via,
)
from atesta_api.modules.identity.bff import (
    SessionCrypto,
    SessionEndedError,
    safe_return,
    session_ended_handler,
)
from atesta_api.modules.identity.bff import router as auth_router
from atesta_api.modules.identity.brand import prepared_by
from atesta_api.modules.identity.certificates import (
    Certificate,
    certificate_sent,
    expire_certificates,
    pending_certificates,
)
from atesta_api.modules.identity.closure import CLOSURE_TASK
from atesta_api.modules.identity.cognito import (
    AccessToken,
    CognitoOAuth,
    CognitoSettings,
    CognitoUserInfo,
    ExpiredTokenError,
    InvalidTokenError,
    ProviderUnavailableError,
    TokenSet,
    TokenVerifier,
    jwks_fetcher,
)
from atesta_api.modules.identity.company_routes import router as company_router
from atesta_api.modules.identity.company_sign_in import company_sign_ins
from atesta_api.modules.identity.context import (
    ContextReason,
    ensure_dev_organization,
    enter_assessment_link_context,
    enter_evidence_request_context,
    enter_invitation_context,
    enter_org_context,
    enter_training_link_context,
    enter_trust_address_context,
    enter_user_context,
)
from atesta_api.modules.identity.deps import (
    CurrentCaller,
    Member,
    OwnOrganization,
    chat_account_read,
    chat_member,
    chat_reads,
    member_read,
    own_organizations,
    request_sender,
    require_member,
    require_member_in_dialogue,
    require_role,
    require_writer,
    without_connection,
)
from atesta_api.modules.identity.erasure import (
    ErasureRefusedError,
    ErasureRun,
    due_erasure_requests,
    run_erasure_request,
    settle_erasure_files,
)
from atesta_api.modules.identity.erasure_requests import (
    ApprovedErasure,
    ErasureStatus,
    ReceiptRow,
    approve_erasure,
    cancel_erasure,
    erasure_receipts,
    latest_erasure,
    request_erasure,
)
from atesta_api.modules.identity.for_operator import (
    PAGE_SIZE,
    SUSPENSION_REASONS,
    ApiKeyCounts,
    OperatorError,
    OrganizationFilters,
    OrganizationMetadata,
    OrganizationPage,
    api_key_counts,
    cancel_operator_closure,
    invitation_counts,
    last_activity,
    member_counts,
    organization_metadata,
    organization_rows,
    reactivate,
    start_operator_closure,
    suspend,
)
from atesta_api.modules.identity.invitations import (
    InvitationToEmail,
    QueryFreeRoute,
    bounded_route,
    invitation_emailed,
    invitation_to_email,
    normalize_email,
    token_hash,
)
from atesta_api.modules.identity.members import detach_member
from atesta_api.modules.identity.models import Role
from atesta_api.modules.identity.org_profile import (
    Author,
    OrganizationProfile,
    Recipient,
    authors,
    organization_created_at,
    organization_profile,
    outgoing_language,
    recipients,
)
from atesta_api.modules.identity.routes import router
from atesta_api.modules.identity.staff import (
    STAFF_ROLES,
    StaffMember,
    StaffRole,
    add_staff,
    change_staff,
    enabled_admins,
    enabled_staff,
    staff_by_email,
    staff_list,
)
from atesta_api.modules.identity.standing import (
    is_stopped,
    is_suspended,
    may_write_to_outsiders,
)
from atesta_api.modules.identity.trial import Trial, trial


def wire_identity(app: FastAPI, client: httpx.Client) -> None:
    settings = CognitoSettings.from_env()
    web_origin = os.environ["ATESTA_WEB_ORIGIN"].rstrip("/")
    verifier = TokenVerifier(settings, jwks_fetcher(settings, client))
    app.state.token_verifier = verifier
    app.state.identity_provider = CognitoUserInfo(settings, client)
    app.state.web_base_url = os.environ["ATESTA_WEB_BASE_URL"].rstrip("/")
    app.state.web_origin = web_origin
    app.state.session_crypto = SessionCrypto(base64.b64decode(os.environ["ATESTA_SESSION_KEY"]))
    app.state.oauth = CognitoOAuth(settings, client, verifier, web_origin)
    app.state.company_sign_in = company_sign_ins(client, web_origin)
    app.state.agent_oauth = AgentOAuth.from_env(os.environ, settings.issuer, settings.app_client_id)


class _AgentAccess:
    """What the hosted MCP server needs for OAuth (mcp-oauth spec). The application state is
    read on every call: it is wired when the application starts, after the server is mounted."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def _oauth(self) -> AgentOAuth | None:
        found: AgentOAuth | None = getattr(self._app.state, "agent_oauth", None)
        return found

    def challenge(self) -> str | None:
        oauth = self._oauth()
        return None if oauth is None else oauth.challenge()

    def verify(self, token: str) -> str | None:
        """The grant digest of a token issued for the hosted server, or None. Nothing about a
        refused token is logged or returned (rule 2)."""
        oauth = self._oauth()
        if oauth is None:
            return None
        verifier: TokenVerifier = self._app.state.token_verifier
        try:
            agent = verifier.verify_agent(token, oauth)
        except (InvalidTokenError, ExpiredTokenError, ProviderUnavailableError):
            return None
        return grant_digest(oauth.issuer, agent.client_id, agent.sub)

    def enter(self, api: ASGIApp, reference: str) -> ASGIApp:
        return as_agent(api, reference)


def agent_access(app: FastAPI) -> _AgentAccess:
    return _AgentAccess(app)


def protected_resource_metadata(request: Request, rest: str = "") -> dict[str, Any]:
    """Protected Resource Metadata of the hosted MCP server (RFC 9728, mcp-oauth spec): public,
    and 404 while OAuth is off. Served at the well-known path, with and without the resource's
    own path after it."""
    oauth = agent_oauth(request)
    if oauth is None or rest not in ("", urlsplit(oauth.resource).path.lstrip("/")):
        raise HTTPException(status_code=404, detail={"code": "identity.not_found"})
    return oauth.metadata()


def install_identity(app: FastAPI) -> None:
    """Routers and the handler that clears cookies when a session ends."""
    app.include_router(router)
    app.include_router(key_router)
    app.include_router(feed_router)
    app.include_router(auth_router)
    app.include_router(company_router)
    app.add_exception_handler(SessionEndedError, session_ended_handler)
    # Outside the web app's contract: MCP clients read it, the console never does.
    for path in (METADATA_PATH, METADATA_PATH + "/{rest:path}"):
        app.add_api_route(
            path, protected_resource_metadata, methods=["GET"], include_in_schema=False
        )


__all__ = [
    "AccountEnd",
    "accounts_to_delete",
    "finish_account_deletion",
    "sign_in_accounts_from_env",
    "Author",
    "authors",
    "Trial",
    "trial",
    "CLOSURE_TASK",
    "Certificate",
    "certificate_sent",
    "expire_certificates",
    "pending_certificates",
    "prepared_by",
    "AgentOAuth",
    "AgentToken",
    # the operator service's staff sign-in (ADR-017, "Staff identity")
    "STAFF_ROLES",
    "AccessToken",
    "CognitoOAuth",
    "CognitoSettings",
    "ExpiredTokenError",
    "InvalidTokenError",
    "ProviderUnavailableError",
    "SessionCrypto",
    "StaffMember",
    "StaffRole",
    "TokenSet",
    "TokenVerifier",
    "enabled_staff",
    "change_staff",
    "staff_list",
    "add_staff",
    "enabled_admins",
    "staff_by_email",
    "ErasureStatus",
    "ErasureRefusedError",
    "ErasureRun",
    "due_erasure_requests",
    "run_erasure_request",
    "settle_erasure_files",
    "ReceiptRow",
    "erasure_receipts",
    "latest_erasure",
    "jwks_fetcher",
    "safe_return",
    "PAGE_SIZE",
    "SUSPENSION_REASONS",
    "USAGE_RETENTION",
    "ApiKeyCounts",
    "ApprovedErasure",
    "OperatorError",
    "OrganizationFilters",
    "OrganizationMetadata",
    "OrganizationPage",
    "api_key_counts",
    "approve_erasure",
    "cancel_erasure",
    "cancel_operator_closure",
    "invitation_counts",
    "last_activity",
    "member_counts",
    "organization_metadata",
    "organization_rows",
    "reactivate",
    "request_erasure",
    "start_operator_closure",
    "suspend",
    "ApiCaller",
    "agent_access",
    "agent_oauth",
    "annotate_scopes",
    "as_agent",
    "ApiTokenCaller",
    "ContextReason",
    "CurrentCaller",
    "Member",
    "OrganizationProfile",
    "OwnOrganization",
    "Recipient",
    "QueryFreeRoute",
    "bounded_route",
    "Role",
    "ensure_dev_organization",
    "enter_invitation_context",
    "enter_org_context",
    "enter_assessment_link_context",
    "enter_evidence_request_context",
    "enter_training_link_context",
    "enter_trust_address_context",
    "enter_user_context",
    "expire_key_usage",
    "grant_digest",
    "request_sender",
    "require_member",
    "require_member_in_dialogue",
    "require_role",
    "require_writer",
    "require_scope",
    "install_identity",
    "can_contribute",
    "detach_member",
    "InvitationToEmail",
    "invitation_emailed",
    "invitation_to_email",
    "contributors",
    "current_emails",
    "is_member",
    "is_stopped",
    "may_write_to_outsiders",
    "is_suspended",
    "member_read",
    "chat_account_read",
    "chat_member",
    "chat_reads",
    "normalize_email",
    "organization_created_at",
    "organization_profile",
    "own_organizations",
    "outgoing_language",
    "signer",
    "recipients",
    "router",
    "token_hash",
    "token_labels",
    "via",
    "wire_identity",
    "without_connection",
]
