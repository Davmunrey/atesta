# Spec: the product is in English

- Requirement ids: NFR-10 (docs/prd.md). Issue: #731
- Status: built
- Decided by the owner, 2026-12-25: "Todo será en inglés siempre" and, when asked about what leaves Atesta, that the
  dossier, policies, employees' tasks and answers to questionnaires stay available in Spanish.

This spec replaces `i18n-complete.md`. Where an older spec asks for the interface in Spanish and English, or quotes its
Spanish text, this one governs: the interface has one language, and its words are those of the message files.

## Problem

Every text was written, reviewed and tested twice. One language halves that work. But what an organization sends to its
employees, to a Spanish auditor or to a client is read by people who may not read English, and a record in the wrong language
is of no use to them.

## Acceptance criteria

**In English**
- [x] The console, the public site, the operator portal, sign-in, emails to the people who run the organization, chat
  messages, the monthly report, downloads, the public API and the sample data. There is no language switch and no
  language cookie, whatever the browser asks for.
- [x] Public addresses are in English.
- [x] A test fails when Spanish enters the product's own text.

**What leaves Atesta, in English or Spanish**

| Piece | Who reads it | How its language is chosen |
| --- | --- | --- |
| Dossier, its downloads and `/verify` | Auditor, client | On the page, starting with the organization's |
| Policies written from a template | Employees, auditor | When the policy is created, starting with the organization's |
| Training confirmation, notice of assigned work | Employees | The organization's |
| Answers to a client's questionnaire | Client | On each questionnaire: the client's |
| Statements the registers leave as evidence | Auditor | The organization's, on the day of the record |

- [x] An organization has one language for what it sends out, English at first. The owner changes it in Settings. An
  organization that already had Spanish keeps it.
- [x] A statement already recorded never changes when the language does.
- [x] The element that holds a document in another language carries `lang`. Dates and numbers follow the document.
- [x] A text missing in Spanish reads in English, never as its key; a test fails first.

**Spanish that stays because it is somebody else's**
- [x] Official texts published only in Spanish are quoted as they are, marked `lang="es"` and never translated.
- [x] Atesta still reads Spanish: documents, spreadsheets, client questionnaires and the assistant's synonyms.
- [x] The names of the frameworks are in English, except what only exists in Spanish (ENS, LOPDGDD).

## Out of scope

- The page where a supplier answers a questionnaire is in English. The questions are the organization's own words.
- More languages.
- The workbook that Spanish ENS specialists fill in to review the catalog stays in Spanish (`apps/api/devtools`).

## Design notes

- **Interface:** `messages/en.json` in each app, and `apps/api/src/atesta_api/messages/en.json`. `message(key)` reads it.
- **Outgoing Spanish is data:** `apps/web/messages/outgoing-es.json` and `messages/spanish.json` in the API hold only the
  keys of the table above. On the web, `InLanguage` draws its children in a language and `outgoing()` writes a file. In the
  API, `words(language, key)` does it.
- **Data:** `organizations.locale` is the language of what goes out. `users.locale` and the certificates' language are
  gone, and a service status update has one text. The operator role can no longer read `organizations.locale`.
- **Contracts:** `POST /api/v1/training/link` says the language of the page. `PolicyIn.locale` and
  `/policy-templates?locale=` start with the organization's. Error messages are in English.
- **Addresses:** those of the public site changed. It had not been published, so none of them redirects.

## Test plan

- **Web unit:** `outgoing.test.tsx` marks every English text and finds none in the Spanish dossier, its download or the
  training page. `messages.test.ts` compares both files. `settings.test.tsx` changes the language.
- **PostgreSQL:** `test_outgoing_language.py`: training, policies, templates, the notice of assigned work, questionnaires, and
  records that do not change.
- **Guard:** `test_product_language.py` reads the source of every app, with the list of files that hold Spanish on purpose.
- **Browser:** every journey in English, the site with a Spanish browser, axe at 375 and 1280 pixels.
