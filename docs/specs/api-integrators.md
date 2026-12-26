# Spec: the API for integrators (more scopes, webhooks, versioning)

- Issues: #579 (scopes), #580 (webhooks), #581 (versioning), #582 (consultancies).
  Extends `api-keys-v2.md` and `public-api-docs.md`. Decision records: ADR-018 and ADR-012
  amendment 13, both accepted.
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one). Part D (#582) was an assessment then; it was
  built on 2026-12-26, with the recommendation it gave. The owner had said "Adelante con todo, tú siempre decides".

## Problem

A key opens 14 operations. It cannot read recorded evidence, periodic records, reports, scan
results or the activity log. An integration learns of a change only by polling. Nothing says what
may change in `/api/v1`, or stops a change that breaks an integration.

## Part A. Scopes (#579)

- [ ] **Five new read scopes.** Each opens one kind of data:

  | Scope | Opens (all `GET`, prefix `/api/v1`) |
  | --- | --- |
  | `evidence:read` | `/controls/{control_key}/evidence/pages/{page}`: statements and file metadata, 50 a page |
  | `routines:read` | `/access-reviews`, `/access-reviews/{review_id}`, `/policies`, `/training-campaigns` |
  | `reports:read` | `/reports/monthly/{month}`, `/frameworks/{framework_key}/applicability`, `/frameworks/{framework_key}/maturity`, `/frameworks/{framework_key}/history` |
  | `scans:read` | `/scans`, `/scans/{scan_id}`, `/scans/{scan_id}/findings/pages/{page}` |
  | `activity:read` | `/activity`, `/activity/after/{event_id}`, `/activity/before/{event_id}` |

- [ ] **No key grows:** a key created before keeps its scopes. New data gets a new scope and never
  joins an old one.
- [ ] **Same answers as the app,** through the same functions, and the plan still decides
  frameworks.
- [ ] **Less than the app where people are named:** a training campaign gives counts, not the
  names and emails of who confirmed it. An access review does list its accounts, because removing
  them is what the integration is for; the scope's text says so.
- [ ] **Reading a report or a statement of applicability** emits the app's audit event, naming the
  key.
- [ ] **Activity can be followed without gaps.** `/activity/after/{event_id}` returns up to 100
  events, oldest first, and holds back events less than 30 seconds old: an event takes the time its
  transaction began, so a slower one can still appear before a newer one.

**What stays with a person.** No scope opens it, and a test classifies every organization route as
one or the other, so a route added later must be decided:

- deciding: assessing a measure, confirming or rejecting a proposal, approving a policy, deciding
  or closing an access review, closing a campaign, reviewing a control, setting the scope,
  confirming what it excludes, choosing a framework or its audit date;
- the auditor's questions and their answers;
- access: members, invitations, roles, keys, agents, webhooks;
- customer systems: connections, and starting or verifying a scan (owner decision, 2026-11-23);
- whole copies: the organization export, the dossier, evidence files;
- the organization itself: closure, language, billing, a person's notification choices.

## Part B. Webhooks (#580)

**Registering an address** (owners and admins, in the app)
- [ ] An HTTPS address on port 443, by name, without user information or fragment; a description
  and at least one event. At most 5 addresses per organization.
- [ ] The signing secret (`whsec_…`) is shown once. Atesta stores no secret: it derives it from
  `ATESTA_WEBHOOK_KEY`, the address's id and a version number.
- [ ] **Rotation:** a new secret, shown once. For 24 hours each notice carries both signatures.
- [ ] **Off** while `ATESTA_WEBHOOK_KEY` is not set: the app offers nothing and nothing is queued.

**What is sent**
- [ ] `POST` with a JSON body, signed as Standard Webhooks
  (<https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md>,
  read 2026-12-24): headers `webhook-id`, `webhook-timestamp` and `webhook-signature`
  (`v1,` and the base64 HMAC-SHA256 of `id.timestamp.body`).
- [ ] **A link** (#754): `data.url` is the page of Grulla where a person reads the detail, after
  signing in. It holds the same ids and nothing else.
- [ ] **Jira** (#754): creating an issue there would be a write, which rule 1 forbids asking for. The
  customer publishes an incoming webhook in Jira Automation, and their own rule creates the issue
  from the notice. The public documentation has the steps. Atlassian accepts the trigger's secret
  as the last part of the address ("Configure the incoming webhook trigger", read 2026-12-25), so
  Grulla sends no header of its own for it. Not tried yet against a real Jira.
- [ ] **Ids only:** `{"type", "timestamp", "data": {"object", "id", "organization_id", "url"}}`. Never a
  title, a name, an email or any customer text. The receiver reads the detail with its key, so
  scopes still decide what it sees.
- [ ] **A closed list of events,** separate from the audit codes, which may change:
  `incident.created`, `incident.updated`, `incident.closed`, `measure.assessed`,
  `measure.assigned`, `proposal.created`, `proposal.decided`, `evidence.recorded`,
  `evidence.malware_found`, `control.reviewed`, `policy.approved`, `access_review.created`,
  `access_review.closed`, `training.created`, `training.closed`, `scan.finished`, `scan.failed`,
  `connection.problem`, `corrective_action.created`, `corrective_action.closed`. `webhook.test` is sent only by the test button.
- [ ] **Queued with the change:** in the transaction that records the audit event. A change rolled
  back queues nothing, and a change committed is never lost.

**Delivery**
- [ ] Any 2xx is success. A redirect is a failure and is not followed. The answer's body is never
  read or stored; only its status code is.
- [ ] 10 seconds in all, DNS lookup apart. Retries after 1 min, 5 min, 30 min, 2 h, 5 h, 10 h, 14 h
  and 20 h, each up to 10 % later: 9 attempts in a little over two days.
- [ ] **At least once, in no fixed order.** A repeated notice keeps its `webhook-id`.
- [ ] **Never an internal address:** the name is resolved for each attempt and refused if any
  answer is not a public address; the connection goes to the address that was checked, and TLS is
  verified against the name.
- [ ] **Below everything else in the queue:** a flood of notices never delays a scan or an
  incident-deadline email.
- [ ] **Pausing:** an address is paused when it answers 410, or when a notice runs out of
  attempts and nothing has succeeded for 48 hours. Owners and admins get an email. A person turns
  it back on. Notices still pending for a paused, removed or suspended destination are cancelled.
- [ ] **Log:** the last 50 deliveries of each address: event, time, state, attempts, status code or
  reason. A finished one can be sent again.
- [ ] **Audit:** created, removed, resumed, secret rotated, paused. The metadata names the host,
  never the full address, whose path can be a secret.

## Part C. Versioning (#581)

- [ ] **Policy, on `/docs/api`:**
  - The version is in the path. Within `v1`, Atesta only adds: routes, optional request fields,
    response fields, event types, error codes, and values in a response field. Clients must ignore
    what they do not know.
  - Breaking: removing or renaming a route, field or event; changing a type; making a field
    required; accepting fewer values; asking for another scope.
  - A breaking change ships as a new version or a new route. The old one keeps working at least
    12 months after it is announced, except where security or the law leaves no choice.
  - A retired route says so in each answer with `Deprecation` (RFC 9745) and `Sunset` (RFC 8594).
    None is retired today, so the code that sends them comes with the first one.
- [ ] **Published contract:** `/openapi/grulla-v1.json` holds the key routes and only the schemas
  they use, as OpenAPI 3.1. A client can be generated from it, so Atesta ships no SDK for now.
- [ ] **Guard:** the contract test compares the code with that file and names each breaking change.
  Regenerating refuses to write one. Limit: it does not stop somebody editing the file by hand; the
  file's diff is what the reviewer reads.

## Part D. Consultancies (#582): one token per client, made in one step

| | One key per client (today) | One key for several clients |
| --- | --- | --- |
| A leaked key exposes | one client | every client |
| Client removes the consultancy | revokes its own key | must be cut out of somebody else's key |
| Usage log and audit | each client sees its own | shared, or split per client |
| Change to the isolation model | none | ADR-012 and ADR-016 say one organization per key |
| Work for a consultancy with 20 clients | 20 keys | 1 key |

**Decision:** one key per client, and the work is removed instead: the same settings make a key in
several organizations in one step, from the portfolio. It gives consultancies the convenience
without widening what one leak exposes, and needs no amendment.

- [x] Whoever administers more than one organization opens "API tokens for your clients" from the
  portfolio, writes the settings once and picks the clients. Suspended organizations, and those that
  do not let this person in, are not offered.
- [x] **One request per client,** the same one that Integrations makes, in that client's own tenant
  context (ADR-012). Each client has its own secret, audit event, usage log and way to revoke it. No
  endpoint is new, and none accepts several organizations.
- [x] The page says for which clients it failed and why, and leaves those selected to try again. The
  keys already made stay on the page. A double press makes one key per client.
- [x] **Shown once.** The list can be copied or saved as a CSV file, which the browser writes: the
  secrets are never sent back or stored by the console. A client's name is never read as a formula.
  Leaving the page before either asks first, also with the Back button.
- [x] A client that gave no answer is not offered again as failed: its token may exist, so the page links to its
  Integrations to look first.
- Limits: it does not revoke or renew several keys at once, and every key acts for the person who
  made it, so it stops if that person stops administering the client.

## Out of scope

- Idempotency keys for writes other than evidence, which has `external_id`.
- A hosted sandbox: it needs the environment to exist. A trial organization serves meanwhile.
- MCP tools for the new reads.
- Suppliers and corrective actions (#560, #567) by key. They came after this spec; each needs its
  own read scope.
- Deleting old deliveries: they hold ids and times only, as `notification_deliveries` does.

## Before it is turned on in AWS

- `ATESTA_WEBHOOK_KEY`, 32 random bytes in base64, in Secrets Manager for the API and the worker.
- The DNS firewall of #458 logs names outside its list today. In `BLOCK` it would stop every
  webhook, since customers choose the names. Before that switch, webhooks need a sender of their
  own outside the application network. ADR-018 records it.

## Test plan

- **Postgres:** each new route needs its scope, returns nothing of another organization and is in
  the usage log; old keys are unchanged; the page and cursor limits; the person-only list.
- **Webhooks, Postgres:** queued with the change and not after a rollback; ids only; only chosen
  events; tenancy; roles; retry schedule, pause, 410, cancel, resend, rotation with two
  signatures; the email.
- **Webhooks, unit:** the specification's signature; refused addresses (private, loopback,
  link-local, mapped, NAT64); a real TLS server for success, redirect, slow answer and wrong
  certificate.
- **Contract:** each kind of breaking change is named; additions pass; the file is fresh.
- **Web:** every scope, event and operation has ES and EN text; the panel's states; 1280 and 375
  pixels, light and dark.
