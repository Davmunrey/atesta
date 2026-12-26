# ADR-023: Connectors are data, and the API can write a credential it cannot read

- Status: accepted (2026-12-25)
- Issues: #740, #741, #746, #747. Spec: `docs/specs/connector-definitions.md`.

## Context

Microsoft 365 and Google Workspace are code, with one sign-in and one verifier each. Prowler covers
clouds, not the business applications a customer uses. Most of those offer a JSON API and a key the
customer creates. Until now Grulla has held no customer key: Microsoft consents to a platform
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
  scan role, and the egress proxy admits each vendor's host. The code is written (#743)
  and the owner applies it.
- On our own servers (ADR-022) the store is a bucket that holds keys sealed for the scan launcher
  (#832). The API seals with a public key and cannot open; the private one is on the scan server only.
- Quality depends on the definitions. Each states its sources and whether it has met a real account.
- Some vendors give each customer a host of its own (`*.auth0.com`, `*.vault.azure.net`,
  `*.s3.amazonaws.com`), so the shared egress proxy admits the family and not one customer's
  address. The scanner only builds the address stored with the connection. The proxy does not
  repeat that check: it holds no list of connections. Accepted for now; a proxy that takes the
  one address of each scan is the way to narrow it. On our own servers each scan has a proxy with the
  hosts of its own application only, still by family.
