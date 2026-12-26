# Spec: guides to upload evidence by hand

- Issue: #766. Builds on `evidence-file-uploads.md` and on the "Candidates left out" of
  `connector-definitions.md`.
- Decision: the owner, 2026-12-25: "Solo lectura y pruebas subidas a mano". Rule 1 stays: a service
  without a key that can only read is never connected.
- Status: built (2026-12-26)

## Problem

Some services offer no key that Grulla can check is read-only, so Grulla does not connect to them.
Someone who uses one found nothing under its name, and had to work out alone what to show an
auditor, where to get it and when to renew it.

## Acceptance criteria

**Finding it**
- [x] The search of "Add a connection" also finds these services, each marked "Evidence uploaded by
  hand". Choosing one never asks for a key.
- [x] A member, who cannot add connections, gets "Upload evidence by hand" with these services only.
- [x] They are never counted or described as connections, in the console or on the public site.

**What it says**
- [x] Each document says, step by step, what to export or capture, the control it supports, how often
  to renew it, and the plan or role the vendor asks for.
- [x] The steps come from the vendor's own documentation, with its link and the day it was read.
- [x] It asks for no more than the steps need, and says that a list of people is personal data.

**What is uploaded**
- [x] It is ordinary evidence of that control: same limits, malware scan, history and audit event.
  The event also names the guide.
- [x] It never sets a check or a control to pass (ADR-005). A guide may only name a control that a
  person decides, and a test checks it.
- [x] A guide that does not exist, or of another control, is refused (422) and stores nothing.

**Renewal**
- [x] The day to upload it again is the day it was uploaded plus the months of the guide, computed by
  the server.
- [x] "Connections" lists what was uploaded this way, apart from the connections: when, and when again.
- [x] It falls due in "Now", the plan and the daily summary, for whoever uploaded it last.
- [x] A file blocked for possible malware does not count: the last good file keeps its date and, with
  none, it is due at once in "Now" and the plan. The daily summary only announces dates ahead.
- [x] "Stop reminders" ends them for one document, after asking. The evidence stays, and it leaves an
  audit event.
- [x] A guide that Grulla no longer ships asks for nothing.

**As data**
- [x] A service is one file in `catalog/by_hand/`. No service has code of its own.

## Design

- **Catalog.** `atesta_core.by_hand` reads and checks each file: key, name, category, the day its
  documentation was read, and its documents (id, title, control, `every_months` from 1 to 12, https
  documentation, steps, and optionally what it needs).
- **Table.** `evidence_renewals`, append-only with RLS: service, document, evidence, day to renew.
  The latest upload that is not blocked counts; a row without evidence says that the reminders were
  stopped.
- **API.** `GET .../evidence-by-hand` (everyone in the organization) and
  `DELETE .../evidence-by-hand/{service}/{document}` (not auditors). The upload is the control's own,
  with an optional `guide` field (`zendesk.team_members`).

## Limits

- The steps were written from documentation, not from an account of each service. A vendor may change
  a screen: each guide shows its date and links to the source.
- How often to renew is Grulla's suggestion: three months for people and access, six for sign-in and
  activity. No framework sets it.
- Left out because the vendor's documentation could not be read or does not describe it: the
  activity log of HCP Terraform (API only), requiring a second factor in Scaleway and in Vultr.
- Grulla does not read the file: it cannot tell whether it is the one the steps ask for.

## Test plan

- Unit: a guide loads, and each malformed one is refused.
- Catalog: vendor's own hosts, controls that a person decides, no guide that is also a connector.
- Database: upload, renewal, retry, refusal, malware, stop, auditor, another organization, append-only.
- Web: search, steps, upload, list, stop, member, uploads disabled.
