"""Microsoft and Google sessions end to end against the local stand-in (company-sign-in spec)."""

import importlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from atesta_api.main import app
from atesta_api.modules.identity.api import AgentOAuth
from atesta_api.modules.identity.bff import (
    ACCESS_COOKIE,
    AUTH_COOKIE,
    REFRESH_COOKIE,
    SESSION_SECONDS,
    SIGNED_OUT_COOKIE,
    SessionCrypto,
)
from atesta_api.modules.identity.company_sign_in import company_sign_ins
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from .conftest import SESSION_KEY, WEB_ORIGIN, FakeOAuth, new_sub
from .test_bff import login, put_cookie

CRYPTO = SessionCrypto(SESSION_KEY)
STAND_IN = "http://localhost:9002"
WRITE = {"Origin": WEB_ORIGIN}
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # apps/api, as test_eu_act does
_idp: Any = importlib.import_module("devtools.fake_company_idp")


@pytest.fixture
def idp(client: TestClient) -> TestClient:
    """The stand-in, with both providers turned on in the API."""
    fake = TestClient(_idp.create_app(STAND_IN), base_url=STAND_IN)
    env = {"ATESTA_ENV": "test", **_idp.api_environment(STAND_IN)}
    app.state.company_sign_in = company_sign_ins(fake, WEB_ORIGIN, env)
    return fake


def address() -> str:
    return f"ana@{new_sub()}.example"


def choose(
    client: TestClient,
    idp: TestClient,
    provider: str,
    email: str,
    *,
    return_to: str = "/app",
    action: str = "accept",
    **boxes: str,
) -> str:
    """Start a sign-in and answer at the provider; the callback URL the browser is sent to."""
    start = client.get(
        "/auth/login", params={"via": provider, "return_to": return_to}, follow_redirects=False
    )
    query = {k: v[0] for k, v in parse_qs(urlsplit(start.headers["location"]).query).items()}
    form = {
        "redirect_uri": query["redirect_uri"],
        "state": query["state"],
        "nonce": query["nonce"],
        "challenge": query["code_challenge"],
        "email": email,
        "action": action,
        **({"mfa": "1", "vouched": "1"} | boxes),
    }
    answer = idp.post(f"/choose/{provider}", data=form, follow_redirects=False)
    return answer.headers["location"].removeprefix(WEB_ORIGIN)


def sign_in(client: TestClient, idp: TestClient, provider: str, email: str) -> None:
    url = choose(client, idp, provider, email)
    response = client.get(url, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (302, "/app")


def refusal(client: TestClient, url: str) -> dict[str, str]:
    response = client.get(url, follow_redirects=False)
    where = urlsplit(response.headers["location"])
    assert (response.status_code, where.path) == (302, "/signin")
    assert client.get("/api/v1/me").status_code == 401
    return {k: v[0] for k, v in parse_qs(where.query).items()}


@pytest.mark.parametrize("provider", ["microsoft", "google"])
def test_a_person_signs_up_works_and_comes_back_as_the_same_person(
    client: TestClient, idp: TestClient, provider: str
) -> None:
    email = address()
    sign_in(client, idp, provider, email)
    me = client.get("/api/v1/me").json()
    assert (me["email"], me["email_verified"], me["sign_in"]) == (email, True, provider)
    created = client.post("/api/v1/orgs", json={"name": "Synthetic"}, headers=WRITE)
    assert created.status_code == 201, created.text
    client.get("/auth/logout")
    sign_in(client, idp, provider, email)
    again = client.get("/api/v1/me").json()
    assert again["id"] == me["id"] and len(again["memberships"]) == 1


def test_the_session_cookie_is_sealed_and_holds_no_provider_token(
    client: TestClient, idp: TestClient
) -> None:
    url = choose(client, idp, "microsoft", address())
    response = client.get(url, follow_redirects=False)
    cookies = response.headers.get_list("set-cookie")
    (access,) = [c for c in cookies if c.startswith(ACCESS_COOKIE)]
    assert all(flag in access for flag in ("HttpOnly", "Secure", "SameSite=lax"))
    held = json.loads(CRYPTO.open(ACCESS_COOKIE, response.cookies[ACCESS_COOKIE]))
    assert set(held) == {"started", "subject"} and held["subject"].startswith("microsoft:")
    assert AUTH_COOKIE not in client.cookies


def test_the_same_email_with_two_methods_is_two_accounts(
    client: TestClient, idp: TestClient
) -> None:
    email, seen = address(), set()
    for provider in ("microsoft", "google"):
        sign_in(client, idp, provider, email)
        seen.add(client.get("/api/v1/me").json()["id"])
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("boxes", "code"),
    [({"mfa": ""}, "mfa_required"), ({"vouched": ""}, "email_unverified")],
)
@pytest.mark.parametrize("provider", ["microsoft", "google"])
def test_a_refusal_returns_to_the_sign_in_page_and_creates_nobody(
    client: TestClient,
    idp: TestClient,
    superuser: Engine,
    provider: str,
    boxes: dict[str, str],
    code: str,
) -> None:
    email = address()
    url = choose(client, idp, provider, email, return_to="/invite", **boxes)
    assert refusal(client, url) == {"error": code, "return_to": "/invite"}
    with superuser.connect() as conn:
        found = conn.execute(text("SELECT count(*) FROM users WHERE email = :e"), {"e": email})
        assert found.scalar() == 0


