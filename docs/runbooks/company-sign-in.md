# Runbook: turn on sign-in with Microsoft and Google

The owner's steps before `docs/specs/company-sign-in.md` works in an environment (issue #583). No
agent can take them. Nothing here has been tried against the real services: every step is a
**candidate** until the first sign-in works. Facts and sources are in the spec.

No secret goes into a chat, an issue, a pull request, the repository or a screenshot.

## Microsoft

It reuses the "Grulla Sign-in" registration and its certificate
(`m365-test-tenant.md`). In that registration:

1. **Authentication, Web:** add the redirect URI `https://<console host>/auth/callback/microsoft`.
2. **Token configuration, optional claims, ID token:** add `email`, `amr` and `xms_edov`. Without
   them every sign-in is refused, as "no second factor" or "unverified email".
3. **API permissions:** `openid`, `profile` and `email`, delegated. Nothing else is needed.
4. In the API's environment set `ATESTA_SIGNIN_MICROSOFT=1`, beside the
   `ATESTA_M365_SIGNIN_CLIENT_ID` and `ATESTA_M365_SIGNIN_CERTIFICATE` it already reads.

## Google

1. In a Google Cloud project of Grulla's own, configure the consent screen: external, scopes
   `openid` and `email`, the console's domain and the privacy page.
2. Create an OAuth client of type "Web application" with the redirect URI
   `https://<console host>/auth/callback/google`.
3. Publish the app and pass Google's verification. Then turn on "Authentication strength claims" in
   the client's advanced settings. Without it Google sends no `amr`, and every sign-in is refused.
4. Store the client secret in the environment's secrets and set `ATESTA_SIGNIN_GOOGLE_CLIENT_ID` and
   `ATESTA_SIGNIN_GOOGLE_CLIENT_SECRET`.

## Check

1. `GET /auth/providers` says `true` for each provider that is on.
2. Sign in with an account that has a second factor: it works.
3. Sign in with one that has none: the page explains that a second factor is required.
4. Sign out, then load a page of the console: it asks to sign in.

To turn a provider off, remove its settings and restart the API. Its open sessions end at once.

Before that, look for organizations that let in only Microsoft or Google accounts. Their people
cannot enter with an email and a password, so turning off the provider they use shuts them out:

```sql
SELECT id, company_sign_in_since FROM organizations WHERE company_sign_in_since IS NOT NULL;
```

Tell their owners first. An owner turns the requirement off in Settings while they can still sign
in. Nothing turns it off by itself, and with their provider gone nobody can.

If an organization is already shut, the way back is to restore the provider. Never clear the column
because somebody asks: whoever writes from an old account is exactly who the owner left out.
