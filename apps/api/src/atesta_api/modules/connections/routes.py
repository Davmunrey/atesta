"""Connection endpoints (scanner-connectors spec, Endpoints): create, list, get, disconnect."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal, cast

from atesta_core.connectors.definition import Definition
from atesta_core.connectors.definition import Field as DefinitionField
from atesta_core.connectors.evaluate import limits
from atesta_core.connectors.readonly import GOOGLE_V1, M365_V1
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr, StringConstraints

from atesta_api.modules.billing.api import require_connector_slot
from atesta_api.modules.connections import service
from atesta_api.modules.connections.credentials import CredentialStore, CredentialStoreError
from atesta_api.modules.connections.models import Connection
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.platform.audit import record
from atesta_api.platform.connectors import (
    CONSENTED,
    definition_of,
    definitions,
    provider_name,
)
from atesta_api.platform.db import DbSession

router = APIRouter(prefix="/api/v1/orgs/{org_id}/connections", tags=["connections"])
connector_router = APIRouter(prefix="/api/v1/orgs/{org_id}/connectors", tags=["connections"])
DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code})


class ConnectionIn(BaseModel):
    provider: Literal["m365", "google_workspace"]
    display_name: DisplayName


class ConnectionOut(BaseModel):
    id: uuid.UUID
    provider: str
    provider_name: str  # the product's own name, the same in every language
    with_key: bool  # connected with a read-only key (connector-definitions spec)
    status: str
    display_name: str
    allowlist_version: str | None
    created_at: datetime
    verified_at: datetime | None
    consented: bool  # Microsoft sign-in and admin consent recorded (web-connections spec)
    tenant_id: str | None  # the pinned tenant, else the consented one; never the admin's oid
    google_subject_set: bool  # Google: a super admin is named; the email is never returned
    primary_domain: str | None  # Google: the customer's primary domain (issue 425)


class GoogleSubjectIn(BaseModel):
    """The super admin Atesta reads as; the primary domain only when it differs (issue 398)."""

    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]
    primary_domain: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=253)]
        | None
    ) = None


class ExpectedAccess(BaseModel):
    """Exactly what the customer grants: the allowlist of the connection's version."""

    permissions: list[str]
    scan_scopes: list[str]
    verifier_scopes: list[str]


class LastVerification(BaseModel):
    """What the last verification found missing or extra, and what it cannot read."""

    missing: list[str]
    extra: list[str]
    limits: list[str]


class ConnectionDetail(ConnectionOut):
    google_client_id: str | None
    google_verifier_client_id: str | None
    expected_access: ExpectedAccess
    last_verification: LastVerification | None
    account: dict[str, str]  # what was typed about the account; never the key


def _last_verification(connection: Connection) -> LastVerification | None:
    report = connection.granted
    if not report:
        return None
    return LastVerification(
        missing=report["missing"], extra=report["extra"], limits=report["limits"]
    )


def _out(connection: Connection) -> ConnectionOut:
    return ConnectionOut(
        id=connection.id,
        provider=connection.provider,
        provider_name=provider_name(connection.provider),
        with_key=connection.provider not in CONSENTED,
        status=connection.status,
        display_name=connection.display_name,
        allowlist_version=connection.allowlist_version,
        created_at=connection.created_at,
        verified_at=connection.verified_at,
        consented=bool(connection.ms_tenant_id and connection.consented_by_oid),
        tenant_id=connection.external_tenant_id or connection.ms_tenant_id,
        google_subject_set=connection.google_subject_email is not None,
        primary_domain=connection.primary_domain,
    )


def _expected(provider: str) -> ExpectedAccess:
    if provider == "m365":
        names = sorted(role.name for role in M365_V1.app_roles)
        return ExpectedAccess(permissions=names, scan_scopes=[], verifier_scopes=[])
    if provider != "google_workspace":
        definition = definition_of(provider)
        asked = [] if definition is None else sorted(definition.read_only.required)
        return ExpectedAccess(permissions=asked, scan_scopes=[], verifier_scopes=[])
    return ExpectedAccess(
        permissions=[],
        scan_scopes=sorted(GOOGLE_V1.scan_scopes),
        verifier_scopes=sorted(GOOGLE_V1.verifier_scopes),
    )


