"""A person deletes their account (account-deletion spec, #778).

The route only records the request. The erasure command (`atesta_api.ops.erase`) deletes the
account as atesta_owner: first in the sign-in service, then its row, so that a failure in between
still says whose account is left.
"""

import os
import uuid
from contextlib import suppress
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Protocol

import boto3  # type: ignore[import-untyped]  # boto3 ships no type stubs
from botocore.config import Config  # type: ignore[import-untyped]  # no type stubs either
from fastapi import APIRouter, Response
from pydantic import BaseModel, Field
from sqlalchemy import Connection, delete, exists, select, update
from sqlalchemy.exc import IntegrityError

from atesta_api.modules.identity.cognito import CognitoSettings
from atesta_api.modules.identity.company_sign_in import sign_in_method
from atesta_api.modules.identity.deps import CurrentCaller, error
from atesta_api.modules.identity.invitations import normalize_email
from atesta_api.modules.identity.models import EMPTIED, Membership, User
from atesta_api.platform.db import DbSession
from atesta_api.platform.devenv import DEV_ENVS

router = APIRouter()


class DeletionIn(BaseModel):
    confirm_email: str = Field(max_length=320)


@router.post("/me/deletion", status_code=204)
def delete_account(body: DeletionIn, caller: CurrentCaller, session: DbSession) -> Response:
    # A new membership needs a lock on this row, so none can appear unseen while this one is held.
    user = session.get_one(User, caller.user_id, with_for_update=True)
    if session.scalar(select(exists().where(Membership.user_id == caller.user_id))):
        raise error(409, "identity.account_in_use")
    if normalize_email(body.confirm_email) != normalize_email(user.email):
        raise error(422, "identity.account_email_mismatch")
    # An erasure that committed while this waited for the lock has marked it: its time stays (#880).
    user.deletion_requested_at = user.deletion_requested_at or datetime.now(UTC)
    return Response(status_code=204)


class SignInAccounts(Protocol):
    def delete(self, subject: str) -> None:
        """Delete it, or find it gone already."""


class CognitoAccounts:
    def __init__(self, client: Any, user_pool_id: str) -> None:
        self._client = client
        self._pool = user_pool_id

    def delete(self, subject: str) -> None:
        with suppress(self._client.exceptions.UserNotFoundException):
            self._client.admin_delete_user(UserPoolId=self._pool, Username=subject)


class NoAccounts:
    """The local stand-in for Cognito keeps no accounts (local-dev-auth spec)."""

    def delete(self, subject: str) -> None:
        pass


def sign_in_accounts_from_env() -> SignInAccounts:
    env = os.environ
    stand_in = "ATESTA_COGNITO_BASE_URL" in env or "ATESTA_COGNITO_USER_POOL_ID" not in env
    if env.get("ATESTA_ENV") in DEV_ENVS and stand_in:
        return NoAccounts()
    settings = CognitoSettings.from_env()
    options = Config(connect_timeout=5, read_timeout=10, retries={"mode": "standard"})
    client = boto3.client("cognito-idp", region_name=settings.region, config=options)
    return CognitoAccounts(client, settings.user_pool_id)


class AccountEnd(StrEnum):
    DELETED = "deleted"
    EMPTIED = "emptied"  # the row stays without personal data while records name it
    KEPT = "kept"  # joined an organization meanwhile


def accounts_to_delete(conn: Connection) -> list[uuid.UUID]:
    """Oldest request first. Emptied rows come too: their last reference may be gone."""
    return list(
        conn.scalars(
            select(User.id)
            .where(User.deletion_requested_at.is_not(None))
            .order_by(User.deletion_requested_at, User.id)
        )
    )


def finish_account_deletion(
    conn: Connection, user_id: uuid.UUID, accounts: SignInAccounts
) -> AccountEnd:
    mine = User.id == user_id
    subject = conn.execute(select(User.cognito_sub).where(mine).with_for_update()).scalar_one()
    if conn.scalar(select(exists().where(Membership.user_id == user_id))):
        conn.execute(update(User).where(mine).values(deletion_requested_at=None))
        return AccountEnd.KEPT
    if not subject.startswith(EMPTIED) and sign_in_method(subject) == "email":
        accounts.delete(subject)
    try:
        with conn.begin_nested():
            conn.execute(delete(User).where(mine))
    except IntegrityError:
        conn.execute(
            update(User)
            .where(mine)
            .values(
                cognito_sub=f"{EMPTIED}{user_id}",
                email="",
                email_verified=False,
                display_name=None,
            )
        )
        return AccountEnd.EMPTIED
    return AccountEnd.DELETED
