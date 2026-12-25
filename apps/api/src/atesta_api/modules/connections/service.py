"""Connections (scanner-connectors spec, Connections): create, read, disconnect.

Every query runs in the caller's org context (RLS). A connection starts waiting for its
onboarding: an M365 one for the admin's Microsoft sign-in and consent, a Google one for its two
service accounts. A removed connection becomes `disconnected`, never deleted.
"""

import contextlib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from atesta_core.connectors.definition import Definition, check_credential, check_values
from atesta_core.connectors.google import (
    email_domain,
    is_domain,
    is_service_account_id,
    is_subject_email,
)
from sqlalchemy import Connection as DatabaseConnection
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

from atesta_api.modules.connections.credentials import CredentialStore, CredentialStoreError
from atesta_api.modules.connections.models import Connection
from atesta_api.platform.audit import record
from atesta_api.platform.connectors import CONSENTED, definition_of

ALLOWLIST_VERSION = {"m365": "m365-v1", "google_workspace": "google-v1"}
# Still onboarding: a sign-in, a consent and a verification may (re)start here (#314, #331).
ONBOARDING = frozenset({"pending_setup", "incomplete", "over_privileged", "revoked"})
FIRST_STATUS = {"m365": "pending_setup", "google_workspace": "pending_provisioning"}
# Google says a delegation change can take up to 24 hours to reach every user (issue 398).
GOOGLE_PROPAGATION = timedelta(hours=24)


class ConnectionStateError(ValueError):
    """The connection cannot make this transition."""


class AccountConnectedError(ConnectionStateError):
    """Another live connection of the organization already reads this account."""


@dataclass(frozen=True, slots=True)
class ScanTarget:
    """What a scan or a verification of a connection needs: ids and references, never a secret.

    The scanner container resolves the references itself (ADR-004); no API or worker process
    ever holds the secret they name.
    """

    connection_id: uuid.UUID
    provider: str
    status: str
    external_tenant_id: str | None
    allowlist_version: str | None
    credential_ref: str | None
    verifier_credential_ref: str | None
    google_client_id: str | None
    google_verifier_client_id: str | None
    google_subject_email: str | None
    ms_tenant_id: str | None = None  # the tenant bound at sign-in (#314)
    consented_by_oid: str | None = None  # the consenting admin's object id: an id, not a secret
    primary_domain: str | None = None  # Google: the pin before the first `ok` (issue 398)
    google_unique_id: str | None = None  # the scan service account's IAM uniqueId
    google_verifier_unique_id: str | None = None
    verified_at: datetime | None = None  # the last `ok`: Google re-reads the audit log from it
    account: Mapping[str, str] = field(default_factory=dict)  # a connector's, as typed

    @property
    def active(self) -> bool:
        return self.status == "active"

    @property
    def verifying(self) -> bool:
        """Only the activation scan runs now: it verifies, then activates (#331)."""
        return self.status == "verifying"


def create_connection(
    session: Session,
    *,
    organization_id: uuid.UUID,
    provider: str,
    display_name: str,
    created_by: uuid.UUID,
) -> Connection:
    connection = Connection(
        organization_id=organization_id,
        provider=provider,
        status=FIRST_STATUS[provider],
        display_name=display_name,
        allowlist_version=ALLOWLIST_VERSION[provider],
        created_by=created_by,
    )
    session.add(connection)
    session.flush()
    session.refresh(connection)
    return connection


class ConnectorValuesError(ValueError):
    """Values the definition does not accept; `fields` are their ids, never what was typed."""

    def __init__(self, fields: list[str]) -> None:
        super().__init__(", ".join(fields))
        self.fields = fields


def _check_values(
    definition: Definition, account: Mapping[str, str], credential: Mapping[str, str]
) -> None:
    wrong = check_values(definition.account, account)
    wrong += check_credential(definition, credential)
    if wrong:  # a name nobody asked for is the sender's text: it is not repeated
        known = {f.id for f in (*definition.account, *definition.credential)}
        raise ConnectorValuesError(sorted({name if name in known else "unknown" for name in wrong}))


