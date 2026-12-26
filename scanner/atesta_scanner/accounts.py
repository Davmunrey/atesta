"""The accounts of a connected system, read with the scan's permissions (account-reading spec).

GET only, like everything else here. A list that cannot be read whole is `unread` with its reason
and never fails the scan. It holds people's names, so it leaves the container sealed for this one
attempt (HPKE, RFC 9180) and never reaches a log.
"""

import base64
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime
from typing import Any

import httpx
from atesta_core.accounts import (
    Account,
    AccountsError,
    Listing,
    account,
    listing,
    write_listing,
)
from atesta_core.connectors import accounts as described
from atesta_core.connectors.definition import Definition
from atesta_core.connectors.readonly import google_allowlist
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

from atesta_scanner.entra_token import (
    TokenRevokedError,
    TokenTransientError,
    TokenUnavailableError,
    m365_graph_token,
)
from atesta_scanner.google_api import GoogleApi, GoogleDeniedError, GoogleTransientError
from atesta_scanner.google_token import TokenRefusedError, delegated_token, load_key
from atesta_scanner.graph import Graph, GraphDeniedError, GraphTransientError
from atesta_scanner.invocation import GOOGLE_SCAN_KEY
from atesta_scanner.job import Job
from atesta_scanner.rest import RestDeniedError, RestRevokedError, RestTransientError

