"""Backend for frontend (web-shell spec): the API signs users in and keeps the tokens.

Tokens live only in AES-GCM sealed, HttpOnly cookies; the browser never reads them. The access
cookie also seals when the person signed in: a request that refreshes the session can answer after
sign-out and store its cookies again, so sign-out leaves a sealed mark, and a session that started
before the mark has ended. Nothing here logs a token, a cookie or a code.
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from atesta_api.modules.identity.cognito import (
    InvalidTokenError,
    ProviderUnavailableError,
    TokenSet,
    TokenVerifier,
)

AUTH_COOKIE = "atesta_auth"  # pending sign-in: state, nonce, PKCE verifier, return path
ACCESS_COOKIE = "atesta_at"
REFRESH_COOKIE = "atesta_rt"
SIGNED_OUT_COOKIE = "atesta_out"  # when this browser last signed out
SESSION_SECONDS = 12 * 3600  # refresh token lifetime (identity spec)
LOGIN_SECONDS = 600
_log = logging.getLogger(__name__)

__all__ = ["ACCESS_COOKIE", "AUTH_COOKIE", "REFRESH_COOKIE", "SessionCrypto", "TokenSet"]


class OAuthClient(Protocol):
    def authorize_url(self, *, state: str, nonce: str, challenge: str, lang: str) -> str: ...
    def exchange_code(self, code: str, verifier: str) -> TokenSet: ...
    def id_token_nonce(self, id_token: str) -> str: ...
    def refresh(self, refresh_token: str) -> TokenSet: ...
    def revoke(self, refresh_token: str) -> None: ...
    def logout_url(self) -> str: ...


class SessionCrypto:
    """Seals a value for one cookie name; a value moved to another cookie does not open."""

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("session key must be 32 bytes")
        self._aead = AESGCM(key)

    def seal(self, name: str, value: str) -> str:
        nonce = os.urandom(12)
        sealed = nonce + self._aead.encrypt(nonce, value.encode(), name.encode())
        return base64.urlsafe_b64encode(sealed).decode().rstrip("=")

    def open(self, name: str, sealed: str) -> str:
        try:
            raw = base64.urlsafe_b64decode(sealed + "=" * (-len(sealed) % 4))
            return self._aead.decrypt(raw[:12], raw[12:], name.encode()).decode()
        except (binascii.Error, InvalidTag, ValueError, UnicodeDecodeError) as exc:
            raise InvalidTokenError("invalid session cookie") from exc


class SessionEndedError(HTTPException):
    """401 that also clears the session cookies (expired refresh, tampered cookie)."""

    def __init__(self) -> None:
        super().__init__(status_code=401, detail={"code": "auth.invalid_token"})


def session_ended_handler(request: Request, exc: Exception) -> Response:
    response = JSONResponse({"detail": {"code": "auth.invalid_token"}}, status_code=401)
    clear_session(response)
    return response


def set_cookie(response: Response, name: str, value: str, max_age: int, path: str = "/") -> None:
    response.set_cookie(
        name, value, max_age=max_age, path=path, secure=True, httponly=True, samesite="lax"
    )


def clear_session(response: Response) -> None:
    for name in (ACCESS_COOKIE, REFRESH_COOKIE):
        response.delete_cookie(name, path="/", secure=True, httponly=True, samesite="lax")


def store_tokens(
    response: Response, crypto: SessionCrypto, tokens: TokenSet, started: float
) -> None:
    value = json.dumps({"started": started, "token": tokens.access_token})
    set_cookie(response, ACCESS_COOKIE, crypto.seal(ACCESS_COOKIE, value), SESSION_SECONDS)
    if tokens.refresh_token:
        sealed = crypto.seal(REFRESH_COOKIE, tokens.refresh_token)
        set_cookie(response, REFRESH_COOKIE, sealed, SESSION_SECONDS)


def _signed_out_at(request: Request, crypto: SessionCrypto) -> float:
    """When this browser last signed out. A mark that does not open (rotated key) counts as none."""
    try:
        return float(crypto.open(SIGNED_OUT_COOKIE, request.cookies.get(SIGNED_OUT_COOKIE, "")))
    except (InvalidTokenError, ValueError):
        return 0.0


def open_access(request: Request, crypto: SessionCrypto) -> tuple[str, float]:
    """The access token of the session cookie and when the session started."""
    sealed = crypto.open(ACCESS_COOKIE, request.cookies.get(ACCESS_COOKIE, ""))
    try:
        value = json.loads(sealed)
        token, started = str(value["token"]), float(value["started"])
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidTokenError("invalid session cookie") from exc
    if started <= _signed_out_at(request, crypto):
        raise InvalidTokenError("signed out")
    return token, started


def safe_return(target: str | None, fallback: str = "/app") -> str:
    """Only same-site absolute paths: no scheme, no '//' host, no backslash tricks.

    Whitespace and control characters are refused here, not left to the framework's encoding of
    the Location header: a browser strips tab, LF and CR, so "/<TAB>/evil" would read "//evil"
    (#325).
    """
    if (
        target
        and target.startswith("/")
        and not target.startswith("//")
        and "\\" not in target
        and not any(ord(c) <= 0x20 or ord(c) == 0x7F for c in target)
    ):
        return target
    return fallback


def _error(status: int, code: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code})


router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login")
def login(request: Request, lang: str = "es", return_to: str | None = None) -> RedirectResponse:
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    oauth: OAuthClient = request.app.state.oauth
    url = oauth.authorize_url(
        state=state, nonce=nonce, challenge=challenge, lang="en" if lang == "en" else "es"
    )
    pending = json.dumps(
        {"state": state, "nonce": nonce, "verifier": verifier, "return_to": safe_return(return_to)}
    )
    response = RedirectResponse(url, status_code=302)
    crypto: SessionCrypto = request.app.state.session_crypto
    set_cookie(response, AUTH_COOKIE, crypto.seal(AUTH_COOKIE, pending), LOGIN_SECONDS, "/auth")
    return response


@router.get("/callback")
def callback(request: Request, code: str, state: str) -> RedirectResponse:
    crypto: SessionCrypto = request.app.state.session_crypto
    oauth: OAuthClient = request.app.state.oauth
    verifier: TokenVerifier = request.app.state.token_verifier
    try:
        pending = json.loads(crypto.open(AUTH_COOKIE, request.cookies.get(AUTH_COOKIE, "")))
    except InvalidTokenError:
        raise _error(400, "auth.bad_state") from None
    if not hmac.compare_digest(str(pending["state"]), state):
        raise _error(400, "auth.bad_state")
    try:
        tokens = oauth.exchange_code(code, pending["verifier"])
        nonce = oauth.id_token_nonce(tokens.id_token or "")
        verifier.verify(tokens.access_token)
    except InvalidTokenError:
        raise _error(401, "auth.invalid_token") from None
    except ProviderUnavailableError:
        raise _error(503, "auth.provider_unavailable") from None
    if not hmac.compare_digest(nonce, str(pending["nonce"])):
        raise _error(400, "auth.bad_nonce")
    response = RedirectResponse(pending["return_to"], status_code=302)
    store_tokens(response, crypto, tokens, time.time())
    response.delete_cookie(AUTH_COOKIE, path="/auth", secure=True, httponly=True, samesite="lax")
    return response


def _revoke_session(request: Request, oauth: OAuthClient) -> None:
    """Revoke the refresh token, so a copied session cookie stops working (#324).

    Cognito's /logout revokes no token. Best effort: sign-out never waits on Cognito, and only the
    error's type is logged, never the token.
    """
    sealed = request.cookies.get(REFRESH_COOKIE)
    if not sealed:
        return
    crypto: SessionCrypto = request.app.state.session_crypto
    try:
        oauth.revoke(crypto.open(REFRESH_COOKIE, sealed))
    except (InvalidTokenError, ProviderUnavailableError) as exc:
        _log.warning("sign-out: refresh token not revoked (%s)", type(exc).__name__)


@router.get("/logout")
def logout(request: Request) -> RedirectResponse:
    oauth: OAuthClient = request.app.state.oauth
    _revoke_session(request, oauth)
    response = RedirectResponse(oauth.logout_url(), status_code=302)
    clear_session(response)
    crypto: SessionCrypto = request.app.state.session_crypto
    mark = crypto.seal(SIGNED_OUT_COOKIE, str(time.time()))
    set_cookie(response, SIGNED_OUT_COOKIE, mark, SESSION_SECONDS)
    return response