def _undo_with(session: Session, store: CredentialStore, connection: Connection) -> None:
    """Deletes a new connection's key if its row is never committed: nothing else names it."""
    pending = [(connection.organization_id, connection.id)]

    def rolled_back(_: Session) -> None:
        while pending:
            with contextlib.suppress(CredentialStoreError):  # the first error is the one to tell
                store.discard(*pending.pop())

    def committed(_: Session) -> None:
        pending.clear()

    event.listen(session, "after_rollback", rolled_back)
    event.listen(session, "after_commit", committed)


def account_connected(session: Session, connection: Connection, tenant_id: str) -> bool:
    """Whether another connection that is neither revoked nor disconnected reads the account."""
    query = select(Connection.id).where(
        Connection.organization_id == connection.organization_id,
        Connection.provider == connection.provider,
        Connection.external_tenant_id == tenant_id,
        Connection.id != connection.id,
        Connection.revoked_at.is_(None),
        Connection.status != "disconnected",
    )
    return session.scalars(query.limit(1)).first() is not None


def connect_with_key(
    session: Session,
    store: CredentialStore,
    definition: Definition,
    *,
    organization_id: uuid.UUID,
    display_name: str,
    account: Mapping[str, str],
    credential: Mapping[str, str],
    created_by: uuid.UUID,
) -> Connection:
    """A connector's connection, with its key already in the store and ready to verify.

    The row goes first: a refused one leaves no key behind.
    """
    _check_values(definition, account, credential)
    connection = Connection(
        id=uuid.uuid4(),
        organization_id=organization_id,
        provider=definition.key,
        status="pending_setup",
        display_name=display_name,
        allowlist_version=definition.version,
        account=dict(account),
        created_by=created_by,
    )
    session.add(connection)
    session.flush()
    _undo_with(session, store, connection)  # first: a store may keep the key and not answer
    connection.credential_ref = store.put(
        organization_id, connection.id, connection.provider, credential
    )
    connection.key_set_at = func.clock_timestamp()
    session.flush()
    session.refresh(connection)
    return connection


def replace_key(
    session: Session,
    store: CredentialStore,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    account: Mapping[str, str],
    credential: Mapping[str, str],
) -> Connection | None:
    """A new key for a connection that is not being verified. It must be verified again.

    What was typed about the account can change until the first `ok` pins it.
    """
    connection = _locked(session, organization_id, connection_id)
    if connection is None:
        return None
    definition = definition_of(connection.provider)
    if definition is None or connection.status not in ONBOARDING | {"active"}:
        raise ConnectionStateError("not a connection whose key can be replaced")
    _check_values(definition, account, credential)
    if connection.external_tenant_id is not None and dict(account) != connection.account:
        raise ConnectionStateError("the account is pinned")
    pinned = connection.external_tenant_id
    if pinned is not None and account_connected(session, connection, pinned):
        raise AccountConnectedError("another connection reads this account")
    connection.account = dict(account)
    connection.status = "pending_setup"
    connection.revoked_at = None
    session.flush()
    connection.credential_ref = store.put(
        organization_id, connection.id, connection.provider, credential
    )
    # After the store has it: a scan that started before this moment may have read the old one.
    connection.key_set_at = func.clock_timestamp()
    session.flush()
    session.refresh(connection)
    return connection


def list_connections(session: Session) -> list[Connection]:
    query = select(Connection).order_by(Connection.created_at, Connection.id)
    return list(session.scalars(query))


def get_connection(session: Session, connection_id: uuid.UUID) -> Connection | None:
    return session.get(Connection, connection_id)


def disconnect_connection(
    session: Session, connection_id: uuid.UUID, store: CredentialStore | None = None
) -> Connection | None:
    """Lock, then mark disconnected; a second call is a state error, not a second event.

    A connector's key is deleted in the same step: while it cannot be, nothing changes.
    """
    query = select(Connection).where(Connection.id == connection_id).with_for_update()
    connection = session.scalars(query.execution_options(populate_existing=True)).one_or_none()
    if connection is None:
        return None
    if connection.status == "disconnected":
        raise ConnectionStateError("already disconnected")
    if connection.provider not in CONSENTED and connection.credential_ref is not None:
        if store is None:
            raise CredentialStoreError("no_store")
        ref, connection.credential_ref = connection.credential_ref, None
        connection.status = "disconnected"
        session.flush()
        store.delete(ref)
    connection.status = "disconnected"
    session.flush()
    session.refresh(connection)
    return connection


