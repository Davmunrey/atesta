# Spec: reading a document and proposing its data

- Issues: #627 (certificates and contracts), #628 (approved policies). Builds on `supplier-register.md` and `recorded-routines.md`.
- Status: built (2026-12-24)

## Problem

Recording a supplier's certificate means opening the PDF and copying who issued it, what it covers
and when it ends. It is slow, and a date copied wrong is a certificate that expires unnoticed. The
same happens with the version, the approver and the date of a policy approved outside Atesta.

Atesta reads the document, proposes each item with the words and the page it comes from, and a
person confirms.

**What Atesta never does:**
- record anything the person has not confirmed;
- choose between two values the document gives: it shows both;
- keep the file or its text, or write any of it to a log or to the audit trail;
- send the text to an AI model. It uses rules only, so ADR-010 is untouched;
- decide whether a supplier, a contract or a measure is good enough (ADR-005).

## Acceptance criteria

**Reading**
- [x] A PDF or Word (.docx) file of up to 10 MB. The kind is recognised (certificate, contract or
  policy) and the person can change it. If it is not recognised, the person is asked.
- [x] **Certificate:** standard, certified company, issuer, scope, start and end.
- [x] **Contract:** title, supplier, scope, start, end, and which of the register's nine clauses it includes.
- [x] **Policy:** title, version, approver and approval date.
- [x] Every item carries its quote and page. Word files have no fixed pages, so only the quote.
- [x] An end date worked out from a duration is labelled as calculated.
- [x] Two different values, or a date such as 03/04/2026 whose order cannot be told, are offered as options.
- [x] A clause that the contract denies anywhere is left unticked. A contract with no end gets no
  calculated date, and only a duration of the contract itself is used for one.
- [x] When the end of a long document was not read, the page says so.
- [x] The supplier is matched to the register by name, ignoring case, accents and legal form. Ended
  suppliers do not count. A
  certificate of the organization itself is pointed out, not filed under a supplier.
  A document that names several companies without saying which is the supplier shows them all. A new
  supplier can be recorded even when one was proposed.
- [x] The related common control is shown.

**Confirming**
- [x] Nothing is stored by reading. Confirming goes through the endpoints the registers already
  have, with their roles, checks and audit events.
- [x] Contributors read for suppliers; only administrators record a policy's approval.
- [x] Only policies kept as a link take this approval. One written in Atesta is approved on its own
  page, on its text; the reader says so and links to it.
- [x] The approval keeps the SHA-256 of the file that was read.
- [x] A double click records once, and a retry after a failed approval does not add the policy twice.

**Refusals, each with what to do about it:** empty, too large, other type, damaged, with a password,
scanned without text, too complex, and another document being read.

## How often it is right

102 invented documents in Spanish and English, rendered as real PDF and Word files
(`apps/api/tests/document_corpus/`). 17 were used to write the rules. The other five sets were
each measured once **before** any rule was changed because of them. This is that first run:

| Set | Kind recognised | Items stated | Right | Wrong | Left blank | Clauses right (wrong) |
|---|---|---|---|---|---|---|
| First: written before the rules | 21 of 22 | 93 | 80 (86 %) | 3 | 10 | 11 of 15 (0) |
| Second: unusual wording on purpose | 15 of 19 | 79 | 31 (39 %) | 4 | 44 | 4 of 17 (1) |
| Third: after correcting the rules | 16 of 16 | 66 | 49 (74 %) | 0 | 17 | 11 of 15 (0) |
| Fourth: traps of real documents, after a code review | 16 of 16 | 67 | 65 (97 %) | 1 | 2 | 11 of 11 (1) |
| Fifth: usual secondary dates and companies, after a second review | 12 of 12 | 59 | 57 (97 %) | 1 | 1 | 9 of 9 (0) |

The first code review found eight ways to propose a wrong value that the first three sets never provoked:
a price promotion taken for the term, a payment period taken for the duration, the oldest version of
a policy, a clause that the contract denies. The rules were corrected and the fourth set was written
with traps of those kinds. The second review looked only at those corrections and found nine more ways,
such as a review date taken for the approval and a warranty taken for the duration. A third review
of those second corrections found thirteen cases, most of them values that they had left blank without
need. All are now tests. The author of the
last two sets knew what the rules look for, so their figures are the most favourable and not the ones
to quote. The third set's 74 % is the one to quote.

The rules were then corrected with all five sets, so the tests on them now guard against
regressions and no longer measure anything. A new figure needs new documents.

**What these figures do not say:**
- No real certificate, contract or policy was used. The same author wrote the documents and the
  rules, so expect less on real ones.
- One expected value of the second set was corrected after its first run ("Permanencia 24 meses" is
  not an end date). The table counts it as first measured.
- Zero wrong on a set never meant zero wrong in general: each review proved it. A person checks each value.
- When the wording is unusual, most items stay blank. The rules prefer a blank to a guess.

## Out of scope

- Scanned documents (no OCR), .doc, images and spreadsheets.
- Keeping the file as evidence, or filing the organization's own certificate as evidence.
- An AI model. If real documents show that rules fall short, that is a new decision with its cost.
- API keys and MCP: only a signed-in person reads documents.

## Design notes

- `packages/core/.../documents.py`: the rules, pure, no I/O. The vocabulary is data:
  `apps/api/.../platform/document_words.toml`. No framework is named in a code path (rule 9).
- `POST /api/v1/orgs/{org_id}/document-readings` (compliance module) returns the proposals. No
  table and no migration. The audit event `document.read` holds the kind and the size only.
- Web: `/app/read-document`, reached from Suppliers, a supplier and Policies. No menu entry.

**The document is untrusted (rules 2 and 5).** It is parsed in a separate process that:
- starts per document with an empty environment, so it holds no secret, and gets the bytes by pipe;
- has at most 320 MB of memory, 10 s of CPU and 20 s of clock, and cannot write files;
- refuses to open sockets, start programs or read files outside Python's own, through an audit hook.
  The hook is a second barrier, not a sandbox: native code could pass it. The limits come from the kernel;
- reads at most 60 pages, 200,000 characters, and 20 MB once a Word file is unzipped. XML entities are refused;
- has its error output discarded, because a parser's message can quote the document.

One document is read at a time in each API process. A second waits up to 5 s and is then told to
retry. Together that is under the 30 s that CloudFront waits for an answer. The request gives its
database connection back while it reads, and checks the person's access again afterwards. A normal document took about 0.2 s and 51 MB
on the development container; it has not been measured on the hosted task (0.25 vCPU, 512 MB).

Text a PDF hides (white or tiny) is read as any other. It cannot instruct anything, because no
model reads it, but it could propose a false value: the person sees the quote and page to compare.

**Dependencies:** `pypdf` (BSD-3-Clause) and `defusedxml` (PSF); `reportlab` (BSD) only in tests.

## Test plan

- `apps/api/tests/test_document_reader.py`: the corpus, each refusal, the limits and hostile files.
- `apps/api/tests/db/test_document_readings.py`: roles, another organization, supplier match, that
  nothing is stored, and that neither the audit event nor the logs hold document text.
- `apps/web/tests/unit/document-reader.test.tsx` and `apps/web/tests/e2e/document-reader.spec.ts`:
  the page, through the real API, with accessibility at 375 and 1280 pixels.