def test_a_person_who_cancels_there_is_told_so(client: TestClient, idp: TestClient) -> None:
    url = choose(client, idp, "google", "", action="cancel")
    assert refusal(client, url) == {"error": "cancelled", "return_to": "/app"}


def test_the_providers_own_error_text_goes_nowhere(client: TestClient, idp: TestClient) -> None:
    url = choose(client, idp, "microsoft", "", action="cancel").replace("access_denied", "<b>x")
    assert refusal(client, url) == {"error": "failed", "return_to": "/app"}


def test_one_providers_answer_never_ends_a_sign_in_with_another(
    client: TestClient, idp: TestClient
) -> None:
    url = choose(client, idp, "microsoft", address())
    assert refusal(client, url.replace("callback/microsoft", "callback/google")) == {
        "error": "failed"
    }
    url = choose(client, idp, "microsoft", address())
    cognito = client.get(url.replace("/microsoft", ""), follow_redirects=False)
    assert (cognito.status_code, cognito.json()["detail"]["code"]) == (400, "auth.bad_state")


@pytest.mark.parametrize("state", ["forged", "ñ", ""])
def test_a_forged_state_or_a_second_use_is_refused(
    client: TestClient, idp: TestClient, state: str
) -> None:
    url = choose(client, idp, "google", address())
    assert refusal(client, f"{url.split('&state=')[0]}&state={state}") == {"error": "failed"}
    assert refusal(client, url) == {"error": "failed"}  # the pending sign-in is gone


@pytest.mark.parametrize("target", ["//evil.example", "https://evil.example", "/\\evil"])
def test_a_refused_sign_in_is_no_open_redirect(
    client: TestClient, idp: TestClient, target: str
) -> None:
    url = choose(client, idp, "google", "", action="cancel", return_to=target)
    assert refusal(client, url)["return_to"] == "/app"


def test_sign_out_ends_a_copied_cookie_on_the_server_and_any_cognito_cookie(
    client: TestClient, idp: TestClient, oauth: FakeOAuth
) -> None:
    email = address()
    sign_in(client, idp, "microsoft", email)
    copied = client.cookies[ACCESS_COOKIE]
    out = client.get("/auth/logout", follow_redirects=False)
    assert out.headers["location"] == oauth.logout_url() and oauth.revoked == []
    client.cookies.delete(SIGNED_OUT_COOKIE)  # the thief's browser has no mark
    put_cookie(client, ACCESS_COOKIE, copied)
    assert client.get("/api/v1/me").status_code == 401
    client.cookies.clear()
    sign_in(client, idp, "microsoft", email)
    assert client.get("/api/v1/me").status_code == 200


def test_the_session_ends_after_twelve_hours_whatever_the_browser_keeps(
    client: TestClient, idp: TestClient, superuser: Engine
) -> None:
    email = address()
    sign_in(client, idp, "google", email)
    with superuser.begin() as conn:  # an account older than its session
        conn.execute(
            text("UPDATE users SET created_at = now() - interval '1 day' WHERE email = :e"),
            {"e": email},
        )
    held = json.loads(CRYPTO.open(ACCESS_COOKIE, client.cookies[ACCESS_COOKIE]))
    for age, status in ((SESSION_SECONDS - 60, 200), (SESSION_SECONDS + 1, 401)):
        old = json.dumps({**held, "started": time.time() - age})
        put_cookie(client, ACCESS_COOKIE, CRYPTO.seal(ACCESS_COOKIE, old))
        assert client.get("/api/v1/me").status_code == status


def test_turning_a_provider_off_ends_its_sessions(client: TestClient, idp: TestClient) -> None:
    sign_in(client, idp, "google", address())
    del app.state.company_sign_in["google"]
    assert client.get("/api/v1/me").status_code == 401


def test_a_company_session_writes_only_from_our_own_origin(
    client: TestClient, idp: TestClient
) -> None:
    sign_in(client, idp, "microsoft", address())
    foreign = client.post(
        "/api/v1/orgs", json={"name": "X"}, headers={"Origin": "https://evil.example"}
    )
    assert (foreign.status_code, foreign.json()["detail"]["code"]) == (403, "auth.bad_origin")


