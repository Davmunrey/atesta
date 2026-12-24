"""Everyday words for the ones official titles use (console-shell spec, issue 623).

People search for "MFA"; the official title says "autenticación". Each entry says which words of
a title a typed term also stands for. The list changes only what a search finds: it is never
shown, and it is no statement about what a requirement asks.

Terms are written as `plain` leaves them: lower case, no accents. An official term may be the
start of a word ("criptogr").
"""

import re
import unicodedata

type Terms = tuple[str, ...]

EQUIVALENTS: tuple[tuple[Terms, Terms], ...] = (
    (
        ("mfa", "2fa", "doble factor", "dos factores", "segundo factor", "multifactor")
        + ("two-factor", "two factor", "multi-factor"),
        ("autenticacion", "authentication"),
    ),
    (
        ("contrasena", "contrasenas", "password", "passwords", "clave de acceso", "login"),
        ("autenticacion", "authentication", "contrasena", "password"),
    ),
    (("backup", "backups", "respaldo", "respaldos"), ("copias de seguridad", "backup")),
    (
        ("antivirus", "malware", "ransomware", "virus", "edr"),
        ("codigo danino", "malware", "malicious"),
    ),
    (
        ("parche", "parches", "parchear", "patch", "patches", "patching"),
        ("actualizaciones de seguridad", "vulnerabilidad", "vulnerabilit", "parche", "patch"),
    ),
    (
        ("cifrado", "cifrar", "encriptar", "encriptacion", "encryption", "encrypt"),
        ("criptogr", "cryptogr", "cifrado", "encrypt"),
    ),
    (
        ("firewall", "firewalls", "cortafuegos"),
        ("perimetro", "flujos de informacion en la red", "network security", "segregation"),
    ),
    (
        ("proveedor", "proveedores", "supplier", "suppliers", "vendor", "vendors", "terceros"),
        ("contratacion", "cadena de suministro", "proveedor", "supplier", "supply chain"),
    ),
    (("cloud", "saas"), ("nube", "cloud")),
    (("permisos", "privilegios", "permissions"), ("derechos de acceso", "access rights")),
    (("log", "logs", "trazas", "auditoria de accesos"), ("registro de la actividad", "logging")),
    (("portatil", "portatiles", "laptop", "laptops", "movil", "moviles"), ("portatiles",)),
    (("phishing",), ("concienciacion", "correo electronico", "awareness")),
    (("ddos", "dos attack"), ("denegacion de servicio", "denial of service")),
    (
        ("contingencia", "disaster recovery", "drp", "bcp", "desastre"),
        ("continuidad", "continuity"),
    ),
    (("brecha", "brechas", "breach", "hackeo", "ciberataque"), ("incidente", "incident")),
)


def plain(text: str) -> str:
    """Lower case and without accents, so that both sides compare alike."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def alternatives(query: str) -> list[list[str]]:
    """Other ways to write the query: each a list of texts that must all be found. Empty when no
    word of it has an equivalent."""
    text = " ".join(plain(query).split())
    found: list[list[str]] = []
    for typed, official in EQUIVALENTS:
        for term in sorted(typed, key=len, reverse=True):  # "two factor" before a shorter one
            rest, times = re.subn(rf"(?<!\w){re.escape(term)}(?!\w)", " ", text)
            if times:
                found.extend([[word, *rest.split()] for word in official])
                break
    return found
