"""Reading the accounts of a connected system (account-reading spec)."""

import base64
import json
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

import httpx
import pytest
from atesta_core.accounts import Account, Listing, account, read_listing
from atesta_scanner.accounts import (
    ACCOUNTS_FILE,
    google_accounts,
    m365_accounts,
    sealed,
)
from atesta_scanner.entra_token import TokenRevokedError, TokenTransientError
from atesta_scanner.google_api import GoogleApi
from atesta_scanner.graph import Graph, GraphDeniedError, GraphTransientError
from atesta_scanner.job import Job, JobError, load_job
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite
from test_run import JOB

KEY = X25519PrivateKey.generate()
PUBLIC = base64.b64encode(KEY.public_key().public_bytes_raw()).decode()
GROUP = "33333333-0000-4000-8000-000000000001"
APP = "33333333-0000-4000-8000-000000000002"


def job(**changes: object) -> Job:
    return load_job(json.dumps({**JOB, "accounts_key": PUBLIC, **changes}).encode())


def opened(data: bytes, scan_id: str = str(JOB["scan_id"]), attempt: int = 1) -> bytes:
    suite = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.AES_256_GCM)
    return suite.decrypt(data, KEY, info=f"accounts/{scan_id}/{attempt}".encode())


def serve(answers: Mapping[str, Any], seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = answers.get(request.url.path, 404)
        return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def graph_answers(**changes: Any) -> dict[str, Any]:
    roles = "/v1.0/roleManagement/directory"
    return {
        "/v1.0/users": {
            "value": [
                {
                    "id": "u1",
                    "displayName": "Ana Gil",
                    "mail": "ana@fixture.example",
                    "userPrincipalName": "ana.gil@fixture.example",
                    "accountEnabled": True,
                    "userType": "Member",
                    "createdDateTime": "2024-03-01T09:00:00Z",
                },
                {
                    "id": "u2",
                    "displayName": "Guest",
                    "mail": None,
                    "userPrincipalName": "g@fixture.example",
                    "accountEnabled": False,
                    "userType": "Guest",
                    "externalUserState": "Accepted",
                },
                {
                    "id": "u3",
                    "displayName": "Invited",
                    "userPrincipalName": "i@fixture.example",
                    "accountEnabled": True,
                    "userType": "Guest",
                    "externalUserState": "PendingAcceptance",
                },
            ]
        },
        f"{roles}/roleDefinitions": {"value": [{"id": "r1", "displayName": "Global Reader"}]},
        f"{roles}/roleAssignments": {
            "value": [
                {"principalId": "u1", "roleDefinitionId": "r1"},
                {"principalId": GROUP, "roleDefinitionId": "r2"},
                {"principalId": APP, "roleDefinitionId": "r1"},
            ]
        },
        f"/v1.0/groups/{GROUP}/transitiveMembers": {"value": [{"id": "u2"}, {"id": "device"}]},
        **changes,
    }


def m365(answers: Mapping[str, Any], seen: list[httpx.Request] | None = None) -> list[Account]:
    return m365_accounts(Graph("token", serve(answers, seen if seen is not None else [])))


def test_microsoft_365_accounts_with_direct_and_group_roles() -> None:
    seen: list[httpx.Request] = []
    assert m365(graph_answers(), seen) == [
        Account(
            "u1",
            "Ana Gil",
            "ana@fixture.example",
            True,
            date(2024, 3, 1),
            ("Global Reader",),
        ),
        Account("u2", "Guest", "g@fixture.example", False, None, ("Guest", "r2")),
    ]
    assert {r.method for r in seen} == {"GET"}
    assert not any("signIn" in str(r.url) for r in seen)  # when people sign in is never asked


@pytest.mark.parametrize(
    ("path", "status", "error"),
    [
        ("/v1.0/users", 403, GraphDeniedError),
        ("/v1.0/roleManagement/directory/roleAssignments", 503, GraphTransientError),
        (f"/v1.0/groups/{GROUP}/transitiveMembers", 403, GraphDeniedError),
    ],
)
def test_half_a_directory_is_never_a_list(path: str, status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        m365(graph_answers(**{path: status}))


def test_google_accounts_with_their_own_admin_roles() -> None:
    root = "/admin/directory/v1"
    seen: list[httpx.Request] = []
    answers = {
        f"{root}/users": {
            "users": [
                {
                    "id": "1",
                    "primaryEmail": "ana@fixture.example",
                    "name": {"fullName": "Ana Gil"},
                    "isAdmin": True,
                    "creationTime": "2024-03-01T09:00:00.000Z",
                },
                {"id": "2", "primaryEmail": "b@fixture.example", "suspended": True},
                {"id": "3", "primaryEmail": "c@fixture.example", "isDelegatedAdmin": True},
                {"id": "4", "primaryEmail": "d@fixture.example", "archived": True},
            ]
        },
        f"{root}/customer/C0123abcd/roles": {
            "items": [
                {"roleId": "10", "roleName": "_SEED_ADMIN_ROLE", "isSuperAdminRole": True},
                {"roleId": "11", "roleName": "Help desk"},
            ]
        },
        f"{root}/customer/C0123abcd/roleassignments": {
            "items": [
                {"assignedTo": "1", "roleId": "10"},
                {"assignedTo": "2", "roleId": "11"},
            ]
        },
    }
    api = GoogleApi("token", serve(answers, seen))
    assert google_accounts(api, "C0123abcd") == [
        Account(
            "1",
            "Ana Gil",
            "ana@fixture.example",
            True,
            date(2024, 3, 1),
            ("Super admin",),
        ),
        Account("2", "", "b@fixture.example", False, None, ("Help desk",)),
        Account("3", "", "c@fixture.example", True, None, ("Delegated admin",)),
        Account("4", "", "d@fixture.example", False, None, ()),
    ]
    assert "lastLoginTime" not in str([r.url for r in seen])
    assert all("fields" in r.url.params for r in seen)


def failing(error: Exception) -> Callable[[], list[Account]]:
    def read() -> list[Account]:
        raise error

    return read


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (GraphDeniedError("no"), "denied"),
        (TokenRevokedError("no"), "denied"),
        (GraphTransientError("no"), "transient"),
        (TokenTransientError("no"), "transient"),
        (KeyError("value"), "unanswered"),
        (RuntimeError("not foreseen"), "unanswered"),
    ],
)
def test_a_list_that_cannot_be_read_says_why(error: Exception, reason: str) -> None:
    data = sealed(job(), failing(error))[ACCOUNTS_FILE]
    assert read_listing(opened(data)) == Listing(reason=reason)


def test_the_file_opens_only_with_its_key_and_its_attempt() -> None:
    data = sealed(job(), lambda: [account("1", name="Ana Gil")])[ACCOUNTS_FILE]
    assert b"Ana" not in data
    assert read_listing(opened(data)).accounts == (Account("1", "Ana Gil"),)
    with pytest.raises(InvalidTag):
        opened(data, attempt=2)


def test_a_job_that_asks_for_no_accounts_reads_none() -> None:
    assert sealed(job(accounts_key=None), failing(AssertionError("read"))) == {}


@pytest.mark.parametrize("key", ["", "no", 7, base64.b64encode(b"short").decode()])
def test_a_malformed_key_is_refused(key: object) -> None:
    with pytest.raises(JobError):
        job(accounts_key=key)
