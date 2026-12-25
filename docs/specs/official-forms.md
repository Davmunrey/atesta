# Spec: official forms

- Issue: #569. Builds on `dora-technical-standards.md` (the templates' official text), `supplier-register.md` and `requirement-register.md`.
- Status: implemented (2026-12-24)

## Problem

An authority asks for some records in its own tables and file format. The first one is the register of information of Implementing Regulation (EU) 2024/2956: 15 linked templates and 117 columns. The pack shows their instructions, and the supplier register holds suppliers and contracts, but nobody can turn them into the file the authority accepts. In a spreadsheet the same code is typed in up to nine templates, and the European Banking Authority (EBA) rejects the whole file when one of them does not match.

**What Atesta never does:**
- send anything to an authority, or say that a file will be accepted;
- fill in an official field from a guess. What nobody recorded stays empty and is listed.

## Acceptance criteria

**Definition (catalog content)**
- [x] `form.yaml` in a framework pack holds the tables, columns, types, keys, references, option codes, conditions, the format of the file, and the sources with their SHA-256. No framework is named in the code (rule 9).
- [x] Column and table names are those of the official text in the pack. A test compares them.
- [x] A definition with an unknown table, column or option list does not load.

**Rows (contributors and admins; members and auditors read)**
- [x] Add, edit and remove rows, table by table. Every change is a new version. Saving over a version of the row somebody else has replaced is refused (409), and changes to one form run one at a time, so two people at once never bring a supplier in twice.
- [x] A reference column points to a row, not to a typed code: changing a provider's code changes it everywhere. A column that repeats data of the row it points to is shown and not asked.
- [x] A draft may be incomplete. Text that is not of the column's type is refused (422): a date that does not exist, a code outside the list, a negative amount.
- [x] A row that others point to cannot be removed (409).

**Bring in from the supplier register**
- [x] For each supplier that has not ended, one row. For each of their contracts in force, the rows the definition lists, linked to each other and to the supplier. When the register has a single financial entity, they are linked to it.
- [x] A supplier or contract already brought in is skipped, so it can be repeated. It copies the name and the dates that day; later changes in the supplier register are not followed.

**What is missing or wrong**
- [x] **Blocks the file:** an empty or repeated key, a reference to a row that is gone, a contract used by an entity that is not listed as its user, no reporting entity, or a reporting entity without a valid LEI or country, because they name the file.
- [x] **Does not block:** a mandatory column that is empty, or a code without the expected format. The EBA flags these and does not reject the file.

**File**
- [x] The EBA plain-CSV reporting package, framework 4.0: name, folders, `report.json`, `parameters.csv`, `FilingIndicators.csv` with every template declared, and one CSV per template in UTF-8.
- [x] For a reference date that is not in the future, individual or consolidated. Refused (409) while something blocks it.
- [x] Audit events for each row change, bring-in and export. They carry no names or codes.

**Everywhere:** RLS on `organization_id`; another organization's rows are 404; Spanish and English. Option names that the source publishes only in English (licensed activities) are shown as they are and marked `lang="en"`.

## Out of scope

- The CNMV's Excel template. In 2026 the CNMV asked for its own workbook instead of the CSV package (operational guide of 12 February 2026).
- Checking codes against GLEIF or BRIS. The EBA does it on receipt.
- Reading an existing package or spreadsheet.
- The incident report forms, which have their own issue.

## Design notes

- `atesta_core/forms.py` reads rows against a definition; `atesta_core/filing.py` writes the package. Both are pure.
- Where the Regulation leaves a column blank and the EBA data model makes it a key, the EBA's instruction is followed (FAQ of 28 March 2025, questions 59 to 65): "Not Applicable" for the branch, the provider's own code as recipient at rank 1.
- A column that is mandatory in the Regulation "if the provider is a direct one" (B_05.01.0100) is not reported as missing: no column says whether a provider is direct.
- The base currency and decimals of `parameters.csv` are those of the EBA's sample package.

## Test plan

- **Unit:** conditions, references, defaults, keys and findings on a small invented form; the package's files byte by byte; the definition against the official text and the EBA's column codes.
- **Postgres:** roles, isolation, versions, removal, bring-in twice, refusal and download, audit.
- **Web unit and e2e:** the table list, a row form, the findings and the download, ES and EN, at 375 and 1280 pixels.
- **By hand:** the two worked examples of the CNMV's 2026 help package go through the definition and come back equal.
