# Documentation

Start with the question you have.

## What Grulla is and where it stands

- [README](../README.md): what it is, layout, quick start.
- [PRODUCT.md](../PRODUCT.md): product context, what is usable and what is not.
- [DESIGN.md](../DESIGN.md): visual and interaction design.
- [status/dashboard-readiness.md](status/dashboard-readiness.md): implementation inventory and
  what is missing per framework.
- [ROADMAP.md](../ROADMAP.md): the engineering order of work and its gates.
- [prd.md](prd.md): product requirements: who it is for, every requirement id and its state.
- [glossary.md](glossary.md): the terms used here, with their Spanish.

## How it is built

- [architecture.md](architecture.md): the parts, how they connect and three flows end to end.
- [data-model.md](data-model.md): what is stored, by module, and the rules of every table.
- [testing.md](testing.md): what each kind of test proves and what none covers.

## How to change it

- [AGENTS.md](../AGENTS.md): the rules for every change (imported by `CLAUDE.md`).
- [GOVERNANCE.md](../GOVERNANCE.md): who decides what, where it is recorded, how releases work.
- [CONTRIBUTING.md](../CONTRIBUTING.md): set up, checks, issue to merge, review.
- [specs/_template.md](specs/_template.md): start of every feature.

## Architecture decisions

