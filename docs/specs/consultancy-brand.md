# Spec: the consultancy's name and logo (2026-12-24)

- Issue: #645. Builds on `consultancy-portfolio.md`, `auditor-dossier.md`, `management-report.md` and `notifications.md`.
- Status: built. The owner, 2026-12-24: "Adelante absolutamente todo, ponte en la piel de muchos champions, decisores,
  clientes finales, etc etc" (it approves the next phase, whose fifth piece is white label), and "tú siempre decides" on
  product and design.

## Problem

A consultancy hands each client a dossier and a monthly report that carry only the Atesta name. The client cannot tell who
did the work or whom to call, so the consultancy pastes its logo over the PDF by hand, every month and for every client.

## Acceptance criteria

- [x] An owner or admin sets a name, a contact and, if they want, a logo for an organization. They appear on the dossier's
  cover, the monthly report's cover, the files downloaded from both (name and contact, no logo), the console's top bar (from 1024 pixels, like the
  organization's name) and the foot of its emails, next to the Atesta name, never
  instead of it (landing-legal L6: one product and one brand).
- [x] From the portfolio, somebody who administers several organizations sets the brand once and picks which clients get
  it. Each client is one request in its own tenant context; the page says which were saved and which failed.
- [x] The client's owner sees the brand in Settings, with what it does, and can remove it. Setting and removing are audit
  events. The brand never grants access to anything.
- [x] The logo is a PNG of at most 100 KB and 800 by 400 pixels, and the API checks it from its bytes: signature, sizes,
  every chunk's checksum and nothing after the end. The browser converts the picture that the person picks. No SVG and
  no external address.
- [x] The dossier and the report still say that Atesta does not certify. The label is "Preparado con", never "Auditado por".
- [x] Spanish and English; 1280 and 375 pixels, light, dark and print. The logo sits on a white plate, so a dark logo reads
  in dark mode.

## Out of scope

- Own subdomains: they need DNS and AWS, which the owner has parked.
- Own colours: the contrast of every state is checked against the shared tokens.
- Removing the Atesta name, and the brand on the public training and unsubscribe pages.

## Design notes

- **Data:** `organization_brands`, a tenant table with RLS (rule 3), append-only; the latest row is current and one with no
  name means removed. The logo is stored in the row: it is small, read with the brand and erased with the organization.
- **API** (identity module): `GET`, `PUT` and `DELETE /api/v1/orgs/{org_id}/brand`. Reading is for every member, writing for
  owners and admins. The logo travels as base64 in the JSON, so there is no image address to open or to share, and the
  Content Security Policy does not change (`img-src 'self' data:`).
- **Emails:** `OrganizationProfile` carries one line, and the notice's foot adds it. Name and contact are one line each,
  with no control characters, and the mail is plain text, so they cannot add a header or markup.
- **Security:** a person who administers a client can already rename things that the client reads; the brand adds a name and
  a logo beside the Atesta name. The owner can remove it, and the activity says who set it. Logs carry neither.

## Test plan

- Core: the PNG check accepts a real picture and refuses a wrong signature, sizes, checksum, trailing bytes and truncation.
- API with Postgres: roles, limits, tenant isolation, history, audit events, and the line in a sent notice.
- Web unit: the covers with and without a brand, several clients with one that fails, removing it.
- Browser: setting it from the portfolio and reading it on the report, at both widths and themes.
