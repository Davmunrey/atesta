"""Microsoft and Google ID tokens: what is accepted and every refusal (company-sign-in spec)."""

import importlib
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from atesta_api.modules.identity.company_sign_in import (
    CompanyIdentity,
    CompanySignIn,
    SignInRefusedError,
    company_sign_ins,
    sign_in_method,
)
from atesta_api.platform.entra_certificate import AppCertificate
from atesta_api.platform.oidc import (
    MICROSOFT,
    ProviderDownError,
    SignInError,
    SigningKeys,
)
from cryptography.hazmat.primitives.asymmetric import rsa

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # apps/api, as test_eu_act does
_stand_in: Any = importlib.import_module("devtools.fake_company_idp")
TENANT = "11111111-2222-4333-8444-555555555555"
OTHER_TENANT = "99999999-2222-4333-8444-555555555555"
PERSONAL = "9188040d-6c67-4c5b-b112-36a304b66dad"
OID = "66666666-7777-4888-8999-aaaaaaaaaaaa"
NONCE = "synthetic-nonce"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=3072)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=3072)
ENV = {
    "ATESTA_ENV": "production",
    "ATESTA_SIGNIN_MICROSOFT": "1",
    "ATESTA_M365_SIGNIN_CLIENT_ID": "ms-client",
    "ATESTA_M365_SIGNIN_CERTIFICATE": _stand_in.throwaway_certificate(),
    "ATESTA_SIGNIN_GOOGLE_CLIENT_ID": "google-client",
    "ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET": "synthetic-google-secret",
}
MICROSOFT_CLAIMS: dict[str, Any] = {
    "iss": f"{MICROSOFT}/{TENANT}/v2.0",
    "aud": "ms-client",
    "tid": TENANT,
    "oid": OID,
    "sub": "pairwise",
    "amr": ["pwd", "mfa"],
    "email": "Ana@Example.com",
    "xms_edov": True,
}
GOOGLE_CLAIMS: dict[str, Any] = {
    "iss": "https://accounts.google.com",
    "aud": "google-client",
    "sub": "1234567890",
    "amr": ["pwd", "mfa"],
    "email": "ana@example.com",
    "email_verified": True,
    "hd": "example.com",
}


class Provider:
    """Both providers' endpoints, answering with one ID token."""

    def __init__(self, claims: dict[str, Any], key: Any = KEY) -> None:
        now = int(time.time())
        body = {"iat": now, "exp": now + 600, "nonce": NONCE, **claims}
        body = {k: v for k, v in body.items() if v is not None}
        self.id_token = jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})
        self.key_issuer: str | None = f"{MICROSOFT}/{{tenantid}}/v2.0"
        self.status = 200
        self.requests: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.method == "GET":
            public = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
            entry = {**public, "kid": "k1", "alg": "RS256"}
            if self.key_issuer and "microsoft" in request.url.host:
                entry["issuer"] = self.key_issuer
            return httpx.Response(200, json={"keys": [entry]})
        return httpx.Response(self.status, json={"id_token": self.id_token, "access_token": "x"})

    def offered(self) -> dict[Any, CompanySignIn]:
        client = httpx.Client(transport=httpx.MockTransport(self.handle))
        return company_sign_ins(client, "https://app.example.com", ENV)


def signed_in(name: str, provider: Provider) -> CompanyIdentity:
    return provider.offered()[name].sign_in(code="the-code", verifier="the-verifier", nonce=NONCE)


def test_a_person_is_the_tenant_and_object_id_or_googles_subject_never_the_email() -> None:
    assert signed_in("microsoft", Provider(MICROSOFT_CLAIMS)) == CompanyIdentity(
        f"microsoft:{TENANT}:{OID}", "Ana@Example.com"
    )
    assert signed_in("google", Provider(GOOGLE_CLAIMS)) == CompanyIdentity(
        "google:1234567890", "ana@example.com"
    )
    assert sign_in_method("6f1a8a3e-1b3c-4c2e-9d55-2f0e6f7c9a10") == "email"


@pytest.mark.parametrize(
    ("name", "claims"), [("microsoft", MICROSOFT_CLAIMS), ("google", GOOGLE_CLAIMS)]
)
@pytest.mark.parametrize("amr", [None, [], ["pwd"], "mfa", ["pwd", "MFA"]])
def test_a_sign_in_without_proof_of_a_second_factor_is_refused(
    name: str, claims: dict[str, Any], amr: object
) -> None:
    with pytest.raises(SignInRefusedError) as refused:
        signed_in(name, Provider({**claims, "amr": amr}))
    assert refused.value.code == "mfa_required"


