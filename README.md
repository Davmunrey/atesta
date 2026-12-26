# Grulla

[![ci](https://github.com/Davmunrey/grulla/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Davmunrey/grulla/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Davmunrey/grulla/badge)](https://scorecard.dev/viewer/?uri=github.com/Davmunrey/grulla)

Continuous audit readiness across compliance frameworks: one record of controls and evidence, mapped
to every framework an organization prepares for. It starts with ENS (RD 311/2022) and NIS2 for Spanish
SMEs.

> Readiness tool. Grulla does not issue certificates.

The product was called Atesta until December 2026. Its packages, database roles, environment
variables and cloud resources keep `atesta` ([brand-grulla](docs/specs/brand-grulla.md)).

## What it does

- **Assess:** each framework measure by measure, with its evidence, owner, date and review, and a
  statement of applicability.
- **Keep the registers an audit asks for:** suppliers and their questionnaires, risks and MAGERIT
  analyses, policies, training, access reviews, incidents with their legal deadlines, internal
  audits, business continuity, privacy, and governance.
- **Work day to day:** one queue of what is next, a home for each role, a plan with dates, notices by email, Slack and
  Teams, and import from Excel or CSV.
- **Show it to others:** an auditor dossier and a signed copy that its reader can check, an audit
  rehearsal, a monthly report, answers to clients' security questionnaires, and the official files of
  INES and DORA.
- **Read, never write:** Microsoft 365, Google Workspace and 30 more products are read with
  read-only keys. None has met a real account yet, and each connection says so. The
  results are observations on common controls; a person decides each measure.
- **Integrate:** API keys, webhooks and an MCP server for AI agents.

## Where it stands

- **Not deployed.** Everything runs on a developer's machine and in CI. Production on OVHcloud and the AWS
  option are written in `infra/` and have never been applied, and no real customer tenant has been scanned.
- **Every framework pack is a draft:** ENS, NIS2 and its Implementing Regulation, GDPR, LOPDGDD,
  DORA and seven of its technical standards, the Cyber Resilience Act, the EU AI Act, NIST CSF 2.0, ISO/IEC 27001,
  27017, 27018, 27701 and 42001, SOC 2, Cyber Essentials and VDA ISA 2027 (TISAX). Few mappings have a
  qualified review, so scoring is off.
- **AI never decides.** Checks and people do (ADR-005). Drafts by AI are built and off: no provider is configured (ADR-010).
- **In English.** What an organization sends out can also be in Spanish.

The [inventory](docs/status/dashboard-readiness.md) gives the spec, the test and the limit of each
capability, and the [changelog](CHANGELOG.md) what each release changed.

## Repository layout

```text
apps/
  api/        FastAPI service (modular monolith)
  worker/     Background jobs: scans, notices, webhooks, chat messages
  web/        Next.js + TypeScript UI: the console and the public site
  operator/, operator-web/  The Grulla team's portal: API and UI (metadata only)
  mcp/        MCP server for AI agents
scanner/      Container image: pinned Prowler and the engine that reads connector definitions
packages/
  core/       Pure domain logic: scoring, applicability, dates, risk, file formats
  ui/         Shared web UI (@atesta/ui): tokens, fonts, shared components, CSP build step
catalog/      Common controls, framework packs, connectors, evidence guides and risk methods (YAML)
infra/        OpenTofu (OVHcloud in the EU; AWS eu-south-2)
docs/         Start at docs/README.md: requirements, architecture, data model, tests
docs/adr/     Architecture decision records
docs/specs/   One spec per feature, written before code
changes/      What changed since the last release, one file per change
```

## Quick start

```bash
uv sync --all-packages
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run lint-imports
docker compose up -d postgres   # database tests need it; without the URL they are skipped
ATESTA_TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/postgres uv run pytest
```

The API needs a migrated database, a session key and the local sign-in server before it starts:
`apps/api/devtools/README.md` lists every step. The web app: `apps/web/README.md`.

## Source of truth

- **What it must do:** [docs/prd.md](docs/prd.md). **What works today:**
  [docs/status/dashboard-readiness.md](docs/status/dashboard-readiness.md).
- **How it is built:** [docs/architecture.md](docs/architecture.md). Decisions that change it get an
  ADR in `docs/adr/`.
- **Everything else:** [docs/README.md](docs/README.md). The business plan stays outside the repository
  (ADR-015).

## License

Proprietary. All rights reserved: see `LICENSE`. Third-party notices in `THIRD_PARTY_NOTICES.md`.

## Security

How to report a vulnerability, and which control is held by which test: `SECURITY.md`.
