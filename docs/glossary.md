# Glossary

The words this repository uses, and their Spanish term, which the dossier, the policies and a Spanish
questionnaire use. Definitions explain how Atesta uses
a word; for a legal meaning, read the official text the pack cites.

## Atesta

| Term | In Spanish | Meaning here |
| --- | --- | --- |
| Framework | Marco | A law or standard an organization prepares for |
| Pack | | The versioned folder that holds one framework's content (`catalog/frameworks/`) |
| Requirement | Requisito; in the ENS, medida | One unit of a framework |
| Common control | Control | Something to have in place, written by Atesta, that serves requirements of several frameworks |
| Mapping | | The link between a requirement and a control, with its source and its reviewer |
| Candidate | Candidato | Content no qualified person has reviewed yet |
| Draft / released | Borrador / publicado | A pack's state. All are drafts today |
| Check | Comprobación | An automatic test the scanner runs |
| Finding | Hallazgo | One result of a check on one resource |
| Manual control | Control documental | A control only a person can review |
| Evidence statement | | A dated declaration, with an optional link. Atesta does not open the link |
| Self-assessment | Autoevaluación | What the organization says about each of its measures |
| Regression | | A control that passed and stopped passing |
| Corrective action | Acción correctiva | Something to fix, with an owner and a date |
| Dossier | Dossier | The record printed in the framework's own order, for the auditor |
| Verifiable copy | Copia verificable | A signed file of a dossier, or of its statement of applicability, that anyone checks at `/verify`. Not an electronic seal or signature in the sense of eIDAS |
| Entitlement | | What an organization's plan opens |
| Tenant | | In the code, an organization. In a connector, the customer's Microsoft or Google tenant |
| Operator | Equipo de Atesta | The Atesta team, in its own portal |

## Spanish and European compliance

| Term | Meaning |
| --- | --- |
| ENS | Esquema Nacional de Seguridad, Royal Decree 311/2022: the security framework of the Spanish public sector and its suppliers |
| Annex II | The part of the ENS that lists its 73 measures |
| Categoría BÁSICA, MEDIA, ALTA | A system's category. It decides which measures apply |
| Dimensions C, I, T, A, D | Confidentiality, integrity, traceability, authenticity and availability (disponibilidad) |
| Declaración de aplicabilidad | Statement of applicability: which measures apply, and why the others do not |
| Responsable de la seguridad | The security officer the ENS asks for, who signs that statement |
| CCN | Centro Criptológico Nacional. It publishes the CCN-STIC guides |
| CCN-STIC | The CCN's guides on applying the ENS |
| Perfil de cumplimiento | A set of measures the CCN defines for a kind of organization |
| INES | The CCN's yearly report on the state of security |
| PILAR, MAGERIT | The CCN's risk analysis tool, and the Spanish risk method behind it |
| BOE | Boletín Oficial del Estado: Spain's official gazette, the source of the ENS text |
| NIS2 | Directive (EU) 2022/2555 on cybersecurity, applied through national law |
| Transposition | The national law that applies a directive |
| DORA | Regulation (EU) 2022/2554 on the digital resilience of financial entities |
| RTS, ITS | Technical standards that detail DORA |
| GDPR (RGPD) | Regulation (EU) 2016/679 on personal data |
| LOPDGDD | Organic Law 3/2018, Spain's data protection law |

## Technical

| Term | Meaning |
| --- | --- |
| RLS | Row-level security: PostgreSQL filters rows by organization, whatever the query says |
| Tenant context | The organization a transaction works for, set only by `identity` |
| Prowler | The open source scanner Atesta runs, pinned to one version (ADR-002) |
| OCSF | The open format of the scanner's results |
| Golden test | It compares a run with a recorded, reviewed result |
| MCP | Model Context Protocol: how an AI agent uses Atesta's tools (ADR-016) |
| Fragment | A file in `changes/` that describes one change for the next release |