def inactive_connection_count(session: Session) -> int:
    """Connections that need attention: neither active nor disconnected (weekly summary)."""
    query = select(func.count()).where(Connection.status.not_in(("active", "disconnected")))
    return int(session.scalar(query.select_from(Connection)) or 0)


def active_connection_ids(session: Session) -> list[uuid.UUID]:
    query = select(Connection.id).where(Connection.status == "active").order_by(Connection.id)
    return list(session.scalars(query))


def scan_target(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID
) -> ScanTarget | None:
    """None for an unknown connection, another org's (RLS) or ids that do not match."""
    connection = session.scalars(
        select(Connection).where(
            Connection.id == connection_id, Connection.organization_id == organization_id
        )
    ).one_or_none()
    if connection is None:
        return None
    return ScanTarget(
        connection_id=connection.id,
        provider=connection.provider,
        status=connection.status,
        external_tenant_id=connection.external_tenant_id,
        allowlist_version=connection.allowlist_version,
        credential_ref=connection.credential_ref,
        verifier_credential_ref=connection.verifier_credential_ref,
        google_client_id=connection.google_client_id,
        google_verifier_client_id=connection.google_verifier_client_id,
        google_subject_email=connection.google_subject_email,
        ms_tenant_id=connection.ms_tenant_id,
        consented_by_oid=connection.consented_by_oid,
        primary_domain=connection.primary_domain,
        google_unique_id=connection.google_unique_id,
        google_verifier_unique_id=connection.google_verifier_unique_id,
        verified_at=connection.verified_at,
        account=connection.account,
    )


