"""One-click unsubscribe tokens (notifications spec, PR 1; ADR-012 amendment 7).

Sealed with AES-GCM under ATESTA_NOTIFICATIONS_KEY and bound to the name `unsubscribe`: the token
hides who and what it names, and a token sealed for anything else does not open. The worker
issues them, so it holds this key and never the session-cookie key.

`SealedLinks` uses the same key for the links Grulla can write again (employee-training spec): an
employee's own training link and the link to report something to the organization.
"""

import base64
import binascii
import json
import os
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from atesta_api.modules.notifications.kinds import OPTIONAL, Kind

NAME = b"unsubscribe"
LIFETIME = timedelta(days=60)
_NONCE = 12


class TokenError(Exception):
    """The token does not open, names no valid type, or is too old."""


@dataclass(frozen=True, slots=True)
class Unsubscribe:
    organization_id: uuid.UUID
    user_id: uuid.UUID
    kind: Kind


class UnsubscribeTokens:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the notifications key must be 32 bytes")
        self._aead = AESGCM(key)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "UnsubscribeTokens | None":
        raw = env.get("ATESTA_NOTIFICATIONS_KEY")
        return cls(base64.b64decode(raw)) if raw else None

    def issue(
        self, organization_id: uuid.UUID, user_id: uuid.UUID, kind: Kind, *, today: date
    ) -> str:
        if kind not in OPTIONAL:
            raise ValueError(f"no unsubscribe token for the critical type {kind}")
        payload = {
            "o": str(organization_id),
            "u": str(user_id),
            "k": kind.value,
            "d": today.isoformat(),
        }
        nonce = os.urandom(_NONCE)
        sealed = nonce + self._aead.encrypt(nonce, json.dumps(payload).encode(), NAME)
        return base64.urlsafe_b64encode(sealed).decode().rstrip("=")

    def open(self, token: str, *, today: date) -> Unsubscribe:
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            data = json.loads(self._aead.decrypt(raw[:_NONCE], raw[_NONCE:], NAME))
            issued = date.fromisoformat(data["d"])
            opened = Unsubscribe(uuid.UUID(data["o"]), uuid.UUID(data["u"]), Kind(data["k"]))
        except (InvalidTag, ValueError, KeyError, TypeError, binascii.Error):
            raise TokenError("invalid unsubscribe token") from None
        if opened.kind not in OPTIONAL or not issued <= today <= issued + LIFETIME:
            raise TokenError("expired or not optional")
        return opened


type LinkPurpose = Literal["training", "employee_report"]


class SealedLinks:
    """Links that name an organization and a row of it. Nothing about them is stored, so each email
    can carry the link again; the row they name says whether they still work."""

    LENGTH = 80  # of the token: nonce, organization, row and tag, in base64

    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the notifications key must be 32 bytes")
        self._aead = AESGCM(key)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "SealedLinks | None":
        raw = env.get("ATESTA_NOTIFICATIONS_KEY")
        return cls(base64.b64decode(raw)) if raw else None

    def seal(self, purpose: LinkPurpose, organization_id: uuid.UUID, row_id: uuid.UUID) -> str:
        nonce = os.urandom(_NONCE)
        payload = organization_id.bytes + row_id.bytes
        sealed = nonce + self._aead.encrypt(nonce, payload, purpose.encode())
        return base64.urlsafe_b64encode(sealed).decode().rstrip("=")

    def open(self, purpose: LinkPurpose, token: str) -> tuple[uuid.UUID, uuid.UUID]:
        """The organization and the row it names."""
        try:
            raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
            data = self._aead.decrypt(raw[:_NONCE], raw[_NONCE:], purpose.encode())
            return uuid.UUID(bytes=data[:16]), uuid.UUID(bytes=data[16:])
        except (InvalidTag, ValueError):  # binascii.Error is a ValueError
            raise TokenError("invalid link") from None
