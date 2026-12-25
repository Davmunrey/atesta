# ADR-006: No AGPL/GPL dependencies in network-facing services

- Status: accepted (2026-11-12)

## Context
CISO Assistant Community is AGPL v3. Network use of AGPL code can force source disclosure and
weakens IP in an acquisition.

## Decision
No AGPL/GPL code in services exposed over the network. License checker in CI (Phase 2).

## Consequences
Some open-source GRC components cannot be reused; framework content is rebuilt from official
sources.

## Amendment 1 (accepted 2026-11-12): LGPL libraries
LGPL-licensed libraries are allowed when used unmodified as installed dependencies (dynamic
linking, no copied or patched source). LGPL has no network-use clause. Trigger: psycopg 3
(LGPL-3.0) is required by Procrastinate (ADR-003) and serves as the SQLAlchemy driver. AGPL and
GPL stay banned. Any patch to an LGPL library must be published, so patches need an ADR first.

## Amendment 2 (accepted 2026-12-25): ClamAV, as a process of its own
Decided by the owner on a decision card on 2026-12-25: to "¿Aceptas usar ClamAV, un antivirus con
licencia GPL?" the answer was "Sí, como proceso aparte", described there as unmodified, isolated and without
mixing its code with ours, for this antivirus only.

ClamAV (GPL-2.0) scans what customers upload where no cloud service does (ADR-022,
`docs/specs/eu-hosting.md`). The conditions:
- Debian's package, unmodified. Atesta ships no copy of it, in no image and no repository.
- Its own process, on the server that accepts nothing from the internet. Atesta sends it bytes over a
  Unix socket (`atesta_worker/antivirus.py`) and imports or links none of its code.

Every other GPL or AGPL component stays banned in network-facing services.
