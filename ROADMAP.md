# Roadmap

The engineering order of work, and what gates each step. Product context is in
[PRODUCT.md](PRODUCT.md); what exists today is in
[docs/status/dashboard-readiness.md](docs/status/dashboard-readiness.md). Every item becomes an
issue before work starts (AGENTS.md rule 12) and a spec before code (rule 7).

Two rules hold throughout: connectors stay read-only, and AI never decides pass or fail.

## Gate A: a hosted ENS workspace, safe to invoice

The first thing a customer uses has no connection to their tenant. They record their own ENS
self-assessment and keep it current.

1. **Honest copy.** No string, export or document claims that a customer complies (#130,
   `docs/specs/claims-honesty.md`).
2. **ENS register.** For the customer's category, per Annex II measure: state (implantada /
   sujeta a revisión regular), linked evidence statements, who performed it and when; the
   Annex III 2.1.b review by the security officer and the corrective actions.
3. **Declaración de Aplicabilidad export** (RD 311/2022 art. 28.2), with a signer field for
   the responsable de la seguridad.
4. **Applicability.** The reviewed ENS selection tables filter the measures by category, with
   a manual "No aplica" and its justification as the fallback.
5. **Production workspace**, on OVHcloud in the EU, with sign-in, email and alarms in AWS (ADR-022,
   `docs/specs/eu-hosting.md`): two servers, database, storage, malware scanning, hosted sign-in with MFA and a
   deploy with migrations and manual approval. The code is ready and nothing is applied. The first plan, all of
   it in AWS eu-south-2, stays in `infra/envs` for a customer that needs data in Spain.
6. **Public legal and trust pages.** Aviso legal, privacidad, cookies, `/security`,
   `security@` and `/.well-known/security.txt`, from the real legal entity.
7. **Operations.** Restore drill with measured RTO and RPO; runbooks (onboarding,
   incident, deploy and rollback, offboarding); alarms and an external status page.
   Status (2026-12-26):
   - Onboarding, offboarding and security-incident runbooks exist (#156), and so do organization export, closure and operator erasure, stored files included (#690).
   - The team can publish incidents on a status page (#721). The same installation serves it, so an external one is still needed.
   - The deploy runbook and workflow, the alarms, the operator portal and the email sender are built (#219, #220, #405, #223). None has run: they wait for the servers at OVHcloud (`docs/runbooks/deploy-ovh.md`), and so does the restore drill.
8. **Independent penetration test** of web, API, sessions and cross-tenant RLS, with critical
   and high findings fixed and retested.

Exit: every item above has evidence (a command, a test, a signed document or a URL).

## In parallel: preparation packs for the other frameworks

Content work that does not block Gate A. Each pack is labelled "preparation", carries no
score, and is released only after a qualified reviewer signs it off and the owner decides.

- **Content model v2 and coverage.** Every pack records every unit of its official source
  (each article, paragraph and annex point) as covered or excluded with a reason, so "all
  guides" is measured against the source, not against a list we chose.
- **NIS2** (Directive (EU) 2022/2555; Spanish transposition tracked with its date), **GDPR**
  security of processing (Art. 32 and linked duties, with LOPDGDD), **DORA**
  (Reg. (EU) 2022/2554 with its RTS and ITS): official ES and EN text from EUR-Lex and BOE.
- **Status (2026-12-25):**
  - Content model v2 and coverage ledgers are in (#148).
  - NIS2 Art. 20, 21 and 23 are in (#148), as are GDPR Art. 32 to 34 (#150) and DORA Chapters II to V (#152), in official ES and EN.
  - Implementing Regulation (EU) 2024/2690, the LOPDGDD security provisions and seven DORA technical standards are in as drafts: (EU) 2024/1773, 2024/1774, 2024/2956, 2025/301, 2025/302, 2025/532 and 2025/1190.
  - The rest of the GDPR, the Cyber Resilience Act, the EU AI Act and NIST CSF 2.0 are in as drafts with official text, and ISO/IEC 27017, 27018, 27701 and 42001 as reference packs (`docs/specs/european-frameworks.md`). Cyber Essentials and VDA ISA 2027, which TISAX uses, have their official English text beside Grulla's guides.
  - Qualified review is the main gap: 19 of 2,049 mappings name a reviewer. Spain had notified no NIS2 transposition measure on 2026-11-24 (#437). The DORA standards left out bind authorities and critical providers (`docs/specs/dora-technical-standards.md`).
- **ISO/IEC 27001:2022 and SOC 2:** clause and control identifiers with Grulla-authored guides
  only; no ISO or AICPA text is stored. In as drafts (#544, #545); qualified review pending.
- **ISO 27001 to ENS crosswalk** for organizations that already hold ISO 27001: in as a candidate
  from CCN-STIC 825 (#553); qualified review pending.
- **Regulatory watch** (#602): amendments of the Spanish acts behind a framework, with the
  provisions and measures involved. EU acts are not watched. The first run against the live BOE API
  is pending.

## In parallel: the governance, risk and compliance tool

The owner widened the scope in December 2026. The registers (suppliers, risks, internal audits,
continuity, governance, privacy), the plan with tasks, the audit rehearsal, the verifiable dossier and
clients' questionnaires are in `main`; [docs/prd.md](docs/prd.md#beyond-the-original-plan) lists them with
their specs. They need no connection to a customer's systems, so Gate A covers them too.

## Gate B: live, read-only tenant collection

Before any customer tenant is connected: the Fargate scan runner with deny-by-default egress,
the Microsoft 365 connector passing its live golden test on a Grulla-owned tenant, Microsoft
publisher verification, and a penetration-test extension to the scanner and the consent flows.
Automated coverage is always stated exactly, taken from the pack's mappings.

**Status (2026-12-25):** the runner, the egress allowlist, the DNS firewall and both connectors are built (#237, #221, #458). The DNS firewall only alerts until webhooks have a sender of their own (ADR-018). The live golden tests (#300), publisher verification and the penetration-test extension are open.

## Device agent: specification first

A read-only, on-device posture agent (disk encryption, screen lock, supported OS, updates,
firewall, platform integrity, malware protection) for macOS first. It never changes a setting,
runs a remote command or remediates. The ADR, the threat model, the data boundary and the
employee-notice templates come first; the build starts when customers ask for it.
- **Status (2026-11-23):** design done (#154):
  - ADR-014;
  - `docs/specs/device-agent.md`, which includes the notice template;
  - `docs/security/device-agent-threat-model.md`.

## Later

Turning on drafts by AI (ADR-010, EU-only: built, waiting for the provider's account and the golden set) and the hosted MCP server. Open work is in the
[issue tracker](https://github.com/Davmunrey/grulla/issues).

## Only a human can do

Qualified review and sign-off of each framework pack; legal review of terms, the DPA and the
employee notices; creating cloud accounts and applying infrastructure; custody of signing keys;
releasing a pack (AGENTS.md, "Owner decisions").
