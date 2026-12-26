# Governance

How decisions about Grulla are made, recorded and enforced.

## Who decides

- **The owner** (GitHub `Davmunrey`) decides product direction, accepts ADRs, releases catalog
  packs, changes repository settings, applies infrastructure and speaks for Grulla to customers,
  auditors and anyone outside the project. The closed list is in AGENTS.md, "Owner decisions".
- **Agents and contributors** propose. They open issues, write specs and ADRs as *proposed*, and
  open pull requests. One coordinator session, named by the owner, merges them one at a time once CI
  is green; no other agent merges (AGENTS.md, "Owner decisions").
- **Qualified reviewers** sign off framework packs and mappings before release. **Legal
  reviewers** sign off terms, the DPA and employee notices (ROADMAP, "Only a human can do").

## Where decisions live

| Kind | Where | Changed by |
| --- | --- | --- |
| Rules every change follows | `AGENTS.md` (imported by `CLAUDE.md`) | a pull request the owner agrees to |
| Architecture | `docs/adr/`, numbered, statuses *proposed* or *accepted* | proposed by anyone; accepted by the owner |
| Features | `docs/specs/`, written before code (rule 7) | the feature's pull request |
| Order of work and gates | `ROADMAP.md` | the owner, or a pull request that records progress |
| What changed, for users and auditors | `changes/` fragments, folded into `CHANGELOG.md` at release | every pull request; the release by the owner |
| Framework content and provenance | `catalog/`, each pack's `SOURCES.md` and `coverage.yaml` | pull requests; release by the owner after qualified review |

## How a decision is enforced

The rules are enforced by checks, not by memory:

- **CI jobs:**
  - `python`: tests, lint, types and module boundaries;
  - `web`: types, lint, tests, build and licences, and the ENS journey in Safari's engine;
  - `e2e`: browser tests;
  - `images`: the service images start with a read-only disk, and the ENS journey in Firefox;
  - `security`: dependency audits and semgrep;
  - `secrets`: gitleaks;
  - `changes`: changelog fragments;
  - `scanner` and `infra`.
- **The `main` ruleset** requires a pull request, squash merge, every job green and a branch up to date with `main`, with no
  bypass.
- **Code owners:** `.github/CODEOWNERS` assigns every path to the owner and marks where a review must slow down.

## Releases

Releases are numbered `vMAJOR.MINOR.PATCH`, such as `v1.12.123`. The next one raises one number by one and
sets those to its right to zero:

| Number | Raised when | Example |
| --- | --- | --- |
| MAJOR | Someone who uses Grulla must act for it to keep working: the public API, a webhook or an integration changes in an incompatible way | `v1.12.123` to `v2.0.0` |
| MINOR | Something is added, changed, deprecated or removed, and nobody has to act | `v1.12.123` to `v1.13.0` |
| PATCH | Only fixes and security | `v1.12.123` to `v1.12.124` |

The count starts at `v1.0.0`. The four releases before it were numbered by date, `v2026.11.1` to
`v2026.12.1`, and keep their names. They are older, although their numbers are higher.

1. The owner chooses the version.
2. `uv run python -m apps.api.devtools.changes release --version vMAJOR.MINOR.PATCH` folds the pending
   fragments into `CHANGELOG.md` and deletes them. It refuses a number that does not come next, and a
   patch release with anything but fixes and security.
3. The release pull request's body carries `Release: vMAJOR.MINOR.PATCH`, so the `changes` job lets it
   edit `CHANGELOG.md`. Once it is merged, the owner publishes the GitHub release, which
   tags the commit, with "Set as latest release" ticked: left to itself, GitHub picks the highest number, and that
   would be a release numbered by date.

## Changing this file

Through a pull request the owner merges. If this file and AGENTS.md disagree, AGENTS.md wins
until both are fixed.
