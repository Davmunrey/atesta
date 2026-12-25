Fixes #

<!-- One independent change per issue; two problems mean two Fixes lines (AGENTS.md rule 12). -->

Spec: <!-- docs/specs/<slug>.md, or "not a feature" -->

## What this changes

## Why

## Evidence

<!-- Each command and its result, test names, or REA Evidence ids. For a new guard: the fault
     planted, the red run, then the green run. -->

## Limits

<!-- What was not checked, and where the checks ran. -->

## Checklist

- [ ] Code review of the final diff, with its result under Evidence (AGENTS.md)
- [ ] One commit per issue when several issues share this pull request
- [ ] A changelog fragment per issue in `changes/` (changes/README.md)
- [ ] User-facing text in the message files, and in Spanish too if it leaves Atesta
- [ ] Audit event for each user-visible action
- [ ] ADR added or amended if the architecture changed
- [ ] Security impact stated if this touches RLS, scopes, auth, infra, CI or dependencies
