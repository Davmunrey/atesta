# Spec: the customer's experience, from the invitation to the certificate of erasure (2026-12-25)

- Issues: #715 to #721.
- Requirement ids: NFR-08 (docs/prd.md).
- Status: built (in `main`, 2026-12-25). The owner saw thirteen proposed screens and answered "Adelante implementa todo, me gusta" (2026-12-25).
- Builds on `guided-start.md`, `identity-auth.md`, `rbac.md`, `work-plan.md`, `notifications.md`, `operator-portal.md`,
  `organization-closure.md` and `less-text.md`.

## Problem

The owner of an organization has a guided start. Whoever they invite does not, nobody can reach the team from the app, and
leaving hands over a file that only a program reads. A walk through the app as owner, contributor and auditor (2026-12-25)
found each gap listed below.

## Acceptance criteria

**A person leaves (#715)**
- [x] Before removing somebody, an administrator sees how much open work they have, by kind, and chooses who takes each kind,
  or nobody. Handing over and removing are one transaction.
- [x] A measure whose owner left counts as without an owner on the home, as it already does in the plan.
- [x] Any member can leave the organization on their own. The last owner cannot (409 `identity.last_owner`).
- [x] What the person recorded keeps its author and its date.

**An invitation arrives (#716)**
- [x] Creating an invitation emails it: who invites, to which organization, with which role and until when. The email holds no
  secret: it leads to the sign-in page, and the invited address does the rest. The link to copy stays.
- [x] At most 20 invitations a day are emailed for one organization. The next ones still have their link.
- [x] The page of a copied link says who invites, to what and with which role before signing in.
- [x] A signed-in person whose verified email has an open invitation sees it instead of the form to create an organization, and
  accepts it there. No link is needed.
- [x] Atesta asks for the person's name when they create an organization or accept an invitation. It is optional.

**The first screen (#717)**
- [x] A contributor's home starts with their next piece of work, with its button, and then the rest of theirs. The organization's
  figures come after. Legal clocks that nobody gave them stay out of the first region.
- [x] Work somebody else gave them can be given back to that person, with its date.
- [x] With no work, the page says so.

**Help (#718)**
- [x] The top bar's assistant becomes "Ayuda": the catalog's search as today, and the way to write to the team.
- [x] Before sending, the person reads what the team receives: the message, the page's path without its parameters, and the code
  of the last error. The form says what the team never sees.
- [x] A conversation is waiting for the team, answered or solved. Whoever opened it, the owners and the administrators read it.
- [x] The team reads and answers in the operator portal. It reads what customers write to it and nothing else.
- [x] The answer reaches the person by email, without its text, and in the app.
- [x] The page promises an answer within one working day, Monday to Friday, in Spain's hours (the owner, on a card, 2026-12-25), and
  names the day. Public holidays are not taken into account, and the page does not claim otherwise.
- [x] An organization whose trial ended, and the owner of a suspended one, can still write.

**An organization leaves (#719)**
- [x] An owner pauses the organization: it is read only, nothing is deleted, no scan runs and no notice is sent, except those about
  the service. One button ends the pause.
- [x] "Dejar Atesta" lists what to take: each framework's dossier (Word, Excel), the files, the full export, and how to remove
  Atesta's access in Microsoft 365 or Google when there is a connection.
- [x] Owners get an email when the closure starts or is cancelled, and 7 days and 1 day before the erasure.
- [x] When the erasure is complete, whoever were its owners get a certificate by email with the dates, the counts, the receipt's
  id and how long the encrypted copies last (#877). Their addresses are kept only until it is sent.

**The trial (#720)**
- [x] Owners and administrators get an email 3 days before the end and one when it has ended.
- [x] From 3 days before the end, the home shows what the organization has done and its options.
- [x] An owner adds 7 days, once, from 3 days before the end until 30 days after it.

**Service status and what is new (#721)**
- [x] `/estado` shows each part of the service and the open incidents, in both languages, without an account.
- [x] The team opens, updates and solves an incident in the operator portal.
- [x] The app shows an open incident as a notice with a link.
- [x] The help panel lists what is new in the published versions.

## Out of scope

- A phone, a live chat, a bot that answers as a person, and files attached to a message.
- Calls or forms to keep a customer who leaves, and bringing back an erased organization.
- A status page on another provider. If the whole service is down, `/estado` is down too; the page says who to write to.
- Handing over one's work in an organization that is suspended or whose trial ended: nothing can be written there. A
  person can still leave it (`account-deletion.md`, #778).

## Design notes

- **Handing over:** `compliance/handover.py` reuses the writers of each kind of work, so every change keeps its own history and audit
  event. The removal itself stays in identity.
- **Invited people:** ADR-012 amendment (named policy `invited_person` on `invitations`, SELECT only, by the verified email of the
  caller). Accepting passes the same checks as the link.
- **Support:** two tenant tables in the notifications module, `support_threads` and `support_messages`. `atesta_operator` may read
  them and add the team's messages (ADR-017 and ADR-012 amendments).
- **Notices:** everything about the service itself is a service notice: nobody turns it off, and it reaches a paused or suspended
  organization. No email carries what a person wrote.
- **Certificate:** `erasure_requests.certificate` holds the name, the language and the owners' addresses from the erasure until the
  email is sent, and is then emptied.
- **Status:** `service_incidents` is a global table that `atesta_app` only reads.

## Test plan

- **Postgres:** each kind of work handed over, to a person and to nobody; the policy for invited people against another person's
  email; the operator's grants; pause, trial extension and their limits; the certificate's data is gone once sent.
- **Unit:** the promised day around a weekend; each email's text in both languages; each screen's states.
- **Browser:** an invited person from the email to the first task; a question and its answer; leaving, at 1280 and 375 pixels.