| ADR | Status |
| --- | --- |
| [ADR-001: Python backend, Next.js frontend](adr/0001-python-backend-nextjs-frontend.md) | accepted (2026-11-12) |
| [ADR-002: Prowler as scan engine, pinned, wrapped not forked](adr/0002-prowler-scan-engine.md) | accepted (2026-11-12) |
| [ADR-003: Postgres-backed job queue](adr/0003-postgres-queue.md) | accepted (2026-11-12) |
| [ADR-004: One ephemeral Fargate task per scan](adr/0004-one-container-per-scan.md) | accepted (2026-11-12) |
| [ADR-005: AI explains, deterministic checks decide](adr/0005-ai-explains-checks-decide.md) | accepted (2026-11-12) |
| [ADR-006: No AGPL/GPL dependencies in network-facing services](adr/0006-no-agpl.md) | accepted (2026-11-12) |
| [ADR-007: AWS Spain region only](adr/0007-aws-spain-region.md) | accepted (2026-11-12) |
| [ADR-008: Modular monolith with enforced boundaries](adr/0008-modular-monolith.md) | accepted (2026-11-12) |
| [ADR-009: Single entitlements service gates plans and add-ons](adr/0009-entitlements.md) | accepted (2026-11-12) |
| [ADR-010: RAG with citations and guardrails; no fine-tuning](adr/0010-rag-with-guardrails.md) | accepted (2026-11-12) |
| [ADR-011: Framework-agnostic control model; frameworks are content packs](adr/0011-framework-agnostic-control-model.md) | accepted (2026-11-12) |
| [ADR-012: Tenant isolation with Postgres row-level security](adr/0012-tenant-isolation-rls.md) | accepted (2026-11-12) |
| [ADR-013: Third-party agent tooling is vendored, pinned and reviewed](adr/0013-agent-tooling.md) | accepted (2026-11-12) |
| [ADR-014: A read-only device agent that reports posture and never acts](adr/0014-device-agent.md) | accepted (2026-11-23) |
| [ADR-015: The repository is public](adr/0015-public-repository.md) | accepted (2026-11-23) |
| [ADR-016: An MCP server lets AI agents work with Atesta through scoped API keys](adr/0016-mcp-server-for-ai-agents.md) | accepted (2026-11-23) |
| [ADR-017: A separate operator portal manages customer organizations from their metadata only](adr/0017-operator-portal.md) | accepted (2026-11-24) |
| [ADR-018: Webhooks carry ids only, to addresses the customer chooses](adr/0018-webhooks.md) | accepted (2026-12-24) |
| [ADR-019: Members sign in with Microsoft or Google through Atesta's own OpenID Connect](adr/0019-company-sign-in.md) | proposed (2026-12-24) |
| [ADR-020: The Slack and Teams apps write their own messages and read nothing](adr/0020-chat-apps.md) | accepted (2026-12-24) |
| [ADR-021: Verifiable copies of a dossier are signed files, checked in the reader's browser](adr/0021-verifiable-copies.md) | accepted (2026-12-25) |
| [ADR-022: Production on OVHcloud, inside the EU](adr/0022-eu-hosting-ovhcloud.md) | accepted (2026-12-25) |
| [ADR-023: Connectors are data, and the API can write a credential it cannot read](adr/0023-connector-definitions.md) | accepted (2026-12-25) |

## Feature specs

- [account-deletion](specs/account-deletion.md)
- [ai-drafts](specs/ai-drafts.md)
- [ai-systems](specs/ai-systems.md)
- [api-integrators](specs/api-integrators.md)
- [api-keys-v2](specs/api-keys-v2.md)
- [assistant](specs/assistant.md)
- [audit-rehearsal](specs/audit-rehearsal.md)
- [auditor-dossier](specs/auditor-dossier.md)
- [auditor-package](specs/auditor-package.md)
- [auditor-questions](specs/auditor-questions.md)
- [billing-entitlements](specs/billing-entitlements.md)
- [brand-grulla](specs/brand-grulla.md)
- [business-continuity](specs/business-continuity.md)
- [chat-desk](specs/chat-desk.md)
- [chat-notices](specs/chat-notices.md)
- [claims-honesty](specs/claims-honesty.md)
- [client-questionnaires](specs/client-questionnaires.md)
- [company-sign-in](specs/company-sign-in.md)
- [account-reading](specs/account-reading.md)
- [connector-definitions](specs/connector-definitions.md)
- [console-navigation](specs/console-navigation.md)
- [external-audits](specs/external-audits.md)
- [queue](specs/queue.md)
- [console-redesign](specs/console-redesign.md)
- [console-shell](specs/console-shell.md)
- [console-unification](specs/console-unification.md)
- [consultancy-brand](specs/consultancy-brand.md)
- [consultancy-portfolio](specs/consultancy-portfolio.md)
- [content-model-v2](specs/content-model-v2.md)
- [control-evidence-statements](specs/control-evidence-statements.md)
- [control-model-schema](specs/control-model-schema.md)
- [control-regressions](specs/control-regressions.md)
- [cookie-information](specs/cookie-information.md)
- [customer-experience](specs/customer-experience.md)
- [dashboard-overview](specs/dashboard-overview.md)
- [design-pass](specs/design-pass.md)
- [device-agent](specs/device-agent.md)
- [document-downloads](specs/document-downloads.md)
- [document-reading](specs/document-reading.md)
- [dora-technical-standards](specs/dora-technical-standards.md)
- [employee-training](specs/employee-training.md)
- [english-only](specs/english-only.md)
- [eu-hosting](specs/eu-hosting.md)
- [european-frameworks](specs/european-frameworks.md)
- [evidence-file-uploads](specs/evidence-file-uploads.md)
- [evidence-ingestion-api](specs/evidence-ingestion-api.md)
- [evidence-malware-scanning](specs/evidence-malware-scanning.md)
- [evidence-requests](specs/evidence-requests.md)
- [expert-review-pack](specs/expert-review-pack.md)
- [framework-catalog-preview](specs/framework-catalog-preview.md)
- [framework-crosswalk](specs/framework-crosswalk.md)
- [framework-detail](specs/framework-detail.md)
- [governance](specs/governance.md)
- [guided-work](specs/guided-work.md)
- [guided-start](specs/guided-start.md)
- [home-goals](specs/home-goals.md)
- [home-roles](specs/home-roles.md)
- [hosted-environment](specs/hosted-environment.md)
- [i18n-complete](specs/i18n-complete.md)
- [identity-auth](specs/identity-auth.md)
- [incident-reports](specs/incident-reports.md)
- [incident-situations](specs/incident-situations.md)
- [infra-dev](specs/infra-dev.md)
- [insights](specs/insights.md)
- [internal-audits](specs/internal-audits.md)
- [keyboard-and-screen-reader](specs/keyboard-and-screen-reader.md)
- [landing-legal](specs/landing-legal.md)
- [launch-readiness](specs/launch-readiness.md)
- [law-watch](specs/law-watch.md)
- [less-text](specs/less-text.md)
- [linked-records](specs/linked-records.md)
- [local-dev-auth](specs/local-dev-auth.md)
- [log-redaction](specs/log-redaction.md)
- [management-report](specs/management-report.md)
- [manual-control-review](specs/manual-control-review.md)
- [manual-evidence-guides](specs/manual-evidence-guides.md)
- [mcp-oauth](specs/mcp-oauth.md)
- [mcp-server](specs/mcp-server.md)
- [nis2-transposition](specs/nis2-transposition.md)
- [notifications](specs/notifications.md)
- [official-forms](specs/official-forms.md)
- [operator-portal](specs/operator-portal.md)
- [organization-closure](specs/organization-closure.md)
- [organization-shell-design](specs/organization-shell-design.md)
- [privacy-register](specs/privacy-register.md)
- [public-api-docs](specs/public-api-docs.md)
- [rbac](specs/rbac.md)
- [readiness-cockpit](specs/readiness-cockpit.md)
- [recorded-routines](specs/recorded-routines.md)
- [reference-packs](specs/reference-packs.md)
- [request-size-and-key-standing](specs/request-size-and-key-standing.md)
- [requirement-register](specs/requirement-register.md)
- [risk-analysis](specs/risk-analysis.md)
- [risk-register](specs/risk-register.md)
- [scanner-connectors](specs/scanner-connectors.md)
- [security-txt](specs/security-txt.md)
- [spreadsheet-import](specs/spreadsheet-import.md)
- [status-report-exchange](specs/status-report-exchange.md)
- [supplier-assessment](specs/supplier-assessment.md)
- [supplier-register](specs/supplier-register.md)
- [tenant-data-layer](specs/tenant-data-layer.md)
- [trust-page](specs/trust-page.md)
- [ui-package](specs/ui-package.md)
- [ui-polish](specs/ui-polish.md)
- [verifiable-dossier](specs/verifiable-dossier.md)
- [volume-performance](specs/volume-performance.md)
- [web-connections](specs/web-connections.md)
- [web-shell](specs/web-shell.md)
- [work-plan](specs/work-plan.md)
- [workspace-ux](specs/workspace-ux.md)
- [written-policies](specs/written-policies.md)

## Integrations

- [evidence-api](integrations/evidence-api.md): record evidence from your own tools.

## Scanner notes

- [prowler-coverage](scanner/prowler-coverage.md): where each pinned Prowler check lands, Prowler's
  own mappings compared, and what the PowerShell-backed M365 checks need.

## Runbooks

- [onboarding](runbooks/onboarding.md): a new customer, from contract to first review.
- [demo](runbooks/demo.md): a realistic demo organization on the local stack.
- [offboarding](runbooks/offboarding.md): export, closure and erasure at the end of a contract.
- [security-incident](runbooks/security-incident.md): triage, containment, fix and notification.
- [deploy](runbooks/deploy.md): from no AWS account to a running environment, rollback, and the
  monthly cost estimate.
- [restore](runbooks/restore.md): bring the database back to a moment, check it, switch to it.
- [deploy-ovh](runbooks/deploy-ovh.md): the owner's steps for production on OVHcloud, not run yet.
- [company-sign-in](runbooks/company-sign-in.md): register Grulla with Microsoft and Google and turn
  on their sign-in buttons.
- [real-account](runbooks/real-account.md): running a connector against a real account for the
  first time, starting with GitHub, and revoking the key afterwards.
- [m365-test-tenant](runbooks/m365-test-tenant.md): the Microsoft 365 test tenant, the Grulla
  dev tenant and the two app registrations, before the first real scan.
- [google-workspace](runbooks/google-workspace.md): create a customer's service accounts and connect
  its domain.
- [plans-and-trials](runbooks/plans-and-trials.md): set a plan, end a trial, handle non-payment.
- [operator-staff](runbooks/operator-staff.md): give, change and remove access to the operator portal.
- [service-status](runbooks/service-status.md): publish an incident on the status page, and what to write.
- [chat-apps](runbooks/chat-apps.md): registering, trying and publishing the Slack and Teams apps.

Restore drills come with the first applied environment.

## Catalog

- [catalog/README.md](../catalog/README.md): common controls and framework packs.
- [catalog/PREPARATION.md](../catalog/PREPARATION.md): preparation templates and their limits.
- Sources behind each pack:
  - [ENS](../catalog/frameworks/ens_rd311_2022/SOURCES.md)
  - [NIS2](../catalog/frameworks/nis2/SOURCES.md) and its
    [Implementing Regulation](../catalog/frameworks/nis2_ir_2024_2690/SOURCES.md)
  - [GDPR](../catalog/frameworks/gdpr_art32/SOURCES.md) and
    [LOPDGDD](../catalog/frameworks/lopdgdd/SOURCES.md)
  - [DORA](../catalog/frameworks/dora/SOURCES.md) and its technical standards:
    [2024/1773](../catalog/frameworks/dora_rts_2024_1773/SOURCES.md),
    [2024/1774](../catalog/frameworks/dora_rts_2024_1774/SOURCES.md),
    [2024/2956](../catalog/frameworks/dora_its_2024_2956/SOURCES.md),
    [2025/301](../catalog/frameworks/dora_rts_2025_301/SOURCES.md),
    [2025/302](../catalog/frameworks/dora_its_2025_302/SOURCES.md),
    [2025/532](../catalog/frameworks/dora_rts_2025_532/SOURCES.md) and
    [2025/1190](../catalog/frameworks/dora_rts_2025_1190/SOURCES.md)
  - [Cyber Resilience Act](../catalog/frameworks/eu_cra/SOURCES.md),
    [EU AI Act](../catalog/frameworks/eu_ai_act/SOURCES.md) and
    [NIST CSF 2.0](../catalog/frameworks/nist_csf_2/SOURCES.md)
  - [ISO/IEC 27001](../catalog/frameworks/iso27001_2022/SOURCES.md),
    [27017](../catalog/frameworks/iso27017_2026/SOURCES.md),
    [27018](../catalog/frameworks/iso27018_2025/SOURCES.md),
    [27701](../catalog/frameworks/iso27701_2025/SOURCES.md),
    [42001](../catalog/frameworks/iso42001_2023/SOURCES.md) and
    [SOC 2](../catalog/frameworks/soc2/SOURCES.md): identifiers only
  - [Cyber Essentials](../catalog/frameworks/uk_cyber_essentials/SOURCES.md) and
    [VDA ISA 2027](../catalog/frameworks/vda_isa_2027/SOURCES.md): official text in English
  - [Risk method](../catalog/risk_methods/SOURCES.md)

  Each pack's `coverage.yaml` lists every unit of its source.

## Security and legal

- [SECURITY.md](../SECURITY.md): reporting, controls and the tests that hold them.
- [security/device-agent-threat-model.md](security/device-agent-threat-model.md): STRIDE threat
  model of the device agent (design only).
- [legal/subprocessors.md](legal/subprocessors.md): draft sub-processor list for the DPA.
- [LICENSE](../LICENSE) and [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Components

- [apps/web](../apps/web/README.md), [apps/worker](../apps/worker/README.md),
  [apps/operator](../apps/operator/README.md), [apps/mcp](../apps/mcp/README.md),
  [local development tools](../apps/api/devtools/README.md),
  [scanner](../scanner/README.md), [infra](../infra/README.md).
