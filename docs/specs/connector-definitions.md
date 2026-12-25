# Spec: connector definitions

- Requirement ids: MF-02, FR-02 (docs/prd.md)
- Status: draft
- Issues: #740 (format, engine, first applications), #741 (connecting one from the console),
  #746 (AWS, Azure and GitHub, read by Prowler), #747 (eight more applications)
- Decision record: `docs/adr/0022-connector-definitions.md`

## Problem

A customer's risk is not only in Microsoft 365 and Google Workspace. It is in the code host, the
cloud console, the monitoring tool and the network. Each connector Atesta has today is code: a
sign-in, a verifier, columns and a screen. At that cost the other applications never get checked,
and their controls rest on evidence uploaded by hand.

## Acceptance criteria

Format and engine (#740):

- [x] One YAML file in `catalog/connectors/` is a whole connector. Adding one needs no code,
      migration or screen.
- [x] The scanner sends `GET` only, except the token exchange at a path fixed in the file.
- [x] The host is fixed by the file, or is one label or one choice the file limits. Redirects are
      refused, and a next page is followed only under the same base.
- [x] The credential travels in headers only, and never appears in a log, an error or an output.
- [x] A credential that holds more than the file allows is `over_privileged` and reads nothing.
- [x] A field the vendor did not send leaves the check not evaluated, never passed.
- [x] Every definition names its sources. `scanner/tools/check_definitions.py` compares it with the
      vendor's published description.

Connecting one (#741):

- [x] An owner or administrator finds an application in a searchable list, reads the steps, pastes
      the credential and verifies it.
- [x] The credential goes to the credential store, and no API or worker process can read it back.
      It never reaches the database, a log, an audit event or an answer.
- [x] It can be replaced, and disconnecting deletes it.
- [x] The connection shows what the verification found, what it could not check, and that the
      connector has not been run against a real account while that is so.
- [x] Results reach common controls, so every framework reads them.
- [x] The database refuses a reference to another organization's credential.

Clouds read by Prowler (#746):

- [x] A definition names a cloud the pinned Prowler reads, how the credential reaches it, the checks
      to run and the control each one feeds. Only those run, and each exists in the pinned version.
- [x] Everything the credential holds is listed before Prowler starts. One permission that is not
      expected refuses it, and what cannot be listed is never taken for an absence.
- [x] A finding of another account, or of a check nobody asked for, rejects the whole output.
- [x] No secret reaches the command line or the stored log.

## Out of scope

- Any write to a customer's system (rule 1). A product whose credential can always write has no
  definition, however much it is asked for.
- Sign-in with a vendor's own consent screen (OAuth with a registered Atesta application).
- Running commands, parsing HTML or reading documents. Definitions read JSON settings.

## Design notes

### The file

`atesta_core.connectors.definition` loads it and refuses anything it does not know.

| Part | What it says |
|---|---|
| `key`, `name`, `category`, `version` | Who it is. The version changes when what it asks for or reads changes |
| `sources`, `openapi` | Vendor pages it was written from; the vendor's published description, if any |
| `setup_es`, `setup_en` | The steps to create the read-only credential |
| `account`, `credential` | What the customer types. `account` is stored; `credential` is a secret |
| `base_url`, `auth` | Where the API is and how it signs in: headers, Basic, Digest, or client credentials, whose exchange may be at another fixed host |
| `read_only` | What proves the credential only reads (below) |
| `pin` | The account's own id, so a scan never lands on another account |
| `refusal` | Only for a vendor that says no inside a 200, as Slack does: the field that must be true, where the reason is, and which reasons mean a dead credential or a passing failure. Any other is a denial |
| `requests` | Paths, their rows and their pages |
| `checks` | Which rows count, what passes, the severity, the control and the resource |
| `scan`, `reads` | Instead of `base_url`, `auth`, `read_only`, `pin`, `requests` and `checks`: a cloud read by Prowler (below) |
| `tested` | The date it was run against a real account. Absent: never |

### Proof that a credential only reads

| `proof` | When | What happens |
|---|---|---|
| `scopes` | The vendor answers what the credential holds | Anything outside `required` and `allowed` is refused |
| `role` | The vendor answers its role | Any role but the listed ones is refused |
| `key_type` | The vendor sells a read-only kind but does not answer which one this is | It is accepted, and the connection says so: `credential_kind_not_readable` |

When neither the proof nor `pin` reads anything from the API (Hetzner, Auth0, Tailscale, Zoom), the
first request of the definition is made before the credential is accepted. Without an answer the
verification is `incomplete`, so a wrong key or a wrong account is never shown as connected.

### Clouds

AWS, Azure and GitHub have thousands of calls and an engine that already makes them. Their
definitions say `scan`: the Prowler provider, the environment variables that carry the credential,
the arguments, the hosts its checks connect to, and what the credential must hold. `reads` lists Prowler's checks under the control
they feed, with one sentence for a person per group. A check is stored as `<key>_<Prowler id>`.

`atesta_scanner.verify_cloud` has one reading per cloud:

| Cloud | Credential | Accepted only when |
|---|---|---|
| AWS | An IAM user's access key | The user holds `SecurityAudit` and `ViewOnlyAccess`, both AWS's own, and no other policy, inline policy or group. The root user and roles are refused |
| Azure | An application's secret | Its roles in every subscription it reaches, directly or through a group, are `Reader` and `Security Reader`, and it has no Entra application permission and no directory role in its token |
| GitHub | The private key of the customer's own GitHub App | Every permission is `read`, in the app and in each installation |

GitHub answers how a branch is protected only to an app that may read contents. That permission
would also allow reading the code, and the steps say so. Prowler
asks for `SECURITY.md` and `CODEOWNERS` in every repository and for no other file.

### The credential

The console sends it once, over TLS, in the request that connects or replaces. The API writes it to
the credential store and forgets it: in AWS, Secrets Manager with a role that may create, put and
delete under `atesta/<environment>/connector/`, and may not read. The scanner's role of that
organization reads only `…/connector/<organization>/`. The connection keeps the reference, and a
database check ties the reference to the connection's own organization and id. In development, the
store is a folder outside the repository with files of mode 0600.

Disconnecting deletes the credential first; if the store does not answer, nothing changes and the
person is told. Closing an organization deletes every credential it has left with its data.

If the transaction that creates a connection fails after the key is stored, the key is deleted.

Replacing a key records when (`key_set_at`). A scan that started earlier may have read the old one,
so its verdict changes nothing: the connection waits for a verification of the new key.

One live connection per account: verifying a second one of the same account ends in
`scanning.account_already_connected`. A disconnected or revoked connection leaves its place, and
a revoked one gets it back only if no other holds it (`connections.account_already_connected`).

### Where a run may connect

The hosts come from the definition: `base_url` with every choice of its closed lists, the sign-in
host, and `scan.hosts` for a cloud. `*` stands for one label. `infra/egress/build.py` turns them
into the proxy's allowlist and the DNS firewall's, so after adding a definition, run it:

```bash
uv run python infra/egress/build.py
```

AWS's hosts were recorded by running Prowler's 45 checks against a simulated account. Azure's
include `*.vault.azure.net`: without it Prowler drops the whole vault from its results.

### Logos

Every service shows its owner's official logo, unmodified, in the console only: it names the service
and claims no partnership, and an owner's request to take one down is met (owner decision,
2026-12-25, #767). It never appears on the public site.

- **In this repository:** the six logos whose owners offer them publicly with terms that allow it, or
  with none written. Files, source and terms are in `THIRD_PARTY_NOTICES.md`.
- **Outside it:** the repository is public and does not redistribute the rest. Their files go in
  `apps/web/public/connector-logos/local/`, which git ignores, before the web app is built:
  `<key>.svg` or `<key>.png`, and `<key>-dark.*` for dark backgrounds. The deployment that builds the
  app has to put them there.
- **Missing file:** the service shows one neutral icon. The build lists the files it has, so nothing
  asks for one that is not there, and a build without the folder is a valid build.

### Results

A run writes `atesta.ocsf.json` with the fields `atesta_core.ocsf` reads, engine `atesta` and the
definition's version. Each check names one common control, so the control catalog gains the checks
without a list to maintain by hand. The control rules do not change: any failure fails it, and a
check without an answer leaves it without a result.

## Limits

- **Nothing of this has run in AWS.** The roles, the egress allowlist and the settings are written
  (#743) and not applied. A customer's keys can be read only once the owner adds `application` to
  that organization in `scan_organizations` (`docs/runbooks/deploy.md`, section 10).
- **No definition has been run against a real account.** They were written from the vendors'
  documentation and compared with their published descriptions. The console says so on each one.
- PostHog does not list `/api/personal_api_keys/@current/` in its description; the definition follows
  its published source code. Slack's and Zoom's were checked by hand against their reference pages.
- For the clouds, the real Prowler was run with invented credentials: it accepts the command and
  stops at the sign-in. What it finds in a real account is unproven.
- AWS: a resource's own policy may give the user something its policies do not. The connection says
  so (`resource_policies_not_readable`).
- Azure: the list of assignments is asked for with `assignedTo()`. Whether it always includes a role
  given above the subscription, in a management group, is a candidate until a real account shows it.
- Azure: Microsoft documents `wids`, the claim that names directory roles, without saying that an
  application's token always carries it. Atesta refuses any role it finds there; that every role
  appears is a candidate until a real account shows it (`directory_roles_not_readable`).
- A cloud's checks with no result stay not evaluated and the results page does not name them as
  silent: a service the customer does not use has none either. They never count as a pass.
- SendGrid adds `2fa_required` and `sender_verification_eligible` to every key. That comes from the
  source of a public client, not from SendGrid's documentation.
- A `key_type` connector depends on the customer creating the right kind of key.
- A list longer than the page limit ends the attempt instead of scoring half of it.

## Test plan

- Unit: every definition loads, passes with a good answer, fails with a bad one, and stays not
  evaluated without the field; every refusal of the loader; retries, pages, redirects, hosts.
- Clouds: each verifier against synthetic answers (botocore's own stubs for AWS), and a run with a
  fake Prowler; `scanner/golden.sh` compares the expected lists with the built image.
- Database: the reference checks, row security, the first verification and the ingest.
- HTTP: roles, unknown application, malformed values, the credential absent from every answer.
- Web: search, steps, form, limits and the not-tested notice, in both languages.
- By hand: `check_definitions` when a definition changes.
