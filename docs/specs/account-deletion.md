# Spec: a person deletes their own account

- Issue: #778
- Requirement id: NFR-08 (docs/prd.md)
- Status: built, except what needs AWS (the sign-in service's own deletion runs only there)
- Builds on `identity-auth.md`, `company-sign-in.md`, `customer-experience.md` and `organization-closure.md`

## Problem

A person can leave every organization, and an organization can be erased, but nobody can delete the account
itself. Its name and email stay in `users`, and the account stays in the sign-in service (Amazon Cognito) with
its email and password hash. Erasing an organization has the same gap: it deletes the row of whoever is left
without one, never the sign-in account.

## Acceptance criteria

**Asking**
- [x] The account menu leads to *Your account*: the email, how the person signs in, and the way to delete it.
- [x] A person in no organization types their email and deletes the account:
  `POST /api/v1/me/deletion` with `{"confirm_email": ...}` answers 204, and the browser signs out. Another
  email answers 422 `identity.account_email_mismatch`.
- [x] A person who belongs to an organization cannot (409 `identity.account_in_use`). The page lists each one
  with the way to leave it. An organization never loses its last owner this way.
- [x] Leaving always works for anyone but the last owner: also when their access has expired, and when the
  organization is suspended, paused or after its trial.
- [x] From that moment every request of that account answers 403 `identity.account_deleted`, in every browser.

**Deleting**
- [x] The erasure command, which runs every 6 hours, deletes the account in the sign-in service and then its
  row in `users`. An account of Microsoft or Google has nothing in our sign-in service: only the row goes.
- [x] When an organization's records still name the person (an invitation they sent, an API key they made), the row
  stays without email, name or subject, and goes with the last of those records. Organizations keep who did
  what: it is their record, and Grulla is only its processor.
- [x] A person who joined an organization in the same instant keeps the account, and the request is dropped.
- [x] One account that fails never holds back the next. It is tried again on the next run, and the run counts
  as failed, which raises the alarm.
- [x] The person's Slack or Teams account goes too: its ids, its address and its name, in every organization.
- [x] The log says how many accounts were deleted, are waiting or were kept, and the ids of those deleted or emptied, which
  name nobody any more. After a restore they say which accounts to delete again (`docs/runbooks/restore.md`).
- [x] Erasing an organization marks the accounts of the people it leaves with no organization, and the same run deletes them.
  A run that dies in between loses none.
- [x] The erasure task may call `AdminDeleteUser` on the customers' pool and on nothing else.
- [x] After that, the person can sign up again with the same email and gets a new, empty account. A Microsoft or Google
  session of the old account does not open it, although the provider gives the person the same subject.
- [x] An erased organization's receipt and certificate do not count these accounts among the rows deleted.

## Out of scope

- **A grace period.** Without an organization the account holds only an email and a name. Typing the email is the check.
- **Deleting from inside an organization in one step.** Leaving hands over open work, and that is a choice per organization.
- **Backups.** They age out, as `docs/runbooks/offboarding.md` says.

## Design notes

- `users.deletion_requested_at` holds the request: no new table. The API may set it, as it may already
  update a person's own row. ADR-012 amendment 19.
- The request locks the person's row (`FOR UPDATE`), and a new membership needs a lock on that row, so
  both cannot be missed. The command looks again before it deletes anything.
- The sign-in account goes first. If the row went first and the call then failed, nothing would say
  whose sign-in account is left. An account that the service no longer knows counts as deleted.
- There is no audit event: the audit trail belongs to an organization, and this person has none.

## Test plan

- **Postgres:** each answer of the route; every later request refused; the command with a working, a failing and an
  already empty sign-in service; a referenced person; a person who joined meanwhile; an organization's erasure.
- **Unit:** the call to Cognito and its errors, with botocore's stubber; the page.
- **Infra:** the role's one new action and its resource.
- **Not covered:** a real Cognito pool. It waits for the first deploy.
