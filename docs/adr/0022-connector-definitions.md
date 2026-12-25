# ADR-022: Connectors are data, and the API can write a credential it cannot read

- Status: proposed (2026-12-25)
- Issues: #740, #741, #746. Spec: `docs/specs/connector-definitions.md`.

## Context

Microsoft 365 and Google Workspace are code, with one sign-in and one verifier each. Prowler covers
clouds, not the business applications a customer uses. Most of those offer a JSON API and a key the
customer creates. Until now Atesta has held no customer key: Microsoft consents to a platform
application, and the owner provisions Google's by hand.

## Decision

- **A connector is a data file** that one engine in the scanner container runs. The file cannot
  express a write: the engine only sends `GET`, plus one token exchange at a fixed path.
- **Read-only is proven, or its limit is stated.** The vendor's own answer about the credential
  decides where there is one. Where the vendor only offers a read-only kind, the connection says it
  could not be checked. Where no read-only credential exists, there is no connector (rule 1).
- **The API writes the credential and cannot read it.** It may create, replace and delete under the
  connector prefix of the credential store. Only the scan role of that organization reads it.
- **The database knows the shape of a provider's name, not the list.** The application checks the
  name against the definitions it ships, so a new connector needs no migration.
- **A check names its control in the definition.** Frameworks keep mapping controls (ADR-011).

## Not chosen

- **One module of code per application:** each would need its own review for writes, and the cost
  is the reason there were two.
- **Encrypting the credential in the database:** the API would hold the key that opens it.
- **An integration broker:** another processor holding every customer's keys.
- **Prowler custom checks:** its providers are code, and it has none for most of these products.

## Consequences

- The API process handles a customer secret for the length of one request. Request bodies are
  never logged, and validation errors do not repeat what was sent.
- In AWS, the API's role gains create, put and delete on one prefix, each organization gains one
  scan role, and the egress proxy admits each vendor's host. None of it is written yet (#743):
  until then `ATESTA_CREDENTIAL_STORE` stays unset there and the console offers no key.
- Quality depends on the definitions. Each states its sources and whether it has met a real account.
