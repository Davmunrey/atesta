"""Microsoft Entra sign-in for M365 onboarding (scanner-connectors spec, Microsoft 365 onboarding).

Two app registrations in Atesta's tenant: "Grulla Sign-in" (openid profile, no application
permissions) binds a connection to the tenant of a real admin, and "Grulla Scanner" receives the
admin consent. The protocol, the certificate credential and the ID token checks live in
`platform/oidc.py`, shared with signing people in (ADR-019). Nothing here logs a code or a token.
"""

import os
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Protocol
from urllib.parse import urlencode

import httpx

from atesta_api.platform.entra_certificate import AppCertificate
from atesta_api.platform.oidc import (
    CERTIFICATE_VARIABLE,
    MicrosoftOidc,
    SignInError,
)
from atesta_api.platform.oidc import MICROSOFT as AUTHORITY
from atesta_api.platform.oidc import ProviderDownError as MicrosoftUnavailableError

SIGNIN_PATH = "/auth/m365/signin-callback"
CONSENT_PATH = "/auth/m365/consent-callback"
SCOPE = "openid profile"
_RETIRED_SECRET = "ATESTA_M365_SIGNIN_CLIENT_SECRET"  # noqa: S105 - a variable name, not a secret

__all__ = [
    "AUTHORITY",
    "EntraSettings",
    "EntraSignIn",
    "M365Identity",
    "MicrosoftUnavailableError",
    "SignInError",
    "SignedIn",
]


@dataclass(frozen=True, slots=True)
class SignedIn:
    tenant_id: str  # tid: the Entra tenant the admin signed in to
    object_id: str  # oid: the admin's object id in that tenant; never `sub` (pairwise per app)


class M365Identity(Protocol):
    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str: ...
    def sign_in(self, *, code: str, verifier: str, nonce: str) -> SignedIn: ...
    def consent_url(self, *, tenant_id: str, state: str) -> str: ...


@dataclass(frozen=True, slots=True)
class EntraSettings:
    signin_client_id: str
    signin_certificate: AppCertificate = field(repr=False)
    scanner_client_id: str
    web_base_url: str  # the callbacks are served on the web origin, like /auth/callback

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "EntraSettings | None":
        """None until the owner registers both apps (owner steps); onboarding answers 503.

        ValueError, so the API does not start, when the certificate is unusable or the retired
        client secret is still configured: it must be deleted, here and in Entra (issue 363).
        """
        if env.get(_RETIRED_SECRET):
            raise ValueError(
                f"{_RETIRED_SECRET} is no longer used: delete it and the secret in Entra;"
                f" the Sign-in app authenticates with {CERTIFICATE_VARIABLE}"
            )
        names = (
            "ATESTA_M365_SIGNIN_CLIENT_ID",
            CERTIFICATE_VARIABLE,
            "ATESTA_M365_SCANNER_CLIENT_ID",
        )
        if not all(env.get(n) for n in names):
            return None
        return cls(
            env[names[0]],
            AppCertificate.from_pfx_base64(env[names[1]], CERTIFICATE_VARIABLE),
            env[names[2]],
            env["ATESTA_WEB_BASE_URL"].rstrip("/"),
        )


class EntraSignIn:
    """Authorize and consent URLs, code redemption and ID token validation against Entra."""

    def __init__(
        self,
        settings: EntraSettings,
        client: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], float] = time.time,
    ) -> None:
        self._settings = settings
        self._redirect_uri = settings.web_base_url + SIGNIN_PATH
        self._oidc = MicrosoftOidc(
            settings.signin_client_id, settings.signin_certificate, client, clock, now
        )

    def authorize_url(self, *, state: str, nonce: str, challenge: str) -> str:
        return self._oidc.authorize_url(
            redirect_uri=self._redirect_uri,
            scope=SCOPE,
            state=state,
            nonce=nonce,
            challenge=challenge,
        )

    def consent_url(self, *, tenant_id: str, state: str) -> str:
        query = {
            "client_id": self._settings.scanner_client_id,
            "state": state,
            "redirect_uri": self._settings.web_base_url + CONSENT_PATH,
        }
        return f"{AUTHORITY}/{tenant_id}/adminconsent?{urlencode(query)}"

    def sign_in(self, *, code: str, verifier: str, nonce: str) -> SignedIn:
        id_token = self._oidc.redeem(
            code=code, verifier=verifier, redirect_uri=self._redirect_uri, scope=SCOPE
        )
        return self.validate(id_token, nonce)

    def validate(self, id_token: str, nonce: str) -> SignedIn:
        claims = self._oidc.claims(id_token, nonce)
        return SignedIn(tenant_id=str(claims["tid"]), object_id=str(claims["oid"]))
