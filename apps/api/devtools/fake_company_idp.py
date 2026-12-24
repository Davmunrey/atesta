"""Local stand-in for Microsoft and Google sign-in (company-sign-in spec). Developer machines only.

Run: uv run python apps/api/devtools/fake_company_idp.py  (listens on http://localhost:9002)
Then start the API with the variables that `--env` prints, which include a throwaway certificate.
This stand-in reads who signed the API's certificate assertion, but not the signature: only
Microsoft knows the registered certificate. `test_company_sign_in.py` checks the signature.
"""

import base64
import hashlib
import html
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any
from urllib.parse import urlencode

import jwt
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

KID = "local-company"
MICROSOFT_CLIENT = "local-microsoft"
GOOGLE_CLIENT = "local-google"
GOOGLE_SECRET = "local-only"  # noqa: S105 - a stand-in's own value, valid nowhere else
_NAMESPACE = uuid.UUID("0c0f8a52-3f0f-4c7e-8a43-5a1d1c0c9d11")
_MICROSOFT_PATH = "/organizations/oauth2/v2.0"


def tenant_of(email: str) -> str:
    """One tenant per domain, so two people of one company share it."""
    return str(uuid.uuid5(_NAMESPACE, email.split("@")[-1]))


def object_of(email: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, email))


@dataclass
class _Grant:
    provider: str
    email: str
    second_factor: bool
    vouched: bool
    nonce: str
    redirect_uri: str
    challenge: str


