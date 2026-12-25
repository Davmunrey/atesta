"""Values Atesta hands to a chat platform or a browser and gets back (chat-notices spec, ADR-020).

AES-GCM under ATESTA_CHAT_KEY. Each value is bound to a name, so one made for a purpose does not
open for another, and may carry the moment it stops being good. Compressed first: a Teams button
carries its whole card, and Teams limits the size of a message.
"""

import base64
import binascii
import json
import os
import zlib
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE = 12
_EXPIRES = "exp"


class SealError(Exception):
    """The value does not open under this name, or it is too old."""


class ChatSeal:
    def __init__(self, key: bytes) -> None:
        if len(key) != 32:
            raise ValueError("the chat key must be 32 bytes")
        self._aead = AESGCM(key)

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "ChatSeal | None":
        raw = env.get("ATESTA_CHAT_KEY")
        return cls(base64.b64decode(raw)) if raw else None

    def seal(
        self,
        name: str,
        payload: Mapping[str, Any],
        *,
        now: datetime | None = None,
        lifetime: timedelta | None = None,
    ) -> str:
        body = dict(payload)
        if now is not None and lifetime is not None:
            body[_EXPIRES] = int((now + lifetime).timestamp())
        nonce = os.urandom(_NONCE)
        plain = zlib.compress(json.dumps(body, separators=(",", ":")).encode())
        sealed = nonce + self._aead.encrypt(nonce, plain, name.encode())
        return base64.urlsafe_b64encode(sealed).decode().rstrip("=")

    def open(self, name: str, value: str, *, now: datetime | None = None) -> dict[str, Any]:
        """`now` is required for a value sealed with a lifetime: without it, it does not open."""
        try:
            raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
            plain = self._aead.decrypt(raw[:_NONCE], raw[_NONCE:], name.encode())
            data = json.loads(zlib.decompress(plain))
        except (InvalidTag, ValueError, binascii.Error):
            raise SealError("the value does not open") from None
        expires = data.pop(_EXPIRES, None)
        if expires is not None and (now is None or now.timestamp() >= expires):
            raise SealError("the value has expired")
        return dict(data)
