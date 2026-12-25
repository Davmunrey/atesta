"""OpenID Connect sign-in with Microsoft and Google: codes, ID tokens and signing keys.

Shared by `connections` (binding a Microsoft 365 tenant) and `identity` (signing people in,
ADR-019). Codes are redeemed as a confidential web client: Microsoft with a certificate, never a
client secret (entra_certificate.py); Google offers web clients only a secret. Nothing here logs a
code, a token, an assertion, a key or a secret (rule 2).
"""

import hmac
import json
import re
import threading
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from atesta_api.platform.entra_certificate import (
    ASSERTION_TYPE,
    AppCertificate,
    CertificateExpiredError,
)

MICROSOFT = "https://login.microsoftonline.com"
JWKS_REFETCH_SECONDS = 300
LEEWAY_SECONDS = 60
CERTIFICATE_VARIABLE = "ATESTA_M365_SIGNIN_CERTIFICATE"
_GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class SignInError(Exception):
    """The code or the ID token is not acceptable."""


class ProviderDownError(Exception):
    """The provider could not be reached, or this environment cannot call it."""


class SigningKeys:
    """A provider's published keys; an unknown kid refetches at most once every 5 minutes."""

    def __init__(self, client: httpx.Client, url: str, clock: Callable[[], float]) -> None:
        self._client = client
        self._url = url
        self._clock = clock
        self._keys: dict[str, jwt.PyJWK] = {}
        self._issuers: dict[str, str] = {}
        self._fetched_at: float | None = None
        self._fetching = False
        self._lock = threading.Lock()

    def get(self, kid: str) -> tuple[Any, str | None]:
        """The key and the issuer the provider ties it to, when it publishes one."""
        with self._lock:
            if kid in self._keys:
                return self._keys[kid].key, self._issuers.get(kid)
            if self._fetching:
                raise ProviderDownError  # cannot tell yet whether the key is valid
            now = self._clock()
            if self._fetched_at is not None and now - self._fetched_at < JWKS_REFETCH_SECONDS:
                raise SignInError("unknown signing key")
            self._fetching, self._fetched_at = True, now
        try:
            response = self._client.get(self._url, timeout=5)
            response.raise_for_status()
            published = response.json()["keys"]
            keys = {str(k["kid"]): jwt.PyJWK(k) for k in published}
            issuers = {str(k["kid"]): str(k["issuer"]) for k in published if "issuer" in k}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, jwt.PyJWTError) as exc:
            with self._lock:
                self._fetching, self._fetched_at = False, None
            raise ProviderDownError from exc
        with self._lock:
            self._keys, self._issuers, self._fetching = keys, issuers, False
        if kid not in keys:
            raise SignInError("unknown signing key")
        return keys[kid].key, issuers.get(kid)


def _redeem(client: httpx.Client, endpoint: str, form: dict[str, str]) -> str:
    """The ID token for a code. Any other token in the answer is dropped here."""
    try:
        response = client.post(endpoint, data=form, timeout=10)
    except httpx.HTTPError as exc:
        raise ProviderDownError from exc
    if response.status_code >= 500:
        raise ProviderDownError
    if response.status_code != 200:
        raise SignInError("the code was refused")
    try:
        return str(response.json()["id_token"])
    except (ValueError, KeyError, TypeError) as exc:
        raise SignInError("no ID token") from exc


def _claims(
    id_token: str, keys: SigningKeys, audience: str, nonce: str, require: list[str]
) -> tuple[dict[str, Any], str | None]:
    """Signature, audience, expiry and nonce; the caller checks the issuer. Returns the claims
    and the signing key's own issuer."""
    try:
        header = jwt.get_unverified_header(id_token)  # only `kid` and `alg`, checked below
        if header.get("alg") != "RS256":
            raise SignInError("bad algorithm")
        key, key_issuer = keys.get(str(header.get("kid", "")))
        claims: dict[str, Any] = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=audience,
            leeway=LEEWAY_SECONDS,
            options={
                "require": ["exp", "iat", "iss", "aud", "nonce", *require],
                "verify_iss": False,  # the caller's check
            },
        )
    except jwt.PyJWTError as exc:
        raise SignInError("invalid ID token") from exc
    if not hmac.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
        raise SignInError("bad nonce")
    return claims, key_issuer


