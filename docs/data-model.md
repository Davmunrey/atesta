# Data model

What Grulla stores, which module owns it and the rules every table follows. Columns, policies and
grants are not copied here: the models are in each module's `models.py`, and
`apps/api/src/atesta_api/platform/schema_snapshot.json` is the reviewed snapshot that CI compares
with a real database.

Tables as of migration `0090`.

## Kinds of table

ADR-012 closes this list. A table that fits none of them needs an amendment first.

| Kind | Tables | Rule |
| --- | --- | --- |
| Tenant root | `organizations` | One row per customer |
| Tenant | Everything an organization records | `organization_id` is required, with row-level security |
| Global identity | `users` | One person can belong to several organizations; seen by themselves and their co-members. `deletion_requested_at` marks an account for the erasure command |
| Catalog | `frameworks`, `requirements`, `controls`, `checks`, `control_checks`, `mappings` | Same for everyone; the application only reads |
| Outbox | `service_notices` | Has `organization_id` but **no row-level security**: the operator service adds a row and the worker reads all of them. Ids and a kind only, never content (ADR-012 amendment 12) |
| Service status | `service_incidents`, `service_incident_updates` | About Grulla, never about a customer: the public status page. The customer application only reads; the operator service adds rows and nobody changes them |
| Queue | Procrastinate's own | Ids only in job arguments; no row-level security |
| Operator | `operator_staff`, `operator_audit_events`, `erasure_requests`, `erasure_receipts`, `erasure_certificates` | The customer application has no privilege. Only the erasure command reads the certificates' addresses |

## Rules

- **Every query of a tenant table runs in one organization's context.** Without it, the database
  returns no rows. The outbox, queue and operator tables have no such net.
- **History is added, not overwritten.** Assessments, reviews, evidence, versions and audit events are
  new rows. The current state is the latest one.
- **Keys between tenant tables include `organization_id`**, so a row cannot point at another
  customer's.
- **Modules do not join each other's tables.** A key across modules exists only to `organizations`.
- **Nothing names a framework.** Levels and dimensions are data in the catalog (ADR-011).
- **Every action a user can see writes an audit event** in the same transaction, with ids and codes,
  never content.

## Tables by module

### identity

`organizations`, `users`, `memberships` (role, and an end date for auditors), `invitations`,
`api_tokens` (stored as a hash), `api_token_usage` and `organization_brands` (who prepares the
work, with a checked logo). The base layer keeps `audit_events`.

### compliance

