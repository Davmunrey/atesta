# Spec: internal audits

- Issue: #597. Builds on `requirement-register.md` (corrective actions), `supplier-register.md`,
  `auditor-dossier.md`, `management-report.md` and `notifications.md`.
- Status: built (2026-12-24)

## Problem

An organization that prepares for a certification must audit itself first: on a programme, with
someone who does not run what they audit, and following up what was found. Atesta keeps corrective
actions but not the audits they come from, so the programme and its reports live in a spreadsheet.

Requirements that ask for it, all mapped to the common control `ctl.internal_audit_review`:

- **ISO/IEC 27001:2022:** 9.2.1, 9.2.2 and A.5.35.
- **DORA:** Article 6(6) (audits on a regular basis, following an audit plan, by independent
  auditors) and 6(7) (a formal follow-up of the findings).

The register is one generic model (rule 9). An audit names the frameworks it covers as data, by
key, and no table, column or code path names one.

**What Atesta never does:**
- audit anything, grade a finding or decide whether an auditor is independent (ADR-005). It records
  what a person states;
- open the report the organization links to.

## Acceptance criteria

**Programme**
- [x] **Plan and change (admins):**
  - what is audited, with a title and a scope;
  - the criteria it is audited against;
  - optionally, the frameworks it covers, among those the organization can open;
  - optionally, who will audit;
  - the planned date.
- [x] A change names the version the form was opened on: if someone changed the plan meanwhile, it is
  refused (409) and nothing is overwritten.
- [x] **History:** every change is a new version and the page lists them with what changed. Saving
  without a change records nothing.
- [x] **Cancel:** a planned audit is cancelled by recording the reason in the plan, and resumed by
  removing it. A cancelled audit stays in the register, raises nothing that falls due and takes no
  findings or conclusion (409 `compliance.audit_cancelled`).

**Findings**
- [x] **Record (contributors and admins):** its kind (major nonconformity, minor nonconformity or
  observation), a title and the evidence that supports it. The person chooses the kind.
- [x] **Withdraw (contributors and admins):** once, before the audit is concluded, when it was
  recorded by mistake. It stays visible as withdrawn. A finding that has a corrective action is
  not withdrawn (409 `compliance.audit_finding_has_action`).
- [x] **Corrective action (admins):** a finding opens one corrective action, before or after the
  conclusion, in a framework the organization can open, with an optional requirement, owner and
  date. The action follows the corrective actions spec from there, and the audit shows its state.

**Conclusion**
- [x] **Conclude (admins), once:** the date it finished, not in the future; who audited; how they
  are independent of what they audited; the conclusion; and an optional HTTPS link to the report. A
  link that carries a credential is refused (rule 2, #256).
- [x] **Fixed afterwards:** a concluded audit takes no change to its plan or findings (409
  `compliance.audit_concluded`). Changes to one audit run one at a time, so no finding is recorded
  while it is being concluded.
- [x] **Evidence:** the conclusion writes a statement on `ctl.internal_audit_review`, in the
  language of the person who records it: scope, criteria, auditor, independence, how many findings
  of each kind, and the conclusion.

**What falls due**
- [x] `GET /orgs/{org}/routines/due` adds:
  - `internal_audit`: an audit neither concluded nor cancelled whose planned date is within 30 days,
    or past;
  - `audit_finding`: a nonconformity of a concluded audit with no corrective action. `item_id` names
    the finding. An observation asks for nothing.
- [x] The same items show in "Ahora" and in the monthly report, which also counts the audits
  concluded in the month. API keys and the MCP server read them through `list_due`.
- [x] The daily digest and the weekly summary count planned dates.
- [x] The auditor dossier of a framework lists the audits concluded in the last year and those
  planned, when they cover that framework or name none, and counts what is pending. An
  older one with an unanswered nonconformity stays listed, and the counts cover the same audits.

**Everywhere**
- [x] Every table has RLS on `organization_id`; another organization's audit is 404.
- [x] Audit events: `internal_audit.created`, `internal_audit.updated`,
  `internal_audit.finding_recorded`, `internal_audit.finding_withdrawn`,
  `internal_audit.finding_actioned` and `internal_audit.concluded`. They carry no title, name or
  free text.
- [x] The page follows the records-page pattern (DESIGN.md), and "Registros" has an audits row.
- [x] Every text in Spanish and English.

## Out of scope

- Audit checklists per requirement, and sampling.
- Recurring audits created automatically: a person plans each one.
- The external certification audit: [external-audits](external-audits.md) added it to this register.
- Writing audits through API keys or the MCP server.
- Attaching files to an audit. The report is linked, or attached to the control as evidence.

## Design notes

Module `compliance`, file `audits.py`. Four tenant tables: `internal_audits` (identity),
`internal_audit_versions` (the plan), `internal_audit_findings` and `internal_audit_reports`
(one per audit). All are append-only except `internal_audit_findings`, updated once to withdraw a
finding or to name its corrective action.

`corrective.py` exposes the creation of an action as a function, so a finding opens one with the
same checks and audit event as the framework page.

## Test plan

- **Postgres:** roles, isolation between organizations, history, cancelled and concluded audits,
  withdrawal, the corrective action of a finding, a finding racing the conclusion, the evidence
  statement, what falls due, the digest, the dossier and the report.
- **Web unit:** the sentence, the list, the detail page, the forms, the due items, ES and EN.
- **e2e:** plan an audit, record a finding and conclude it, with axe at
  375 and 1280 pixels.