@router.post("", status_code=201)
def create_connection(
    body: ConnectionIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ConnectionOut:
    in_use = sum(1 for c in service.list_connections(session) if c.status != "disconnected")
    require_connector_slot(session, member.organization_id, in_use)  # billing-entitlements spec
    connection = service.create_connection(
        session,
        organization_id=member.organization_id,
        provider=body.provider,
        display_name=body.display_name,
        created_by=member.user_id,
    )
    record(
        session,
        organization_id=member.organization_id,
        action="connection.created",
        target_type="connection",
        target_id=str(connection.id),
        actor_user_id=member.user_id,
        metadata={"provider": connection.provider},
    )
    return _out(connection)


@router.get("")
def list_connections(
    member: Annotated[Member, Depends(require_member)], session: DbSession
) -> list[ConnectionOut]:
    return [_out(c) for c in service.list_connections(session)]


@router.get("/{connection_id}")
def get_connection(
    connection_id: uuid.UUID,
    member: Annotated[Member, Depends(require_member)],
    session: DbSession,
) -> ConnectionDetail:
    connection = service.get_connection(session, connection_id)
    if connection is None:
        raise _error(404, "connections.not_found")
    return ConnectionDetail(
        **_out(connection).model_dump(),
        google_client_id=connection.google_client_id,
        google_verifier_client_id=connection.google_verifier_client_id,
        expected_access=_expected(connection.provider),
        last_verification=_last_verification(connection),
        account=connection.account,
    )


@router.put("/{connection_id}/google")
def set_google_subject(
    connection_id: uuid.UUID,
    body: GoogleSubjectIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
) -> ConnectionOut:
    """Onboarding step 3 for Google: who Atesta reads as. Never logged or audited (rule 2)."""
    try:
        connection = service.set_google_subject(
            session,
            member.organization_id,
            connection_id,
            email=body.email,
            primary_domain=body.primary_domain,
            user_id=member.user_id,
        )
    except service.GoogleSubjectError:
        raise _error(422, "connections.google_subject_invalid") from None
    except service.ConnectionStateError:
        raise _error(409, "connections.state_invalid") from None
    if connection is None:
        raise _error(404, "connections.not_found")
    return _out(connection)


@router.delete("/{connection_id}")
def disconnect_connection(
    connection_id: uuid.UUID,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
    request: Request,
) -> ConnectionOut:
    try:
        connection = service.disconnect_connection(session, connection_id, _store(request))
    except CredentialStoreError:
        raise _error(503, "connections.credentials_unavailable") from None
    except service.ConnectionStateError:
        raise _error(409, "connections.state_invalid") from None
    if connection is None:
        raise _error(404, "connections.not_found")
    record(
        session,
        organization_id=member.organization_id,
        action="connection.disconnected",
        target_type="connection",
        target_id=str(connection.id),
        actor_user_id=member.user_id,
        metadata={"provider": connection.provider},
    )
    return _out(connection)


def _store(request: Request) -> CredentialStore | None:
    return cast(CredentialStore | None, getattr(request.app.state, "credential_store", None))


class ConnectorSummary(BaseModel):
    """One application in the list; its steps and form come with its detail."""

    key: str
    name: str
    category: str
    checks: int
    tested_on: date | None  # the day it was run against a real account; None: never


class ConnectorList(BaseModel):
    enabled: bool  # false where this environment has no credential store
    items: list[ConnectorSummary]


class ConnectorField(BaseModel):
    id: str
    label_es: str
    label_en: str
    choices: list[str]
    multiline: bool


class ConnectorCheck(BaseModel):
    id: str
    title_es: str
    title_en: str


class ConnectorDetail(ConnectorSummary):
    setup_es: list[str]
    setup_en: list[str]
    documentation: str  # the vendor's own page on the credential
    account: list[ConnectorField]
    credential: list[ConnectorField]
    reads: list[ConnectorCheck]
    limits: list[str]  # what Atesta cannot check about the credential, as codes


type Values = dict[
    Annotated[str, StringConstraints(min_length=1, max_length=40)],
    Annotated[str, StringConstraints(max_length=4096)],
]
type SecretValues = dict[
    Annotated[str, StringConstraints(min_length=1, max_length=40)],
    Annotated[SecretStr, Field(max_length=4096)],
]


class KeyIn(BaseModel):
    """The key is written to the credential store and never returned, logged or audited."""

    account: Annotated[Values, Field(max_length=10)] = {}
    credential: Annotated[SecretValues, Field(min_length=1, max_length=10)]

    def secret(self) -> dict[str, str]:
        return {name: value.get_secret_value().strip() for name, value in self.credential.items()}

    def typed(self) -> dict[str, str]:
        return {name: value.strip() for name, value in self.account.items()}


class KeyConnectionIn(KeyIn):
    display_name: DisplayName | None = None  # the product's name when there is none


def _summary(definition: Definition) -> ConnectorSummary:
    return ConnectorSummary(
        key=definition.key,
        name=definition.name,
        category=definition.category,
        checks=len(definition.checks),
        tested_on=definition.tested,
    )


def _definition(key: str) -> Definition:
    definition = definition_of(key)
    if definition is None:
        raise _error(404, "connections.connector_not_found")
    return definition


def _form(fields: tuple[DefinitionField, ...]) -> list[ConnectorField]:
    return [
        ConnectorField(
            id=f.id,
            label_es=f.label_es,
            label_en=f.label_en,
            choices=list(f.choices),
            multiline=f.multiline,
        )
        for f in fields
    ]


@connector_router.get("")
def list_connectors(
    member: Annotated[Member, Depends(require_member)], request: Request
) -> ConnectorList:
    """The applications that connect with a read-only key, by name."""
    found = sorted(definitions().values(), key=lambda d: d.name.casefold())
    return ConnectorList(
        enabled=_store(request) is not None, items=[_summary(definition) for definition in found]
    )


@connector_router.get("/{connector_key}")
def get_connector(
    connector_key: str, member: Annotated[Member, Depends(require_member)]
) -> ConnectorDetail:
    definition = _definition(connector_key)
    return ConnectorDetail(
        **_summary(definition).model_dump(),
        setup_es=list(definition.setup_es),
        setup_en=list(definition.setup_en),
        documentation=definition.sources[0],
        account=_form(definition.account),
        credential=_form(definition.credential),
        reads=[
            ConnectorCheck(id=c.id, title_es=c.title_es, title_en=c.title_en)
            for c in definition.reads
        ],
        limits=limits(definition),
    )


def _values_error(error: service.ConnectorValuesError) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"code": "connections.connector_values_invalid", "fields": error.fields},
    )


