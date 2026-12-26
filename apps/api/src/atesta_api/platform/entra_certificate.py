"""How an Entra application of Grulla's proves who it is: a certificate, never a client secret
(issue 363). Microsoft says secrets "should not be used in production environments" (Add
credentials to your application, read 2026-11-23). The assertion follows "Assertion format" in
Microsoft's certificate credentials page (read 2026-11-24). Nothing here logs an assertion or the
key (rule 2).
"""

import base64
import binascii
import uuid
from dataclasses import dataclass, field
from datetime import datetime

import jwt
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12

ASSERTION_TYPE = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
ASSERTION_SECONDS = 300  # Microsoft: "5-10 minutes after nbf at most"
MIN_RSA_BITS = 2048


class CertificateExpiredError(Exception):
    """Microsoft would refuse it, so Microsoft is not called."""


@dataclass(frozen=True, slots=True)
class AppCertificate:
    """An application's key and what the assertion says about its certificate."""

    private_key: rsa.RSAPrivateKey = field(repr=False)
    thumbprint: str  # the x5t#S256 header: SHA-256 of the certificate's DER, base64url
    not_after: datetime

    @classmethod
    def from_pfx_base64(cls, value: str, variable: str) -> "AppCertificate":
        """Read a passwordless PFX (base64), the format of the Scanner app's certificate.

        Every refusal names the variable and never the content or the library's message, which
        could carry key material (rule 2).
        """
        try:
            key, certificate, _ = pkcs12.load_key_and_certificates(
                base64.b64decode(value, validate=True), None
            )
        except (binascii.Error, ValueError, TypeError):
            raise ValueError(f"{variable} is not a passwordless base64 PFX") from None
        if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < MIN_RSA_BITS:
            raise ValueError(f"{variable} needs an RSA key of at least {MIN_RSA_BITS} bits")
        if certificate is None:
            raise ValueError(f"{variable} holds no certificate")
        # Encoded as Microsoft's own library does (MSAL for Python 1.39.0, assertion.py).
        thumbprint = base64.urlsafe_b64encode(certificate.fingerprint(hashes.SHA256())).decode()
        return cls(key, thumbprint, certificate.not_valid_after_utc)

    def assertion(self, *, client_id: str, audience: str, now: float) -> str:
        """A fresh client assertion: PS256, the certificate's thumbprint, five minutes."""
        moment = int(now)
        if moment >= self.not_after.timestamp():
            raise CertificateExpiredError
        claims = {
            "aud": audience,
            "iss": client_id,
            "sub": client_id,
            "jti": str(uuid.uuid4()),
            "iat": moment,
            "nbf": moment,
            "exp": moment + ASSERTION_SECONDS,
        }
        return jwt.encode(
            claims,
            self.private_key,
            algorithm="PS256",
            headers={"typ": "JWT", "x5t#S256": self.thumbprint},
        )
