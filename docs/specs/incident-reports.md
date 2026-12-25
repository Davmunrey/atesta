# Spec: incident reports for the authority

- Issue: #571. Builds on `dora-technical-standards.md` (the templates' official text), `recorded-routines.md` part B (the incident register and its deadlines) and `official-forms.md`.
- Status: implemented (2026-12-24)

## Problem

A major ICT-related incident is reported to the authority up to three times, the first within hours. Implementing Regulation (EU) 2025/302 sets one template of 77 columns for the three reports, and another of 21 for a significant cyber threat. The CNMV asks for them in its own Excel workbook. Atesta shows the instructions and counts the deadlines, but the person who reports starts from an empty spreadsheet and copies the same data into each report.

**What Atesta never does:**
- send anything to an authority, or say that a report will be accepted;
- decide that an incident is major, or answer an official field from a guess. What nobody recorded stays empty and is listed.

## Acceptance criteria

**Definition (catalog content)**
- [x] `reports.yaml` in a framework pack holds the reports, their stages, fields, types, options, conditions and the place of each field in the authority's workbook, with its address and SHA-256. No framework is named in the code (rule 9).
- [x] Titles, options and the text that says when a field is mandatory are those of the official text in the pack. A test compares them.
- [x] A definition with an unknown field, option list, stage or requirement does not load.

**Filling in (contributors and admins; members and auditors read)**
- [x] A report starts from a recorded incident, one for each incident, or on its own for a cyber threat. It copies when the organization became aware, when it classified the incident, and a reference code. From the last report of the same kind it copies the entity and the contacts. All of it can be changed.
- [x] One record serves every stage: initial, intermediate, final, and reclassified as non-major. It says which mandatory fields of the chosen stage are empty.
- [x] A field that is mandatory only in some cases says so in the official words. When the case depends on another answer, it is listed as missing only then.
- [x] A draft may be incomplete. An answer that is not of the field's type is refused (422).
- [x] Every save is a new version. Saving over a version somebody else has replaced is refused (409), so nobody's work is lost in silence.

**The authority's workbook**
- [x] The person downloads the workbook from the authority and chooses it in Atesta, which returns it filled in. Its lists, protection and styles do not change.
- [x] A file without the expected sheets and field codes is refused (422), and so is one over 2 MB. The file is not stored or logged.
- [x] An incomplete report can be downloaded: the deadline may come before the data.
- [x] Audit events for each creation, save and workbook. They carry no answers.

**Everywhere:** RLS on `organization_id`; another organization's reports are 404; Spanish and English.

## Out of scope

- One report for several entities (Article 7 of the Implementing Regulation).
- Other authorities' portals and formats (Banco de España, DGSFP).
- Removing a report: like an incident, it stays.
- Marking the deadline as met. The person does it in the incident once the report is sent.

## Design notes

- `atesta_core/reports.py` reads answers against a definition; `atesta_core/workbook.py` writes cells. Both are pure.
- Atesta does not keep or serve the CNMV's workbook. Its [legal notice](https://www.cnmv.es/portal/utilidades/NotaLegal) grants no licence by default, and choosing the file also means that the person uses the current one.
- The workbook is edited as text. Spreadsheet libraries drop its drop-down lists, which are in an extension they do not read, and it would mean one more dependency reading a file from outside.
- Amounts are typed in full and written in thousands, as the template and the ESAs' instructions of 16 September 2026 ask.
- Article 5 asks only for the type of report and "other information" when an incident is reclassified as non-major, so only those are listed as missing in that stage.
- Field 4.3 is marked as mandatory without conditions, but its description limits it to four categories of field 4.2. The description is followed.

## Test plan

- **Unit:** stages, conditions and types on a small invented report; the workbook writer on an invented workbook, with files that are not a workbook and hostile ones; the definition against the official text.
- **Postgres:** roles, isolation, one report for each incident, what is copied, versions, a save over a newer version, the workbook, audit.
- **By hand:** the two workbooks of the CNMV filled in and read back.
- **Web unit and e2e:** start, fill in, what is missing, save and download, ES and EN, at 375 and 1280 pixels.
