# VDA ISA 2027 source and mapping review record

Status: draft. Prepared on 2026-12-26; qualified review is pending. This pack cannot be scored.

## Source boundary

- **Document:** Information Security Assessment (ISA) of the VDA, version ISA2027, English edition, https://portal.enx.com/isa2027-en.xlsx. TISAX assessments ordered from 1 January 2027 use it, and the English edition is the authoritative one ([ENX, 1 July 2026](https://enx.com/en-US/news/ISA2027/)).
- **Captured** on 2026-12-26: workbook, SHA-256 `0e4ca80054a65e861e4b0b07a6afbe71f5b5c60f52b6f1eb4d43d53b92de6b1f`.
- **Imported:** the 77 control questions of the sheets Information Security (45), Prototype Protection (20) and Data Protection (12), each with its objective and its requirements by level. The headings between them are those of the sheet's columns. Line endings were normalized and zero-width characters dropped; the words were not changed. A cell that says "None" is left out.
- **Excluded:** 3.1.2, which the catalogue withdrew; maturity levels, results, definitions, indicators, examples and the references to other standards (`coverage.yaml`).
- **Hashes:** SHA-256 of the JSON with the code and the English paragraphs, keys sorted.

## Licence

© 2026 ENX Association; the Data Protection sheet, © Verband der Automobilindustrie e. V. (VDA). [CC BY-ND 4.0](https://creativecommons.org/licenses/by-nd/4.0/), with a section 9 that also allows distributing a modified version if it is marked as not approved by the licensor, keeps the licence terms and carries no logo or trademark of the licensor.

- The official text is quoted unchanged, with its attribution, in `license_notes` and on the page of the framework.
- Titles, guides and mappings are Grulla's own work and are not approved by the licensor.
- TISAX is a registered trademark of the ENX Association. It is used only to name the assessment the catalogue serves. No logo is used, and the ENX Association has no relationship with Grulla.

## Limits

- **Pending legal review:** that a pack with quoted text beside Grulla's guides is a collection and not a modified version, and the use of the TISAX name.
- There is no official Spanish text. The titles and guides in both languages are Grulla's.
- Grulla does not work out the maturity level of each question, which the assessment asks for.
- The catalogue is renewed every year: the next version applies to assessments ordered in 2028.

## Candidate mappings

158 mappings to common controls, chosen by subject. Each question keeps a documentary control. Every `reviewed_by` is null. The catalogue's own references to ISO/IEC 27001 and NIST CSF 2.0 are not imported.
