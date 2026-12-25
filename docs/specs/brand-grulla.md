# Spec: the product is called Grulla

- Requirement ids: none
- Status: built

## Problem

The owner asked on 2026-12-25 for a complete new brand and brand book, because the name "se hace largo". On the same day the
owner chose the name Grulla, the palette "Carbón, gris y menta" and, when it was ready, answered "Sube sin miedo".

## Acceptance criteria

- [x] Nothing a customer or an integrator reads says Atesta: the site, the console, emails, chat notices, the sign-in page,
  documents and their file names, the catalog's own texts, the published API contract and the MCP server. A test in
  `apps/api/tests/test_claims.py` fails if the old name comes back in a text file.
- [x] What an integrator types changes too, while nobody uses it: API keys start with `grulla_`, the Slack command is
  `/grulla`, the MCP command is `grulla-mcp` with `GRULLA_*` settings, and the contract is `/openapi/grulla-v1.json`.
- [x] The mark, the palette and the type of the brand book reach every screen through `packages/ui`: no screen has its own.
- [x] Every text pair keeps its contrast in light and dark, checked by the axe suite and the contrast tests.
- [x] The claims rules do not change: we never say that we certify, and the planted-claim test looks for the new name.
- [x] Every public footer, and the home page from 48rem, say how the name is said: "GROO-yuh", Spanish for crane. The tagline is "Someone's keeping watch."

## Out of scope

- The web and mail addresses (`legal-entity.ts`, `site.ts`, `security-txt.ts`, the notifications service): their own change.
- Names nobody outside reads: the repository, packages, database roles, cookies, environment variables of our own services,
  AWS resources and metrics. Changing them sells nothing and can break keys and data.
- The stone as a state indicator in the console (held, about to fall, fallen): its own issue.
- The owner's steps: applying the sign-in page's branding, and creating under the new name the Slack and Teams apps and the
  Entra registrations ("Grulla Sign-in", "Grulla Scanner"), which the runbooks now name.
- Specs, ADRs and code comments keep the name they were written with.

## Design notes

- `DESIGN.md` holds the visual rules. No data model change and no new dependency: the fonts are self-hosted files.
- Existing API keys with the old prefix stop working. The product is not deployed and has no customers.

## Test plan

The whole Python, web and browser suites with the new expectations, the guard above, and the rendered pages at 1280 and
375 pixels, light and dark.
