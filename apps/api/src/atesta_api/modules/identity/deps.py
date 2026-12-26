"""Request authentication and membership checks (identity-auth spec, Request flow)."""

import base64
import json
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Row, Select, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from atesta_api.modules.identity.bff import (
    ACCESS_COOKIE,
    REFRESH_COOKIE,
    BrowserSession,
    OAuthClient,
    SessionCrypto,
    SessionEndedError,
    company_providers,
    open_session,
    store_tokens,
)
from atesta_api.modules.identity.cognito import (
    ExpiredTokenError,
    IdentityProvider,
    InvalidTokenError,
    ProviderUnavailableError,
    TokenVerifier,
    UserInfo,
)
from atesta_api.modules.identity.company_sign_in import shut_out, sign_in_method
from atesta_api.modules.identity.context import (
    ContextReason,
    enter_chat_account_context,
    enter_org_context,
    enter_user_context,
)
from atesta_api.modules.identity.models import Membership, Role, User
from atesta_api.modules.identity.standing import enforce
from atesta_api.platform.db import DbSession, read_only_transaction
from atesta_api.platform.limits import sender_address
from atesta_api.platform.tenancy import Organization

_bearer = HTTPBearer(auto_error=False)
RANK = {Role.AUDITOR: -1, Role.MEMBER: 0, Role.ADMIN: 1, Role.OWNER: 2}


def error(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code})


def get_verifier(request: Request) -> TokenVerifier:
    verifier: TokenVerifier = request.app.state.token_verifier
    return verifier


def get_identity_provider(request: Request) -> IdentityProvider:
    provider: IdentityProvider = request.app.state.identity_provider
    return provider


@dataclass(frozen=True, slots=True)
class Caller:
    user_id: uuid.UUID
    sub: str
    access_token: str  # empty for a Microsoft or Google session, which has none
    profile_refreshed: bool  # the email is current: just read, or set by the sign-in itself


@dataclass(frozen=True, slots=True)
class Member:
    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: Role


def upsert_user(session: Session, info: UserInfo) -> uuid.UUID:
    """Parallel first calls yield one row: ON CONFLICT on the cognito_sub arbiter only."""
    statement = (
        insert(User)
        .values(
            id=uuid.uuid4(),
            cognito_sub=info.sub,
            email=info.email,
            email_verified=info.email_verified,
        )
        .on_conflict_do_update(
            index_elements=[User.cognito_sub],
            set_={"email": info.email, "email_verified": info.email_verified},
        )
        .returning(User.id)
    )
    user_id: uuid.UUID = session.execute(statement).scalar_one()
    return user_id


_WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _refuse_deleted(requested_at: datetime | None) -> None:
    """The person deleted their account; the erasure command has not reached it yet."""
    if requested_at is not None:
        raise error(403, "identity.account_deleted")


def _browser_session(request: Request) -> BrowserSession:
    try:
        return open_session(request, request.app.state.session_crypto)
    except InvalidTokenError:
        raise SessionEndedError from None


def request_sender(request: Request) -> str:
    """Whose request this is, for a limit that is counted before anyone is authenticated. The
    session cookie is sealed by us, so what it says of the person is true even once it has expired;
    a new sign-in is still the same person. An API key counts by its address: nobody has checked it
    yet, and each invented one would open a count of its own."""
    try:
        browser = _browser_session(request)
        if browser.subject is not None:
            return browser.subject
        claims = browser.token.split(".")[1]
        return str(json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))["sub"])
    except (SessionEndedError, ValueError, KeyError, IndexError, TypeError):
        return sender_address(request)


CLOCKS_APART = timedelta(minutes=5)  # at most, between this process and the database


def _company_caller(request: Request, session: Session, subject: str, started: float) -> Caller:
    """A Microsoft or Google session (company-sign-in spec): over once the person signs out
    anywhere, or once this environment stops offering the provider."""
    if sign_in_method(subject) not in company_providers(request):
        raise SessionEndedError
    enter_user_context(session, subject)
    row = session.execute(
        select(User.id, User.created_at, User.sessions_ended_at, User.deletion_requested_at).where(
            User.cognito_sub == subject
        )
    ).one_or_none()
    if row is None:
        raise SessionEndedError
    if row.sessions_ended_at is not None and started <= row.sessions_ended_at.timestamp():
        raise SessionEndedError
    # A session of an account that was deleted: whoever signs up again keeps the same subject.
    if started < (row.created_at - CLOCKS_APART).timestamp():
        raise SessionEndedError
    _refuse_deleted(row.deletion_requested_at)
    enter_user_context(session, subject, row.id)
    return Caller(row.id, subject, "", profile_refreshed=True)


def _fresh_token(
    request: Request, response: Response, verifier: TokenVerifier, browser: BrowserSession
) -> str:
    """The session's access token; one refresh when it has expired."""
    crypto: SessionCrypto = request.app.state.session_crypto
    try:
        verifier.verify(browser.token)
        return browser.token
    except ExpiredTokenError:
        pass
    except InvalidTokenError:
        raise SessionEndedError from None
    try:
        refresh_token = crypto.open(REFRESH_COOKIE, request.cookies.get(REFRESH_COOKIE, ""))
        oauth: OAuthClient = request.app.state.oauth
        tokens = oauth.refresh(refresh_token)
        verifier.verify(tokens.access_token)
    except InvalidTokenError:
        raise SessionEndedError from None
    store_tokens(response, crypto, tokens, browser.started)
    return tokens.access_token


