# Spec: the console menu (2026-12-24)

- Issue: #616. Builds on `console-shell.md`, `home-goals.md` and ADR-011.
- Since #733 these sections sit under three places, Queue, Records and Audit, and since #844 the place Records has one list
  and a page of its own (`/app/records`) instead of three sections and "More records": see `queue.md`. An auditor has the
  menu below as it is.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one).
  The owner asked for "todo lo que queda para ser GRC tool" and "facilitación, como si fueras un
  cliente" on 2026-12-24, and left the decisions to the project ("tú siempre decides").

## Problem

The menu has 15 entries and the GRC pieces under way add more. Grouped as before, one section would hold ten entries,
and a small organization would see records that nothing asks it to keep.

## The menu

Three loose entries and five sections. A piece adds one entry at most, in the section below.

| Section | Entry | Common control of its records | State |
|---|---|---|---|
| (none) | Resumen | | built |
| (none) | Mi trabajo | | built |
| (none) | Plan (not for auditors, `work-plan.md`) | | built |
| Cumplimiento | Marcos (regulatory changes inside) | | built |
| Cumplimiento | Políticas | `ctl.security_governance` | built |
| Cumplimiento | Gobierno | `ctl.security_governance` | built |
| Cumplimiento | Privacidad | `ctl.privacy_management` | built |
| Riesgos | Riesgos (analysis and company-wide register) | `ctl.risk_analysis` | built |
| Riesgos | Proveedores | `ctl.supplier_cloud_review` | built |
| Riesgos | Continuidad | `ctl.continuity_restore` | built |
| Riesgos | Incidentes | `ctl.incident_response` | built |
| Personas | Miembros (invitations inside) | | built |
| Personas | Formación | `ctl.people_awareness` | built |
| Personas | Revisiones de acceso | `ctl.access_review` | built |
| Auditoría | Auditorías | `ctl.internal_audit_review` | built |
| Auditoría | Simulacro (not for auditors, `audit-rehearsal.md`) | | built |
| Auditoría | Cuestionarios de clientes (not for auditors, `client-questionnaires.md`) | | built |
| Auditoría | Informe mensual | | built |
| Auditoría | Preguntas del auditor (for the rest, once there is a question) | | built |
| Auditoría | Actividad | | built |
| Organización | Conexiones, Integraciones, Ajustes | | built |
| Organización | Trust page (for contributors, `trust-page.md`) | | built |

To add an entry: one line in `useSections` (`console-shell.tsx`), one in `RECORDS` (`compliance/records.py`) when it
keeps records, and this table.

## Acceptance criteria

- [ ] The menu shows the sections above, each entry by role as before.
- [ ] A record that holds nothing, and whose common control no followed framework maps to, moves to "Más registros", folded
  at the end with its count. Unsigned mappings count, so the menu never hides what a framework may ask for. No rule names a
  framework (ADR-011).
- [ ] A record that has been used keeps its place: records are append-only, so a row once written stays.
- [ ] The menu is shown once the answer arrives, so no entry moves from under a person (issue 700). If it fails, nothing is folded.
- [ ] The folded group is open on the page the person is on. In the icon rail its icons stay in sight.
- [ ] Every page is in the search, folded or not. Invitations are reached from Miembros.

## API

`GET /api/v1/orgs/{org_id}/record-use`, every role: `[{key, needed, used}]`. No counts and no content.

## Out of scope

Letting each person arrange the menu, and pinning entries.

## Test plan

Database tests for `needed` and `used` (followed or not, another organization); unit tests for the groups, the folding, the
open page and a failed answer; the shell's browser test at 375, 768 and 1280, light and dark.
