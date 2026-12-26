# Spec: AI drafts for policies, clients' questionnaires and internal audits

- Requirements: AI-01 to AI-07, AI-09, FR-07, FR-20. Builds on ADR-005, ADR-010 (amendment 3), ADR-007 (amendment 3),
  `written-policies.md`, `client-questionnaires.md` and `internal-audits.md`.
- Issue: #818. Status: built, off. The owner chose the provider and the data on 2026-12-25 (ADR-010 amendment 3); the account and the switch wait for them.
- Owner's choice on what it reads, 2026-12-25: "Textos y registros, sin archivos" (texts and records, no files).

## Problem

Adapting a policy section, answering an open question of a client and preparing what to look at in an internal audit all
start from a blank box, although the organization has already recorded most of what they need. Fixed rules find the
records; they cannot write a paragraph from them.

## What it never does

- Record, approve, send or grade anything. A person reads the draft, changes it and saves it with the form that exists today.
- Give a value to a client's question, classify a finding, or say that something passes, fails or complies (ADR-005).
- Read uploaded files, scan results, what a reviewer wrote, names of members, or another organization's data.
- Train a model.

## Acceptance criteria

**Off by default, twice**
- [ ] Without a configured provider the feature does not exist: `GET /orgs/{org}/ai` says `available: false`, no page shows
  it, and a draft is refused (409 `ai.unavailable`).
- [ ] With one, each organization starts with it off. Only the owner turns it on, after reading who processes the text, where, and
  what is sent. It can be turned off at any time, and a draft is then refused (409 `ai.off`).
- [ ] It comes with a plan: a trial cannot turn it on or ask for a draft (409 `ai.needs_plan`). A stand-in on a developer's machine is free, so a trial may use it.
- [ ] These checks come first: with any of them closed, no record is read.
- [ ] The provider's host is one of a closed list in code, over https. Any other address stops the start of the API (ADR-007: EU only).

**Every draft**
- [ ] Is written only from numbered passages chosen by code from this organization's records and the catalog.
- [ ] Cites its passages. A part without a source, or one that names a passage it was not given, rejects the whole answer (422 `ai.rejected`).
- [ ] When no passage is relevant enough the model is not called and the answer is "not enough to go on" (`enough: false`).
- [ ] Lists the figures and links that appear in no source, so the person checks them.
- [ ] Passages travel inside delimiters with a random mark drawn per request; text shaped like a delimiter is neutralised first. An
  instruction inside a passage is data (rule 5).
- [ ] Email addresses, phone numbers, bank accounts and Spanish identity numbers are removed before sending. Names written in a text are not detected, and the page says so.
- [ ] The work on a text is bounded: its time grows with its length, up to the longest policy.
- [ ] What the owner reads before turning it on lists every kind of record that is sent.
- [ ] Leaves a record: who, for what, prompt version, model, passage keys, tokens, cost and outcome. Never the text (AI-06, rule 2).

**A spending limit that holds**
- [ ] Each organization has a monthly limit. The most a draft can cost is reserved before calling, and settled with what the
  provider reports. A call with no answer keeps its reservation. At the limit: 409 `ai.limit_reached`, until the next month.
- [ ] Two requests at once cannot both take the last of the limit.
- [ ] The settings page shows the share of the month used. Passing 80 % is logged once per draft, with ids only.
- [ ] Four drafts at once per process, and one per person: the next one gets 503 `ai.busy`. Turning it on names the provider the owner read about; if it changed meanwhile, 409 `ai.provider_changed`.
- [ ] A provider that is slow, down or answers badly gives 503 `ai.provider_unavailable` and nothing else stops working.
  While it answers, no database connection is held.

**Policies (contributors)**
- [ ] On a policy with a text, a person chooses a section and may write what it must say. The draft rewrites that section in the
  language of the text, from the section itself, what the person wrote, the related measures and the approved policies.
- [ ] The section's own contact details go out as numbers and come back in their place; one that the draft dropped is pointed out. What was
  removed from another text becomes a gap to fill in. The title of the policy and the heading of the section stay.
- [ ] A section that does not fit whole is refused (422 `compliance.policy_section_too_long`), never cut.
- [ ] A gap (`[[like this]]`) stays unless a source fills it. "Use this text" opens the editor with the section replaced; saving and approving are as today.

**Clients' questionnaires (contributors)**
- [ ] On an open questionnaire, a question gets a draft text from the records of its topic, the approved policies and earlier answers.
- [ ] It rests on the question, never on the measures' internal notes. The names of other clients are removed, and a text that shows the mark left in their place is rejected.
- [ ] It never comes with a value. A text that opens with yes or no, or states compliance or a certification, is rejected.
- [ ] "Use this text" fills the answer's box, and the person chooses the value.

**Internal audits (contributors)**
- [ ] On an audit that is neither concluded nor cancelled, a person chooses a measure of one of its frameworks and gets up to six
  points: what to check in practice, and what looks weak, missing or old in the records. Each cites its source. They stay in the panel while the person writes findings from them.
- [ ] No point grades. "Write a finding from this" opens the usual form with the detail filled in, and the person chooses its kind.

**Everywhere**
- [ ] Auditors and API keys never reach these routes (403). Another organization's record is 404.
- [ ] Audit events: `ai.enabled`, `ai.disabled` and `ai.drafted`, with the purpose and the outcome.

## Before it is turned on for a customer

- The owner approves the provider, the limit and the data; the provider is added to `docs/legal/subprocessors.md`.
- The golden set of ADR-010 runs against the chosen model: 100 questions validated by an auditor, every citation valid, at
  least 90 % faithful. **It does not exist yet, and no real model has been called:** the tests use a scripted one, so they prove the guards, not
  the quality of the drafts.

## Out of scope

- A chat, embeddings and pgvector: passages are ranked by shared words, which is enough for tens of policies.
- Uploaded files, drafts of several questions at once, streaming, and running in the worker.

## Known limits

- Passages are ranked by shared words, so a question in one language finds nothing in policies written in another.
- The answer is limited to 2,000 tokens and 25 seconds. A model that spends tokens on reasoning first may need more: to be measured with the real one.
- A verdict is recognised by fixed patterns in English and Spanish. They reject the usual forms and cannot know every one; the person reads the text.

## Design notes

- `packages/core/ai_text.py`, pure: removing personal data, framing, splitting, ranking, and the checks on an answer.
- Module `ai`: `provider.py` (one HTTPS call in the chat-completions format that EU providers share, no SDK),
  `service.py` (`draft()`: gate, reserve, call, check, settle), `routes.py` (settings). Other modules use its `api.py`.
- Module `compliance`: `ai_drafts.py` chooses the passages and has the three routes. Nothing in it names a framework (rule 9).
- Tables `ai_settings` (append-only, the latest counts) and `ai_requests` (updated once, to settle). Both with RLS.
- Configuration: `ATESTA_AI_URL`, `ATESTA_AI_KEY`, `ATESTA_AI_MODEL`, `ATESTA_AI_PRICE_IN`, `ATESTA_AI_PRICE_OUT` (per million tokens) and
  `ATESTA_AI_MONTHLY_LIMIT` (same currency). All or none.
- The limit is per organization. A limit for the whole service is set in the provider's account.

## Test plan

- **Core:** personal data, forged delimiters, ranking and its threshold, citations, figures, statements that grade.
- **Unit:** configuration, and the provider call against a local transport: good, malformed, slow and refused answers.
- **Postgres:** both switches, roles, isolation, the limit and its race, settling, a planted instruction, a wrong citation, that no text reaches the record or the logs.
- **Web unit and browser:** settings, the three panels, 375 and 1280, light and dark, axe.
