"""The list of accounts a scan brings, sealed for its own attempt (account-reading spec).

It holds people's names and the output store is write-once for a year, so the scanner encrypts it
to a key that lives in the database only while the scan runs (HPKE, RFC 9180). Once the scan ends
nobody can open what the store keeps.
"""

import base64

from atesta_core.accounts import Listing, read_listing
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.hpke import AEAD, KDF, KEM, Suite

ACCOUNTS_FILE = "accounts.sealed"  # the wrapper's name for it
_SUITE = Suite(KEM.X25519, KDF.HKDF_SHA256, AEAD.AES_256_GCM)


def _info(scan_id: object, attempt: int) -> bytes:
    return f"accounts/{scan_id}/{attempt}".encode()


def _private(key: str) -> X25519PrivateKey:
    return X25519PrivateKey.from_private_bytes(base64.b64decode(key))


def new_key() -> str:
    return base64.b64encode(X25519PrivateKey.generate().private_bytes_raw()).decode()


def public_half(key: str) -> str:
    return base64.b64encode(_private(key).public_key().public_bytes_raw()).decode()


def seal(public: str, scan_id: object, attempt: int, data: bytes) -> bytes:
    """What the wrapper does, for the development runner. A test holds both to one format."""
    key = X25519PublicKey.from_public_bytes(base64.b64decode(public))
    return _SUITE.encrypt(data, key, info=_info(scan_id, attempt))


def open_listing(key: str, scan_id: object, attempt: int, data: bytes | None) -> Listing:
    """The list, or an unread one when the file is not there, does not open or is malformed."""
    if data is None:
        return Listing(reason="unsealed")
    try:
        return read_listing(_SUITE.decrypt(data, _private(key), info=_info(scan_id, attempt)))
    except (InvalidTag, ValueError):  # AccountsError is a ValueError
        return Listing(reason="unsealed")