def create_app(base_url: str) -> FastAPI:
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    published = {**jwk, "kid": KID, "alg": "RS256", "use": "sig"}
    codes: dict[str, _Grant] = {}
    app = FastAPI(title="Fake Microsoft and Google (local only)")

    def sign(claims: dict[str, Any]) -> str:
        now = int(time.time())
        body = {"iat": now, "exp": now + 3600, **claims}
        return jwt.encode(body, key, algorithm="RS256", headers={"kid": KID})

    def redeem(
        provider: str, code: str, redirect_uri: str, code_verifier: str
    ) -> tuple[_Grant, dict[str, Any]] | None:
        grant = codes.pop(code, None)
        digest = hashlib.sha256(code_verifier.encode()).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
        if (
            grant is None
            or grant.provider != provider
            or grant.redirect_uri != redirect_uri
            or grant.challenge != challenge
        ):
            return None
        return grant, {
            "nonce": grant.nonce,
            "email": grant.email,
            "amr": ["pwd", "mfa"] if grant.second_factor else ["pwd"],
        }

    def page(provider: str, client_id: str, expected: str, hidden: dict[str, str]) -> str:
        if client_id != expected:
            raise HTTPException(400, "invalid_request")
        name = provider.capitalize()
        fields = "".join(
            f'<input type="hidden" name="{k}" value="{html.escape(v)}">' for k, v in hidden.items()
        )
        return (
            f"<!doctype html><title>Fake {name}</title><h1>Fake {name} (local)</h1>"
            f'<form method="post" action="/choose/{provider}">{fields}'
            '<label>Email <input name="email" type="email"></label>'
            '<label><input name="mfa" type="checkbox" value="1" checked> Second factor</label>'
            '<label><input name="vouched" type="checkbox" value="1" checked> Verified email</label>'
            '<button name="action" value="accept">Sign in</button>'
            '<button name="action" value="cancel">Cancel</button></form>'
        )

    @app.get(f"{_MICROSOFT_PATH}/authorize", response_class=HTMLResponse)
    def microsoft_authorize(
        client_id: str, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        hidden = {
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
            "challenge": code_challenge,
        }
        return page("microsoft", client_id, MICROSOFT_CLIENT, hidden)

    @app.get("/o/oauth2/v2/auth", response_class=HTMLResponse)
    def google_authorize(
        client_id: str, redirect_uri: str, state: str, nonce: str, code_challenge: str
    ) -> str:
        hidden = {
            "redirect_uri": redirect_uri,
            "state": state,
            "nonce": nonce,
            "challenge": code_challenge,
        }
        return page("google", client_id, GOOGLE_CLIENT, hidden)

    @app.post("/choose/{provider}")
    def choose(
        provider: str,
        redirect_uri: Annotated[str, Form()],
        state: Annotated[str, Form()],
        nonce: Annotated[str, Form()],
        challenge: Annotated[str, Form()],
        action: Annotated[str, Form()],
        email: Annotated[str, Form()] = "",
        mfa: Annotated[str, Form()] = "",
        vouched: Annotated[str, Form()] = "",
    ) -> RedirectResponse:
        if action != "accept" or not email.strip():
            query = {"error": "access_denied", "state": state}
        else:
            code = secrets.token_urlsafe(24)
            address = email.strip().lower()
            codes[code] = _Grant(
                provider, address, mfa == "1", vouched == "1", nonce, redirect_uri, challenge
            )
            query = {"code": code, "state": state}
        return RedirectResponse(f"{redirect_uri}?{urlencode(query)}", 302)

    @app.post(f"{_MICROSOFT_PATH}/token")
    def microsoft_token(
        client_id: Annotated[str, Form()],
        client_assertion: Annotated[str, Form()],
        code: Annotated[str, Form()],
        redirect_uri: Annotated[str, Form()],
        code_verifier: Annotated[str, Form()],
    ) -> JSONResponse:
        # The certificate is not registered here, so only the assertion's shape is checked.
        # nosemgrep: python.jwt.security.unverified-jwt-decode.unverified-jwt-decode
        assertion = jwt.decode(client_assertion, options={"verify_signature": False})
        if client_id != MICROSOFT_CLIENT or assertion.get("iss") != client_id:
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        redeemed = redeem("microsoft", code, redirect_uri, code_verifier)
        if redeemed is None:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        grant, claims = redeemed
        tenant = tenant_of(grant.email)
        token = sign(
            {
                **claims,
                "iss": f"{base_url}/{tenant}/v2.0",
                "aud": MICROSOFT_CLIENT,
                "tid": tenant,
                "oid": object_of(grant.email),
                "sub": secrets.token_urlsafe(16),
                "xms_edov": grant.vouched,
            }
        )
        return JSONResponse({"id_token": token, "token_type": "Bearer"})

    @app.post("/token")
    def google_token(
        client_id: Annotated[str, Form()],
        client_secret: Annotated[str, Form()],
        code: Annotated[str, Form()],
        redirect_uri: Annotated[str, Form()],
        code_verifier: Annotated[str, Form()],
    ) -> JSONResponse:
        if (client_id, client_secret) != (GOOGLE_CLIENT, GOOGLE_SECRET):
            return JSONResponse({"error": "invalid_client"}, status_code=401)
        redeemed = redeem("google", code, redirect_uri, code_verifier)
        if redeemed is None:
            return JSONResponse({"error": "invalid_grant"}, status_code=400)
        grant, claims = redeemed
        token = sign(
            {
                **claims,
                "iss": base_url,
                "aud": GOOGLE_CLIENT,
                "sub": str(object_of(grant.email).replace("-", "")),
                "email_verified": grant.vouched,
                "hd": grant.email.split("@")[-1],
            }
        )
        return JSONResponse({"id_token": token, "token_type": "Bearer"})

    @app.get("/common/discovery/v2.0/keys")
    def microsoft_keys() -> dict[str, Any]:
        return {"keys": [{**published, "issuer": f"{base_url}/{{tenantid}}/v2.0"}]}

    @app.get("/oauth2/v3/certs")
    def google_keys() -> dict[str, Any]:
        return {"keys": [published]}

    return app


def throwaway_certificate() -> str:
    """A self-signed certificate as the base64 PFX the API reads; new on every call."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "atesta-local")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=30))
        .sign(key, hashes.SHA256())
    )
    pfx = pkcs12.serialize_key_and_certificates(
        b"local", key, certificate, None, serialization.NoEncryption()
    )
    return base64.b64encode(pfx).decode()


def api_environment(base_url: str) -> dict[str, str]:
    """What the API needs to use this stand-in."""
    return {
        "ATESTA_SIGNIN_STAND_IN_URL": base_url,
        "ATESTA_SIGNIN_MICROSOFT": "1",
        "ATESTA_M365_SIGNIN_CLIENT_ID": MICROSOFT_CLIENT,
        "ATESTA_M365_SIGNIN_CERTIFICATE": throwaway_certificate(),
        "ATESTA_SIGNIN_GOOGLE_CLIENT_ID": GOOGLE_CLIENT,
        "ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET": GOOGLE_SECRET,
    }


if __name__ == "__main__":
    import sys

    import uvicorn

    url = "http://localhost:9002"
    if "--env" in sys.argv[1:]:
        print("\n".join(f"{name}={value}" for name, value in api_environment(url).items()))
    else:
        uvicorn.run(create_app(url), host="127.0.0.1", port=9002)
