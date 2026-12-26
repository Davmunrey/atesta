# Spec: request size and standing of API keys

- Requirement ids: none
- Status: built

## Problem

Two rules held in some places and not in all of them.

- Routes that take files, questionnaires by link and chat events each check how much they read. The
  rest relied on whatever sits in front of the API.
- An agent's grant works while the person who approved it is an owner or admin (`mcp-oauth.md`). A
  key, which also acts in its creator's name, was only checked for its own expiry and revocation.

## Acceptance criteria

**Request size**
- [x] The customer API and the operator API read up to 1 MiB of any request, by its declared length
      and by the bytes that arrive, before parsing it: 413 `request.too_large`.
- [x] A route that takes a file names its own limit (`reads_up_to`) and keeps its own message. A
      test fails when a route takes a file and names none, or names one and takes no file.

**How long and how many** (asked for by the security review before the first deployment)
- [x] A body has a time to arrive: 40 seconds for 1 MiB and about five minutes for a file of 25 MB,
      which a line of 0.8 Mbit/s meets. After it: 408 `request.too_slow`, and the place is free.
- [x] One person sends three files at once, in every session of theirs together: the fourth gets 429
      `request.too_many`. Someone with no session is counted by address, and so is an API
      key, which nobody has checked yet when its file starts to arrive.
- [x] One address asks the services 100 times in any ten seconds, for each of the two hosts. Over it:
      429 `request.too_many` with `Retry-After`, and the request reaches no service. Signing in and
      opening the home asks 5 times (measured in the demo organization, 2026-12-25), so twenty people
      behind one address can do it in the same ten seconds. Slack and Teams, which send every
      customer's answers from a few addresses, have 1,000. The pages and their files have no limit:
      they reach no service, and one page asks for more than 50.

**Standing of a key**
- [x] A key works while its creator is an owner or admin of the organization. Otherwise the answer
      is the one of an unknown key: 401 `identity.api_token_invalid`.
- [x] Losing the role stops the key and gaining it back resumes it, because a role is changed with
      one click. The list of keys says "Stopped" and why.
- [x] Leaving or being removed revokes the person's keys and grants for good, with one
      `api_token.revoked` or `agent_grant.revoked` event each. The person who removes them, and the
      administrator who leaves, are told before they confirm.

## Out of scope

- Moving a key to another administrator: create a new one.

## Design notes

The limit per address is in the web server (`infra/ovh/web/Caddyfile`), with a module that
`apps/Dockerfile.web` builds into Caddy at a pinned version. Dependabot updates the two base images
and not that version: a person moves it with Caddy's. The count of uploads lives in the API's one
process; with several, each would count its own.

`platform/limits.py` holds the middleware, installed by both `create_app`. The router has chosen the
endpoint by the time a body is read, so the limit is read from it. `identity/api_tokens.py` applies one
check to keys and grants, and `detach_member` revokes. No migration.

## Test plan

`tests/test_request_limits.py`: declared and undeclared lengths, the limit itself, both APIs, and the
list of upload routes; on a real socket, the fourth upload, one that gives up and one that never ends.
`infra/tests/test_ovh_web.py`: the limit per address, against the real web server. `tests/db/test_api_keys_v2.py`: demoted and restored, removed, handed over, left.