def authenticate(
    request: Request,
    response: Response,
    session: DbSession,
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
    provider: Annotated[IdentityProvider, Depends(get_identity_provider)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Caller:
    """Bearer token (tests, future CLI) or the BFF session cookie (browser)."""
    if credentials is None and ACCESS_COOKIE not in request.cookies:
        raise error(401, "auth.invalid_token")
    if (
        credentials is None
        and request.method in _WRITES
        and request.headers.get("origin") != request.app.state.web_origin
    ):
        raise error(403, "auth.bad_origin")
    try:  # a JWKS outage is a retryable 503 on both paths, never a 500
        if credentials is not None:
            token = credentials.credentials
        else:
            browser = _browser_session(request)
            if browser.subject is not None:
                return _company_caller(request, session, browser.subject, browser.started)
            token = _fresh_token(request, response, verifier, browser)
        sub = verifier.verify(token).sub
    except InvalidTokenError:
        raise error(401, "auth.invalid_token") from None
    except ProviderUnavailableError:
        raise error(503, "auth.provider_unavailable") from None
    enter_user_context(session, sub)
    row = session.execute(
        select(User.id, User.deletion_requested_at).where(User.cognito_sub == sub)
    ).one_or_none()
    refreshed = row is None
    if row is None:
        user_id = refresh_profile(session, provider, sub, token)
    else:
        _refuse_deleted(row.deletion_requested_at)
        user_id = row.id
    enter_user_context(session, sub, user_id)
    return Caller(user_id, sub, token, profile_refreshed=refreshed)


def refresh_profile(
    session: Session, provider: IdentityProvider, sub: str, access_token: str
) -> uuid.UUID:
    try:
        info = provider.userinfo(access_token)
    except InvalidTokenError:
        raise error(401, "auth.invalid_token") from None
    except ProviderUnavailableError:
        raise error(503, "auth.provider_unavailable") from None
    if info.sub != sub:
        raise error(401, "auth.invalid_token")
    return upsert_user(session, info)


CurrentCaller = Annotated[Caller, Depends(authenticate)]


def require_member(
    org_id: uuid.UUID, request: Request, caller: CurrentCaller, session: DbSession
) -> Member:
    """Membership check, then the org context. Non-members get 404: no org enumeration.

    The auditor rules live here so that no endpoint can forget them (rbac spec): access ends
    at the end date, and an auditor never writes, whatever the route. So do suspension and the
    ended trial (operator-portal spec), through `enforce`.
    """

    def enter() -> Member:
        writing = request.method in _WRITES
        member = _enter_as_member(session, org_id, caller.user_id, writing=writing)
        owner = member.role == Role.OWNER
        enforce(session, org_id, method=request.method, path=request.url.path, owner=owner)
        return member

    member = enter()

    def enter_again() -> None:
        enter_user_context(session, caller.sub, caller.user_id)
        if RANK[enter().role] < RANK[member.role]:  # the route goes on with the first answer
            raise error(403, "identity.forbidden")

    request.state.connection = _Held(session, enter_again)
    return member


@dataclass(frozen=True, slots=True)
class _Held:
    """What `without_connection` needs of the request's membership check."""

    session: Session
    enter_again: Callable[[], None]


@asynccontextmanager
async def without_connection(request: Request) -> AsyncIterator[None]:
    """Give the request's database connection back while a person's file arrives.

    A request holds no connection while it waits for the client. What was done so far is
    committed, and the same check runs again, in a new transaction, once the file is here.
    A route without `require_member` keeps its connection."""
    held: _Held | None = getattr(request.state, "connection", None)
    if held is None:
        yield
        return
    await run_in_threadpool(held.session.commit)
    yield
    await run_in_threadpool(held.enter_again)


def require_member_in_dialogue(
    org_id: uuid.UUID, request: Request, caller: CurrentCaller, session: DbSession
) -> Member:
    """`require_member` for the one thing an auditor writes: the questions about a measure
    (auditor-questions spec). Access still ends at the end date, and suspension still applies.
    A route that uses it is a reviewed change to the list in test_route_sweep."""
    member = _enter_as_member(session, org_id, caller.user_id, writing=False)
    owner = member.role == Role.OWNER
    enforce(session, org_id, method=request.method, path=request.url.path, owner=owner)
    return member


def require_member_to_remove(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    caller: CurrentCaller,
    session: DbSession,
) -> Member:
    """`require_member_in_dialogue` for the removal of another person. One's own membership can
    always end: with the access expired, shut out by how they sign in, and with the organization
    suspended, paused or after its trial (account-deletion spec), or its account could never be
    deleted."""
    if user_id != caller.user_id:
        return require_member_in_dialogue(org_id, request, caller, session)
    role = session.scalar(
        select(Membership.role).where(
            Membership.organization_id == org_id, Membership.user_id == user_id
        )
    )
    if role is None:
        raise error(404, "identity.not_found")
    enter_org_context(session, org_id, ContextReason.MEMBERSHIP)
    return Member(user_id=user_id, organization_id=org_id, role=Role(role))


def _enter_as_member(
    session: Session, org_id: uuid.UUID, user_id: uuid.UUID, *, writing: bool
) -> Member:
    """The one membership check: found, not expired, signed in as the organization asks, and an
    auditor only reads."""
    role = _admitted(session, org_id, user_id)
    if role == Role.AUDITOR and writing:
        raise error(403, "identity.forbidden")
    enter_org_context(session, org_id, ContextReason.MEMBERSHIP)
    return Member(user_id=user_id, organization_id=org_id, role=role)


def _admitted(session: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> Role:
    row = session.execute(
        select(
            Membership.role,
            Membership.access_expires_at,
            Organization.company_sign_in_since,
            User.cognito_sub,
        )
        .join(Organization, Organization.id == Membership.organization_id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == org_id, Membership.user_id == user_id)
    ).first()
    if row is None:
        raise error(404, "identity.not_found")
    if row.access_expires_at is not None and row.access_expires_at <= datetime.now(UTC):
        raise error(403, "identity.access_expired")
    if shut_out(row.company_sign_in_since, row.cognito_sub):
        raise error(403, "identity.company_sign_in_required")
    return Role(row.role)


def chat_member(
    session: Session, org_id: uuid.UUID, user_id: uuid.UUID, *, writing: bool
) -> Member:
    """The person behind a linked Slack or Teams account, with what `require_member` checks for a
    session: membership, end of access, how they sign in, suspension and the ended trial. An auditor
    has no chat."""
    enter_org_context(session, org_id, ContextReason.CHAT_ACTION)
    role = _admitted(session, org_id, user_id)
    if role == Role.AUDITOR:
        raise error(403, "identity.forbidden")
    enforce(session, org_id, method="POST" if writing else "GET", path="", owner=False)
    return Member(user_id=user_id, organization_id=org_id, role=role)


def chat_account_read[*Ts](account: str, links: Select[*Ts]) -> list[Row[*Ts]]:
    """The links of one Slack or Teams account, in a transaction of its own that reads nothing
    else: the request's own transaction only ever sees the organization it enters."""
    with read_only_transaction() as session:
        enter_chat_account_context(session, account)
        return list(session.execute(links))


def chat_reads(org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """Whether `chat_member` lets this person read, in a transaction of its own: one transaction
    never enters two organizations (ADR-012 amendment 10)."""
    with read_only_transaction() as session:
        try:
            chat_member(session, org_id, user_id, writing=False)
        except HTTPException:
            return False
        return True


@dataclass(frozen=True, slots=True)
class OwnOrganization:
    organization_id: uuid.UUID
    name: str
    role: Role


def own_organizations(session: Session, user_id: uuid.UUID) -> list[OwnOrganization]:
    """The caller's organizations by name, read in the caller's own user context."""
    found = session.execute(
        select(Membership.organization_id, Organization.name, Membership.role)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == user_id)
        .order_by(Organization.name, Membership.organization_id)
    ).all()
    return [OwnOrganization(org, name, Role(role)) for org, name, role in found]


@contextmanager
def member_read(
    subject: str,
    user_id: uuid.UUID,
    org_id: uuid.UUID,
    *,
    path: str = "",
    minimum: Role = Role.AUDITOR,
) -> Iterator[tuple[Session, Member]]:
    """One organization read as its member, in its own read-only transaction.

    ADR-012 amendment 10: the same check as `require_member`, in a transaction of its own, so
    a request can read the caller's organizations one after another and no query sees two.
    Raises what `require_member` raises: 404 for a non-member, 403 once access has expired, and
    403 for a role below `minimum`. `path` is the request's, for what an owner may still read
    while the organization is suspended.
    """
    with read_only_transaction() as session:
        enter_user_context(session, subject, user_id)
        member = _enter_as_member(session, org_id, user_id, writing=False)
        if RANK[member.role] < RANK[minimum]:
            raise error(403, "identity.forbidden")
        # Without a path nothing of a suspended organization is read (operator-portal spec).
        enforce(session, org_id, method="GET", path=path, owner=member.role == Role.OWNER)
        yield session, member


def require_role(minimum: Role) -> Callable[[Member], Member]:
    def check(member: Annotated[Member, Depends(require_member)]) -> Member:
        if RANK[member.role] < RANK[minimum]:
            raise error(403, "identity.forbidden")
        return member

    return check


def require_writer(minimum: Role) -> Callable[[Member, Session], Member]:
    """`require_role` for a GET that records something of its own, because the browser takes its
    answer as a download: it needs an organization that can write, as a POST does."""

    def check(
        member: Annotated[Member, Depends(require_role(minimum))], session: DbSession
    ) -> Member:
        owner = member.role == Role.OWNER
        enforce(session, member.organization_id, method="POST", path="", owner=owner)
        return member

    return check
