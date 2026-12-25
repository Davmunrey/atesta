"""Checks a verifiable copy as a JOSE library does, apart from the code that signs it (ADR-021)."""

import base64

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

SECRET = bytes(range(1, 33))
OTHER = bytes(range(2, 34))


def unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def verify(jwk: dict[str, str], protected: str, payload: str, signature: str) -> None:
    """Raises InvalidSignature unless the key signed exactly these bytes."""
    point = ec.EllipticCurvePublicNumbers(
        int.from_bytes(unb64(jwk["x"])), int.from_bytes(unb64(jwk["y"])), ec.SECP256R1()
    )
    raw = unb64(signature)
    assert len(raw) == 64
    der = encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:]))
    signed = f"{protected}.{payload}".encode()
    point.public_key().verify(der, signed, ec.ECDSA(hashes.SHA256()))
