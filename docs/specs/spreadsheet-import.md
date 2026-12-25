# Spec: spreadsheet import

- Issues: #585 (self-assessment), #586 (suppliers), #587 (assets of a risk analysis).
- Builds on `requirement-register.md`, `supplier-register.md` and `risk-analysis.md`.
- Status: built (in `main`, 2026-12-25). The owner delegated product decisions on 2026-12-24 ("Adelante con todo, tú siempre decides").

## Problem

A company that prepares an audit already has its self-assessment, its suppliers and its assets in a
spreadsheet. Atesta asks for them again, one form at a time: 73 measures for the ENS alone.

## Acceptance criteria

**The file**
- [x] `.xlsx` or `.csv`, at most 5 MB, 2,000 rows with content and 100 columns. The type comes from the
  name and the content must match. `.xls`, `.ods` and a workbook with a password get a message that says what to do.
- [x] The file is untrusted (rule 5): no XML entities, at most 15 MB once expanded, no formula, macro or
  link is followed. It is read in memory for each request and never stored or logged (rule 2).
- [x] A formula counts by its saved result. One with no saved result, or with an Excel error, is a
  problem of its row, never an empty cell.
- [x] CSV: comma, semicolon or tab; UTF-8, UTF-16 or Windows-1252.

**What Atesta recognises**
- [x] The sheet and the header row, even below a title. Headers and values in Spanish or English,
  whatever their case, accents or punctuation. Labels and synonyms are API messages (rule 11).
- [x] The person can choose another sheet or header row, say which column is which, say what an unknown
  value means ("En marcha" is "Implantada en parte"), and give one value for the empty cells of new rows.
- [x] Atesta never guesses: an unknown value is a problem until the person says what it means.

**Preview**
- [x] Nothing is written. Each row is one of: `new`; `change`, with each field before and after; `same`;
  `skipped`, a row with nothing to import; `error`, with every reason in words.
- [x] An empty cell never erases what is recorded, and a field with no column keeps its value.
- [x] The same item twice in the file is an error on each repeated row.

**Confirm**
- [x] The person confirms rows: new rows come ticked, changes do not. Rows with errors cannot be ticked.
- [x] Apply reads the file again and compares the preview's fingerprint, which covers the file, the
  choices and what is recorded. If anything differs it writes nothing (409 `import.changed`). A second click gets the same answer.
- [x] All the confirmed rows are written, or none.
- [x] Each row leaves what its form leaves (a new version, one audit event). The import adds one event
  with the counts and the file's SHA-256, never its name or contents.

**Template**
- [x] An `.xlsx` with the headers, the allowed values as lists, and what is already recorded. Bringing
  it back unedited changes nothing. Text that starts with `=` is written as text.

**Self-assessment (#585)**
- [x] Code, whether it applies, implementation level, reviewed regularly, justification, who assessed it,
  when, notes, and the maturity level when the pack has a scale. Any framework (rule 9).
- [x] The register's rules hold: an admin imports any measure, a contributor only their own; a measure
  that does not apply, or differs from the proposal, needs a justification. Evidence links stay.
- [x] "No aplica" in the implementation column counts as not applicable. A measure with no level is skipped.

**Suppliers (#586)**
- [x] Every field of the supplier form, matched by name. Two recorded suppliers of the same name are an error.
- [x] Criticality, cloud, personal data and review period are required: never assumed, asked once for the empty cells.

**Assets (#587)**
- [x] Name, type, owner, a value per dimension and the assets it depends on (by name, separated by
  semicolons), into an analysis that is not accepted. Types, dimensions and levels come from its method.
- [x] An asset may depend on another row of the file. Unknown names, a cycle, the asset limit and a row
  that depends on a refused one are errors, and so is a text that can be read as one asset or as several.
  Symbols in a name count ("App C++" is not "App C#"). A dash names nothing. A refused row takes no place under the limit.
  A ticked row that needs an unticked one is refused (422 `import.rows_needed`).
- [x] Two recorded assets of the same name are never told apart by name; links to them stay as they are.

## Out of scope

- Owners and due dates: `guided-work.md` assigns them in bulk.
- Contracts, certificates and reviews of suppliers; threats of a risk analysis.
- Deleting what the file does not have. PILAR files. Import with an API key.

## Design notes

- `atesta_core.spreadsheet`: matching headers and values, dates. Pure.
- `atesta_api.platform.spreadsheet`: bytes to rows, with the limits. New runtime dependencies: openpyxl
  (MIT) and defusedxml (PSF), which openpyxl uses when it is installed.
- `compliance/imports.py`: the engine (columns, rows, preview, fingerprint, apply). Each kind is a `Target`
  that lists its fields, plans rows and writes them.
- No tables and no migration: the browser keeps the file between the preview and the confirmation.

## Test plan

- **Unit:** headers, values and dates; hostile and damaged files; encodings and separators.
- **Postgres:** each state, roles, tenant isolation, the fingerprint, a repeated apply, events, the template's round trip.
- **Web:** the flow with corrections, ES and EN, 1280 and 375 pixels, light and dark; one browser test against the real API.