@connector_router.post("/{connector_key}/connections", status_code=201)
def connect_with_key(
    connector_key: str,
    body: KeyConnectionIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
    request: Request,
) -> ConnectionOut:
    """Store the key and create the connection, ready to verify (POST …/verify)."""
    definition, store = _definition(connector_key), _store(request)
    if store is None:
        raise _error(503, "connections.credentials_unavailable")
    in_use = sum(1 for c in service.list_connections(session) if c.status != "disconnected")
    require_connector_slot(session, member.organization_id, in_use)
    try:
        connection = service.connect_with_key(
            session,
            store,
            definition,
            organization_id=member.organization_id,
            display_name=body.display_name or definition.name,
            account=body.typed(),
            credential=body.secret(),
            created_by=member.user_id,
        )
    except service.ConnectorValuesError as error:
        raise _values_error(error) from None
    except CredentialStoreError:
        raise _error(503, "connections.credentials_unavailable") from None
    _audit(session, member, connection, "connection.created")
    return _out(connection)


@router.put("/{connection_id}/key")
def replace_connection_key(
    connection_id: uuid.UUID,
    body: KeyIn,
    member: Annotated[Member, Depends(require_role(Role.ADMIN))],
    session: DbSession,
    request: Request,
) -> ConnectionOut:
    """A new key for a connector's connection, which must then be verified again."""
    store = _store(request)
    if store is None:
        raise _error(503, "connections.credentials_unavailable")
    try:
        connection = service.replace_key(
            session,
            store,
            member.organization_id,
            connection_id,
            account=body.typed(),
            credential=body.secret(),
        )
    except service.ConnectorValuesError as error:
        raise _values_error(error) from None
    except service.ConnectionStateError:
        raise _error(409, "connections.state_invalid") from None
    except CredentialStoreError:
        raise _error(503, "connections.credentials_unavailable") from None
    if connection is None:
        raise _error(404, "connections.not_found")
    _audit(session, member, connection, "connection.key_replaced")
    return _out(connection)


def _audit(session: DbSession, member: Member, connection: Connection, action: str) -> None:
    record(
        session,
        organization_id=member.organization_id,
        action=action,
        target_type="connection",
        target_id=str(connection.id),
        actor_user_id=member.user_id,
        metadata={"provider": connection.provider},
    )
