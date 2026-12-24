"""The callbacks that end a Microsoft or Google sign-in (company-sign-in spec, Routes).

A refusal is a page, not JSON: the browser goes back to /signin with a code of ours. What the
provider itself said is neither shown nor logged.
"""

import hmac
import json
import logging
import time
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from atesta_api.modules.identity.bff import (
    AUTH_COOKIE,
    REFRESH_COOKIE,
    SessionCrypto,
    company_providers,
    delete_cookie,
    end_replaced_session,
    store_company_session,
)
from atesta_api.modules.identity.cognito import InvalidTokenError, UserInfo
from atesta_api.modules.identity.company_sign_in import Provider, SignInRefusedError
from atesta_api.modules.identity.context import enter_user_context
from atesta_api.modules.identity.deps import upsert_user
from atesta_api.platform.db import DbSession
from atesta_api.platform.oidc import ProviderDownError, SignInError

_log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


class ProvidersOut(BaseModel):
    microsoft: bool
    google: bool


@router.get("/providers")
def providers(request: Request) -> ProvidersOut:
    """Which company sign-ins this environment offers. Public: the sign-in page reads it."""
    offered = company_providers(request)
    return ProvidersOut(microsoft="microsoft" in offered, google="google" in offered)


def _refused(code: str, return_to: str | None = None) -> RedirectResponse:
    query = {"error": code} | ({"return_to": return_to} if return_to else {})
    response = RedirectResponse(f"/signin?{urlencode(query)}", status_code=302)
    delete_cookie(response, AUTH_COOKIE, path="/auth")
    return response


@router.get("/callback/{provider}")
def company_callback(
    provider: Provider,
    request: Request,
    session: DbSession,
    code: str = "",
    state: str = "",
    error: str = "",
) -> RedirectResponse:
    crypto: SessionCrypto = request.app.state.session_crypto
    try:
        pending = json.loads(crypto.open(AUTH_COOKIE, request.cookies.get(AUTH_COOKIE, "")))
    except InvalidTokenError:
        return _refused("failed")
    offered = company_providers(request).get(provider)
    # The provider is sealed with the state, so one provider's answer never ends the other's
    # sign-in (mix-up), nor Cognito's.
    if (
        offered is None
        or pending.get("provider") != provider
        or not hmac.compare_digest(str(pending["state"]).encode(), state.encode())
    ):
        return _refused("failed")
    return_to = str(pending["return_to"])
    if error or not code:
        return _refused("cancelled" if error == "access_denied" else "failed", return_to)
    try:
        person = offered.sign_in(
            code=code, verifier=str(pending["verifier"]), nonce=str(pending["nonce"])
        )
    except SignInRefusedError as exc:
        return _refused(exc.code, return_to)
    except SignInError:
        return _refused("failed", return_to)
    except ProviderDownError as exc:
        _log.warning("company sign-in: %s unavailable (%s)", provider, type(exc).__name__)
        return _refused("unavailable", return_to)
    end_replaced_session(request, session, person.subject)
    enter_user_context(session, person.subject)
    upsert_user(session, UserInfo(sub=person.subject, email=person.email, email_verified=True))
    response = RedirectResponse(return_to, status_code=302)
    store_company_session(response, crypto, person.subject, time.time())
    delete_cookie(response, REFRESH_COOKIE)  # of an earlier email session in this browser
    delete_cookie(response, AUTH_COOKIE, path="/auth")
    return response
