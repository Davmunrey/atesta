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

**Standing of a key**
- [x] A key works while its creator is an owner or admin of the organization. Otherwise the answer
      is the one of an unknown key: 401 `identity.api_token_invalid`.
- [x] Losing the role stops the key and gaining it back resumes it, because a role is changed with
      one click. The list of keys says "Stopped" and why.
- [x] Leaving or being removed revokes the person's keys and grants for good, with one
      `api_token.revoked` or `agent_grant.revoked` event each. The person who removes them, and the
      administrator who leaves, are told before they confirm.

## Out of scope

- Limits on how many requests arrive without a session: they belong in front of the API.
- Moving a key to another administrator: create a new one.

## Design notes

`platform/limits.py` holds the middleware, installed by both `create_app`. The router has chosen the
endpoint by the time a body is read, so the limit is read from it. `identity/api_tokens.py` applies one
check to keys and grants, and `detach_member` revokes. No migration.

## Test plan

`tests/test_request_limits.py`: declared and undeclared lengths, the limit itself, both APIs, and the
list of upload routes. `tests/db/test_api_keys_v2.py`: demoted and restored, removed, handed over, left.
