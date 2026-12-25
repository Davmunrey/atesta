# Spec: guided start (2026-12-24)

- Issue: #631. Builds on `home-goals.md` (followed frameworks, audit date), `requirement-register.md` (scope),
  `console-redesign.md` (one start) and ADR-011.
- Status: built. The owner, 2026-12-24: "Adelante absolutamente todo, ponte en la piel de muchos champions,
  decisores, clientes finales, etc etc", and "tú siempre decides" on product and design.

## Problem

A new customer meets nine frameworks, eighteen menu entries and a scope form preset to the lowest category. Nothing asks
what the company does. A walk through the console as a new company found that one click records a category nobody valued,
that a manager is asked for "un token", and that the trial does not say what happens when it ends.

## Who starts

| Person | Knows | Wants from the first ten minutes |
|---|---|---|
| Manager of a small company | the contract or customer that asks | which framework, how much work, by when |
| Security or quality lead | the framework, roughly | its list of measures, and the team in it |
| IT provider or technical person | the systems | only the connections, without the rest |
| Consultant | everything | to skip the questions |

## Acceptance criteria

**Questions**
- [x] An owner or admin of an organization with no recorded work sees the questions instead of the home's checklist. One
  question per screen, at most six, each answerable without knowing a framework's name. Nothing is preselected.
- [x] Every question takes "No lo sé", which proposes nothing and stays listed as something to find out.
- [x] "Saltar" leaves at any point and goes to today's choice of frameworks. The questions can be opened again from "Marcos".
- [x] Each answer is saved as it is given, so a closed tab loses nothing. Going back keeps the answers.

**Proposal**
- [x] The answers propose frameworks. Each one shows why ("Has dicho que…"), the official source of that reason with its
  link, and how many measures it has. The person ticks what to follow; saving uses the followed frameworks of #578.
- [x] The copy says that a framework "puede afectarte" or that customers ask for it, never that the law applies or does not
  apply. A framework that no answer proposes is still one click away.
- [x] The last question is the audit's or the customer's date. It is recorded as the goal of #576, or left empty.

**Scope**
- [x] A scope form opens with no level chosen and every value required, as assessments do since #573. The API already
  refuses an incomplete scope; the form no longer fills it in.
- [x] For a pack with a valuation guide, the guide's questions come first and the levels are their result. Entering the
  levels directly is the folded alternative, for whoever already has them.

**First steps**
- [x] Each step of the checklist says who usually does it. The technical ones (connect Microsoft 365 or Google, an API key)
  are marked optional, do not count in "N de M", and have a button that invites the person who will do them.
- [x] The next step is always one, and it is the same one on the home and in "Mi trabajo".

**Trial**
- [x] While the trial runs, its notice says what follows: the organization becomes read only, nothing is deleted and
  everything can still be exported.

**Measured**
- [x] The verify flow "a new company starts" (`.claude/skills/verify/flows.mts`: real questions, packs and forms, so it runs
  locally and not in CI, whose database has no packs) goes from sign-up to the first assessed measure and fails
  if it takes more than 25 actions (clicks, choices and fields); it took 24 when written. A person needs under ten minutes: that target is checked with real users, not by the test.

## Out of scope

- Deciding whether an organization is an essential or important entity: that needs a legal reading.
- Filling in assessments from the answers (ADR-005).
- Templates for policies (#584) and spreadsheet import (#585): the checklist links to them once they are in `main`.

## Design notes

- **Content:** `catalog/start.yaml` holds the questions, the options and the rules. A rule names the option, the framework
  it proposes, a reason in both languages and an official source. The loader refuses a rule without a source, or with a
  framework or option that does not exist. The code names no framework (rule 9), and `reviewed_by` stays empty until a
  qualified person signs; until then the proposal says that it is orientative.
- **Data:** `start_answers`, a tenant table with RLS (rule 3), append-only: question, options, who and when. The answers
  describe the company, so logs and audit metadata carry question keys only (rule 2).
- **API:** `GET` and `POST /api/v1/orgs/{org_id}/start`. Reading is for every role, writing for admins. The proposal is
  computed when read, so a corrected rule reaches everyone. Audit events `start.answered` and the existing
  `framework.goal_set`.
- **Web:** `packages/ui` components only. Progress is text ("Pregunta 2 de 6"), and focus moves to each new question.

## Risks

- A wrong proposal costs more than none. Hence the source on every reason, "No lo sé", the orientative notice and a visible
  way to add any other framework.
- Six questions may still be too many. The order puts first the one that proposes most, so leaving early is useful.

## Test plan

- **Unit:** the rule engine in `packages/core` (no answer, "No lo sé", several rules for one framework); the loader's
  refusals; the forms start empty; optional steps do not count.
- **Postgres:** roles, isolation, append-only, saved answers and the proposal after a rule changes.
- **Browser:** the whole flow at 1280 and 375 pixels, with keyboard only and in both languages; skip; resume.
- **By hand:** the four people above, on the verify stack.
- "No recorded work" means no goal, scope, assessment, scan score or record (policies, access reviews, training, incidents,
  suppliers): an organization that has worked in any of them keeps its home.
- "Decidir más tarde" is remembered per organization in that browser, as hiding the checklist is. "Marcos" opens the
  questions again, with the frameworks followed today ticked beside the proposal.
