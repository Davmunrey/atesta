# Testing

What each kind of test proves, where a new one goes and what none of them covers. The commands are in
[CONTRIBUTING.md](../CONTRIBUTING.md#check-before-you-push), which a test keeps equal to CI.

## Principles

- **The test comes first** and fails before the code exists (AGENTS.md rule 7).
- **A guard is proven by planting the fault it catches**, watching it fail, and saying so in the pull
  request.
- **Database behaviour is tested on a real PostgreSQL**, never on a stand-in. Row-level security
  cannot be shown any other way.
- **A flaky test is a defect.** It is fixed at its cause, never skipped or retried until it passes.
- **Synthetic data only.** No customer data or real tenant identifiers, in tests or in fixtures.

## Layers

| Layer | Where | Proves | Runs in CI job |
| --- | --- | --- | --- |
| Domain rules | `packages/core/tests` | Scoring, applicability, dates and parsing, as pure functions | `python` |
| API and database | `apps/api/tests/db` | Endpoints, roles, tenant isolation and audit events, on PostgreSQL | `python` |
| Repository rules | `apps/api/tests` | The catalog, the API contract, claims in texts, CI settings, documents | `python` |
| Worker, operator and MCP | `apps/worker/tests`, `apps/operator/tests`, `apps/mcp/tests` | Jobs, the staff permission matrix, the agent tools | `python` |
| Infrastructure code | `infra/tests` | Security settings in the OpenTofu files, without applying them | `python` |
| Scanner wrapper | `scanner/tests` | Read-only verification, secret scrubbing, exit codes | `python` |
| Scanner image | `scanner/golden.sh` | The real image runs offline and gives the expected output | `scanner` |
| Web components | `apps/web/tests/unit`, `apps/operator-web/tests/unit` | Screens, permissions, the Spanish of what leaves Grulla | `web` |
| Browser | `apps/web/tests/e2e`, `apps/operator-web/tests/e2e` | Whole journeys on the built site, with accessibility checks | `e2e` (Chromium), `web` (WebKit), `images` (Firefox) |
| Container images | `ci.yml` | API, worker and operator start with a read-only disk and no privileges | `images` |
| Product in use | [`verify` skill](../.claude/skills/verify/SKILL.md) | A person's path with nothing simulated between web, API and database | By hand, before calling a change done |

WebKit and Firefox run only the ENS journey on a pull request. The `browsers` workflow, started by
hand on a branch, runs every test in both and repeats nothing else.

## Where does my test go?

- **A rule with no input or output:** `packages/core/tests`.
- **An endpoint or a table:** `apps/api/tests/db`. Include the role that must be refused and the member
  of another organization who must see nothing. The route sweep (`test_route_sweep.py`) fails on a new
  route nobody classified.
- **A screen:** a unit test for its states, and a browser test only for a journey that crosses
  screens.
- **A rule about the repository itself:** `apps/api/tests`.

## Minimum coverage

Python stays at 96% of lines or more. The two web apps have their own minimums in their `vitest.config.ts`.
Coverage shows what never ran, not what is right.

## What no test covers

- **AWS.** Nothing has been applied, so network, permissions, email and malware scanning are checked as
  code only.
- **A real Microsoft 365 or Google Workspace tenant.** The live check is open (#300).
- **Real Slack, Teams, Microsoft and Google sign-in.** Tests use local simulators.
- **A screen reader in use.** Focus, names and announcements are tested; nobody has listened.
- **An attacker.** No independent penetration test has been run.