| Area | Tables |
| --- | --- |
| Catalog | `frameworks`, `requirements`, `controls`, `checks`, `control_checks`, `mappings` |
| Guided start | `start_answers` |
| Assessment | `framework_scopes`, `framework_goals` (which frameworks an organization follows, and the date of its audit), `requirement_assessments`, `assessment_proposals`, `assessment_reviews`, `requirement_assignments`, `control_reviews`, `score_snapshots` |
| Questions and samples from an auditor | `audit_samples`, `audit_questions`, `audit_question_messages` |
| Correction and work | `corrective_actions` (also general tasks, which belong to neither a framework nor a risk; one that a failure proposed keeps its `control_key` or `continuity_test_id`), `corrective_action_updates`, `record_owners` (who is in charge of a policy, a supplier, an audit and the like) |
| Audit rehearsals | `audit_rehearsals`, `audit_rehearsal_questions` |
| Clients' questionnaires | `client_questionnaires` (the file is never kept: its name, its hash and where each answer goes), `client_questions`, `client_answers` |
| Access reviews | `access_reviews`, `access_review_entries`, `access_review_decisions`, `access_removals` |
| Accounts read from the systems | `account_readings` (which scan read them and why one could not), `system_accounts` (name, email, status, opening date and roles), `account_changes` (what a reading found and what a person said about it) |
| Policies | `policies`, `policy_texts`, `policy_approvals`, `policy_retirements` |
| Training | `training_campaigns`, `training_acknowledgements`, `training_people` (employees, without an account), `training_recipients` (whom a training is for, and what was emailed), `training_attempts` |
| Incidents | `incidents`, `incident_updates` |
| Reports from employees | `employee_report_links`, `employee_reports` (their own words, untrusted), `employee_report_decisions` |
| Suppliers | `suppliers`, `supplier_versions`, `supplier_documents`, `supplier_reviews` |
| Supplier assessments | `supplier_questionnaires`, `supplier_questionnaire_versions`, `supplier_assessments` (the link's token only as its SHA-256), `supplier_responses`, `supplier_evaluations`, `supplier_followups`, `supplier_followup_updates` |
| Public trust page | `trust_pages` (one row per organization: what was picked, and its public address) |
| Official forms and reports | `form_rows`, `form_row_versions`, `authority_reports`, `authority_report_versions` |
| Audits, internal and external | `internal_audits`, `internal_audit_versions`, `internal_audit_findings`, `internal_audit_followups`, `internal_audit_reports` |
| Continuity | `continuity_services`, `continuity_service_versions`, `continuity_approvals`, `continuity_tests` |
| Governance | `objectives`, `objective_versions`, `objective_measurements`, `committees`, `committee_versions`, `meetings`, `meeting_versions`, `meeting_decisions`, `meeting_approvals` |
| Privacy | `privacy_profiles`, `privacy_reviews`, `processing_activities`, `processing_activity_versions`, `supplier_processing`, `impact_screenings`, `impact_assessments`, `impact_decisions`, `privacy_requests`, `privacy_request_updates`, `incident_breaches` |
| Assets and links | `assets`, `asset_versions`, `asset_reviews`, `record_links` (which record names which: a service its suppliers and assets, an incident what it is about; the latest row of each pair stands) |
| AI systems | `ai_systems`, `ai_system_versions`, `ai_system_assessments` (what an administrator decided about one version) |
| Regulatory watch | `law_change_reviews` |
| Risk | `risk_analyses`, `risk_asset_revisions`, `risk_threat_revisions`, `risks`, `risk_versions`, `risk_evaluations`, `risk_appetites` |

Anything to correct is a corrective action, whichever register it came from.

Dates that fall due are gathered in **two** places, both named `due_items`: `routines.py` feeds the
console's due list, the API, the report and the portfolio, and `due.py` feeds the daily digest, the
weekly summary and the chat notices. A new kind of date goes in both.

### ai

| Area | Tables |
| --- | --- |
| Drafts by AI | `ai_settings` (append-only: the latest row says whether it is on, and with which provider), `ai_requests` (one per draft: who, for what, passages used, tokens, cost and outcome; never the text) |

### evidence

`evidence` with `evidence_controls` (which controls it supports), `evidence_statements`,
`evidence_file_scans` (malware result) and `api_ingestions` (makes retries safe). File contents live in
the evidence store under the organization's prefix; the row keeps their SHA-256.

`evidence_requests` holds what was asked through a link (its token only as its SHA-256) and
`evidence_request_answers` what came back. An answer is not evidence until a member accepts it, which
writes an ordinary statement.

`evidence_renewals` (append-only) says when to upload again what followed a guide of `catalog/by_hand`.

### connections and scanning

`connections` (a reference to the credential, never the credential; for an application connected with a
key, `account` holds what the customer typed to name it, never the key), `scans`, `scan_check_results`,
`findings` and `control_regressions`. `scans.accounts_key` opens the list of accounts of the running
attempt and is cleared when the scan ends.

### notifications

`notification_preferences`, `notification_deliveries`, `service_notices`, `webhook_endpoints`,
`support_threads`, `support_messages` (what a customer writes to the team, readable by the operator service),
`webhook_deliveries`, `chat_destinations`, `chat_deliveries` and `chat_acknowledgements`.

### billing

`subscriptions` (plan and add-ons; no row means the default plan) and `billing_profiles`.

## How long data is kept

| Data | Kept | Where it is decided |
| --- | --- | --- |
| An organization's records | Database rows: until it closes, then erased 30 days after the request | [organization-closure](specs/organization-closure.md) |
| Evidence files and scan outputs in AWS | Until the organization closes, then erased 30 days after the request, with its rows. Until then no version can be deleted for 365 days | [organization-closure](specs/organization-closure.md), [hosted-environment](specs/hosted-environment.md) |
| Encrypted copies of the database | They hold what was erased until they go: the last one made before an erasure is gone within 8 weeks of it. A copy is deleted after 5 weeks and hidden for 7 days more, and one missed weekly copy delays it by a week; in AWS, 35 days. | `infra/ovh/storage.tf`, `infra/ovh/files/app/pgbackrest.conf`, `infra/envs/prod` |
| Server logs | 365 days at most. They hold IP addresses, and no customer content (AGENTS.md rule 2) | `infra/ovh/files/both/journald.conf`, `log_retention_days` in AWS |
| Usage log of API keys | 90 days | [api-keys-v2](specs/api-keys-v2.md) |
| Accounts read from the systems, with their changes | 24 months after the account was last seen | [account-reading](specs/account-reading.md), ADR-012 |
| Erasure receipts | Kept: ids, dates and counts of rows and files, no names | ADR-012 amendment 3 |

## Changing the schema

1. Write the migration in `apps/api/migrations/versions/` with the next free number.
2. Update the model and the schema snapshot in the same pull request.
3. Run the database tests: they check policies, grants, keys and banned objects against a real
   PostgreSQL ([testing.md](testing.md)).
