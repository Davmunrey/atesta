# Atesta

[![ci](https://github.com/Davmunrey/atesta/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Davmunrey/atesta/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Davmunrey/atesta/badge)](https://scorecard.dev/viewer/?uri=github.com/Davmunrey/atesta)

Continuous audit readiness across compliance frameworks: one set of evidence, mapped to every
framework you prepare for.
Starting with ENS (RD 311/2022) and NIS2 for Spanish SMEs; ISO 27001, GDPR, DORA and SOC 2 follow
as framework packs.

Connect Microsoft 365 or Google Workspace with read-only access. Atesta scans daily, maps results
to common controls, scores every selected framework from the same evidence, guides the
organizational measures and exports an auditor-ready evidence pack.

> Readiness tool. Atesta does not issue certificates.

## Repository layout

```text
apps/
  api/        FastAPI service (modular monolith)
  worker/     Background jobs: schedule, ingest, report
  web/        Next.js + TypeScript UI: the console and the public site
  operator/, operator-web/  The Atesta team's portal: API and UI (metadata only)
  mcp/        MCP server for AI agents
scanner/      Container image: pinned Prowler + Atesta custom checks
packages/
  core/       Pure domain logic: scoring, diff
  ui/         Shared web UI (@atesta/ui): tokens, fonts, shared components, CSP build step
catalog/      Common controls and framework packs (YAML): ENS, NIS2, DORA, GDPR, LOPDGDD, ISO 27001, SOC 2
infra/        OpenTofu (AWS eu-south-2)
docs/         Start at docs/README.md: requirements, architecture, data model, tests
docs/adr/     Architecture decision records
docs/specs/   One spec per feature, written before code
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
