# Spec: Sign in with Microsoft and Google

- Requirement ids: FR-22 (brought forward from v2), FR-01, NFR-03, NFR-10
- Issues: #583 and #846 (an organization that requires it). Builds on `identity-auth.md` and `web-shell.md`.
- ADRs: ADR-019 (proposed), ADR-007, ADR-012
- Status: built, never tried against the real Microsoft or Google (the owner's steps are in the
  runbook). Off by default: nothing here runs until a provider is configured.

## Problem

Customers already sign in to Microsoft 365 or Google Workspace every day. Atesta asks them for one
more password and one more authenticator entry, their administrators cannot apply their own sign-in
rules to it, and removing an employee there does nothing here.

## Acceptance criteria

**Second factor**
- [x] Stays mandatory (identity-auth spec). A sign-in is accepted only when the ID token's `amr`
      contains `mfa`. A missing `amr` counts as no second factor.

**Identity**
- [x] The stored subject is `microsoft:<tid>:<oid>` or `google:<sub>`. Cognito subjects are bare
      UUIDs, so the three never collide. The email is contact data and never the key.
- [x] The email must be vouched for by the provider, otherwise the sign-in is refused:
      Microsoft, `xms_edov` true; Google, `email_verified` true and either `hd` present or a
      `@gmail.com` address.
- [x] Two sign-in methods with the same email are two accounts. Atesta never joins them. The screen
      a person without organizations sees names the account and the method they used, where there is more than one method.
- [x] Personal Microsoft accounts are refused.
- [x] The members list and the question before removing someone say who uses Microsoft or Google.

**Tokens and session**
- [x] ID tokens: RS256 by the provider's published keys, exact audience, expiry, nonce, exact
      issuer. For Microsoft, the issuer is that of the token's own `tid`, and the signing key's own
      `issuer` must match it too.
- [x] Authorization Code with PKCE S256, `state` and `nonce`, one redirect URI per provider. A
      sign-in started with one provider cannot finish at another's callback.
- [x] Scopes: `openid profile email` (Microsoft), `openid email` (Google). No offline access, and no
      token from either is stored.
- [x] The session is the sealed cookie with the subject and the start time. It ends 12 hours after
      sign-in, and is never extended.
- [x] Sign-out ends, on the server, every Microsoft or Google session of that person that started
      before it. A copied cookie stops working. It then passes through Cognito, whose own cookie may
      remain from an earlier email session.
- [x] A sign-in that replaces another session in the same browser ends the replaced one too.
- [x] Turning a provider off ends its sessions.

**Routes**

| Route | Effect |
|---|---|
| `GET /auth/providers` | `{"microsoft": bool, "google": bool}`, public |
| `GET /auth/login` | No provider configured: Cognito, as today. Otherwise the sign-in page `/signin` |
| `GET /auth/login?via=email` | Cognito |
| `GET /auth/login?via=microsoft` or `google` | That provider; 404 `auth.unknown_provider` when off |
| `GET /auth/callback/microsoft`, `/google` | Ends the sign-in; every refusal goes to `/signin?error=<code>` |

- [x] Refusals: `cancelled`, `mfa_required`, `email_unverified`, `work_account_required`,
      `unavailable` and `failed`. The provider's own error text is never shown or logged.
- [x] `return_to` keeps its open-redirect check and survives a refusal.
- [x] `GET /api/v1/me` adds `sign_in`: `email`, `microsoft` or `google`.

**Web**
- [x] `/signin`: one button per configured provider and one for email and password. Each refusal
      says what happened and what to do. ES and EN. Not indexed.

