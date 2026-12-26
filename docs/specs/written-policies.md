# Spec: written policies (2026-12-24)

- Issue: #584. Builds on `recorded-routines.md` (part A, "Policies"), `rbac.md`, `auditor-dossier.md` and
  `console-redesign.md`. Where this spec and the "Policies" part of `recorded-routines.md` differ, this one wins.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one)
- Owner request, 2026-12-24: "Entonces lo que necesito es que mejores el producto al 100%", with "Adelante con todo, tú
  siempre decides" for product choices.

## Problem

A policy is a title and a link. The customer writes it elsewhere, from a blank page, and Atesta cannot show what an
approved version said, what changed since, or that the text behind the link is the one approved.

## Acceptance criteria

**Starting a policy (admins)**
- [ ] From one of Atesta's templates, in Spanish or English, with the organization's name filled in; from a blank
  text; or as an https link, as before.
- [ ] `GET /orgs/{org}/policy-templates?locale=` lists each template's title, purpose, text and common controls, and
  who reviewed it, or that nobody has.
- [ ] Every template is Atesta's own text. It quotes no licensed standard and no guide, names no framework, and says
  on screen that it is guidance pending review by a qualified person until `reviewed_by` names one.

**Writing (contributors and admins)**
- [ ] `POST /orgs/{org}/policies/{id}/texts` saves the whole text as the next number. Texts are append-only.
- [ ] The save names the number it started from (`based_on`). If a newer one exists it is 409
  `compliance.policy_text_stale`, nothing is stored and the person keeps what they typed. They may then save it as the next text.
- [ ] Saving an identical text writes nothing. A text holds 1 to 60,000 characters.
- [ ] What only the customer knows is a gap, `[[like this]]`. The page lists each distinct gap as a field and fills
  every occurrence at once. The text can also be edited directly, with a preview.
- [ ] The text is plain, with headings (`#`), lists (`-`, `1.`), bold (`**`) and paragraphs. It is shown as text: HTML and links in it do nothing (rule 5).

**Approving (admins, in their own session)**
- [ ] The approval names the text's number, a version, the approver and the date. Only the latest text can be approved (409
  `compliance.policy_text_stale`), so nobody approves something they have not seen. Atesta computes the SHA-256.
- [ ] Refused: a text with gaps left (409 `compliance.policy_has_gaps`), a version label already used for this policy
  (409 `compliance.policy_version_used`), a date in the future (422 `compliance.policy_approval_future`).
- [ ] No API key and no AI feature can write or approve a policy.
- [ ] A key with `routines:read` lists policies without their text; a policy written in Atesta gives
  the address of its page as `location_url`, which v1 of the API promises is always a link.
- [ ] The approval writes its evidence statement on `ctl.security_governance` and on the template's common controls, with the SHA-256.
- [ ] A later text leaves the approved version in force. The register says "Cambios sin aprobar" and the page shows
  the lines added and removed since the approved version.

**Reading (every member, auditors included)**
- [ ] The policy page shows the text, its approvals and the saved texts. Any of them can be opened, printed and
  downloaded as the exact bytes the SHA-256 was computed on.

**Retiring (admins)**
- [ ] `POST /orgs/{org}/policies/{id}/retirement` with a reason. A retired policy leaves the register, reminders,
  notices and dossier, takes no more texts or approvals (409 `compliance.policy_retired`), and stays readable under "Retiradas".

**Links**
- [ ] A policy kept as a link works as before, and writing its first text moves it into Atesta with its history.

**Audit**
- [ ] `policy.created`, `policy.text_saved`, `policy.approved` and `policy.retired`; metadata holds numbers and keys, never text, titles or reasons (rule 2).

## Out of scope

AI review of a policy (drafting a section is in `ai-drafts.md`), Word files, co-editing, comments, electronic signature, and
a separation-of-duties rule: the page shows who wrote and who approved, and a small company may have one person for both.

## Design notes

- **Module:** compliance. `policies.py` takes the policies part of `routines.py`; `policy_templates/*.yaml` holds the
  content; `atesta_core.policy_text` holds the pure text rules.
- **Data:** `policies.location_url` becomes nullable and gains `template_key`; new append-only tenant tables
  `policy_texts` (number unique per policy) and `policy_retirements`; `policy_approvals.text_number` references the
  exact text. An append-only text, not an editable draft, so an approval can never point at something that changed.
- **Rule 9:** templates belong to common controls, not to frameworks. A framework reads them through its mappings.
- **Rule 11:** the templates' Spanish is user-facing content, like the message files, and each has its English.
- **Limit:** an approval records that a person approved a text. It does not say that the text is adequate or that any
  requirement is met (ADR-005).

## Test plan

- **Core unit:** gaps, normalization, digest.
- **Content:** each template loads, has both languages with the same sections and gaps, names controls that exist, and names no licensed standard.
- **Postgres:** each criterion above with its roles, another organization, append-only grants, concurrent saves,
  retirement in every reader (register, due, notices, dossier).
- **Web unit:** parser, difference, gap filling, stale save, approval form, ES and EN.
- **e2e:** template to approved version, then a change, at 375 and 1280 with axe.
