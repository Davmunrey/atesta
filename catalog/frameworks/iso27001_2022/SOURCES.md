# ISO/IEC 27001:2022 reference pack

## What is stored

- **Identifiers only:** 30 of clauses 4 to 10 and 93 of Annex A. A number is a fact; the words of the standard are copyrighted and are not stored: no clause, control text, control title or table.
- **Titles, guides and group headings are written by Grulla,** in Spanish and English. The console labels them so and sends the reader to their licensed copy.
- **Climate change:** the guide to 4.1 mentions what Amendment 1:2024 added, in Grulla's words.

## Where the identifiers were checked (2026-12-24)

- **Annex A:** 92 of the 93 are in Prowler 5.49.0 (`prowler/compliance/aws/iso27001_2022_aws.json`, PyPI wheel). Prowler has no entry for A.8.28. All 93 are in the list of [Open Security Architecture](https://opensecurityarchitecture.org/frameworks/iso-27001-2022).
- **Clauses:** the ANSI National Accreditation Board's [comparison of the 2013 and 2022 editions](https://blog.ansi.org/anab/iso-iec-27001-2013-2022-comparison/) names most of them, third level included. It does not name 4.3, 6.1.2, 7.1, 7.3, 7.5.2, 8.2 and 8.3. Of those, the Open Security Architecture list has 4.3, 7.1, 7.3, 8.2 and 8.3. **6.1.2 and 7.5.2 were not found in either source.**
- **Not checked against the standard itself.** No licensed copy was available. A reviewer who has one confirms the identifiers and the fit of each guide.

## Wording check (2026-12-24)

Each English title and guide was compared with the ISO wording that Prowler 5.49.0 carries for 92 controls. No title is identical, and the longest run of equal words is four ("in development and acceptance"). A.8.28 and the clauses were not compared, and neither was the Spanish text.

## Candidate mappings

- 220 mappings to common controls, chosen by subject. Every reference keeps a documentary control.
- Every `reviewed_by` is null. A mapping is a preparation aid, not an equivalence.
