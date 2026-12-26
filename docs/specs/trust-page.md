# Spec: public trust page

- Issue: #737. Requirement id: FR-21.
- ADR: ADR-012 amendment 18 (accepted 2026-12-25): one named read policy for a published page.
- Status: built (2026-12-25)

## Problem

An organization that sells to others is asked, again and again, whether it takes security seriously.
It answers one by one, with a PDF that is out of date the day after. It has no page to point to.

A page like that is only worth reading if it cannot say more than the records do. So the organization
picks what appears, and Grulla takes away what its records stop supporting.

## Acceptance criteria

**Preparing (owners and admins)**
- [x] Nothing is public until an admin publishes. The editor shows the page as others will see it.
- [x] The admin writes a short text (up to 2,000 characters) and a contact email, and picks:
  - **frameworks** among those the organization follows and its plan includes; one that is not validated yet
    says so to the admin and to the reader (control-model-schema spec);
  - **certificates**, up to 20: title, issuer, date it expires, and an optional HTTPS link;
  - **policies**: only approved ones, by title and approval date, never their text;
  - **controls**: only those the records support today.
- [x] Every choice is made one by one. Nothing is picked beforehand, not even what is added later.
- [x] A save over a version somebody else has replaced is refused (409 `compliance.trust_page_changed`),
  and what the admin was typing stays on the page.
- [x] Saving a published page changes what is public at once, and the button says so.

**Only what holds**
- [x] A control is supported when the latest review of a manual control says it is met and is in
  force, or when every check of an automatic one passes in the latest scan of every connection, none older
  than 30 days. One that no framework in view reaches is neither offered nor shown, as in the console.
- [x] It is worked out on each read. A control no longer supported, an expired certificate, a retired
  policy and a framework no longer followed leave the page by themselves. The editor lists what was
  left out and why, and it returns by itself if the records support it again.

**The public page (no account)**
- [x] `/trust?id=<address>`. The address has 128 random bits. It is public, not a secret: it is stored
  as it is, so that an admin can copy it again.
- [x] It asks search engines not to list it.
- [x] It shows the organization's name, its text, its contact, what was picked and still holds, and
  the date of the last change by a person.
- [x] It says that the organization wrote it, that Grulla shows a control only while the records
  support it, and that it is not a certification. A certificate says to check it with its issuer.
- [x] It never shows what fails, what was left out, figures, evidence, files, or names of people or
  suppliers.
- [x] Everything typed is shown as text. A link shows its domain.
- [x] **Withdraw:** the address stops working at once; publishing again brings it back.
- [x] **New address:** the earlier one stops working at once.
- [x] An unknown address, a withdrawn page, a suspended or paused organization, one with no
  plan, and a plan without the trust page all give the same 404 `compliance.trust_page_not_found`.

**Everywhere**
- [x] The plan's `trust_center` feature opens it (ADR-009); without it, 403 `billing.plan_limit`.
- [x] A trial prepares the page and sees its preview, and cannot publish it (403
  `compliance.trust_page_needs_plan`): publishing is part of the contracted plans.
- [x] Members read the editor's page; only owners and admins change it. Auditors do not see it.
- [x] The table has RLS on `organization_id`.
- [x] Audit events `trust_page.saved`, `.published`, `.withdrawn` and `.address_changed`, with counts
  and nothing typed.

## Out of scope

- An own domain, being listed by search engines, and the organization's logo.
- Documents on request, with or without a confidentiality agreement.
- Suppliers and subprocessors: naming them in public depends on each contract.
- Counting visits.

## Design notes

Module `compliance`: `trust_page.py`. One row per organization in `trust_pages`. The public route
finds the row through the named policy, enters the organization's context with the reason
`trust_page`, and only reads. The rule for what holds is `held_controls`, over
`reviewed_control_results` and `scanning.api.current_check_results`.

Publishing is part of the contracted plans. The page says who wrote it and that a certificate is
confirmed with its issuer, and the operator can suspend an organization, which takes its page down.

## Test plan

- **Postgres:** roles, plan, isolation, the read policy, publishing, withdrawing, a new address, a
  stopped organization, and each thing that leaves the page.
- **Web unit:** the editor, the public page, untrusted text and links.
- **e2e:** publish, open without a session, withdraw, with axe at 375 and 1280 pixels.
