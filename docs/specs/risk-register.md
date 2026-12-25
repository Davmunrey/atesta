# Spec: risk register

- Issue: #603. Builds on `risk-analysis.md`, `requirement-register.md` (corrective actions) and
  `supplier-register.md`.
- Status: built (2026-12-24)

## Problem

Atesta analyses the risk of information systems. The rest of the organization's risks (a lawsuit, a
client that stops paying, a process that depends on one person) have nowhere to live: no owner, no
level, no review, and no limit that says when management must act. Management cannot see them
together.

## Acceptance criteria

**Risks**
- [ ] Contributors record a risk: title, description (cause and consequence), category (legal,
  financial, operational or technology), owner, supplier (optional, fixed once recorded) and the
  common controls that reduce it. The owner is a member who can contribute.
- [ ] A change is a new version. Closing a risk needs a reason; reopening it too. A closed risk
  accepts no change, evaluation or new task.

**Evaluation**
- [ ] A person gives impact and likelihood before the controls (inherent) and after them (residual).
  Atesta reads both levels from the table of the catalog's risk method, the same scale as the risk
  analysis, and never proposes one (ADR-005). Residual impact and likelihood never exceed the
  inherent ones.
- [ ] Each evaluation has a treatment (mitigate, avoid, share, finance or accept), a rationale, its
  date and the next review, at most 12 months later.
- [ ] Accepting a risk needs an admin and the name of who accepts it. Accepting one above the
  appetite also needs a rationale (422 `compliance.risk_acceptance_reason`).
- [ ] Evaluations are append-only; the latest one is current and the history stays visible.

**Appetite**
- [ ] An admin records the highest acceptable residual level per category, a statement, who approved
  it and when. Each approval is a new row; the latest applies. A category without a limit is shown
  as "no limit", never as acceptable.
- [ ] A risk is above the appetite when its residual level is higher than its category's limit.

**Tasks**
- [ ] An admin adds tasks to a risk, with an owner and a date. A task is a corrective action whose
  parent is a risk instead of a framework: same history, rules, "Mi trabajo" and due notices.

**Risk analyses**
- [ ] Each accepted analysis that no later one replaces shows in the register as one line, read live:
  title, highest residual level, threats per level, threats above the technology limit and next
  review. Nothing is copied. Its detail opens the analysis.

**Suppliers**
- [x] The register lists the active suppliers whose latest evaluation (`supplier-assessment.md`) gave
  a high or very high risk and that no risk answers to: none open, and none closed after that
  evaluation. A contributor records one from there, with the supplier already chosen; the title can
  be changed, and category, impact and likelihood are never proposed. Nothing is copied by itself.

**Seeing it together**
- [ ] The register lists open risks by residual level, with filters by category and state, and a
  matrix of residual impact by likelihood.
- [ ] `GET /orgs/{org}/risks/summary?on=` counts risks per category and level, and those above the
  appetite, without an evaluation, without an owner and with the review overdue. With a past date it
  counts what was recorded by the end of that day, so management can compare periods.
- [ ] Reviews due and risks without an evaluation appear in "Ahora", `GET /routines/due`, the monthly
  report and the dossier; the review date also in the daily digest, to the owner.
- [ ] `GET /orgs/{org}/risks/export.csv?lang=`, with formula injection neutralised.

## Out of scope

- Amounts of money, simulations and automatic levels.
- More categories, or categories that each organization defines.
- Importing risks (#587).
- Writing through API keys or the MCP server.

## Design notes

- `compliance/risk_register.py`. It reads the scale from `risk_method.py` and the table through
  `atesta_core.risk`. Each evaluation stores its method, so a later method does not reinterpret it.
- Tables: `risks` (identity and supplier), `risk_versions`, `risk_evaluations`, `risk_appetites`, all
  append-only.
- `corrective_actions.framework_key` becomes nullable and `risk_id` is added, with a check that
  exactly one is set. The functions that change an action take its parent.
- Writes to one risk hold an advisory lock, so versions and evaluations are ordered. A change names
  the version its form was opened on; if someone saved another since, it answers 409
  `compliance.risk_changed` and saves nothing.
- An acceptance above the limit stands while the limit is no stricter than the one it was given under
  and the category is the same. Otherwise the risk needs a decision again, and so does an accepted
  analysis. Accepting names the limit on screen; if it changed, the API answers 409
  `compliance.risk_limit_changed`.
- An empty register shows one panel, the first risk to record. The analyses and the limit appear with
  the first risk or accepted analysis.
- `risk_summary(session, org, on)` is exported for the management report.

## Limits

- The scale is qualitative and comes from a method for information systems. Its words suit any
  category, but the organization decides what "very high" means and can say so in the appetite's
  statement.
- A summary at a past date uses the date things were recorded, not the date a person says they
  happened.
- The page of a risk analysis does not show the technology limit. Its acceptance counts as given under
  the limit in force at that moment.

## Test plan

- **Postgres:** life of a risk, refusals, roles, tenant isolation, appetite, tasks in "Mi trabajo" and
  due notices, lines from analyses, summary at a past date, CSV, audit events.
- **Web:** record, evaluate, exceed the appetite, add a task, close; ES and EN, 1280 and 375 pixels,
  light and dark.
