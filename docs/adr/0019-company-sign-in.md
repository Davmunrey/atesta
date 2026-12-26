# ADR-019: Atesta signs people in with Microsoft and Google itself, beside Cognito

- Status: proposed (2026-12-24). Issue #583, spec `docs/specs/company-sign-in.md`.

## Context

Cognito signs people in with email, password and mandatory TOTP (identity-auth spec). Customers want
to use their Microsoft 365 or Google Workspace account. Cognito can federate with both, but:

- **Second factor.** For federated users Cognito "delegates all authentication processes to the IdP
  and doesn't offer them additional authentication factors"
  ([MFA](https://docs.aws.amazon.com/cognito/latest/developerguide/user-pool-settings-mfa.html)).
  Atesta would have to read the provider's own proof through Cognito's attribute mapping.
- **Many tenants.** Cognito wants one fixed issuer per provider. Microsoft's multi-tenant endpoint
  returns each tenant's own, so every customer would need its own Cognito provider, app registration
  and `tofu apply`. This rests on user reports, not on an AWS statement (candidate).
- **Cost.** OIDC-federated users are free up to 50 a month, against 10,000 for direct ones.

Atesta already validates Microsoft ID tokens itself, to connect Microsoft 365.

## Decision

- The API is an OIDC client of Microsoft (multi-tenant, work accounts) and Google, next to Cognito.
  Cognito stays for email and password.
- The mandatory second factor is kept by requiring `mfa` in the ID token's `amr`.
- The provider's immutable identifiers are the key. Email never identifies or joins accounts: a
  tenant administrator can set it at will.
- No provider token is kept. The sealed cookie is the session, 12 hours at most, with a server-side
  end at sign-out.
- The Microsoft protocol code moves to `platform/entra.py`, shared by `connections` and `identity`.

## Consequences

- One Microsoft app and one Google app serve every customer, with nothing to set up per customer.
- Atesta owns more authentication code, so its refusals are tested one by one.
- A company without a second factor in Microsoft or Google cannot use this and is told why. For
  Google, `amr` needs a verified app and may still be absent.
- Removing an employee in Microsoft or Google takes up to 12 hours to end an open session.
- Microsoft and Google learn that a person signs in to Atesta. Both process it for the customer's
  own account, outside ADR-007's EU rule for what Atesta stores; the privacy notice must name them.
- An organization can require it (#846): accounts with email and password then stay out of it, by
  the same subject that identifies them. It depends on the providers more: with both off, nobody
  enters that organization.
