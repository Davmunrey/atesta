# Spec: a register of AI systems

- Issue: #878. Builds on `linked-records.md` (the asset inventory), `privacy-register.md` (official texts as
  content) and `supplier-register.md`.
- Requirement ids: none new.
- Status: built (2026-12-26), not deployed. The owner asked for it on 2026-12-26 ("Sigue integrando
  cumplimiento normativo").
- ADRs: ADR-005 (a person decides), ADR-011 (no framework in code), ADR-012 (tenant tables).

## Problem

`ctl.ai_governance` carries 28 of the 36 requirements of the EU AI Act pack and 47 of the 70 of ISO/IEC 42001.
Its guide asks for an inventory of the AI systems in use, an assessment of each one before it is used and on
each change, and the person who oversees it. Grulla has no place for any of it, so the only evidence is a
file somebody uploads.

## Acceptance criteria

**The register**
- [x] `/app/ai-systems` lists each system with what it is for, its supplier, who answers for it, its use
  (planned, in use, ended) and what its assessment says. Each change is a new version, and one that is no
  longer used stays, with its date.
- [x] A system records: name, purpose, the roles of the organization, supplier (from the supplier register),
  model, data, whether the data is personal, the people it affects, who answers for it, who can stop it and
  how, and the dates its use starts and ends. Only the name and the purpose are required.
- [x] Two systems that have not ended cannot share a name, compared without case, accents or extra spaces.
- [x] Saving on a version that somebody else changed is refused (409 `compliance.ai_system_changed`).

**The assessment (administrators)**
- [x] It records the official categories the system falls under, or none; what it can cause to people; the
  measures; the decision (go ahead, or do not use it) with its reasons and date; and an optional next review.
- [x] It is about the version the person read (409 otherwise). Assessments are never edited: a new one
  replaces the last.
- [x] The page shows the official text of each category, role and date. Grulla never proposes a category and
  never says that a system is high-risk or prohibited.
- [x] It writes an evidence statement on `ctl.ai_governance` with the system, the categories, the decision, who
  decided and when.
- [x] A later change of the roles, purpose, supplier, model, data, people or oversight asks for a new
  assessment. A new name, owner or date does not.

**What falls due**, in both `due_items`:
- [x] `ai_system_assessment`: a system in use with no assessment, or that changed after it. No date, so only
  the console, the report and the portfolio show it.
- [x] `ai_system_stopped`: a system still in use after a decision not to use it. No date either. Editing
  the record does not lift it: only a new assessment, or the date it stopped being used, does.
- [x] `ai_system_review`: the next review, within 30 days or overdue; the digest announces it too.

**Everywhere**
- [x] Contributors keep the register, administrators assess, auditors read. Another organization's system is
  404. Audit events carry keys and counts, never names or free text.
- [x] The console menu shows it when a followed framework maps a requirement to `ctl.ai_governance`.
- [x] The three tables leave with the organization's data export.

## Out of scope

- The conformity assessment, technical documentation and registration that providers of high-risk systems owe.
- Finding AI systems by scanning.
- The auditor's dossier: the evidence statements reach it as any other evidence does.
- An assessment as long as the fundamental rights impact assessment: the page quotes what the official one
  contains, and the organization uploads it as evidence.

## Design notes

- **Module** `compliance`: `ai_systems.py`, `ai_system_models.py`, `ai_rules.py` and `ai_rules.yaml`. The module `ai`
  is Grulla's own assistant and has nothing to do with this register.
- **Tables,** append-only with RLS: `ai_systems`, `ai_system_versions`, `ai_system_assessments`.
- `ai_rules.yaml` holds Grulla's short labels and the official texts in Spanish and English, copied from the
  consolidated text of 27 July 2026. `reviewed_by` is empty and the page says so. The API checks the keys, so a
  change in the rules needs no migration; a key that later leaves the file still reads as its key.
- **Security:** no new scope, dependency or outbound call. Free text never reaches logs or audit events.

## Test plan

- **Content:** each key once, both languages, a citation for each text, the sources' hashes, no reviewer.
- **Postgres:** roles, another organization, history, the name, the stale version, the states, evidence in the
  organization's language, what falls due and its notices, audit events without content.
- **Web:** list, detail, the assessment form, the official texts, empty and error states.
