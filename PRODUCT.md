# Product context

Grulla helps security leads and owners of Spanish SMEs prepare continuously for audits. It
begins with ENS and NIS2. Read-only connectors feed common controls, so the same evidence
supports several frameworks. Grulla prepares evidence; it does not certify. Inside the code its name is
still `atesta` (`docs/specs/brand-grulla.md`).

What exists today is listed in `docs/status/dashboard-readiness.md`, row by row, with the spec
and the test behind each row. Read it before describing the product. In short:

- **The working product is the organization's own record.** An organization sets its ENS scope,
  assesses each measure itself, records evidence statements and files, manual reviews, access
  reviews, policies, training, incidents, suppliers and their questionnaires, internal audits,
  business continuity, risks, objectives and management meetings, keeps its record of processing activities,
  impact assessments, rights requests and data breaches, and prints a statement of applicability, an auditor
  dossier and a monthly report. Roles are owner, admin, member and a time-boxed external auditor.
- **It organizes the work.** A few questions give a new organization its first tasks. The console opens on
  one queue of tasks, and each task leads to the next; there is a plan with dates; an audit rehearsal asks what an
  auditor would, beside the sentence of the dossier it objects to; clients' security questionnaires are answered from
  what is recorded; and whoever receives a dossier can check its signed copy.
- **Automation is partial and says so.** Scans feed technical observations on common controls.
  Every ENS measure keeps a documentary control, so a scan alone never makes a measure pass, and
  a person approves every manual review (ADR-005). No generative AI model is called today; the
  assistant answers from the catalog and cites it, and drafts by AI are built and off (ADR-010).
- **Every framework pack is a draft.** ENS, NIS2 with its Implementing Regulation, the GDPR,
  the LOPDGDD, DORA with seven of its technical standards, the Cyber Resilience Act, the EU AI Act and
  NIST CSF 2.0 hold official text and candidate mappings; few mappings are reviewed. ISO/IEC 27001,
  27017, 27018, 27701 and 42001, and SOC 2, hold identifiers
  with Grulla's own guides and unreviewed mappings, never the licensed text. Cyber Essentials and VDA ISA 2027
  (TISAX) have their official English text beside those guides. No pack is released.
- **Integrations.** API keys with scopes, an evidence ingestion API and a local MCP server let a
  customer's tools and AI agents record evidence and propose assessments; a person confirms a
  proposal. Webhooks tell other systems what changed, and Slack and Teams carry notices and simple tasks
  (tried against simulators only). Microsoft 365, Google Workspace
  and 30 more products can be connected from the web, on the local stack only; no connector has met a real account yet.
- **Not there yet.** Nothing is deployed, so the scan runner, malware scanning, email sending
  and the operator portal are built but have only run locally or in tests. No customer tenant has
  been scanned. There is no payment provider (customers are invoiced), no device agent and no
  hosted MCP server.

Show only implemented actions and recorded data: no invented scores, scans or product states.
Never say that a customer satisfies a framework: states read Passed / Not passed and
Implemented / Not implemented (`docs/specs/claims-honesty.md`). Product views for the public
landing must come from a recorded test-tenant run before release.

One product, one look. Every screen uses the tokens, typography and components that DESIGN.md
and the shared components define; a new screen refines what exists and never brings its own
styles (AGENTS.md, "Interface work"; owner rule of 2026-11-24).

The product and the public site are in English. What an organization sends out (dossier, policies,
employees' tasks and answers to questionnaires) can also be in Spanish. Copy describes the user's
task in direct, specific language. Respect role-based visibility and tenant boundaries. Keep
keyboard navigation, readable small-screen layouts and WCAG AA contrast.

The web is a static export. Browser requests stay on the same origin; fonts and assets are
self-hosted. Preserve the strict CSP and the reduced-motion preference. Approved visual
decisions live in `docs/specs/landing-legal.md` and DESIGN.md; durable architecture decisions
live in `docs/adr/`.
