# ADR-021: Verifiable copies of a dossier are signed files, checked in the reader's browser

- Status: accepted by the owner (2026-12-25), who chose "Aceptar la decisión" when asked whether
  Atesta may sign copies of a dossier with a key of its own. The feature is off until
  `ATESTA_DOSSIER_KEY` is set in an environment.
- Issue: #726. Spec: `docs/specs/verifiable-dossier.md`.

## Context

Someone outside the organization, with no account, needs to know that a dossier is the one Atesta
produced. ADR-012 keeps every tenant row behind a tenant context, and each public way into one is a
named exception.

## Decision

- **A signed file, not a public link.** The proof travels with the document. Checking it reads no
  tenant row, so ADR-012 does not change, and there is no link that can leak or outlive its purpose.
- **JSON Web Signature, ES256** (RFC 7515, RFC 7518): any JOSE library can check it, every browser
  has the algorithm in Web Crypto, and AWS KMS can hold a P-256 key if we later move it there.
- **The server signs only what it has just read** from the database, through a closed list of fields.
  It never signs content sent by a client.
- **One key for this and nothing else,** `ATESTA_DOSSIER_KEY`: 32 random bytes in base64, the P-256
  private value. Its id is the RFC 7638 thumbprint.
- **Rotation:** set a new key and add the old **public** key to `ATESTA_DOSSIER_RETIRED_KEYS`, a JWK
  set. The API refuses to start if a private key is in that list. A key that leaked is left out of
  it: every copy it signed stops verifying, and must be issued again.
- **The check runs in the browser.** The file holds a customer's compliance record, and the reader has
  no contract with Atesta. The page downloads the public keys and sends nothing.

## Not chosen

- **A page behind a secret link:** a new public read policy over most of the schema, and whoever
  holds the link reads everything.
- **A hash printed on the document:** whoever changes the document changes the hash.
- **Ed25519:** simpler, but too recent in browsers to be the only option.
- **A qualified seal and time stamp:** legal weight, but it needs a trust service provider and a cost.

## Consequences

- An authentic copy proves origin and integrity, not truth. The page says so beside the result.
- Atesta does not verify who registers an organization, so a copy proves the name on the account and
  no more.
- Losing the key without keeping its public part makes every earlier copy impossible to check.
- A hosted environment needs the key in Secrets Manager and its reference in `infra/` before it can
  issue copies. Neither is part of this decision's change.
- Format 1 has to be readable for as long as someone may keep a copy.
