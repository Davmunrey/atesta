# Third-party notices

| Component | License | Use |
| --- | --- | --- |
| Prowler (prowler-cloud/prowler) | Apache-2.0 | Scan engine, pinned version in `scanner/Dockerfile`. LICENSE and NOTICE retained in the image. |
| psycopg, psycopg-binary, psycopg-pool | LGPL-3.0-only | Postgres driver, used unmodified as installed libraries (ADR-006 amendment 1). |
| certifi (via httpx) | MPL-2.0 | CA bundle, used unmodified; file-level copyleft only. |
| obra/superpowers skills (9) | MIT | Agent skills vendored in `.claude/skills/`, `LICENSE.superpowers` kept beside them, not shipped in any service (ADR-013). |
| ayghri/i-have-adhd (skill text) | MIT | Agent skill vendored in `.claude/skills/i-have-adhd/`, LICENSE kept beside it, not shipped (ADR-013). |
| juliusbrussee/caveman (caveman, ultracave, megacave skill text) | Apache-2.0 | Agent skills vendored in `.claude/skills/`, LICENSE, NOTICE and LICENSE-MIT kept in `.claude/skills/caveman/`, not shipped (ADR-013). |
| anthropics/skills frontend-design | Apache-2.0 | Agent skill vendored in `.claude/skills/`, LICENSE.txt kept beside it, not shipped (ADR-013). |
| pbakaus/impeccable (text subset) | Apache-2.0 | Agent skill vendored in `.claude/skills/impeccable/`, LICENSE.txt kept beside it, not shipped (ADR-013). |
| GoogleChrome/modern-web-guidance (text subset) | Apache-2.0 | Agent skill vendored in `.claude/skills/modern-web-guidance/`, LICENSE.txt kept beside it, not shipped (ADR-013). |
| Leonxlnx/taste-skill (text subset) | MIT | Agent skill vendored in `.claude/skills/taste-skill/` for the landing page, LICENSE kept beside it, not shipped (ADR-013). |
| vercel-labs/agent-skills react-best-practices (subset) | MIT | Agent skill vendored in `.claude/skills/`, not shipped (ADR-013). |
| Source Serif 4, Figtree, IBM Plex Mono | OFL-1.1 | Unmodified Latin WOFF2 fonts, self-hosted. Fontsource packages; versions, copyright, licenses and checksums in `packages/ui/src/styles/fonts/`. |

## Texts of framework packs

Some packs in `catalog/frameworks/` quote a text that has its own licence. Each `SOURCES.md` has the capture and the limits.

| Pack | Text and owner | Terms |
| --- | --- | --- |
| `uk_cyber_essentials` | NCSC, Cyber Essentials: Requirements for IT Infrastructure v3.3, Crown copyright | [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/) |
| `vda_isa_2027` | VDA ISA catalogue, ISA2027, © 2026 ENX Association; Data Protection part, © VDA | [CC BY-ND 4.0](https://creativecommons.org/licenses/by-nd/4.0/) with the special terms of its section 9; quoted unchanged |

## Logos of connected services

Each logo in `apps/web/public/connector-logos/` is its owner's trademark, outside this repository's
licence, shown only to say that Grulla connects to that service. Grulla is not affiliated with,
sponsored or endorsed by any of them. Files taken on 2026-12-25. A new logo in this
repository needs its line here and terms that allow redistributing it.

| Logo | Owner and source | What its terms say |
| --- | --- | --- |
| buildkite | Buildkite Pty Ltd, <https://buildkite.com/brand-assets> | The mark may be used for icons and small spaces, unaltered |
| github | GitHub, Inc., <https://brand.github.com/foundations/logo> | A permitted logo may say that a project integrates with GitHub, unaltered and less prominent than one's own |
| mongodbatlas | MongoDB, Inc., <https://www.mongodb.com/company/newsroom/brand-resources> | Use allowed under the [Trademark Standards](https://www.mongodb.com/legal/trademark-usage-guidelines): to identify MongoDB's products, unaltered, with the notice of registration. Each file is one leaf of the published sheet, without its background |
| netbird | NetBird GmbH, <https://netbird.io/press> | The logos of the press kit may be used, unaltered |
| posthog | PostHog, Inc., <https://posthog.com/handbook/brand/assets> | Logos in unmodified form, never as one's own main branding |
| sentry | Functional Software, Inc., <https://sentry.io/about/media-resources/> | Offered for download with no written conditions |

Policy: no AGPL or GPL dependencies in network-facing services; unmodified LGPL libraries are
allowed (ADR-006).
