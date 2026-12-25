# Spec: download the report and the dossier

- Issue: #635. Builds on `auditor-dossier.md`, `management-report.md`, `i18n-complete.md`, `claims-honesty.md`.
- Status: built (in `main`, 2026-12-25; the criteria below were not checked again one by one)

## Problem

The monthly report and the auditor dossier can only be printed or saved as PDF. Whoever has to put
them in a board pack, filter the measures or load them in another tool copies the page by hand.

## Acceptance criteria

- [ ] **Where:** both pages offer a format and a Download button beside "Print or save as PDF", for
  everyone who can read the page. The choice is Word, Excel, Markdown or CSV.
- [ ] **Same data:** a file is written from the answer the page is showing, in the language of the
  page. It carries the organization, the date it was generated and the notice that it is not a
  certification.
- [ ] **Word (.docx) and Markdown (.md):** the document as it reads, in the page's order, with
  headings, lists and tables. In Word the headings are real ones, a table repeats its header on each
  page, the pages are numbered, and the dossier and the report end with the signature lines.
- [ ] **Excel (.xlsx):** one sheet per kind of data, each with its header frozen and filterable, dates
  as dates and counts as numbers. The first sheet says what the file is
  and what its figures mean. The evidence the guide suggests has its own sheet.
- [ ] **CSV (.csv):** one flat table in UTF-8 with a byte order mark. For the dossier, one row per
  measure, common control and evidence, without what the guide suggests; for the report, one row per
  figure. Its first lines start with `#` and say what the file is.
- [ ] **Text people wrote is data:** it cannot become a formula in a spreadsheet, a link, a heading or
  a table column in Markdown, or an invalid document (rule 5). Characters XML does not allow are left
  out, and a cell never passes Excel's limit of 32,767 characters.
- [ ] **One writer:** `lib/document` turns a described document into the four formats. A page only
  describes its contents, so the next document gets the four formats without new writing code.
- [ ] The file name says the document, the framework and the organization, and always ends with the date,
  or with the month for the report.
- [ ] Dates fall on the same day in every format: the reader's, as on the page.
- [ ] **Less text at first sight** (issue #647, `less-text.md`): on both pages the intro and the sections'
  explanations open from the help button. The notice that this is not a certification, and
  that the report's framework figures are today's, stay in view.
  On paper and in the downloads the explanations are written out.

## Design notes

- **In the browser, not on the server.** The page already holds the data, and its words, plurals and
  dates come from the web's messages. A server writer would need all of them twice, and the two would
  drift apart. Nothing new leaves the API, and no new permission is needed.
- **No new dependency.** Word and Excel files are XML in a zip. The writer needs a small part of the
  format, stores the entries uncompressed and is checked with independent readers.
- **Audit:** opening the page already records `framework.dossier_viewed` or
  `organization.report_viewed`. As with printing, saving what was read adds no event.

## Out of scope

- The organization's own logo or template.
- PDF without the browser's print dialog.
- Signing the file.

## Test plan

- **Web unit:** each format from one described document, with hostile text; the zip is read back; both
  pages describe every section they show, in ES and EN; the button saves the chosen format.
- **By hand, on the demo organization:** each file opens in LibreOffice and is read with `openpyxl`
  and an XML parser.