class MicrosoftOidc:
    """One multi-tenant app for work and school accounts, with a certificate credential."""

    def __init__(
        self,
        client_id: str,
        certificate: AppCertificate,
        client: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], float] = time.time,
        authority: str = MICROSOFT,
    ) -> None:
        self._client_id = client_id
        self._certificate = certificate
        self._client = client
        self._now = now
        self._authority = authority
        self._token_endpoint = f"{authority}/organizations/oauth2/v2.0/token"
        self._keys = SigningKeys(client, f"{authority}/common/discovery/v2.0/keys", clock)

    def authorize_url(
        self, *, redirect_uri: str, scope: str, state: str, nonce: str, challenge: str
    ) -> str:
        query = {
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": scope,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
        }
        return f"{self._authority}/organizations/oauth2/v2.0/authorize?{urlencode(query)}"

    def _assertion(self) -> str:
        try:
            return self._certificate.assertion(
                client_id=self._client_id, audience=self._token_endpoint, now=self._now()
            )
        except CertificateExpiredError:
            raise ProviderDownError from None

    def redeem(self, *, code: str, verifier: str, redirect_uri: str, scope: str) -> str:
        form = {
            "client_id": self._client_id,
            "client_assertion_type": ASSERTION_TYPE,
            "client_assertion": self._assertion(),
            "grant_type": "authorization_code",
            "scope": scope,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
        return _redeem(self._client, self._token_endpoint, form)

    def claims(self, id_token: str, nonce: str) -> dict[str, Any]:
        """The verified claims, `tid` and `oid` included.

        The issuer is checked after the signature, against the verified `tid`: no claim is read
        from an unverified token. The signing key's own issuer must match it too, so a key
        published for one tenant signs for no other (Microsoft, "Validate the signing key
        issuer", read 2026-12-24).
        """
        claims, key_issuer = _claims(id_token, self._keys, self._client_id, nonce, ["tid", "oid"])
        tenant, issuer = str(claims["tid"]), claims["iss"]
        if not _GUID.match(tenant) or issuer != f"{self._authority}/{tenant}/v2.0":
            raise SignInError("bad tenant or issuer")
        if key_issuer is None or key_issuer.replace("{tenantid}", tenant) != issuer:
            raise SignInError("bad signing key issuer")
        if not _GUID.match(str(claims["oid"])):
            raise SignInError("bad oid")
        return claims


class GoogleOidc:
    """One web client for every Google account."""

    def __init__(
        self,
        client_id: str,
        client_secret: str,
        client: httpx.Client,
        clock: Callable[[], float] = time.monotonic,
        stand_in: str | None = None,  # local development only
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._client = client
        self._authorize = f"{stand_in or 'https://accounts.google.com'}/o/oauth2/v2/auth"
        self._token_endpoint = f"{stand_in or 'https://oauth2.googleapis.com'}/token"
        jwks = f"{stand_in or 'https://www.googleapis.com'}/oauth2/v3/certs"
        self._keys = SigningKeys(client, jwks, clock)
        self._issuers = (
            (stand_in,) if stand_in else ("https://accounts.google.com", "accounts.google.com")
        )

    def authorize_url(
        self, *, redirect_uri: str, state: str, nonce: str, challenge: str, lang: str
    ) -> str:
        query = {
            "client_id": self._client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": "openid email",
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "prompt": "select_account",
            "hl": lang,
            # Without this request Google leaves `amr` out (Security bundle, read 2026-12-24).
            "claims": json.dumps({"id_token": {"amr": {"essential": True}}}),
        }
        return f"{self._authorize}?{urlencode(query)}"

    def redeem(self, *, code: str, verifier: str, redirect_uri: str) -> str:
        form = {
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        }
        return _redeem(self._client, self._token_endpoint, form)

    def claims(self, id_token: str, nonce: str) -> dict[str, Any]:
        claims, _ = _claims(id_token, self._keys, self._client_id, nonce, ["sub"])
        if claims["iss"] not in self._issuers:
            raise SignInError("bad issuer")
        return claims
