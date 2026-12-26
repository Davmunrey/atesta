# Dashboard and framework readiness

Observed on 2026-12-26 at `main` `a074682b`, plus the changes of
the pull request that last edited this file.

This is an inventory of what the repository implements. It is not an assessment of any
customer, and merged code is not a deployed service: nothing runs on a server yet
(`docs/specs/eu-hosting.md`, `docs/specs/hosted-environment.md`). Every row names the spec and a test, so it can be checked.
When this file and `main` disagree, `main` is right and this file needs a pull request.

## What can be used now

Verified on the local stack (fake Cognito, local Postgres, fixture scans). "Spec" is a file in
`docs/specs/`; "test" is a file in `apps/api/tests/db/` unless a path says otherwise.

| Capability | Spec and test | Boundary |
| --- | --- | --- |
| Sign-in, organizations, members, invitations | `identity-auth.md`, `test_identity_http.py`, `test_invitation_flows.py` | Hosted sign-in with MFA is built and not deployed |
| Roles: owner, admin, member, and an external auditor with an end date | `rbac.md`, `test_rbac.py`, `test_route_sweep.py` | The auditor reads, and writes only questions on a measure and messages to the Grulla team |
| Organization home: a task list of what needs someone now, legal deadlines first; then one line per framework and the records | `console-unification.md`, `readiness-cockpit.md`, `test_overview.py`, `test_readiness.py` | Shows recorded rows only; nothing is estimated |
| Queue: the menu has three places, Queue, Records and Audit; the queue orders what waits for this person by now, this week and later, and a page opened from it leads to the next task | `queue.md`, `apps/web/tests/unit/queue.test.tsx`, `apps/web/tests/e2e/queue.spec.ts` | It lists what the home already lists; nothing is stored. An auditor has no queue. Records is one page with every register and how it stands |
| Guided start: a few questions propose the frameworks and the first tasks | `guided-start.md`, `test_start.py`, `apps/web/tests/e2e/guided-start.spec.ts` | It proposes; a person decides which frameworks apply |
| Frameworks followed, audit date and the pace it needs, and a home for each role | `home-goals.md`, `home-roles.md`, `test_framework_goals.py`, `apps/web/tests/unit/home-goals.test.tsx`, `apps/web/tests/unit/home-roles.test.tsx` | The pace is arithmetic on what is recorded, not a forecast |
| ENS scope, self-assessment per measure, reviewer analysis, statement of applicability export | `requirement-register.md`, `test_requirement_register.py` | The organization records its own assessment. Grulla proposes applicability from the BOE tables; a person decides |
| Framework detail: measure text, selection rules, expected evidence, guides, technical observations | `framework-detail.md`, `test_framework_detail.py` | A technical observation never makes a measure pass: every ENS measure keeps a manual control |
| Evidence statements with optional HTTPS links, per common control | `control-evidence-statements.md`, `test_evidence.py`, `test_control_workspace.py` | A statement is a declaration. Grulla does not fetch or verify the link |
| Evidence files: upload beside a control, and download after an integrity check | `evidence-file-uploads.md`, `test_evidence_files.py`, `apps/api/tests/test_evidence_store.py`, `apps/web/tests/unit/evidence-upload.test.tsx` | The S3 store has not run against AWS |
| Malware scanning of evidence files: a file is served only once the scanner reports it clean: clamd on OVHcloud, GuardDuty on AWS | `evidence-malware-scanning.md`, `test_evidence_malware.py`, `test_file_scan_job.py`, `test_antivirus_job.py`, `apps/api/tests/test_malware_events.py` | Neither scanner is deployed, so no customer file has been scanned yet. The local store marks files as not scanned |
| Manual control review that cites its evidence | `manual-control-review.md`, `test_control_reviews.py` | A person approves; the AI and the scanner never do (ADR-005) |
| Policies written from templates, approved and versioned | `written-policies.md`, `test_written_policies.py`, `apps/api/tests/test_policy_templates.py`, `apps/web/tests/unit/written-policies.test.tsx` | Drafts by AI are built and off (`ai-drafts.md`). No electronic signature |
| Recorded routines: access reviews, policies, training acknowledgements, incident register with reporting deadlines | `recorded-routines.md`, `incident-situations.md`, `test_routines.py`, `test_routines_b.py`, `test_incident_situations.py` | Deadlines are computed from what the organization recorded, including the cases that the Cyber Resilience Act and the AI Act define; Grulla sends nothing to an authority |
| Supplier register: criticality, contracts, certificates, reviews and what falls due | `supplier-register.md`, `test_suppliers.py`, `apps/web/tests/unit/suppliers.test.tsx`, `apps/web/tests/e2e/suppliers.spec.ts` | A person decides each outcome. Links are not opened |
| Reading a certificate, a contract or a policy and proposing its data | `document-reading.md`, `apps/api/tests/test_document_reader.py`, `test_document_readings.py`, `apps/web/tests/unit/document-reader.test.tsx`, `apps/web/tests/e2e/document-reader.spec.ts` | Rules, no AI. Measured on invented documents only. No scanned documents. Nothing is recorded until a person confirms |
| Internal audits: programme, findings, corrective actions from a finding, conclusion and what falls due | `internal-audits.md`, `test_internal_audits.py`, `apps/web/tests/unit/audits.test.tsx`, `apps/web/tests/e2e/audits.spec.ts` | A person grades each finding and states the auditor's independence. No recurring audits and no checklists per requirement |
| Tasks for people, someone in charge of each record, and a plan with dates that joins them with measures and what falls due | `work-plan.md`, `test_work_plan.py`, `apps/web/tests/unit/plan.test.tsx`, `apps/web/tests/e2e/plan.spec.ts` | No dependencies, hours or percentages. Closing a task proves nothing by itself (ADR-005) |
| External audits from one to the next: certification, surveillance and renewal, the steps before each date, and nonconformities until their correction is checked | `external-audits.md`, `test_external_audits.py`, `apps/web/tests/unit/audits.test.tsx` | A person gives the dates and decides. The auditor's report is linked, not read |
| Training by employee name with guides and reminders, and reports of suspicious events, without an account | `employee-training.md`, `test_employee_training.py`, `test_employee_reports.py` | The guides await a qualified reviewer. No simulated scam emails. No email has been sent in production |
| One inventory of assets, and links between failures, assets, services, suppliers and incidents | `linked-records.md`, `test_assets.py`, `test_record_links.py`, `apps/web/tests/unit/assets.test.tsx` | It shows what people linked, not whether a service really stops |
| Audit rehearsal: a sample Grulla picks, what an auditor would ask, read beside the sentence of the dossier it objects to, and a task for each gap | `audit-rehearsal.md`, `queue.md`, `test_audit_rehearsals.py`, `packages/core/tests/test_rehearsal.py`, `apps/web/tests/unit/rehearsals.test.tsx`, `apps/web/tests/e2e/rehearsals.spec.ts` | Fixed rules, no AI and no grade. It does not say an audit would be passed. An external auditor does not see it |
| Notice when a control that passed stops passing: email, the home and the due list | `control-regressions.md`, `test_scan_scoring.py`, `test_notify_events.py`, `apps/web/tests/unit/control-worsened.test.tsx` | Checked with recorded scan output; no real tenant scanned (#300) |
| Business continuity: impact analysis, plan, approvals and tests per service, and what falls due | `business-continuity.md`, `test_continuity.py`, `apps/web/tests/unit/continuity.test.tsx`, `apps/web/tests/e2e/continuity.spec.ts` | People state impacts, objectives and outcomes. Grulla runs no test. Dependencies are text, not linked to assets |
| Risk analysis with the MAGERIT v3 method: assets, threats, safeguards and residual risk | `risk-analysis.md`, `test_risk_analysis.py`, `packages/core/tests/test_risk.py`, `apps/web/tests/unit/risk-analysis.test.tsx` | Qualitative tables. The method content awaits a qualified reviewer. No PILAR files |
| Risk register: legal, financial, operational and technology risks, evaluation, limit, tasks and reviews, fed by accepted risk analyses | `risk-register.md`, `test_risk_register.py`, `apps/web/tests/unit/risk-register.test.tsx`, `apps/web/tests/e2e/risks.spec.ts` | A person decides every impact, likelihood and limit. The scale is qualitative, with no amounts of money. The method content awaits a qualified reviewer |
| Governance: objectives with their indicator, committees, minutes, decisions and the management review | `governance.md`, `test_governance.py`, `apps/web/tests/unit/governance.test.tsx`, `apps/web/tests/e2e/governance.spec.ts` | A person sets each target, writes the minutes and approves them. No signature, invitations or attachments |
| Privacy registers: processing activities, processors, impact assessments, rights requests with their time limits, and data breaches on the incident | `privacy-register.md`, `test_privacy.py`, `apps/api/tests/test_privacy_rules.py`, `apps/web/tests/unit/privacy.test.tsx`, `apps/web/tests/e2e/privacy.spec.ts` | Official texts are quoted; the labels and explanations await a legal review and the app says so. A person decides every outcome. Grulla sends nothing to an authority or to the person who asks |
| Register of AI systems: what each one is for, who answers for it and can stop it, and an administrator's assessment of each version | `ai-systems.md`, `test_ai_systems.py`, `apps/api/tests/test_ai_rules.py`, `apps/web/tests/unit/ai-systems.test.tsx` | Official texts are quoted; the labels await a legal review and the page says so. Grulla never proposes a category. It does not find AI systems by itself, and the documentation a provider owes is not covered |
| Auditor dossier | `auditor-dossier.md`, `test_dossier.py` | Printed from recorded rows; no conformity statement |
| Questions from the external auditor on a measure, the organization's answers, and samples of measures closed as enough or not enough, which the dossier repeats | `auditor-questions.md`, `test_audit_questions.py`, `apps/web/tests/unit/audit-questions.test.tsx` | Text only. The auditor gets no email when an answer arrives |
| Dossier and monthly report as Word, Excel, Markdown or CSV | `document-downloads.md`, `apps/web/tests/unit/document.test.ts` | The files are not signed. PDF comes from the browser's print dialog |
| The name and logo of who prepares the work, on the dossier, the report and the notices | `consultancy-brand.md`, `test_brand.py`, `apps/web/tests/e2e/consultancy-brand.spec.ts` | No own subdomain or colours |
| Answers to clients' security questionnaires, proposed from what is recorded | `client-questionnaires.md`, `test_client_questionnaires.py`, `packages/core/tests/test_client_questions.py`, `apps/web/tests/e2e/client-questionnaires.spec.ts` | Fixed rules, no AI. A person accepts each answer. Grulla sends nothing to the client. No Word or PDF questionnaires |
| Verifiable copy of a dossier, and the public page that checks it without an account | `verifiable-dossier.md`, `test_dossier_copies.py`, `apps/web/tests/unit/verifiable-copy.test.tsx`, `apps/web/tests/e2e/verifiable-copy.spec.ts` | Off until the installation has a signing key (ADR-021). It proves origin and integrity, not that what was declared is true. No electronic seal or time stamp |
| Monthly management report, with six months of change, risk, corrective actions and objectives, and its email on the first of the month | `management-report.md`, `test_report.py`, `test_notify_monthly.py`, `apps/web/tests/unit/report.test.tsx` | Counts only. Past months replay the assessments; risk, actions and objectives are as of today |
| INES: maturity levels, the status report's figures and the year's incident file | `status-report-exchange.md`, `test_status_report.py`, `packages/core/tests/test_maturity.py`, `packages/core/tests/test_incident_file.py` | Grulla sends nothing. The live INES platform has never been tried |
| Regulatory watch: amendments of the Spanish and EU acts behind a framework, and the measures involved | `law-watch.md`, `test_law_changes.py`, `apps/api/tests/test_law_watch.py`, `apps/api/tests/test_law_watch_eu.py`, `apps/web/tests/e2e/law-changes.spec.ts` | The Publications Office check ran live on 2026-12-26. The first run against the live BOE API is pending |
| From ISO/IEC 27001 to ENS: what CCN-STIC 825 relates | `framework-crosswalk.md`, `test_crosswalks.py`, `apps/api/tests/test_crosswalk.py` | A candidate until reviewed. It never changes an assessment |
| Official forms: the DORA register of information filled in from the supplier register, checked and exported as the EBA's CSV package | `official-forms.md`, `test_forms.py`, `packages/core/tests/test_forms.py`, `apps/web/tests/unit/official-form.test.tsx`, `apps/web/tests/e2e/official-form.spec.ts` | Grulla sends nothing. No package has been submitted to an authority. No Excel workbook, which the CNMV asked for in 2026 |
| Incident reports and cyber threat notifications of DORA, filled in from an incident and returned in the CNMV's Excel workbook | `incident-reports.md`, `test_authority_reports.py`, `packages/core/tests/test_reports.py`, `packages/core/tests/test_workbook.py`, `apps/web/tests/unit/authority-report.test.tsx`, `apps/web/tests/e2e/authority-report.spec.ts` | Grulla sends nothing. No report has been submitted to an authority. The person brings the blank workbook. No aggregated report |
| Supplier assessments: own questionnaires, answers through an expiring link without an account, an explained risk level and follow-up | `supplier-assessment.md`, `packages/core/tests/test_supplier_risk.py`, `test_supplier_assessments.py`, `apps/web/tests/unit/supplier-assessments.test.tsx`, `apps/web/tests/e2e/supplier-assessments.spec.ts` | Answers are the supplier's own statements; a person checks them and decides. Grulla sends no email to suppliers and takes no files from them |
| Evidence asked for through an expiring link, answered without an account and accepted or discarded by a member | `evidence-requests.md`, `test_evidence_requests.py`, `apps/web/tests/unit/evidence-requests.test.tsx`, `apps/web/tests/e2e/public-links.spec.ts` | Text and one HTTPS link, no files. Grulla does not check who answered and sends no email |
| Public trust page: what an admin picks, while the records support it | `trust-page.md`, `test_trust_page.py`, `apps/web/tests/unit/trust-page.test.tsx`, `apps/web/tests/e2e/public-links.spec.ts` | Certificates are the organization's own statement. No own domain, and search engines are asked not to list it |
| Import from Excel or CSV: the self-assessment of any framework, the suppliers and the assets of a risk analysis, with a preview by row | `spreadsheet-import.md`, `apps/api/tests/test_spreadsheet_file.py`, `test_spreadsheet_import.py`, `test_asset_import.py`, `apps/web/tests/unit/import.test.tsx`, `apps/web/tests/e2e/import.spec.ts` | The file is not stored. Rows with errors are left out, and changes need a tick. Contracts, certificates and reviews, and the threats of a risk analysis, are not imported |
| Portfolio for people in several organizations | `consultancy-portfolio.md`, `test_portfolio.py`, `apps/web/tests/e2e/portfolio.spec.ts` | One request; the API reads each organization in its own context, at most 250 per request (ADR-012 amendment 10) |
| One API token for each of several clients, made in one step from the portfolio | `api-integrators.md` (part D), `apps/web/tests/unit/client-tokens.test.tsx`, `apps/web/tests/e2e/portfolio.spec.ts` | Each client keeps its own token. Several cannot be revoked or renewed at once |
| Activity log, assignments, "My work" | `insights.md`, `rbac.md`, `test_audit.py`, `test_rbac.py` | Audit events are append-only |
| Drafts by AI of a policy section, an answer to a client and what to look at in an internal audit | `ai-drafts.md`, `test_ai_drafts.py`, `packages/core/tests/test_ai_text.py`, `apps/web/tests/unit/ai-drafts.test.tsx` | Off: no provider is configured. Tested against a scripted model. A person edits and approves each draft |
| API keys with scopes, a rate limit and a usage log | `api-keys-v2.md`, `test_api_keys_v2.py`, `test_key_reads.py`, `test_key_writes.py` | A key reaches only its own organization, works while its creator is an owner or admin, and is revoked when they leave |
| Evidence ingestion API and ready-made scripts | `evidence-ingestion-api.md`, `test_ingestion.py` | Statements only; a link that is a credential is refused |
| MCP server for AI agents, local | `mcp-server.md`, `mcp-oauth.md`, `test_mcp_contract.py`, `test_agent_grants.py`, `apps/mcp/` | The hosted server is not available. OAuth for it is built and off; its console screen shows only once an agent is approved (ADR-016 amendment 1). An agent proposes; a person confirms (`test_proposals.py`) |
| Email notices, daily digest, weekly summary, one-click unsubscribe | `notifications.md`, `test_notifications.py`, `test_notify_daily.py`, `test_notify_events.py`, `apps/api/tests/test_notification_mail.py` | Locally, mail is written to a directory. The SES sender (#223) is built and has never sent: it needs the domain and AWS |
| Webhooks: signed notices of what changes, with retries and a delivery log | `api-integrators.md`, `test_webhooks.py`, `apps/api/tests/test_webhook_send.py`, `apps/web/tests/unit/webhooks.test.tsx` | Ids only, never content. Off until the installation has its key |
| Slack and Teams: notices, what is due, assigning a measure and reporting an incident | `chat-notices.md`, `chat-desk.md`, `test_chat.py`, `test_chat_desk.py`, `apps/web/tests/unit/chat.test.tsx` | Tried against simulators, never with real accounts. Grulla reads no conversation (ADR-020) |
| Sign-in with Microsoft and Google | `company-sign-in.md`, `test_company_session.py`, `apps/api/tests/test_company_sign_in.py` | Off by default, never tried against the real services. No SAML |
| Deleting one's own account | `account-deletion.md`, `test_account_deletion.py`, `apps/web/tests/unit/account.test.tsx` | The deletion in the sign-in service has never run against AWS |
| Plans by size of staff, each with every framework | `billing-entitlements.md`, `test_billing.py`, `catalog/plans.yaml` | No payment provider. The operator portal sets the plan; prices are not in this repository |
| Data export with a ZIP of the evidence files, organization closure, erasure of rows and files after 30 days | `organization-closure.md`, `test_org_closure.py`, `test_files_export.py`, `test_erasure_runner.py` | Erasure is requested and approved in the operator portal; a scheduled runner executes it as `atesta_owner`. It has never run in AWS |
| Invitations by email, handing over a leaver's work, help from the Grulla team, a pause, the end of the trial, the state of the service and a certificate of erasure | `customer-experience.md`, `test_invited_person.py`, `test_handover.py`, `test_support.py`, `test_trial.py`, `test_leaving.py`, `apps/web/tests/unit/service-status.test.tsx` | People write the state of the service; it is not a monitor, and the same installation serves it |
| Operator portal for the Grulla team: organizations, plans, billing details, suspension, closure, erasure, staff and the operations log | `operator-portal.md`, `apps/operator/tests/test_organizations.py`, `apps/operator/tests/test_actions.py`, `apps/operator-web/tests/e2e/organizations.spec.ts` | Organization metadata only, never content (ADR-017). Run only against the local staff pool |
| Microsoft 365 connection: sign-in, admin consent, read-only verification, activation | `scanner-connectors.md`, `web-connections.md`, `test_m365_onboarding.py`, `test_m365_activation.py`, `test_connection_verification.py` | Not run against a customer tenant. The live golden test is Gate B in `ROADMAP.md` |
| Google Workspace connection: scopes to authorize, super admin, verification with hourly retries | `web-connections.md`, `test_google_onboarding.py`, `apps/web/tests/unit/connections-view.test.tsx` | Grulla creates each customer's service accounts with a script (`docs/runbooks/google-workspace.md`). Not run against a real domain |
| Scans: queue, one container per scan, ingestion, scoring snapshots | `scanner-connectors.md`, `test_scan_jobs.py`, `test_scan_ingest.py`, `test_scan_scoring.py`, `apps/api/tests/test_aws_scan_runner.py` | The Fargate runner, per-customer scan roles and egress allowlist are built (#444, #453, #454) and have never run in AWS |
| Applications connected with a read-only key: 30 products, each a file in `catalog/connectors/` | `connector-definitions.md`, `test_connectors.py`, `apps/web/tests/unit/connectors.test.tsx` | None has met a real account. A key that can do more than the file allows is refused |
| Accounts read from each connected system, with joiners, leavers and role changes confirmed by a person | `account-reading.md`, `test_account_reading.py`, `test_scan_accounts.py`, `test_removal_checks.py`, `apps/web/tests/unit/accounts.test.tsx` | Microsoft 365, Google Workspace and 17 applications, never with a real account. Grulla disables nothing (rule 1) |
| Guides to upload evidence by hand from services without a connector | `manual-evidence-guides.md`, `test_by_hand.py`, `apps/web/tests/unit/by-hand.test.tsx` | Written from each vendor's documentation, not from an account. Grulla does not read the file |
| Assistant that answers from the catalog with citations | `assistant.md`, `apps/web/tests/e2e/assistant.spec.ts` | It uses no AI model |
| Public site: landing, product, ENS, security, consultancies, API and MCP docs, legal pages | `landing-legal.md`, `public-api-docs.md`, `apps/web/tests/e2e/public-pages.spec.ts` | Legal pages are drafts until a lawyer reviews them; `pnpm check-legal` gates release |
| The product in English, and what an organization sends out in English or Spanish | `english-only.md`, `test_outgoing_language.py`, `apps/api/tests/test_product_language.py`, `apps/web/tests/unit/outgoing.test.tsx` | Official text published only in Spanish stays in Spanish |

## Framework packs

Counted from `catalog/frameworks/`; `apps/api/tests/test_readiness_inventory.py` fails when a count
below differs. Every pack is `status: draft` with
`assessment_enabled: false`; the catalog schema accepts nothing else today
(`apps/api/src/atesta_api/modules/compliance/catalog_schema.py`). A mapping counts as reviewed
when it names its reviewer.

| Pack | Version | Requirements | Mappings (reviewed) | Still missing |
| --- | --- | --- | --- | --- |
| ENS, RD 311/2022 | `2024-11-06.draft12` | 73 Annex II measures, Spanish | 118 (9) | Qualified review; articles, technical instructions and audit rules; release |
| NIS2, Directive (EU) 2022/2555 | `2022-2555.draft10` | 23, Spanish and English | 59 (3) | Spanish transposition; qualified review |
| NIS2 Implementing Regulation (EU) 2024/2690 | `2024-2690.draft5` | 162, Spanish and English | 310 (0) | Qualified review |
| GDPR, Regulation (EU) 2016/679 | `2016-679.draft8` | 50, Spanish and English | 116 (3) | Qualified review |
| LOPDGDD security provisions | `lo-3-2018.draft2` | 6, Spanish | 8 (0) | Qualified review |
| DORA, Regulation (EU) 2022/2554 | `2022-2554.draft11` | 22, Spanish and English | 75 (4) | Qualified review; Article 10 of 2024/1772 |
| DORA RTS (EU) 2024/1773, ICT supplier contracts | `2024-1773.draft1` | 10, Spanish and English | 22 (0) | Qualified review |
| DORA RTS (EU) 2024/1774, ICT risk management | `2024-1774.draft4` | 41, Spanish and English | 130 (0) | Qualified review |
| DORA ITS (EU) 2024/2956, register of information | `2024-2956.draft2` | 21, Spanish and English | 34 (0) | Qualified review; a package accepted by an authority |
| DORA RTS (EU) 2025/301, incident reports | `2025-301.draft1` | 6, Spanish and English | 8 (0) | Qualified review |
| DORA ITS (EU) 2025/302, incident report templates | `2025-302.draft2` | 13, Spanish and English | 18 (0) | Qualified review; a report accepted by an authority |
| DORA RTS (EU) 2025/532, subcontracting | `2025-532.draft1` | 6, Spanish and English | 13 (0) | Qualified review |
| DORA RTS (EU) 2025/1190, threat-led penetration testing | `2025-1190.draft1` | 18, Spanish and English | 37 (0) | Qualified review |
| Cyber Resilience Act, Regulation (EU) 2024/2847 | `2024-2847.draft2` | 36, Spanish and English | 72 (0) | Qualified review; implementing acts and harmonised standards |
| EU AI Act, Regulation (EU) 2024/1689 | `2024-1689.2026-07-27.draft1` | 36, Spanish and English | 78 (0) | Qualified review; guidelines and harmonised standards |
| NIST CSF 2.0 | `2.0.draft1` | 106 subcategories, Spanish and English | 201 (0) | Qualified review |
| ISO/IEC 27701:2025 | `2025.draft1` | 108 identifiers with Grulla guides, no ISO text | 203 (0) | Check against a licensed copy; qualified review |
| ISO/IEC 27017:2026 | `2026.draft1` | 37 identifiers with Grulla guides, no ISO text | 73 (0) | Check against a licensed copy; qualified review |
| ISO/IEC 27018:2025 | `2025.draft1` | 25 identifiers with Grulla guides, no ISO text | 46 (0) | Check against a licensed copy; qualified review |
| ISO/IEC 42001:2023 | `2023.draft1` | 70 identifiers with Grulla guides, no ISO text | 134 (0) | Check against a licensed copy; qualified review |
| ISO/IEC 27001:2022 | `2022-amd1-2024.draft3` | 123 identifiers with Grulla guides, no ISO text | 232 (0) | Check against a licensed copy; qualified review |
| SOC 2 | `2017-tsc-2022.draft3` | 61 identifiers with Grulla guides, no AICPA text | 145 (0) | Check against an authorized copy; qualified review |
| Cyber Essentials v3.3 | `3.3.draft1` | 30, English, with Grulla guides | 77 (0) | Qualified review |
| VDA ISA 2027 (TISAX) | `2027.draft1` | 77 control questions, English, with Grulla guides | 158 (0) | Legal review of the licence's terms; qualified review |

- **Common controls:** 60 in `catalog/controls/`: 26 documentary (`manual: true`) and 34 technical,
  34 of them with a pinned scanner check or a connector's. Controls are shared across packs (ADR-011).
- **Sources:** each pack with requirements has a `SOURCES.md` and a `coverage.yaml` ledger of its
  official source. The ENS hashes can be recomputed from `source_records.json`
  (`apps/api/tests/test_ens_boe.py`).
- **Scanner:** Prowler 5.52.0, pinned (`scanner/expected/5.52.0/`).

## Not built, or built and not released

- **Hosted environment.** Production will be on OVHcloud in the EU, with sign-in, email and alarms in AWS
  (ADR-022, `eu-hosting.md`). It is written in `infra/ovh`, rehearsed on test machines and not applied;
  `docs/runbooks/deploy-ovh.md` has the steps. The AWS code in `infra/envs` is kept for a customer that needs data in
  Spain (`hosted-environment.md`, `docs/runbooks/deploy.md`).
- **Live tenant collection.** No customer or test tenant has been scanned end to end (Gate B).
  The live goldens for Prowler 5.52.0 are open (#300).
- **Email in production.** The SES sender has never sent (#223).
- **Payments.** None, by decision: customers are invoiced outside the app (ADR-009 amendment 3).
- **AI.** Drafts by AI are built and off: no provider is configured and no real model has been called
  (`ai-drafts.md`, ADR-010).
- **Device agent.** Designed (`device-agent.md`, ADR-014) and not built.
- **Released packs.** None. A pack is released by the owner after qualified review
  (AGENTS.md, "Owner decisions").
- **Penetration test, restore drill and a status page on another provider.** Gate A in `ROADMAP.md`.

## Reading the requirement states

`pass` means the recorded requirement passed within its recorded scope and date. `fail` means at
least one mapped control failed. `manual` means a documentary review or missing control data; it
is not an approval. `not_applicable` is a recorded outcome, never inferred from missing data.
The four values are `Status` in `packages/core/src/atesta_core/scoring.py`. On screen they read
Passed / Not passed, never "compliant" (`claims-honesty.md`).

Catalog and score versions are distinct. When they differ, original outcomes are kept and
current guidance is labelled; history is never rebuilt with newer mappings.

## Where the work is tracked

Open work is in the [issue tracker](https://github.com/Davmunrey/grulla/issues), its order and
gates in [ROADMAP.md](../../ROADMAP.md), and what each release changed in
[CHANGELOG.md](../../CHANGELOG.md) and `changes/`. This file keeps no list of pull requests.