def test_signing_in_with_a_company_replaces_an_email_session_in_the_same_browser(
    client: TestClient, idp: TestClient, oauth: FakeOAuth
) -> None:
    params, _ = login(client, "?via=email")
    client.get(f"/auth/callback?code=code-{new_sub()}&state={params['state']}")
    assert client.get("/api/v1/me").json()["sign_in"] == "email"
    sign_in(client, idp, "microsoft", address())
    assert client.get("/api/v1/me").json()["sign_in"] == "microsoft"
    assert REFRESH_COOKIE not in client.cookies
    assert len(oauth.revoked) == 1  # no later sign-out could reach it


def test_another_sign_in_ends_the_company_session_it_replaces(
    client: TestClient, idp: TestClient
) -> None:
    sign_in(client, idp, "google", address())
    copied = client.cookies[ACCESS_COOKIE]
    params, _ = login(client, "?via=email")
    client.get(f"/auth/callback?code=code-{new_sub()}&state={params['state']}")
    assert client.get("/api/v1/me").json()["sign_in"] == "email"
    client.cookies.clear()
    put_cookie(client, ACCESS_COOKIE, copied)
    assert client.get("/api/v1/me").status_code == 401


def test_a_company_account_is_told_apart_in_the_members_list_and_cannot_authorize_an_agent(
    client: TestClient, idp: TestClient
) -> None:
    sign_in(client, idp, "google", address())
    org = client.post("/api/v1/orgs", json={"name": "Synthetic"}, headers=WRITE).json()["id"]
    (member,) = client.get(f"/api/v1/orgs/{org}/members").json()
    assert member["sign_in"] == "google"
    app.state.agent_oauth = AgentOAuth("https://a.example/mcp", "https://i.example", {"c1": "Uno"})
    try:
        answer = client.post(
            f"/api/v1/orgs/{org}/agent-grants",
            json={"client_id": "c1", "scopes": ["compliance:read"], "expires_in_days": 30},
            headers=WRITE,
        )
    finally:
        app.state.agent_oauth = None
    assert (answer.status_code, answer.json()["detail"]["code"]) == (
        409,
        "identity.agent_email_only",
    )


def test_an_invitation_is_accepted_with_the_invited_address_only(
    client: TestClient, idp: TestClient
) -> None:
    sign_in(client, idp, "microsoft", address())
    org = client.post("/api/v1/orgs", json={"name": "Synthetic"}, headers=WRITE).json()["id"]
    invited = address()
    made = client.post(
        f"/api/v1/orgs/{org}/invitations", json={"email": invited, "role": "member"}, headers=WRITE
    )
    assert made.status_code == 201, made.text
    token = made.json()["accept_link"].split("#")[-1].removeprefix("token=")
    for email, status in ((address(), 403), (invited, 200)):
        client.cookies.clear()
        sign_in(client, idp, "google", email)
        answer = client.post("/api/v1/invitations/accept", json={"token": token}, headers=WRITE)
        assert answer.status_code == status, answer.text


def test_the_page_is_offered_only_where_there_is_a_choice(
    client: TestClient, idp: TestClient
) -> None:
    assert client.get("/auth/providers").json() == {"microsoft": True, "google": True}
    page = client.get("/auth/login?return_to=/invite", follow_redirects=False)
    assert page.headers["location"] == "/signin?return_to=%2Finvite"
    email = client.get("/auth/login?via=email", follow_redirects=False)
    assert email.headers["location"].startswith("https://auth.example.com/")
    app.state.company_sign_in = {}
    assert client.get("/auth/providers").json() == {"microsoft": False, "google": False}
    direct = client.get("/auth/login", follow_redirects=False)
    assert direct.headers["location"].startswith("https://auth.example.com/")
    for via in ("microsoft", "google", "okta"):
        off = client.get(f"/auth/login?via={via}", follow_redirects=False)
        assert (off.status_code, off.json()["detail"]["code"]) == (404, "auth.unknown_provider")


def test_nothing_about_the_person_is_logged(
    client: TestClient, idp: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="atesta_api")
    email = address()
    sign_in(client, idp, "microsoft", email)
    refusal_url = choose(client, idp, "google", email, mfa="")
    client.get(refusal_url, follow_redirects=False)
    client.get("/auth/logout", follow_redirects=False)
    logged = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("atesta_api"))
    assert email not in logged and "microsoft:" not in logged and "code=" not in logged


@pytest.mark.parametrize("provider", ["microsoft", "google"])
def test_a_session_of_a_deleted_account_does_not_open_the_one_made_after_it(
    client: TestClient, idp: TestClient, superuser: Engine, provider: str
) -> None:
    """The provider's subject is the same for both accounts (account-deletion spec, #778)."""
    sign_in(client, idp, provider, address())
    me = client.get("/api/v1/me").json()
    with superuser.begin() as conn:  # as if they had signed up again ten minutes after this session
        conn.execute(
            text("UPDATE users SET created_at = now() + interval '10 minutes' WHERE id = :u"),
            {"u": me["id"]},
        )
    refused = client.get("/api/v1/me")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (401, "auth.invalid_token")