**Operations**
- [x] Microsoft reuses the "Atesta Sign-in" app and its certificate, never a client secret (#363),
      behind its own switch, `ATESTA_SIGNIN_MICROSOFT=1`. The switch without the app's settings stops the API from
      starting.
- [x] Google needs `ATESTA_SIGNIN_GOOGLE_CLIENT_ID` and `ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET`; one
      without the other stops the API from starting. Google offers web clients only a secret.
- [x] `accounts.google.com` is opened by the browser. The API calls `oauth2.googleapis.com` and
      `www.googleapis.com` (keys); the second is new in the DNS allowlist.
- [x] The owner's steps in each provider are in `docs/runbooks/company-sign-in.md`.
- [x] A stand-in for both providers runs locally. Its address is accepted only in local, dev or
      test environments.

**An organization that requires it (#846)**

An owner can let in only who signs in with Microsoft or Google. It is a setting of the
organization, in every plan. A company's own rules (from where, with which second factor, and an
account that is closed) then apply to its accounts here too.

It does not say which accounts: a personal Google account and any other company's pass. Who belongs
is decided by the invitations and the members list, and the panel says so.

| Route | Effect |
|---|---|
| `PUT /orgs/{org_id}/company-sign-in` `{company_sign_in_only}` | Owner only. 409 `identity.company_sign_in_first` when whoever turns it on signed in with an email and a password |
| `GET /me` | Each membership adds `company_sign_in_only` |
| `POST /invitations/link` | Adds `company_sign_in_only`, so the page says it before the sign-in |

- [x] An account with email and password gets 403 `identity.company_sign_in_required` from every
      route of the organization, whatever its role: external auditors have no exception. Its other
      organizations stay open to it, and who does not belong still gets 404.
- [x] It acts on the next request. Nobody's session has to end first.
- [x] That person can still leave the organization and delete their account, and an owner can still
      remove them and hand over their work.
- [x] Somebody can always enter: only owners with a company account count for the rule of the last
      owner, and only one of them can turn it on.
- [x] An owner can change it while the organization is read-only (paused, or after the trial).
      With both providers off no owner can enter to change it: it fails closed (runbook).
- [x] API keys and agent grants of a person who is left out stop, show as stopped, and work again
      if the setting is turned off. Slack and Teams refuse that person and say why.
- [x] An invitation cannot be accepted, nor seen without its link, from an account with email and
      password.
- [x] An invitation sent before by someone who is now left out stays valid for a company account:
      an owner can invite everybody first and turn it on after. The open ones are in Invitations.
- [x] Before turning it on, the panel names who would be left out. In place of the organization,
      those people see why, with a button to sign out and one to leave.
- [x] Turning it on and off is audited: `organization.company_sign_in_required` and
      `organization.company_sign_in_optional`.
- [x] Nobody who is left out gets a notice with the organization's content, by email or in their own
      chat, not even the critical ones. Owners, and administrators for some, still get the service's
      own: closure, suspension and the like.
- [x] Links without an account (evidence, training, questionnaires, reports, the trust page) do not
      change.

## Out of scope

- SAML, other OIDC providers, SCIM.
- An organization that admits only one Microsoft tenant or one domain. The members list decides
  who belongs; the tenant does not.
- Joining an existing email account with a Microsoft or Google one. Until then: sign out and use
  the first method, or invite the same address and accept with the new one.
- Agents that sign in through the hosted MCP server's OAuth: that server trusts Cognito only. API
  keys work for everybody. Authorizing an agent from a Microsoft or Google account is refused with
  `identity.agent_email_only`.
- Staff sign-in to the operator portal.
- The OpenTofu variables and secrets that turn a provider on in AWS: they come with the first
  hosted environment.

## Design notes

**Why not Cognito federation:** ADR-019.

**Removing someone.** The administrator removes them in Atesta, which acts at once. Removing them
only in Microsoft or Google stops the next sign-in, so a session already open lasts 12 hours at
most. The page that explains this must say so.

**Invitations.** No provider token is kept, so the address an invitation is checked against is the
one vouched for at sign-in, 12 hours old at most. An address that changed hands within that time
would still match; the invitation's secret link is needed as well.

**Data model.** `users.sessions_ended_at` (nullable timestamp). `users` is global identity
(ADR-012) and its self-update policy already covers it. `users.cognito_sub` keeps its name and now
holds any provider's subject.

**Requiring it.** `organizations.company_sign_in_since` (nullable timestamp). The method is read
from the subject (`users.cognito_sub`), never from the session, so one check at the membership
covers a browser, a key, an agent and a chat. The grant on the column comes from the frozen helper
`organizations_v2`. `shut_out` in `company_sign_in.py` is that rule, and
the only place that has it. It fails closed: if the environment stops offering both providers, the
organizations that require one stay shut until a provider is back (runbook).

**Sign-out and a database failure.** The browser's cookies are always cleared; the server-side end
is then best effort and logged by error type, as with Cognito.

## Facts checked (2026-12-24, official pages)

- Microsoft, [optional claims](https://learn.microsoft.com/en-us/entra/identity-platform/optional-claims-reference):
  `mfa` in `amr` is "emitted only when the user has completed MFA"; `email` "isn't guaranteed to be
  correct"; `xms_edov` says whether the email's domain owner was verified. All three are optional
  claims that the app registration must request.
- Microsoft, [access tokens](https://learn.microsoft.com/en-us/entra/identity-platform/access-tokens):
  issuer and signing key issuer rules for multi-tenant apps.
- Google, [verify the ID token](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token):
  key on `sub`; when Google is authoritative for an email.
- Google, [security bundle](https://developers.google.com/identity/siwg/security-bundle): `amr` needs
  a published and verified app with "Authentication strength claims" on, and may be absent.

## Test plan

| Area | Cases |
|---|---|
| ID tokens (unit) | wrong signature, key, key issuer, audience, issuer, tenant, nonce, expiry; no `mfa`; unverified email; personal account |
| Routes (real Postgres) | each provider signs in; each refusal; provider mix-up; open redirect; 12-hour end; sign-out ends a copied cookie; provider turned off; same email twice gives two accounts; invitation accepted |
| An organization that requires it (real Postgres) | who can turn it on; every organization route refuses; leaving; last owner; keys stop and come back; invitations by both ways; chat |
| Logs | no code, token, cookie or email |
| Web | unit for the page; e2e with the stand-in at 1280 and 375 pixels, dark mode, axe |
| Not covered here | the real Microsoft and Google services: needs the registered apps |
