# Spec: evidence asked for through a link

- Issue: #654. Builds on `control-evidence-statements.md` and the link rules of `supplier-assessment.md`.
- ADR: ADR-012 amendment 18 (accepted 2026-12-25): one named read policy for the link.
- Status: built (2026-12-25)

## Problem

The person who has the proof often does not use Grulla: the systems provider, HR, the maintenance
company. Today someone writes to them, waits and copies the answer by hand, or invites them to a
console they will open once.

**What Grulla never does:** contact that person (a member copies the link and sends it), or count
an answer as evidence before a member accepts it (ADR-005).

## Acceptance criteria

**Asking (contributors)**
- [x] From the evidence of a control: what is needed (1 to 200 characters), an optional explanation
  (up to 2,000) and an answer date from today to 90 days ahead.
- [x] The API returns the link once and keeps only the SHA-256 of its token.
- [x] **New link:** while it is unanswered, a new link with a new date replaces the earlier one,
  which stops working at once.
- [x] **Cancel:** while it is unanswered. The link stops working. If an answer has arrived since the
  person looked, it is refused (409 `evidence.request_already_answered`), so nobody loses it unread.
- [x] At most 200 open requests per organization (409 `evidence.requests_full`).

**The page of who answers (public, no account)**
- [x] The token travels in the URL fragment and in request bodies, never in a query string. The page
  is served with no referrer and is not indexed.
- [x] It shows the organization's name, what is needed, the explanation and the date. Nothing else:
  neither the control nor the framework.
- [x] It says that the answer goes to that organization, and not to put secrets in it.
- [x] **Answer once:** name, email, the answer (up to 4,000 characters) and one optional HTTPS link
  to a document. A link that carries a credential is refused.
- [x] Afterwards the link says it was answered (410 `evidence.request_answered`) and never shows the
  answer again. An unknown link is 404. One past its date or cancelled, or whose organization is
  suspended or paused, is 410 `evidence.request_link_closed`.
- [x] A body over 64 KB is refused before it is read (413), and one without a declared length (411).
- [x] What was typed survives a reload of the same tab, and is erased once sent.
- [x] **No files.** The evidence store keeps every object for 365 days and Grulla cannot delete one,
  so an open door would let a stranger fill it.

**Deciding (contributors)**
- [x] An answer is shown as text, with who wrote it and when. A document link shows its domain and
  says that Grulla has not checked it. A link the browser cannot read is shown as text.
- [x] **Record as evidence:** writes a statement on the control that names who answered, when, and
  who accepted it, with the answer as it was written. **Discard:** writes nothing on the control.
- [x] Two decisions at once: the first one counts, the second is 409 `evidence.request_closed`.

**What waits**
- [x] "Now" and "My work" show each answer that waits for a decision, and each request whose date has
  passed with no answer, to whoever asked. If that person has left, to everyone.
- [x] `/app/evidence-requests` lists the open ones, answers first. It is reached from those entries
  and from a control's evidence; it is not in the menu.
- [x] An auditor sees the evidence once it is recorded, and never the requests.

**Everywhere**
- [x] Both tables have RLS on `organization_id`. The answer is append-only for `atesta_app`.
- [x] What was answered is never sent to the assistant, and never appears in logs or audit metadata.
- [x] Audit events `evidence_request.created`, `.link_replaced`, `.answered` (without an actor),
  `.accepted` and `.discarded`, with the control's key and nothing typed.

## Out of scope

- Files, emails to that person, reminders, and several answers to one link.
- API keys and the MCP server: a person decides.
- The digest and the portfolio: they do not count requests.

## Design notes

Module `evidence`: `requests.py`. `evidence_requests` is updated to replace its link and to close it;
`evidence_request_answers` is insert-only. The request row is locked when it is answered and when it
is decided. `compliance` reads what waits through `evidence.api.waiting_requests`.

## Test plan

- **Postgres:** roles, isolation, the link policy, replacement, expiry, cancellation, single answer,
  size limits, stopped organizations, accept, discard, two at once, due items, the auditor.
- **Web unit:** the public page, asking, deciding, untrusted text and links.
- **e2e:** the page of who answers, with axe at 375 and 1280 pixels, over a mocked API: that database
  has no catalog. The whole journey, unmocked, is a flow of the `verify` skill.