ACCOUNTS_FILE = "accounts.sealed"
_GUID = re.compile(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
_DENIED = (GraphDeniedError, GoogleDeniedError, RestDeniedError, RestRevokedError)
_DENIED_TOKEN = (TokenRevokedError, TokenRefusedError, TokenUnavailableError)
_TRANSIENT = (GraphTransientError, GoogleTransientError, RestTransientError, TokenTransientError)


def _day(value: object) -> date | None:
    try:
        return datetime.fromisoformat(value).date() if isinstance(value, str) else None
    except ValueError:
        return None


def m365_accounts(graph: Graph) -> list[Account]:
    """Every user of the directory with its directory roles, held directly or through a group.

    A guest who has not accepted the invitation cannot enter yet: not an account.
    """
    listed = graph.get_all(
        "/users",
        {
            "$select": "id,displayName,mail,userPrincipalName,accountEnabled,userType,"
            "createdDateTime,externalUserState",
            "$top": "999",
        },
    )
    users = [user for user in listed if user.get("externalUserState") != "PendingAcceptance"]
    names = {
        role["id"]: role["displayName"]
        for role in graph.get_all(
            "/roleManagement/directory/roleDefinitions", {"$select": "id,displayName"}
        )
    }
    held: dict[str, set[str]] = {user["id"]: set() for user in users}
    others: dict[str, set[str]] = {}
    for given in graph.get_all("/roleManagement/directory/roleAssignments"):
        role = names.get(given["roleDefinitionId"], given["roleDefinitionId"])
        principal = given["principalId"]
        target = held if principal in held else others
        target.setdefault(principal, set()).add(role)
    for principal, roles in others.items():
        if not _GUID.fullmatch(principal):
            raise AccountsError("a role is held by something without an id")
        try:
            members = graph.get_all(
                f"/groups/{principal}/transitiveMembers", {"$select": "id", "$top": "999"}
            )
        except GraphDeniedError as refused:
            if refused.status != 404:
                raise
            continue  # an application, not a group
        for member in members:
            if member["id"] in held:
                held[member["id"]] |= roles
    return [
        account(
            user["id"],
            name=user.get("displayName"),
            email=user.get("mail") or user.get("userPrincipalName"),
            enabled=user["accountEnabled"] if type(user.get("accountEnabled")) is bool else None,
            opened_on=_day(user.get("createdDateTime")),
            roles=held[user["id"]] | ({"Guest"} if user.get("userType") == "Guest" else set()),
        )
        for user in users
    ]


def google_accounts(api: GoogleApi, customer: str) -> list[Account]:
    """Every user of the customer with the admin roles it holds itself.

    A role given to a group is not read: the scan holds no scope for groups. Google still says
    that such a user is a delegated administrator.
    """
    root = f"admin/directory/v1/customer/{customer}"
    users = api.get_all(
        "admin/directory/v1/users",
        "users",
        {
            "customer": customer,
            "maxResults": "500",
            "fields": "nextPageToken,users(id,primaryEmail,name/fullName,suspended,archived,"
            "isAdmin,isDelegatedAdmin,creationTime)",
        },
    )
    names = {
        role["roleId"]: role["roleName"]
        for role in api.get_all(
            f"{root}/roles",
            "items",
            {"fields": "nextPageToken,items(roleId,roleName,isSuperAdminRole)"},
        )
        if not role.get("isSuperAdminRole")  # Google says it of the user, as isAdmin
    }
    held: dict[str, set[str]] = {}
    for given in api.get_all(
        f"{root}/roleassignments", "items", {"fields": "nextPageToken,items(assignedTo,roleId)"}
    ):
        if given["roleId"] in names:
            held.setdefault(given["assignedTo"], set()).add(names[given["roleId"]])
    found = []
    for user in users:
        roles = held.get(user["id"], set())
        if user.get("isAdmin") is True:
            roles = roles | {"Super admin"}
        elif user.get("isDelegatedAdmin") is True and not roles:
            roles = {"Delegated admin"}
        # Google leaves out a field that is false.
        stopped = user.get("suspended") is True or user.get("archived") is True
        found.append(
            account(
                user["id"],
                name=(user.get("name") or {}).get("fullName"),
                email=user.get("primaryEmail"),
                enabled=not stopped,
                opened_on=_day(user.get("creationTime")),
                roles=roles,
            )
        )
    return found


def read_consented(job: Job, credential: Mapping[str, str], tenant: str) -> list[Account]:
    """Microsoft 365 or Google Workspace, with a token of its own: Prowler took its time."""
    with httpx.Client(timeout=30.0) as client:
        if job.provider == "m365":
            token = m365_graph_token(
                credential["AZURE_CLIENT_ID"], tenant, credential["M365_CERTIFICATE_CONTENT"]
            )
            return m365_accounts(Graph(token, client))
        if job.google_subject is None:
            raise AccountsError("the job names nobody to read as")
        token = delegated_token(
            client,
            load_key(credential[GOOGLE_SCAN_KEY]),
            job.google_subject,
            google_allowlist(job.allowlist_version).scan_scopes,
        )
        return google_accounts(GoogleApi(token, client), tenant)


def read_described(
    definition: Definition, rows: Callable[[str], Sequence[Any] | None], now: datetime
) -> list[Account]:
    """An application, from the rows its checks already read."""
    if definition.accounts is None:
        raise AccountsError("this definition lists no accounts")
    found = rows(definition.accounts.request)
    if found is None:
        raise RestDeniedError(403)
    return described.read_accounts(definition.accounts, found, now)


def _read(read: Callable[[], list[Account]]) -> Listing:
    try:
        return listing(read())
    except (*_DENIED, *_DENIED_TOKEN):
        return Listing(reason="denied")
    except _TRANSIENT:
        return Listing(reason="transient")
    except Exception:  # whatever reading an undocumented answer stumbles on; the scan goes on
        return Listing(reason="unanswered")


def seal(job: Job, data: bytes) -> bytes:
    """Only the holder of this attempt's private key opens it, and only as this attempt's."""
    if job.accounts_key is None:
        raise ValueError("the job asks for no accounts")
    suite = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.AES_256_GCM)
    key = X25519PublicKey.from_public_bytes(base64.b64decode(job.accounts_key))
    return suite.encrypt(data, key, info=f"accounts/{job.scan_id}/{job.attempt}".encode())


def sealed(job: Job, read: Callable[[], list[Account]]) -> dict[str, bytes]:
    """The output file with the accounts, or nothing when the job asks for none."""
    if job.accounts_key is None:
        return {}
    return {ACCOUNTS_FILE: seal(job, write_listing(_read(read)))}
