# Runbook: customer offboarding (export, closure, erasure)

- **When:** a customer ends its contract, or asks for its data to be deleted.
- **Specs:** `docs/specs/organization-closure.md`, `docs/specs/operator-portal.md` ("Erasure").
  ADR-012 amendment 3, ADR-017.
- **Who:** the customer's owner exports and may request the closure in the app. Operator portal
  admins ask for the export, start or follow the closure, and request and approve the erasure.
  The erasure runner executes it.
- **Legal basis:** as processor, Grulla deletes or returns all personal data at the end of the
  service, at the controller's choice (GDPR art. 28(3)(g)).

## A person leaves, the organization stays

An administrator removes them in *Members → Remove*. The panel counts the open work in their name and asks who takes each
kind, or nobody. Anyone can also leave on their own from the same page, and an external auditor from their home. What they
recorded keeps their name. Their API keys and agents' grants are revoked for good. The last owner cannot leave: make somebody else an owner first, or close the organization.

## A person deletes their account

Whoever belongs to no organization can delete their account in *Account menu → Your account*. The erasure runner does it, within
6 hours: the account in Cognito, then the row in `users`. If a customer's records still name the person, the row stays without
email or name. The log says how many: `erasure.accounts`, with `deleted`, `emptied`, `kept` (they joined an organization
meanwhile) and `failed`. A failure fails the run and is tried again on the next one; check the erasure task's role and Cognito's
state. A person who writes to ask for it instead: ask them to leave their organizations and delete it there, so that nobody but
the holder of the account can.

## A pause, before a closure

An owner can pause the organization in *Settings → Leave Grulla*. It is then read-only for everybody: no scan runs and no notice is
sent, except those about the service. Nothing is deleted, and the plan, the trial's end and a closure under way keep their dates.
The same page, or the notice above every page, ends the pause. Staff can neither pause nor resume it.

## Steps

1. **Written request.** Record the customer's request in the support ticket: who asked, their
   role, the date, and whether they want the data returned, deleted, or both. Only an owner
   closes an organization from the app. If the requester is not an owner, ask an owner to act.
2. **Return (if asked).** In the portal, *Export and closure → Ask the owners to export* emails every owner and records the request in their Activity, as done by the Grulla
   team. The
   owner opens *Settings → Take your data with you*, which lists each framework's dossier, the full JSON
   copy, and a ZIP of the uploaded evidence files. Credential references
   and invitation token hashes are left out by design. **Grulla staff never download it on the
   customer's behalf**, and the portal has no way to.
3. **Closure.** Either:
   - the owner opens *Settings → Leave Grulla → Close the organization* and types the name. Only the owner can
     cancel it; or
   - an admin, on the customer's written request, chooses *Start the closure* in the portal, with
     the typed name and a sign-in within the last 15 minutes. Only a portal admin can cancel it.

   Every member then sees the erase date, 30 days later. Owners get an email when the closure
   starts or is cancelled, 7 days before the erase date and the day before.
4. **Connected tenants.** Ask the customer to remove Grulla's application from their Microsoft
   Entra ID or Google Workspace admin console. The steps are in *Settings → Take your data with you* while there is a connection. Grulla's access is read-only, but removing the
   consent is the customer's own control. Note in the ticket when they confirm.
5. **Erasure request.** An admin chooses *Erasure → Request erasure*, with the typed name and the
   ticket in the internal reason. The organization must already be closing. It can be done at any
   time during the 30 days; nothing is deleted before the erase date.
6. **Approval, two people.**
   - **Two or more admins:** a second admin opens the organization, checks the ticket, and
     chooses *Approve the erasure* with the typed name, within 7 days of the request. The requester
     cannot approve their own request.
   - **One admin:** the same admin approves only 72 hours after the request (owner answer 3).
   - **Expiry:** a request not approved within 7 days expires. Request it again.
   - **Cancel:** until it runs, any admin can choose *Cancel the erasure request*.
7. **Execution.** The erasure runner starts every 6 hours. It erases each approved, uncancelled
   request whose erase date has passed. Every tenant row of the organization is deleted, then
   the users left without any organization, with their accounts in Cognito, and its stored files. A run a day later checks that
   no file came in meanwhile, and only then is the request *Executed*; until then the log says
   `erasure.to_confirm`. If the owner cancelled the closure, the runner refuses
   the request.
8. **Receipt.** *Erased organizations* lists the receipt: the organization id, the closure and
   erase dates, and the rows deleted. It holds no names. The request shows *Executed* with the
   receipt id, and *Operations log* shows "Ran the erasure". Paste the receipt id
   in the ticket and close it with the customer's confirmation.

9. **Certificate.** The run that finds nothing left emails each person who was an owner: the dates, the rows and files deleted, and
   the receipt id. Their addresses are kept in `erasure_certificates`, which only the erasure command can read, until the email is
   sent and for 30 days at most. It waits while an account that the erasure marked is still to be deleted (#880): `erasure.accounts`
   then says `failed` above zero.

## If the runner fails

A line `erasure.certificates` with `waiting` above zero means that mail was down, refused the message or is not set up: the next
run tries again. With `expired` above zero, a certificate was never sent and its addresses are gone: send the receipt id to the
customer through the ticket. A refusal and an expiry fail the run.

The alarm `<env>-erasure-runner` emails the alerts address when a run fails or none finishes in a
day. Read the log group `/atesta/<env>/erasure`: each request has one line, and the last line has
the run's status. A refusal (`refused: …`) names the request and why. To run one request by hand,
first as a dry run, use the one-off task of `operator-staff.md`, "Running a staff command in
AWS":

```bash
run_ops atesta_api.ops.erase --request <request id>            # dry run: row counts only
run_ops atesta_api.ops.erase --request <request id> --execute
```

From a local checkout with the migration credential, `uv run python -m apps.api.devtools.erase_org`
takes the same arguments. Without an approved request, both refuse. There is no other way to erase.

## Billing details after erasure

`billing_profiles` is erased with the organization. Grulla's copy is a working copy. The invoices
and accounting records that tax and commercial law require keeping live in the owner's invoicing
system: RD 1619/2012 art. 19, and Código de Comercio art. 30 (six years). **Candidate, open for
the owner's tax adviser** (spec, "Owner answers" 4): if the adviser says Grulla itself must keep
them, the rows are blocked under LOPDGDD art. 32, readable by no role, and destroyed when the
period ends. Until the adviser answers, erasure deletes them.

## What erasure does not reach yet

- **Backups** are not edited. The last copy made before the erasure is gone within 8 weeks, and the certificate says so (#877). That
  allows for one missed weekly copy: if two are missed, tell the customer the new date.
  After a restore, repeat the erasures (`deploy-ovh.md`, section 9).
- **A file the store refuses to delete.** The runner deletes every stored version, locked ones
  included (issue 690). If one stays, the receipt says how many are left, the log says
  `erasure.files_left`, the run fails, so the alarm goes off, and the request is not executed until
  none is. Check the erasure task's
  role and the bucket policy, and whether someone put a legal hold on the version.
- **Queue jobs** carry ids only and expire on their own.
- **Logs** never contain customer content (AGENTS.md rule 2) and expire with their retention.
- **The operator trail** keeps the ids and actions of what staff did, and outlives erasure by
  design (ADR-017, "Audit").
