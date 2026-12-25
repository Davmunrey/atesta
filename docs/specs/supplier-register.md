# Spec: supplier register

- Issue: #548. Builds on `recorded-routines.md`, `auditor-dossier.md`, `management-report.md` and `notifications.md`.
- Status: built (2026-12-24)

## Problem

An organization that prepares for an audit is asked which suppliers it depends on, what it agreed
with them and when it last looked at them. Today that list is a spreadsheet, and nobody is told
when a certificate expires.

Requirements that ask for it, all mapped to the common control `ctl.supplier_cloud_review`:

- **ENS (RD 311/2022, Anexo II):** op.ext.1, op.ext.2, op.ext.3 and op.nub.1.
- **NIS2:** Article 21(2)(d), read with 21(3).
- **DORA:** Article 28.

The register is one generic model (rule 9). No table, column or code path names a framework: a
framework reaches it through the evidence each review leaves on the common control.

**What Atesta never does:**
- decide whether a supplier is acceptable or a measure is met (ADR-005);
- contact a supplier, or open the links the organization records.

## Acceptance criteria

**Suppliers**
- [ ] **Record and edit (contributors and admins):**
  - name and the service it provides;
  - criticality: low, important or critical. The form says what each means;
  - whether it is a cloud service, and whether it handles personal data;
  - optionally: where the data is, its subcontractors, and its security contact;
  - a review period from 1 to 36 months;
  - optionally, the date the relationship ended, which cannot be in the future.
- [ ] **History:** every change is a new version. The latest one is current, and the page lists
  them with what changed. Saving without a change records nothing.
- [ ] **Ended suppliers** stay in the register, raise nothing that falls due, and take no more
  documents or reviews (409 `compliance.supplier_ended`) until the end date is removed.

**Contracts and certificates**
- [ ] **Add (contributors and admins):** a title, what it covers, a start date, an optional end
  date and an optional HTTPS link. A link that carries a credential is refused (rule 2, #256).
  - **A contract** also records which clauses it has, from a fixed list: service levels,
    responsibilities, security requirements, incident notice, audit right, subcontracting,
    vulnerability handling, continuity, and exit and return of data. The page shows the clauses
    that are not recorded, as a fact and not as a verdict.
  - **A certificate** also records who issued it.
- [ ] **About to end (#750):** a document in force whose end date is within 30 days shows a warning
  with that date, the same days `routines/due` uses. Only a later end date reads as settled.
- [ ] **Renew:** a new document may replace one of the same kind and supplier, which is withdrawn
  in the same step.
- [ ] **Withdraw (contributors and admins):** once per document (409
  `compliance.supplier_document_withdrawn`). It stays visible as withdrawn.

**Reviews**
- [ ] **Record (admins):** the date, not in the future; an outcome the person chooses (acceptable,
  acceptable with measures, or not acceptable); the impact if the supplier fails; and the measures
  agreed. The measures are required unless the outcome is acceptable. Reviews are append-only.
- [ ] **Current review:** the one with the latest review date, so recording an old review late
  does not replace a newer one. The next review is its date plus the review period.
- [ ] **Evidence:** each review writes a statement on `ctl.supplier_cloud_review`, in the
  language of the person who records it. It gives the supplier, criticality, outcome, impact,
  measures, and how many contracts and certificates are in force and past their end date.

**What falls due**
- [ ] `GET /orgs/{org}/routines/due` adds, for suppliers that have not ended:
  - `supplier_unreviewed`: never reviewed;
  - `supplier_review`: next review within 30 days, or overdue;
  - `supplier_document`: a document not withdrawn whose end date is within 30 days, or past.
    `item_id` names the document, because one supplier may have several.
- [ ] The same items show in "Ahora" and in the monthly report, which also counts suppliers
  reviewed in the month. API keys and the MCP server read them through `list_due`.
- [ ] The daily digest and the weekly summary count reviews and end dates.
- [ ] The auditor dossier lists the suppliers with their last review, and counts what is pending.

**Everywhere**
- [ ] Every table has RLS on `organization_id`; another organization's supplier is 404.
- [ ] Audit events: `supplier.created`, `supplier.updated`, `supplier.document_added`,
  `supplier.document_withdrawn`, `supplier.reviewed`. They carry no supplier name or free text.
- [ ] The page follows the records-page pattern (DESIGN.md), and "Registros" has a suppliers row.
- [ ] Every text in Spanish and English.

## Out of scope

- The DORA register of information in its official templates (Implementing Regulation (EU)
  2024/2956). This register does not hold every field those templates need.
- Questionnaires sent to suppliers, and scores of any kind (added later by `supplier-assessment.md`).
- Writing suppliers through API keys or the MCP server.
- Attaching files to a supplier. Evidence files are attached to the control.

## Design notes

Module `compliance`, file `suppliers.py`. Four tenant tables: `suppliers` (identity),
`supplier_versions`, `supplier_documents` and `supplier_reviews`. All are append-only except
`supplier_documents`, updated once to withdraw a document, as `training_campaigns` is to close.

## Test plan

- **Postgres:** roles, isolation between organizations, history, ended suppliers, replacement and
  withdrawal, the latest review by its date, the evidence statement, what falls due, the digest,
  the dossier and the report.
- **Web unit:** the sentence, the list, the detail page with clauses not recorded, the forms, the
  due items, ES and EN.
- **e2e:** record a supplier, a contract and a review, with axe at 375 and 1280 pixels.
