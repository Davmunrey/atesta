# Product requirements

What Grulla must do, for whom, and how far `main` is from it. The requirement ids that specs,
ADRs and code cite are defined here.

- **Source:** the owner's requirements plan of 2026-11-12, brought into the repository on 2026-12-25
  (#682). Later owner decisions that changed a requirement are named in its row.
- **Left out on purpose:** prices, dates, commercial targets and competitors (ADR-015).
- **Related:** [PRODUCT.md](../PRODUCT.md) is the short context to read first,
  [the status inventory](status/dashboard-readiness.md) names the spec and test behind each
  capability, and [ROADMAP.md](../ROADMAP.md) gives the order of work and its gates.

## Problem

A small or medium company that sells to the Spanish public sector must show that it follows the ENS
(RD 311/2022), and often other frameworks too. Its evidence is scattered, its systems drift between
audits, and each framework asks for the same facts in different words. Keeping up means consultants,
spreadsheets and screenshots with no date or source.

Grulla keeps one dated record of controls and evidence, reads what it can from the customer's
systems with read-only access, and presents it in the order each framework and its auditor expect.
It prepares the audit; it never certifies.

## Who it is for

| Person | What they need | What hurts today |
| --- | --- | --- |
| Security lead of an SME, often the IT manager | Pass the audit and stay ready for the next one | Scattered evidence, drift between audits, cost of consultants |
| Management of that company | Know what is missing and what falls due, and sign | Reports nobody but the technician can read |
| Consultancy or managed service provider | Run the same service for many clients | No single place for all its clients |
| External auditor (invited, read-only) | Complete evidence that can be checked | Screenshots without a date or a source |
| Grulla's own team, in the operator portal | Manage organizations and plans | Must never see customer content (ADR-017) |

## Product rules

A feature that breaks one of these is not built, whatever its value:

1. **Read-only** on every system Grulla assesses. The one exception is Slack and Teams, where
   it posts its own messages and receives what a person sends to it (ADR-020).
2. **People and deterministic checks decide.** AI never sets a pass or a fail (ADR-005).
3. **No claim of conformity.** States say what is recorded, never that a customer complies
   ([claims-honesty](specs/claims-honesty.md)).
4. **Frameworks are content.** Adding one adds no table and no code path (ADR-011).
5. **Official text is copied from its source**, never written from memory.
6. **The product is in English; what leaves it can be in Spanish.**

## How to read the state

- **Built:** in `main` and checked on the local stack or in tests. It does not mean deployed: nothing
  runs on a server yet, and no real customer tenant has been scanned.
- **Partial:** some of it is built; the row says what is missing.
- **Not built** and **Replaced:** as they say.

Priority is Must, Should or Could. Release is where the plan placed it: the first version (v1), v2 or v3.

## Functional requirements

| Id | Requirement | Priority | State in `main` |
| --- | --- | --- | --- |
| FR-01 | Sign up an organization, invite people, mandatory second factor | Must, v1 | Built. Hosted sign-in is built and not deployed ([identity-auth](specs/identity-auth.md)) |
| FR-02 | Connect Microsoft 365 with read-only Graph permissions and admin consent | Must, v1 | Built, never run on a customer tenant ([web-connections](specs/web-connections.md)) |
| FR-03 | Connect Google Workspace with read-only scopes | Must, v1 | Built, never run on a real domain ([web-connections](specs/web-connections.md)) |
| FR-04 | Daily scan, and a scan on demand | Must, v1 | Built; the AWS runner has never run ([scanner-connectors](specs/scanner-connectors.md)). Applications connected with a read-only key are built as data and none has met a real account ([connector-definitions](specs/connector-definitions.md)). A scan of Microsoft 365, Google Workspace and 17 applications also reads who has an account ([account-reading](specs/account-reading.md)) |
| FR-05 | Map every finding to the ENS Annex II measure and level it bears on | Must, v1 | Partial. Checks feed common controls that map to requirements (ADR-011), and few mappings are reviewed |
| FR-06 | Guided categorization in five dimensions that gives the applicable measures and a draft statement of applicability | Must, v1 | Built; the organization decides ([requirement-register](specs/requirement-register.md)) |
| FR-07 | Organizational measures: a policy per measure, a review of its gaps, human approval | Should, v1 | Partial. Policies, reviews and approvals are built; the AI gap review is not, and a draft of a section by AI is built and off ([written-policies](specs/written-policies.md), [manual-control-review](specs/manual-control-review.md)) |
| FR-08 | Score per measure and dimension, with its trend | Must, v1 | Partial. The scoring engine is built, but every pack is a draft with scoring off. Progress of the self-assessment is shown instead ([insights](specs/insights.md)) |
| FR-09 | Guide to fix each failing check, citing CCN-STIC | Must, v1 | Partial. Guides belong to the common control, not to each check, and await qualified review |
| FR-10 | Evidence pack: a PDF summary, and a ZIP with hashed files and a manifest | Must, v1 | Built. The dossier prints to PDF from the browser ([auditor-dossier](specs/auditor-dossier.md)) and downloads as Word, Excel, Markdown or CSV. One ZIP joins a signed copy of the dossier and every document it lists, and whoever receives it checks both without an account ([auditor-package](specs/auditor-package.md)). The owner can also take all the evidence files ([organization-closure](specs/organization-closure.md)) |
| FR-11 | Exceptions and risk acceptance with reason, owner and expiry | Should, v1 | Partial. Risks can be accepted, with a review date; a failing check cannot be excepted ([risk-register](specs/risk-register.md)) |
| FR-12 | Email when a control that passed stops passing | Should, v1 | Built ([control-regressions](specs/control-regressions.md)); email has never been sent in production |
| FR-13 | Audit log of what people do | Must, v1 | Built, append-only |
| FR-14 | One entitlements service for plans, features and limits | Must, v1 | Built. Card payments were dropped: customers are invoiced (ADR-009 amendment 3) |
| FR-15 | Console for consultancies: many clients, and reports under their brand | Should, v2 | Built: the portfolio ([consultancy-portfolio](specs/consultancy-portfolio.md)), and the name and logo of who prepares the work on the dossier and the report ([consultancy-brand](specs/consultancy-brand.md)). An own subdomain needs AWS |
| FR-16 | NIS2 Article 21 view that reuses ENS evidence | Should, v2 | Built as a draft pack over the same controls |
| FR-17 | Connectors for AWS, Azure and GitHub | Should, v2 | Built, read by the pinned Prowler with a read-only key; never run on a real account ([connector-definitions](specs/connector-definitions.md)) |
| FR-18 | Buy and activate add-ons in the app | Could, v2 | Replaced: the operator sets plans and add-ons (ADR-009 amendment 3) |
| FR-19 | Import CCN CLARA reports for Windows computers | Could, v2 | Not built |
| FR-20 | Fill in a client's supplier questionnaire from recorded evidence | Could, v2 | Built, without an AI model; a draft of the text by AI is built and off ([client-questionnaires](specs/client-questionnaires.md)) |
| FR-21 | Public trust page for each customer | Could, v2 | Built ([trust-page](specs/trust-page.md)). It shows what an admin picks and the records still support; no own domain and no documents on request |
| FR-22 | Single sign-on | Could, v2 | Partial. Microsoft and Google are built and off by default, and an organization can require them ([company-sign-in](specs/company-sign-in.md)); SAML is not |

## Multi-framework requirements

| Id | Requirement | Priority | State in `main` |
| --- | --- | --- | --- |
| MF-01 | One model of framework, requirement, common control, check and evidence, with nothing specific to a framework in tables or code | Must, v1 | Built, and a test guards it (`apps/api/tests/test_framework_guard.py`) |
| MF-02 | One control and its evidence serve every requirement mapped to it | Must, v1 | Built |
| MF-03 | Framework packs are versioned content; a new one needs no code | Must, v1 | Built |
| MF-04 | Each organization chooses its frameworks, and each is scored from the same scan | Must, v1 | Partial. The plan decides which frameworks open; each organization follows the ones it needs ([home-goals](specs/home-goals.md)), and scoring is off (FR-08) |
| MF-05 | Show what is shared and what is new when adding a framework | Should, v2 | Partial: ISO/IEC 27001 to ENS only ([framework-crosswalk](specs/framework-crosswalk.md)) |
| MF-06 | Every mapping cites its source and its reviewer | Must, v1 | Partial. The source is always there; most mappings have no reviewer yet |
| MF-07 | Move to a new version of a framework and keep the evidence history | Could, v3 | Not built |

## Beyond the original plan

The owner widened the scope in December 2026 to a full governance, risk and compliance tool. These
have no requirement id; each has a spec and a row in
[the inventory](status/dashboard-readiness.md):

- **Registers:** [suppliers](specs/supplier-register.md) with
  [their questionnaires](specs/supplier-assessment.md), [risks](specs/risk-register.md),
  [risk analysis with MAGERIT](specs/risk-analysis.md), [internal audits](specs/internal-audits.md),
  [business continuity](specs/business-continuity.md),
  [governance](specs/governance.md) (objectives, committees, management review),
  [privacy](specs/privacy-register.md) (processing record, impact assessments, rights requests,
  breaches) and
  [routines](specs/recorded-routines.md) (access reviews, policies, training, incidents), with
  [training and reports for employees without an account](specs/employee-training.md).
- **Less typing:** [import from Excel or CSV](specs/spreadsheet-import.md) and
  [reading a document to propose its data](specs/document-reading.md).
- **Integrations:** [API keys](specs/api-keys-v2.md), [webhooks](specs/api-integrators.md),
  [an MCP server for AI agents](specs/mcp-server.md) and
  [Slack and Teams notices](specs/chat-notices.md), where a linked person can also
  [see what is due, assign and report an incident](specs/chat-desk.md).
- **From one external audit to the next:** [its date, the steps before it, what changed and its nonconformities until they are
  closed](specs/external-audits.md).
- **Before the auditor comes:** [an audit rehearsal](specs/audit-rehearsal.md): a sample Grulla picks and what an
  auditor would ask about it, beside the sentence of the dossier it objects to. It gives no grade and does not say an audit would be passed.
- **Watching the law:** [amendments to the texts behind each framework](specs/law-watch.md).
- **Official exchange:** [the INES status report](specs/status-report-exchange.md),
  [the register of information of DORA](specs/official-forms.md) and
  [its incident reports](specs/incident-reports.md). Grulla sends nothing to an authority.
- **The day to day:** [one queue of what is next](specs/queue.md), [a home for each role](specs/home-roles.md), with the audit date and what is
  still open ([home-goals](specs/home-goals.md)),
  [tasks for people and a plan with dates](specs/work-plan.md), and
  [questions from the auditor on a measure](specs/auditor-questions.md).
- **Records that know each other:** [a failure proposes its task, one asset inventory, and what stops if a
  supplier fails](specs/linked-records.md), as people linked them.
- **AI systems:** [what each one is for, who can stop it and what an administrator decided](specs/ai-systems.md), beside the
  official text of each category. Grulla classifies nothing.
- **From joining to leaving:** [invitations by email, help from the team, a pause, the end of the trial and a
  certificate of erasure](specs/customer-experience.md).

New work gets an issue and a spec, not a new id here, unless the owner adds a requirement.

## Quality requirements

| Id | Area | Requirement | State in `main` |
| --- | --- | --- | --- |
| NFR-01 | Access | Read-only credentials; a write permission fails the connection | Built: checked before every scan |
| NFR-02 | Tenant isolation | Row-level security on every tenant table (global tables: closed list in ADR-012); one container per scan | Built; the containers have run only locally |
| NFR-03 | Encryption | TLS 1.2 or later, KMS at rest, credentials in Secrets Manager and never in logs | Written in `infra/`, not applied |
| NFR-04 | Residency | Customer data in the EU: OVHcloud in France, Germany or Poland, with sign-in and email in AWS regions of the EU | Decided (ADR-022); not applied |
| NFR-05 | Evidence integrity | SHA-256 per file, a manifest, S3 Object Lock | Partial. Hashes are checked before each download; scan manifests are hashed but not signed; a [verifiable copy](specs/verifiable-dossier.md) of a dossier is signed and lists the SHA-256 of each document; Object Lock is not applied |
| NFR-06 | Availability | 99.5% a month for the web; scans retried three times | Retries built; the team publishes incidents on a status page ([customer-experience](specs/customer-experience.md)), and a check from outside is written in `infra/`, not applied |
| NFR-07 | Performance | First report within 15 minutes of connecting; dashboard p95 under 1.5 s | Local timings and load only ([volume-performance](specs/volume-performance.md)); the alarm on the production p95 is written in `infra/`, not applied |
| NFR-08 | Privacy | Data processing agreement, configuration rather than content, erasure within 30 days of a request | Partial. Of the people with an account in a connected system it keeps name, email, status, opening date and roles, for 24 months after the account was last seen ([account-reading](specs/account-reading.md)). Export, closure and erasure are built for the database and the files ([organization-closure](specs/organization-closure.md)), never run in AWS, and the agreement is pending legal review |
| NFR-09 | Accessibility | WCAG 2.1 AA | Checked with axe and by keyboard ([keyboard-and-screen-reader](specs/keyboard-and-screen-reader.md)); nobody has listened with a real screen reader |
| NFR-10 | Language | English, with Spanish available in what an organization sends out; no text in code | Built, and tests guard it ([english-only](specs/english-only.md)) |
| NFR-11 | Observability | Track errors, scan time and failure rate; alert above 5% of failed scans | The alarms (scans, erasure, both APIs, database storage, dead letters, broken pages) are written in `infra/`, not applied |
| NFR-12 | Own compliance | Grulla assesses itself against the ENS, category MEDIA | Not started |

## AI requirements

No generative model is called today. The assistant answers from the catalog and cites it, without a
model ([assistant](specs/assistant.md)). Drafts by AI ([ai-drafts](specs/ai-drafts.md)) are built and off: they meet
AI-01 to AI-06 against a scripted model, and AI-09 with a limit instead of an alert. AI-07 is missing and blocks turning them on (ADR-010):

| Id | Requirement | Priority |
| --- | --- | --- |
| AI-01 | Every output cites the passages it used; an invalid citation rejects it | Must, v1 |
| AI-02 | Below the relevance threshold the answer is "insufficient basis" | Must, v1 |
| AI-03 | Customer documents are untrusted data: isolated, filtered, and personal data removed before embedding | Must, v1 |
| AI-04 | Retrieval is filtered by organization, and a test tries to cross it | Must, v1 |
| AI-05 | Outputs are drafts until a person approves, and the approval is audited | Must, v1 |
| AI-06 | Prompt version, model and passages are stored with each answer | Must, v1 |
| AI-07 | 100 questions validated by an ENS auditor; under 90% faithfulness blocks the release | Must, v1 |
| AI-08 | The corpus is versioned with the catalog and indexed again on each release | Should, v1 |
| AI-09 | Cost per customer is tracked, with an alert | Should, v1 |
| AI-10 | "Ask Grulla" over the customer's own evidence | Should, v2 |

## When the first version is good enough

From the plan. None can be ticked before hosting, except the last:

- [ ] A new customer connects Microsoft 365 or Google Workspace without help and sees a first result
  in under 15 minutes.
- [ ] At least 30 checks mapped to ENS measures, each with its guide.
- [ ] Fewer than 10% false positives on three test tenants.
- [ ] An ENS auditor confirms that the evidence pack is usable.
- [x] No write permission in connector code or requested scopes
  (`packages/core/tests/test_readonly.py`, `scanner/tests/test_verify_m365.py`).

The gates that decide when a customer may use it are in [ROADMAP.md](../ROADMAP.md).

## Out of scope

- Issuing certificates, or stating that a customer complies.
- Changing anything in a customer's systems, remediation included.
- Vulnerability scanning and penetration testing as a service.
- Taking card payments.
- Agents on customers' computers, until customers ask for one (ADR-014).

## Open

- **Qualified review:** no framework pack is released until a qualified person signs its mappings.
- **Usage measures:** no target for adoption or retention has been set. The owner sets them.
