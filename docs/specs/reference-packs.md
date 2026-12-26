# Spec: reference packs (identifiers and Atesta guides)

- Issues: #543 (schema and console), #544 (ISO/IEC 27001:2022), #545 (SOC 2), #546 (mappings of the
  NIS2 Implementing Regulation and the DORA RTS)
- Builds on: `content-model-v2.md`, ADR-011, rules 9 and 10
- Status: built. Its issues are closed and the code is in `main` (2026-12-25; the criteria below were
  not checked again one by one).

## Problem

Two of the frameworks customers ask for abroad are published under copyright. Their packs were
empty templates, so an organization preparing them had nothing to assess. `ROADMAP.md` settled the
content: clause and control identifiers with Atesta-authored guides, and no ISO or AICPA text.

Two packs with official text had the opposite gap. Every requirement had one mapping, chosen by
its section, so network security pointed at the guide for updates and changes.

## Acceptance criteria

**Two kinds of requirement (#543)**
- [ ] A requirement has either `official_text_es` with `source_sha256`, or `guidance_es` and
      `guidance_en`. The schema refuses both together, neither, or a guide in one language. Since #879 a
      guide can stand beside `official_text_en` with its hash, for a text published only in English.
- [ ] A pack whose requirements are guides has `content_state: reference`. The catalog refuses a
      pack that mixes the two kinds, or whose state does not match its kind.
- [ ] A pack without guides keeps the fingerprint it had before this field existed.
- [ ] The console shows the guide open, headed as Atesta's, with a note that it is not the text of
      the standard. It never shows the "official text" disclosure for it.
- [ ] The measure API returns `guidance_es` and `guidance_en`; the official text fields stay null.

**ISO/IEC 27001:2022 (#544) and SOC 2 (#545)**
- [ ] ISO: 30 identifiers of clauses 4 to 10 and 93 of Annex A. SOC 2: 61 criteria.
- [ ] Titles and guides are Atesta's own words, ES and EN. The guide ends with the evidence to
      gather. No clause, control, criterion, point of focus or official title is stored.
- [ ] Each reference maps to at least one documentary control. No mapping is reviewed.
- [ ] `coverage.yaml` accounts for the whole source, and `SOURCES.md` says where the identifiers
      were checked and what was not.

**Mappings by subject (#546)**
- [ ] Each point of 2024/2690 and article of 2024/1774 maps to the guides of its own subject, and
      to technical controls where the text names what they observe.
- [ ] No requirement text or hash changes.

**Common controls**
- [ ] Three documentary controls are added because no existing guide covers their subject:
      `internal_audit_review`, `privacy_management` and `processing_integrity`.

## Out of scope

- Reviewing or releasing any pack, and scoring (a qualified person and the owner decide).
- Storing licensed text, or letting a customer upload their copy.
- An ISO 27001 to ENS crosswalk: it needs CCN-STIC 825 and its own issue.
- The assistant's corpus.

## Design notes

`RequirementContext` gains two optional fields and `official_text_es` and `source_sha256` become
optional; a validator keeps the two kinds apart. The pack's attributes are JSON, so there is no
migration. Rule 10 stands: what is written by Atesta is never labelled as requirement text.

## Test plan

- **Schema and catalog:** each refused combination, and a stable fingerprint for existing packs.
- **Content:** the exact identifier sets, both languages, a documentary control per reference, no
  reviewer, no official text field.
- **Mappings:** the subjects that were wrong (network, segmentation, malware, logging, MFA).
- **API and web:** the guide is returned and shown with its note, in ES and EN; the rendered page at
  1280 and 375 pixels and in dark mode.