def _locked(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID
) -> Connection | None:
    return session.scalars(
        select(Connection)
        .where(Connection.id == connection_id, Connection.organization_id == organization_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()


def _ready_to_verify(connection: Connection) -> bool:
    if connection.status not in ONBOARDING:
        return False
    if connection.provider not in CONSENTED:  # its key is stored and its definition still ships
        return (
            connection.credential_ref is not None and definition_of(connection.provider) is not None
        )
    if connection.provider == "m365":  # signed in and consented (#314)
        return connection.ms_tenant_id is not None and connection.consented_by_oid is not None
    return None not in (  # provisioned by the owner and named by the customer (issue 398)
        connection.credential_ref,
        connection.verifier_credential_ref,
        connection.google_client_id,
        connection.google_verifier_client_id,
        connection.google_unique_id,
        connection.google_verifier_unique_id,
        connection.google_subject_email,
        connection.primary_domain,
    )


def begin_verification(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID, user_id: uuid.UUID
) -> Connection | None:
    """Onboarding: a connection ready to verify and still onboarding starts verifying.

    M365 is ready once signed in and consented (#314); Google once the owner provisioned its
    service accounts and the customer named the super admin (issue 398). None when the
    connection is unknown; ConnectionStateError when it is not ready, or once it is verifying,
    active or disconnected. The caller then queues the activation scan, which verifies (#331).
    """
    connection = _locked(session, organization_id, connection_id)
    if connection is None:
        return None
    if not _ready_to_verify(connection):
        raise ConnectionStateError("not a connection ready to verify")
    connection.status = "verifying"
    connection.verifying_since = func.now()
    record(
        session,
        organization_id=organization_id,
        action="connection.verification_requested",
        target_type="connection",
        target_id=str(connection.id),
        actor_user_id=user_id,
        metadata={"provider": connection.provider},
    )
    session.flush()
    return connection


@dataclass(frozen=True, slots=True)
class GoogleServiceAccounts:
    """What the owner's runbook created for one org (D7, D8): ids and references only."""

    client_id: str
    verifier_client_id: str
    unique_id: str
    verifier_unique_id: str
    credential_ref: str
    verifier_credential_ref: str

    def __post_init__(self) -> None:
        ids = (self.client_id, self.verifier_client_id, self.unique_id, self.verifier_unique_id)
        if not all(is_service_account_id(i) for i in ids) or len(set(ids[:2])) != 2:
            raise ValueError("service account ids must be numeric, one client per account")


def register_google_client(
    session: Session,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID,
    accounts: GoogleServiceAccounts,
) -> Connection | None:
    """The owner's runbook result (D8): a provisioned Google connection waits for its setup.

    The database CHECKs refuse a reference to another org's secret. Runs in a `job` context.
    """
    connection = _locked(session, organization_id, connection_id)
    if connection is None:
        return None
    if connection.provider != "google_workspace" or connection.status != "pending_provisioning":
        raise ConnectionStateError("not a Google connection waiting for provisioning")
    connection.google_client_id = accounts.client_id
    connection.google_verifier_client_id = accounts.verifier_client_id
    connection.google_unique_id = accounts.unique_id
    connection.google_verifier_unique_id = accounts.verifier_unique_id
    connection.credential_ref = accounts.credential_ref
    connection.verifier_credential_ref = accounts.verifier_credential_ref
    connection.status = "pending_setup"
    record(
        session,
        organization_id=organization_id,
        action="connection.provisioned",
        target_type="connection",
        target_id=str(connection.id),
        metadata={"provider": connection.provider},
    )
    session.flush()
    return connection


class GoogleSubjectError(ValueError):
    """The email or domain is not one a Google super admin can have."""


def set_google_subject(
    session: Session,
    organization_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    email: str,
    primary_domain: str | None,
    user_id: uuid.UUID,
) -> Connection | None:
    """The super admin Atesta reads as, and the customer's primary domain (onboarding step 3).

    The domain is the email's unless the admin sits on a secondary domain (owner, 2026-11-24).
    The email is never logged or put in the audit metadata (rule 2).
    """
    if not is_subject_email(email):
        raise GoogleSubjectError("not a Google user email")
    domain = email_domain(email) if primary_domain is None else primary_domain.lower()
    if not is_domain(domain):
        raise GoogleSubjectError("not a domain")
    connection = _locked(session, organization_id, connection_id)
    if connection is None:
        return None
    if connection.provider != "google_workspace" or connection.status not in (
        ONBOARDING | {"pending_provisioning"}
    ):
        raise ConnectionStateError("not a Google connection still onboarding")
    connection.google_subject_email = email
    connection.primary_domain = domain
    record(
        session,
        organization_id=organization_id,
        action="connection.google_subject_set",
        target_type="connection",
        target_id=str(connection.id),
        actor_user_id=user_id,
        metadata={"provider": connection.provider},
    )
    session.flush()
    return connection


def google_propagation_open(
    session: Session, organization_id: uuid.UUID, connection_id: uuid.UUID
) -> bool:
    """A verifying Google connection still inside Google's 24 h propagation window."""
    connection = _locked(session, organization_id, connection_id)
    if connection is None or connection.provider != "google_workspace":
        return False
    if connection.status != "verifying" or connection.verifying_since is None:
        return False
    now = session.execute(select(func.now())).scalar_one()
    return bool(now - connection.verifying_since < GOOGLE_PROPAGATION)


ENDED_STATUSES = ("disconnected", "revoked")


def ended_connection_ids(session: Session, organization_id: uuid.UUID) -> set[uuid.UUID]:
    """Connections whose results no longer count: disconnected, or access revoked."""
    query = select(Connection.id).where(
        Connection.organization_id == organization_id, Connection.status.in_(ENDED_STATUSES)
    )
    return set(session.scalars(query))


def stored_keys(conn: DatabaseConnection, organization_id: uuid.UUID) -> list[str]:
    """The references of an organization's connector keys, for its erasure (as atesta_owner)."""
    query = select(Connection.credential_ref).where(
        Connection.organization_id == organization_id,
        Connection.provider.not_in(CONSENTED),
        Connection.credential_ref.is_not(None),
    )
    return [ref for ref in conn.execute(query).scalars() if ref is not None]
