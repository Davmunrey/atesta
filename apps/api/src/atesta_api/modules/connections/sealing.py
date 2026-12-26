"""Seals a customer's key so that only the scan launcher opens it (connector-definitions spec, The
credential). The API holds the public half alone, so it cannot open what it wrote.

A sealed key is: the version, which private key opens it, a public key made for this one message,
and the ciphertext. Its owner is bound to it: the launcher opens it for that organization,
connection and application, or not at all. `infra/scan-launcher/launcher.py` holds the other half
of this format, and infra/tests/test_scan_launcher.py runs both together.

X25519, HKDF-SHA256 and ChaCha20-Poly1305. The nonce is fixed because every message has its own key.
"""

import base64
import binascii
import hashlib

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

VERSION = b"\x01"
LABEL = b"grulla connector key v1"
_SIZE = 32


def public_key(text: str) -> bytes:
    """The launcher's public key as setup.sh prints it."""
    try:
        key = base64.b64decode(text, validate=True)
    except binascii.Error:
        key = b""
    if len(key) != _SIZE:
        raise ValueError("ATESTA_CREDENTIAL_PUBLIC_KEY is not the key that setup.sh prints")
    return key


def seal(public: bytes, owner: str, plain: bytes) -> bytes:
    once = X25519PrivateKey.generate()
    ours = once.public_key().public_bytes_raw()
    shared = once.exchange(X25519PublicKey.from_public_bytes(public))
    key = HKDF(SHA256(), _SIZE, salt=None, info=LABEL + ours + public).derive(shared)
    head = VERSION + hashlib.sha256(public).digest()[:8] + ours
    return head + ChaCha20Poly1305(key).encrypt(bytes(12), plain, head + owner.encode())