@pytest.mark.parametrize(
    ("name", "claims"),
    [
        ("microsoft", {**MICROSOFT_CLAIMS, "xms_edov": None}),  # the claim was not requested
        ("microsoft", {**MICROSOFT_CLAIMS, "xms_edov": False}),  # nOAuth: any address at all
        ("microsoft", {**MICROSOFT_CLAIMS, "xms_edov": "0"}),
        ("microsoft", {**MICROSOFT_CLAIMS, "email": None}),
        ("google", {**GOOGLE_CLAIMS, "email_verified": False}),
        ("google", {**GOOGLE_CLAIMS, "email_verified": "true"}),
        ("google", {**GOOGLE_CLAIMS, "hd": None}),  # someone else's domain, once verified
        ("google", {**GOOGLE_CLAIMS, "hd": None, "email": "ana@gmail.com.example"}),
        ("google", {**GOOGLE_CLAIMS, "email": None}),
    ],
)
def test_an_email_the_provider_does_not_vouch_for_is_refused(
    name: str, claims: dict[str, Any]
) -> None:
    with pytest.raises(SignInRefusedError) as refused:
        signed_in(name, Provider(claims))
    assert refused.value.code == "email_unverified"


def test_microsoft_may_send_the_verified_domain_as_text_and_gmail_needs_no_workspace() -> None:
    assert signed_in("microsoft", Provider({**MICROSOFT_CLAIMS, "xms_edov": "1"})).email
    gmail = {**GOOGLE_CLAIMS, "hd": None, "email": "ana@gmail.com"}
    assert signed_in("google", Provider(gmail)).email == "ana@gmail.com"


def test_a_personal_microsoft_account_is_refused() -> None:
    claims = {**MICROSOFT_CLAIMS, "tid": PERSONAL, "iss": f"{MICROSOFT}/{PERSONAL}/v2.0"}
    with pytest.raises(SignInRefusedError) as refused:
        signed_in("microsoft", Provider(claims))
    assert refused.value.code == "work_account_required"


@pytest.mark.parametrize(
    ("name", "claims"),
    [
        ("microsoft", {**MICROSOFT_CLAIMS, "aud": "another-app"}),
        ("microsoft", {**MICROSOFT_CLAIMS, "iss": f"{MICROSOFT}/{OTHER_TENANT}/v2.0"}),
        (
            "microsoft",
            {**MICROSOFT_CLAIMS, "tid": "../common", "iss": f"{MICROSOFT}/../common/v2.0"},
        ),
        ("microsoft", {**MICROSOFT_CLAIMS, "oid": None}),
        ("microsoft", {**MICROSOFT_CLAIMS, "oid": "x:y"}),
        ("microsoft", {**MICROSOFT_CLAIMS, "nonce": "another"}),
        ("microsoft", {**MICROSOFT_CLAIMS, "nonce": "ñ"}),
        ("microsoft", {**MICROSOFT_CLAIMS, "exp": 1}),
        ("google", {**GOOGLE_CLAIMS, "aud": "another-app"}),
        ("google", {**GOOGLE_CLAIMS, "iss": "https://accounts.google.com.example"}),
        ("google", {**GOOGLE_CLAIMS, "nonce": None}),
        ("google", {**GOOGLE_CLAIMS, "sub": None}),
        ("google", {**GOOGLE_CLAIMS, "exp": 1}),
    ],
)
def test_a_token_for_someone_or_something_else_is_refused(
    name: str, claims: dict[str, Any]
) -> None:
    with pytest.raises(SignInError):
        signed_in(name, Provider(claims))


@pytest.mark.parametrize(
    ("name", "claims"), [("microsoft", MICROSOFT_CLAIMS), ("google", GOOGLE_CLAIMS)]
)
def test_a_token_signed_with_another_key_is_refused(name: str, claims: dict[str, Any]) -> None:
    with pytest.raises(SignInError):
        signed_in(name, Provider(claims, OTHER_KEY))


