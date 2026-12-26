# Spec: what a launch checklist found missing

- Issues: #773 (alarms), #784 (check from outside, answer times), #785 (terms), #772 (broken pages), #774 (restore), #775 (slow network), #776
  (structured data), #777 (cookies page), #801 (share image). Deleting an account (#778) has its own spec,
  [account-deletion](account-deletion.md).
- Requirement ids: NFR-06, NFR-08, NFR-11 (docs/prd.md)
- Status: built. The alarms below are the AWS option's (ADR-007); production on OVHcloud has its own
  (`eu-hosting.md`). Nothing is applied in either.

## Problem

The owner compared Grulla with a public pre-launch checklist (2026-12-25). Most points were met or
do not apply: there is no generative model, so no evaluations, token limits or model fallback, and
no analytics, so no consent banner. The points below were missing.

## Acceptance criteria

**A page that breaks (#772)**
- [x] A page that throws while rendering shows our own message, *Try again* and a way back. In the
  console and the portal the menu stays. When the root layout breaks, a plain page in the same style.
- [x] A signed-in person's browser sends one `POST /api/v1/page-faults` per route and page load with the
  kind of error (its class name) and the route without identifiers or query. The
  API answers 204 and writes one log line, `{"event": "page.fault", ...}`, with nothing about who sent it.
- [x] The error's message is never sent: it can quote what a person typed. The API refuses any field
  or shape outside the list.
- [x] At most 20 reports a minute are logged per server process; the rest are answered and dropped.
- [x] Public pages and the operator portal show the message and report nothing: the first have no
  session, and the second is a separate API whose users can tell the team.

**Alarms (#773)**
- [x] Customer API (five 5xx in 5 minutes, or no healthy task), database storage under 2 GB, any
  message in the dead-letter queue. The deploy runbook says what to do with each.

**From outside, and answer times (#784)**
- [x] In prod, Route 53 asks `GET /api/v1/status` every 30 seconds from several regions, through
  CloudFront to the database, and emails when it fails and when it is back.
- [x] An alarm when the p95 at the load balancer passes 1.5 s for 15 minutes (NFR-07), and one
  dashboard: answer times, requests, failures, database.

**Terms of service (#785)**
- [x] `/terms`, a draft like the other legal pages, linked beside them. It states what the product does today; what
  the owner or a lawyer decides stays `[PENDING]`.

**Restore (#774)**
- [x] `python -m atesta_api.ops.restore_check` checks a restored database before any service uses it:
  the migration version this code expects, every table, policy and grant (`platform.schema_check`),
  and that the three roles exist and none bypasses row-level security. It prints counts and the time
  of the last audit event, and exits non-zero on any problem.
- [x] A test dumps a database with two organizations, restores it into an empty one and runs that
  check, compares every table's row count, and reads as one organization. A restored copy with a
  policy missing fails the check.

**Slow network (#775)**
- [x] A browser test at a slow connection's speed: the console says that it is loading, then opens.
- [x] Offline, a save fails and says that Grulla could not be reached. It is not held in silence and sent later.
- [x] A save that got no answer is not said to be lost: the message asks to check before repeating it.
- [x] Offline, a page being opened says that there is no connection, and loads when it is back. A page already open
  stays, with what is half typed in it.
- [x] A save during a cut says so, keeps what was typed, and works when pressed again.

**Structured data (#776)**
- [x] The home page carries JSON-LD (`Organization`, `WebSite`, `SoftwareApplication`) made from the
  texts the page shows. No price, rating, review or customer.

**Image of a shared link (#801)**
- [x] Every public page names one 1200 x 630 image, with its size and a text alternative, for Open Graph and X. It
  holds the mark, the name and the home's headline. `apps/web/scripts/share-image.ts` draws it.

**Cookies page (#777)**
- [x] It names every cookie and storage key of the web app, and a test finds any new one it leaves out.

## Out of scope

- **An image for shared links.** It carries the logo, so it goes with the brand's next change.
- **A general request limit.** It belongs to the security review.
- **A third-party error tracker.** It would be one more processor of customer data for what one log
  line answers today.

## Design notes

- The check from outside lives in us-east-1, the only region with Route 53 metrics. ADR-007 keeps
  customer data in the EU, and this has none: a public route that names nobody, and an alarm's name.
- The fault route needs a session, so nobody outside can write to the log, and carries no tenant.
- JSON-LD is data, not a script the browser runs, so `script-src` does not apply to it and no hash is
  added.

## Test plan

Unit (messages, the report's content, the inventory), Postgres (the route, the restore), `infra/tests` (alarms) and browser (a page that breaks, a slow and an interrupted network).
