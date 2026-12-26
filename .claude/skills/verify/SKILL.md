---
name: verify
description: Use after any change to apps/web, apps/api, packages or catalog, and before calling it done - runs the real console on synthetic data and uses it as a customer would, beyond what the tests cover
---

# Verify a change in the running product

Tests passing is not the feature working. Many browser tests answer the framework API with
fixtures; this skill runs the web, API and Postgres together with nothing mocked. It adds to the
CI checks in CONTRIBUTING.md and replaces none of them.

Local and synthetic only. Never point any of this at a hosted environment or a customer tenant.

## 1. Start

```bash
uv sync --all-packages --locked
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build
.claude/skills/verify/stack.sh up
```

`up` starts a throwaway Postgres on port 55432, the fake Cognito (9000), the API (8000) and the
static export (3000), imports the draft packs and seeds the demo organization. It prints the link
and the account; any email signs in with code `123456`. Each `up` starts from empty data.

- **After a change in Python or the catalog:** run `up` again.
- **After a change in the web:** run the build and then `up`.
- **Docker is not running:** start it (`dockerd &` in a cloud container).
- **Docker Hub is not reachable:** set `ATESTA_VERIFY_POSTGRES_IMAGE` to a Postgres image you have.
- **Playwright finds no browser:** set `PW_CHROMIUM_PATH` to a Chromium, in Claude Code on the
  web `/opt/pw-browsers/chromium`.
- **Slack and Teams notices:** `up --chat` also starts the worker and a simulator of both platforms
  (9100). Then `node .claude/skills/verify/chat.mts` connects, receives, links and acknowledges.
- **Drafts by AI:** `up` starts a stand-in for the provider (9200) that hands back passages it was given. Turn it on in
  Settings as the owner. It says nothing about the quality of a real model.
- **Something fails to start:** the logs are in `.atesta-dev/verify/`.

## 2. The flows that must never break

```bash
node .claude/skills/verify/flows.mts
```

1. A measure is assessed in the page, survives a reload, and reaches the dossier and the CSV.
2. A record made in its page reaches what falls due, the report and the dossier, and settles when done.
3. A copy of the dossier, alone or in one ZIP with its documents, is checked by someone with no account, and a
   changed one is caught.
4. Evidence asked for by link is answered without an account, and counts only once a person accepts it.
5. A signed-in member of another organization reads nothing of this one.
6. A write sent from another origin is refused and stores nothing.

It exits 1 if any fails. A failure is a finding: never loosen the check to get past it.
A new register joins the list of paths in the flow of the other organization.

## 3. The change itself

Do by hand what the change is for, with a short Playwright script or curl, as the person who would
use it. Then try to break it. Pick what fits:

- empty, 2,000 characters, accents, `<script>`, a date in the past
- a double click on the save button, a reload halfway, the back button
- the role that must not be able to do it: member, auditor, someone from another organization
- an organization whose documents are in Spanish (Settings), and one with no data (sign in with a new email)

For anything visible, look at it:

```bash
node .claude/skills/verify/look.mts '/app/framework?framework=ens_rd311_2022' /app/org
```

It saves each page at 1280 and 375 pixels, light and dark, and prints console errors, failed
requests and sideways scrolling. Open the pictures. A clean printout says nothing about how the
page looks.

A change in `apps/operator-web` or `apps/operator` is outside this stack. Use its own suite, which
runs the real operator API. With the stack up:

```bash
pnpm --dir apps/operator-web build
cd apps/operator-web
ATESTA_E2E_ADMIN_URL=postgresql+psycopg://postgres@127.0.0.1:55432/postgres pnpm exec playwright test --trace off
```

## 4. Stop and report

```bash
.claude/skills/verify/stack.sh down
```

Report what you did as the user and what happened, each flow's line, the pictures you looked at,
and what you could not check. This stack never checks Microsoft 365 or Google consent, real
scans, email, malware scanning, real Cognito or anything in AWS.
