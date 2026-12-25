"""The key that signs verifiable copies of a dossier (ADR-021): JSON Web Signature, ES256.

ATESTA_DOSSIER_KEY holds 32 random bytes in base64, the P-256 private value.
ATESTA_DOSSIER_RETIRED_KEYS holds a JWK set with the public keys of earlier ones, so that copies
already issued keep verifying, also where no key signs any more. The signing key signs this and
nothing else, and never reaches a log.
"""

import base64
import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

COPY_TYPE = "dossier-copy"
_SIZE = 32  # bytes of a P-256 coordinate


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _coordinate(value: object) -> int:
    if not isinstance(value, str) or len(value) != 43:
        raise ValueError("a retired dossier key needs its x and y")
    raw = base64.b64decode(value + "=", altchars=b"-_", validate=True)
    return int.from_bytes(raw)


@dataclass(frozen=True, slots=True)
class PublicKey:
    kid: str
    x: str
    y: str


def _public(key: ec.EllipticCurvePublicKey) -> PublicKey:
    numbers = key.public_numbers()
    x, y = _b64(numbers.x.to_bytes(_SIZE)), _b64(numbers.y.to_bytes(_SIZE))
    # RFC 7638: the thumbprint of the required members, in this order and without spaces.
    canonical = json.dumps({"crv": "P-256", "kty": "EC", "x": x, "y": y}, separators=(",", ":"))
    return PublicKey(_b64(hashlib.sha256(canonical.encode()).digest()), x, y)


def _retired(raw: str) -> list[PublicKey]:
    found = []
    for jwk in json.loads(raw)["keys"]:
        if "d" in jwk:  # its value is never named: this message can reach a log
            raise ValueError("a retired dossier key must be public, and one holds a private value")
        if jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
            raise ValueError("a retired dossier key must be a P-256 key")
        point = ec.EllipticCurvePublicNumbers(
            _coordinate(jwk.get("x")), _coordinate(jwk.get("y")), ec.SECP256R1()
        )
        found.append(_public(point.public_key()))  # raises for a point outside the curve
    return found


class SigningKey:
    def __init__(self, secret: bytes) -> None:
        if len(secret) != _SIZE:
            raise ValueError("the dossier key must be 32 bytes")
        self._key = ec.derive_private_key(int.from_bytes(secret), ec.SECP256R1())
        self.public = _public(self._key.public_key())

    def sign(self, payload: bytes) -> tuple[str, str, str]:
        """The three members of a flattened JWS: payload, protected and signature."""
        header = {"alg": "ES256", "kid": self.public.kid, "typ": COPY_TYPE}
        protected = _b64(json.dumps(header, separators=(",", ":")).encode())
        body = _b64(payload)
        der = self._key.sign(f"{protected}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)  # JWS wants both numbers side by side, not DER
        return body, protected, _b64(r.to_bytes(_SIZE) + s.to_bytes(_SIZE))


@dataclass(frozen=True, slots=True)
class CopyKeys:
    """What this installation signs with, if anything, and every key it still answers for."""

    signing: SigningKey | None = None
    retired: tuple[PublicKey, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "CopyKeys":
        raw, retired = env.get("ATESTA_DOSSIER_KEY"), env.get("ATESTA_DOSSIER_RETIRED_KEYS")
        return cls(
            SigningKey(base64.b64decode(raw, validate=True)) if raw else None,
            tuple(_retired(retired)) if retired else (),
        )

    @property
    def public(self) -> list[PublicKey]:
        current = [self.signing.public] if self.signing else []
        return [*current, *(k for k in self.retired if k not in current)]


_keys = CopyKeys()


def configure_copies(keys: CopyKeys) -> None:
    """Once, at start-up. Without a signing key no copy is issued."""
    global _keys  # noqa: PLW0603 - one process-wide setting, set at start-up
    _keys = keys


def copy_keys() -> CopyKeys:
    return _keys
