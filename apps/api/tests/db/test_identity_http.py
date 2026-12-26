"""Identity endpoints over HTTP with RLS on (identity-auth spec test plan)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated

import pytest
from atesta_api.main import app
from atesta_api.modules.identity.api import Member, Role, require_member, require_role
from atesta_api.modules.identity.cognito import ProviderUnavailableError
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.engine import URL

from .conftest import APP_PASSWORD, FakeProvider, auth, new_sub


@app.get("/test/orgs/{org_id}/member")
def _member(member: Annotated[Member, Depends(require_member)]) -> dict[str, str]:
    return {"role": member.role}


@app.get("/test/orgs/{org_id}/admin")
def _admin(member: Annotated[Member, Depends(require_role(Role.ADMIN))]) -> dict[str, str]:
    return {"role": member.role}


def test_missing_or_invalid_token_is_401(client: TestClient) -> None:
    for headers in ({}, {"Authorization": "Bearer garbage"}):
        response = client.get("/api/v1/me", headers=headers)
        assert response.status_code == 401
        assert response.json() == {"detail": {"code": "auth.invalid_token"}}


def test_first_call_provisions_and_me_refreshes_email(
    client: TestClient, provider: FakeProvider, superuser: Engine
) -> None:
    sub = new_sub()
    first = client.get("/api/v1/me", headers=auth(sub)).json()
    assert (first["email"], first["memberships"], provider.calls) == (f"{sub}@example.com", [], 1)
    provider.emails[sub] = "changed@example.com"
    assert client.get("/api/v1/me", headers=auth(sub)).json()["email"] == "changed@example.com"
    with superuser.connect() as conn:
        rows = conn.execute(text("SELECT count(*) FROM users WHERE cognito_sub = :s"), {"s": sub})
        assert rows.scalar_one() == 1


def test_same_email_different_subs_coexist(
    client: TestClient, provider: FakeProvider, superuser: Engine
) -> None:
    """Email is not unique on purpose: a conflict on a row RLS hides could never be repaired."""
    first, second, third = new_sub(), new_sub(), new_sub()
    shared = f"{first}@example.com"
    provider.emails[second] = shared.upper()
    for sub in (first, second, third):
        assert client.get("/api/v1/me", headers=auth(sub)).status_code == 200
    provider.emails[third] = shared  # an email change onto a taken address
    assert client.get("/api/v1/me", headers=auth(third)).json()["email"] == shared
    with superuser.connect() as conn:
        query = text("SELECT count(DISTINCT cognito_sub) FROM users WHERE lower(email) = :e")
        assert conn.execute(query, {"e": shared}).scalar_one() == 3


def test_concurrent_first_calls_create_one_user(client: TestClient, superuser: Engine) -> None:
    sub = new_sub()
    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = list(
            pool.map(lambda _: client.get("/api/v1/me", headers=auth(sub)).status_code, range(4))
        )
    assert codes == [200] * 4
    with superuser.connect() as conn:
        rows = conn.execute(text("SELECT count(*) FROM users WHERE cognito_sub = :s"), {"s": sub})
        assert rows.scalar_one() == 1


def test_create_org_makes_caller_owner_and_audits(client: TestClient, superuser: Engine) -> None:
    sub = new_sub()
    created = client.post("/api/v1/orgs", json={"name": "Acme"}, headers=auth(sub))
    assert created.status_code == 201
    org_id = created.json()["id"]
    memberships = client.get("/api/v1/me", headers=auth(sub)).json()["memberships"]
    assert memberships == [
        {
            "organization_id": org_id,
            "organization_name": "Acme",
            "role": "owner",
            "access_expires_on": None,
            "closure_erase_after": None,
            "organization_locale": "en",  # of what goes out: English by default
            "closure_origin": None,
            "paused_at": None,
            "company_sign_in_only": False,
            "suspended": False,
            "suspended_at": None,
            "suspension_reason": None,
        }
    ]
    assert client.get(f"/test/orgs/{org_id}/admin", headers=auth(sub)).json() == {"role": "owner"}
    with superuser.connect() as conn:
        events = conn.execute(
            text("SELECT action FROM audit_events WHERE organization_id = :o"), {"o": org_id}
        )
        assert events.scalars().all() == ["org.created"]


def test_non_member_gets_404_and_member_below_admin_gets_403(
    client: TestClient, superuser: Engine
) -> None:
    owner, outsider, member = new_sub(), new_sub(), new_sub()
    org_id = client.post("/api/v1/orgs", json={"name": "Beta"}, headers=auth(owner)).json()["id"]
    user_id = client.get("/api/v1/me", headers=auth(member)).json()["id"]
    with superuser.begin() as conn:
        conn.execute(
            text("INSERT INTO memberships VALUES (:o, :u, 'member')"), {"o": org_id, "u": user_id}
        )
    outsider_resp = client.get(f"/test/orgs/{org_id}/member", headers=auth(outsider))
    assert (outsider_resp.status_code, outsider_resp.json()["detail"]["code"]) == (
        404,
        "identity.not_found",
    )
    assert client.get(f"/test/orgs/{org_id}/member", headers=auth(member)).status_code == 200
    assert client.get(f"/test/orgs/{org_id}/admin", headers=auth(member)).status_code == 403


def test_tokens_never_reach_logs(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    sub = new_sub()
    client.get("/api/v1/me", headers=auth(sub))
    client.get("/api/v1/me", headers={"Authorization": "Bearer garbage-token-value"})
    client.post("/api/v1/orgs", json={"name": "Gamma"}, headers=auth(sub))
    assert f"tok-{sub}" not in caplog.text
    assert "garbage-token-value" not in caplog.text


@pytest.fixture
def cognito_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {
        "ATESTA_COGNITO_REGION": "eu-south-2",
        "ATESTA_COGNITO_USER_POOL_ID": "eu-south-2_TEST",
        "ATESTA_COGNITO_APP_CLIENT_ID": "client-1",
        "ATESTA_COGNITO_DOMAIN": "auth.example.com",
        "ATESTA_DB_SSLMODE": "disable",
        "ATESTA_WEB_BASE_URL": "https://app.example.com",
        "ATESTA_WEB_ORIGIN": "https://app.example.com",
        "ATESTA_SESSION_KEY": "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    }.items():
        monkeypatch.setenv(name, value)


@pytest.mark.usefixtures("cognito_env", "probe")
def test_startup_runs_the_guard(database: URL, monkeypatch: pytest.MonkeyPatch) -> None:
    app_url = database.set(username="atesta_app", password=APP_PASSWORD)
    monkeypatch.setenv("ATESTA_DATABASE_URL", app_url.render_as_string(hide_password=False))
    with TestClient(app) as started:
        assert started.get("/health").status_code == 200
    monkeypatch.setenv("ATESTA_DATABASE_URL", database.render_as_string(hide_password=False))
    with pytest.raises(RuntimeError, match="unsafe database setup"), TestClient(app):
        pass


def test_jwks_outage_is_a_retryable_503(client: TestClient) -> None:
    class Down:
        def verify(self, token: str) -> None:
            raise ProviderUnavailableError

    client.app.state.token_verifier = Down()  # type: ignore[attr-defined]
    response = client.get("/api/v1/me", headers={"Authorization": "Bearer tok-x"})
    assert (response.status_code, response.json()["detail"]["code"]) == (
        503,
        "auth.provider_unavailable",
    )