@pytest.mark.parametrize("issuer", [None, f"{MICROSOFT}/{OTHER_TENANT}/v2.0"])
def test_a_microsoft_key_of_another_tenant_signs_nothing_here(issuer: str | None) -> None:
    provider = Provider(MICROSOFT_CLAIMS)
    provider.key_issuer = issuer
    with pytest.raises(SignInError):
        signed_in("microsoft", provider)


def test_a_provider_that_fails_is_unavailable_and_one_that_refuses_the_code_is_not() -> None:
    for status, expected in ((503, ProviderDownError), (400, SignInError)):
        provider = Provider(GOOGLE_CLAIMS)
        provider.status = status
        with pytest.raises(expected):
            signed_in("google", provider)


def _query(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}


def test_only_the_identity_is_asked_for_and_each_provider_has_its_own_callback() -> None:
    offered = Provider({}).offered()

    def start(name: Any) -> dict[str, str]:
        url = offered[name].authorize_url(state="s", nonce="n", challenge="c", lang="es")
        return _query(url)

    microsoft, google = start("microsoft"), start("google")
    assert microsoft["scope"] == "openid profile email" and google["scope"] == "openid email"
    assert microsoft["redirect_uri"] == "https://app.example.com/auth/callback/microsoft"
    assert google["redirect_uri"] == "https://app.example.com/auth/callback/google"
    for query in (microsoft, google):
        assert query["code_challenge_method"] == "S256" and "access_type" not in query
    assert json.loads(google["claims"]) == {"id_token": {"amr": {"essential": True}}}


def test_microsoft_gets_a_certificate_assertion_and_never_a_secret() -> None:
    provider = Provider(MICROSOFT_CLAIMS)
    signed_in("microsoft", provider)
    form = parse_qs(provider.requests[0].content.decode())
    assert "client_secret" not in form
    certificate = AppCertificate.from_pfx_base64(
        ENV["ATESTA_M365_SIGNIN_CERTIFICATE"], "ATESTA_M365_SIGNIN_CERTIFICATE"
    )
    [assertion] = form["client_assertion"]
    claims = jwt.decode(
        assertion,
        certificate.private_key.public_key(),
        algorithms=["PS256"],
        audience=str(provider.requests[0].url),
    )
    assert claims["iss"] == claims["sub"] == form["client_id"][0]
    assert jwt.get_unverified_header(assertion)["x5t#S256"] == certificate.thumbprint


def _without(*names: str) -> dict[str, str]:
    return {k: v for k, v in ENV.items() if k not in names}


def test_nothing_is_offered_until_it_is_configured() -> None:
    client = httpx.Client()
    assert company_sign_ins(client, "https://x.example", {}) == {}
    # The Microsoft 365 connector's own settings do not turn sign-in on.
    only = _without(
        "ATESTA_SIGNIN_MICROSOFT",
        "ATESTA_SIGNIN_GOOGLE_CLIENT_ID",
        "ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET",
    )
    assert company_sign_ins(client, "https://x.example", only) == {}


@pytest.mark.parametrize(
    "env",
    [
        _without("ATESTA_M365_SIGNIN_CERTIFICATE"),
        _without("ATESTA_M365_SIGNIN_CLIENT_ID"),
        _without("ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET"),
        _without("ATESTA_SIGNIN_GOOGLE_CLIENT_ID"),
        {**ENV, "ATESTA_SIGNIN_STAND_IN_URL": "http://localhost:9002"},  # production
    ],
)
def test_a_half_configured_provider_stops_the_api_and_shows_no_value(env: dict[str, str]) -> None:
    with pytest.raises(RuntimeError) as stopped:
        company_sign_ins(httpx.Client(), "https://x.example", env)
    assert not any(value in str(stopped.value) for value in ENV.values() if len(value) > 3)


def test_a_sign_in_during_the_first_key_download_is_asked_to_retry_not_refused() -> None:
    """Two people at once after a start: the second cannot be told their valid token is bad."""
    seen: list[type[Exception]] = []

    def answer(_: httpx.Request) -> httpx.Response:
        try:
            keys.get("k1")
        except (SignInError, ProviderDownError) as exc:
            seen.append(type(exc))
        return httpx.Response(200, json={"keys": []})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    keys = SigningKeys(client, "https://keys.example", lambda: 0.0)
    with pytest.raises(SignInError):
        keys.get("k1")
    assert seen == [ProviderDownError]
