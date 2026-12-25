# Spec: joiners, leavers and access, read from the connected systems

- Issues: opened at its turn. Part A, reading the accounts; part B, confirming what changed.
- Requirement ids: MF-02, FR-04 (docs/prd.md)
- Status: built, not deployed and never run against a real account. The owner decided on
  2026-12-25 what may be kept: name, email, whether the account is active, the date it was opened
  and its roles, erased 24 months after the person leaves. When a person signs in is not kept.
- ADRs: ADR-004 (write-once outputs), ADR-005 (a person decides), ADR-008 (module boundaries),
  ADR-011 (no framework in code), ADR-012 (tenant tables, retention), ADR-023 (definitions).

## Problem

Who joined, who left and who can enter where is typed by hand, or pasted from a file, each time an
access review is due. It is slow, it is out of date the next day, and nobody notices the account
that stays open after a person leaves. Grulla already reads those systems every day.

## Acceptance criteria

**A. Reading the accounts**
- [x] Each scan of Microsoft 365, Google Workspace or an application whose definition says how also
  reads its accounts, with the permissions the connection already has. No new permission.
- [x] Of each account it keeps an id, name, email, whether it is active, the day it was opened and
  its roles. Nothing else that the vendor sends is stored, in the scan's output included.
- [x] A list that could not be read whole says so and changes nothing: nobody "left" because a
  vendor failed. An empty list counts as not read.
- [x] A list that cannot be read never makes the scan fail.
- [x] The list travels encrypted for its own scan. The write-once store keeps only what nobody can
  open once the scan ends, so an erasure is an erasure.
- [x] An account is erased 24 months after it was last seen, with its changes. The database refuses
  to delete one sooner.

**B. Confirming what changed**
- [x] The first whole reading is the starting point and proposes nothing. Each one after it lists
  who joined, came back, left, was disabled or enabled, and who gained or lost a role.
- [x] A person confirms each change, one by one or several together, and corrects its date. A change
  that should not have happened asks for a note and becomes a corrective action with an owner and a
  date. Nothing is confirmed by itself.
- [x] An account that is still active in an application after its person left the directory
  (Microsoft 365 or Google Workspace) is marked, whether or not the change was confirmed.
- [x] An access review starts from a reading, with its accounts and roles filled in.
- [x] When the last change of a system is confirmed, an evidence statement on `ctl.access_review`
  says how many there were, with no name.
- [x] Changes to confirm appear once per system among what needs attention.
- [x] `account_presence` answers, for one account of one connection, seen, disabled, absent or
  unknown, with the reading it comes from. Absent needs a whole reading and an account that had been
  seen before.
- [x] Members, administrators and owners read and confirm. An external auditor does not see the
  list of accounts, and no API key reads it.

## Out of scope

- Granting, disabling or removing access in any system (rule 1). Grulla says what to do and where.
- The proof that a revoked access was removed: it belongs to access reviews, and reads
  `account_presence`.
- When each person signs in.
- Clouds read by Prowler (AWS, Azure, Google Cloud, GitHub, Okta): its output does not list accounts.
- Human resources systems.

## Design notes

### What each system gives

| System | Accounts | Roles | Not read |
|---|---|---|---|
| Microsoft 365 | `/users` | Directory roles, held directly or through a group, and "Guest" | Roles a person may activate (PIM); access to one site, team or mailbox |
| Google Workspace | `users.list` | Admin roles held directly, and "Super admin" | Roles assigned to a group |
| Applications | The request its definition names in `accounts` | The field it names | What the vendor does not document |

`accounts` in a connector definition:

```yaml
accounts:
  request: members          # one of its requests, a list
  id: id
  name: user.name           # optional, as every field below
  email: email
  roles: [orgRole]          # each a text or a list of texts
  opened: dateCreated
  where: [{field: pending, is: false}]           # rows that are not accounts are left out
  enabled: [{field: flags.disabled, is: false}]  # all true: active. Left out: the vendor never says
```

A row that lacks its id, or anything that `where`, `enabled` or `roles` names, makes the whole list
unread. Read as "no role" or "not disabled", the gap would show a change that never happened.
A name, an email or an opening day that is missing stays empty.

### The sealed file

`start_attempt` makes an X25519 key pair for the attempt. The public half goes in `job.json`; the
private half stays in `scans.accounts_key`. The wrapper writes `accounts.sealed`, encrypted with
HPKE (RFC 9180, `cryptography`), bound to the scan and the attempt, and the manifest lists it. The
ingest opens it, and every way a scan ends clears the key. It is not registered as evidence.
A file that does not open, or is not what the wrapper writes, is an unread list.

### Tables (compliance, migration at its turn)

- `account_readings`: connection, scan, when, why it was not read (empty when it was) and how many.
- `system_accounts`: one row per connection and vendor id, with what was last seen, `first_seen_at`,
  `last_seen_at` and `gone_at`. Rows change and, after 24 months, are deleted.
- `account_changes`: what a reading found, and what a person said about it, written once.
- `access_reviews` gains the connection and the reading it started from.

Comparing is pure (`atesta_core.accounts`). Readings of one connection are applied one at a time,
and one older than the last applied is ignored.

### API

`/api/v1/orgs/{org_id}`: `GET /account-systems`, `GET /account-systems/{connection_id}/accounts`,
`GET /account-changes`, `POST /account-changes/confirm`, `POST /account-changes/{id}/unexpected`,
`POST /account-systems/{connection_id}/access-review` (administrators).

A cloud read by Prowler and Okta have no `accounts`, and the page says that Grulla does not read them.

### Limits

- No account list has been read from a real account. The connection's own page says that its
  connector has not been tried against one.
- An account is matched to a person by its email. A person with another address in an application is
  not matched. Slack gives the email only when the token holds `users:read.email`.
- An invitation nobody accepted is not an account.
- A list over 20,000 accounts or 32 MiB counts as not read, with that reason.
- Zoom lists only active users, so one that is deactivated there reads as gone.
- What people write stays: the name in a task or an access review follows those records, not the 24
  months. The statement left as evidence holds no name.
- A redelivered job writes a new key but not a new `job.json`, so that attempt's list does not open
  and counts as not read until the next scan.
- The first reading says nothing about who joined or left before it.

## Tests

- Core: parsing refuses what is not the format; each kind of change; the starting point.
- Scanner: each vendor's answers; a refusal, a failure and a cut list are unread; the sealed file
  opens only with its key and its scan.
- Database: a second reading, an unread one, an older one, a retried ingest; isolation between
  organizations; retention; the key is gone after every ending.
- Web: confirm one, several, correct a date, report one, start a review; 1280 and 375 pixels, dark.
