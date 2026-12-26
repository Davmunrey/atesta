"""Who a Microsoft or Google sign-in is, and whether Grulla accepts it (company-sign-in spec).

The provider's immutable identifiers are the key and the email never is: in Microsoft a tenant's
administrator can set it to any address. Nothing here logs a token, a code or an email.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

import httpx

from atesta_api.platform.devenv import DEV_ENVS
from atesta_api.platform.entra_certificate import AppCertificate
from atesta_api.platform.oidc import (
    CERTIFICATE_VARIABLE,
    MICROSOFT,
    GoogleOidc,
    MicrosoftOidc,
)

Provider = Literal["microsoft", "google"]
SignInMethod = Literal["email", "microsoft", "google"]
_PERSONAL_ACCOUNTS = "9188040d-6c67-4c5b-b112-36a304b66dad"  # the tenant of every personal account
_MICROSOFT_SCOPE = "openid profile email"  # `profile` carries oid
_MAX_EMAIL = 320


class SignInRefusedError(Exception):
    """Really signed in there, and not acceptable here. `code` names the page's explanation."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True, slots=True)
class CompanyIdentity:
    subject: str
    email: str


class CompanySignIn(Protocol):
    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str: ...
    def sign_in(self, *, code: str, verifier: str, nonce: str) -> CompanyIdentity: ...


def sign_in_method(subject: str) -> SignInMethod:
    """Cognito subjects are bare UUIDs, so a prefix always means a company sign-in."""
    if subject.startswith("microsoft:"):
        return "microsoft"
    return "google" if subject.startswith("google:") else "email"


def shut_out(company_only_since: datetime | None, subject: str) -> bool:
    """Whether an organization that asks for Microsoft or Google refuses this account."""
    return company_only_since is not None and sign_in_method(subject) == "email"


def _require_second_factor(claims: dict[str, Any]) -> None:
    methods = claims.get("amr")
    if not isinstance(methods, list) or "mfa" not in methods:
        raise SignInRefusedError("mfa_required")


def _email(claims: dict[str, Any], *, vouched: bool) -> str:
    email = claims.get("email")
    if not vouched or not isinstance(email, str) or not 3 <= len(email.strip()) <= _MAX_EMAIL:
        raise SignInRefusedError("email_unverified")
    return email.strip()


def microsoft_identity(claims: dict[str, Any]) -> CompanyIdentity:
    """From claims whose signature, issuer, tid and oid are already verified."""
    if claims["tid"] == _PERSONAL_ACCOUNTS:
        raise SignInRefusedError("work_account_required")
    _require_second_factor(claims)
    # Documented as Boolean; Microsoft's optional claims also arrive as "1" or "true".
    owner_verified = str(claims.get("xms_edov")).lower() in ("true", "1")
    return CompanyIdentity(
        f"microsoft:{claims['tid']}:{claims['oid']}", _email(claims, vouched=owner_verified)
    )


def google_identity(claims: dict[str, Any]) -> CompanyIdentity:
    _require_second_factor(claims)
    # Google vouches only for its own mail and for Workspace domains ("Verify the Google ID
    # token", read 2026-12-24); other verified addresses may have changed hands since.
    own_mail = str(claims.get("email", "")).lower().endswith("@gmail.com")
    vouched = claims.get("email_verified") is True and (bool(claims.get("hd")) or own_mail)
    return CompanyIdentity(f"google:{claims['sub']}", _email(claims, vouched=vouched))


class MicrosoftSignIn:
    def __init__(self, oidc: MicrosoftOidc, web_origin: str) -> None:
        self._oidc = oidc
        self._redirect_uri = f"{web_origin}/auth/callback/microsoft"

    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str:
        return self._oidc.authorize_url(
            redirect_uri=self._redirect_uri,
            scope=_MICROSOFT_SCOPE,
            state=state,
            nonce=nonce,
            challenge=challenge,
        )

    def sign_in(self, *, code: str, verifier: str, nonce: str) -> CompanyIdentity:
        id_token = self._oidc.redeem(
            code=code, verifier=verifier, redirect_uri=self._redirect_uri, scope=_MICROSOFT_SCOPE
        )
        return microsoft_identity(self._oidc.claims(id_token, nonce))


class GoogleSignIn:
    def __init__(self, oidc: GoogleOidc, web_origin: str) -> None:
        self._oidc = oidc
        self._redirect_uri = f"{web_origin}/auth/callback/google"

    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str:
        return self._oidc.authorize_url(
            redirect_uri=self._redirect_uri,
            state=state,
            nonce=nonce,
            challenge=challenge,
        )

    def sign_in(self, *, code: str, verifier: str, nonce: str) -> CompanyIdentity:
        id_token = self._oidc.redeem(code=code, verifier=verifier, redirect_uri=self._redirect_uri)
        return google_identity(self._oidc.claims(id_token, nonce))


def company_sign_ins(
    client: httpx.Client, web_origin: str, env: Mapping[str, str] = os.environ
) -> dict[Provider, CompanySignIn]:
    """The providers this environment offers; none by default. A half-configured provider stops
    the API from starting, and no message shows a value."""
    stand_in = env.get("ATESTA_SIGNIN_STAND_IN_URL")
    if stand_in and env.get("ATESTA_ENV") not in DEV_ENVS:
        raise RuntimeError("ATESTA_SIGNIN_STAND_IN_URL requires ATESTA_ENV local, dev or test")
    found: dict[Provider, CompanySignIn] = {}
    if env.get("ATESTA_SIGNIN_MICROSOFT") == "1":
        client_id = env.get("ATESTA_M365_SIGNIN_CLIENT_ID")
        certificate = env.get(CERTIFICATE_VARIABLE)
        if not client_id or not certificate:
            raise RuntimeError(
                "ATESTA_SIGNIN_MICROSOFT=1 needs ATESTA_M365_SIGNIN_CLIENT_ID and"
                f" {CERTIFICATE_VARIABLE}"
            )
        microsoft = MicrosoftOidc(
            client_id,
            AppCertificate.from_pfx_base64(certificate, CERTIFICATE_VARIABLE),
            client,
            authority=stand_in or MICROSOFT,
        )
        found["microsoft"] = MicrosoftSignIn(microsoft, web_origin)
    google_id = env.get("ATESTA_SIGNIN_GOOGLE_CLIENT_ID")
    google_secret = env.get("ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET")
    if bool(google_id) != bool(google_secret):
        raise RuntimeError(
            "ATESTA_SIGNIN_GOOGLE_CLIENT_ID and ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET go together"
        )
    if google_id and google_secret:
        google = GoogleOidc(google_id, google_secret, client, stand_in=stand_in)
        found["google"] = GoogleSignIn(google, web_origin)
    return found
