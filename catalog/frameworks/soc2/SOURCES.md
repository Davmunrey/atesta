# SOC 2 reference pack

## What is stored

- **Identifiers only:** the 61 criteria of the 2017 Trust Services Criteria: 33 common (CC1 to CC9), 3 availability, 2 confidentiality, 5 processing integrity and 18 privacy. The AICPA's words are copyrighted and are not stored: no criterion and no point of focus.
- **Titles, guides and group headings are written by Grulla,** in Spanish and English. The console labels them so.

## Where the identifiers were checked (2026-12-24)

- All 61 are in the list of [Open Security Architecture](https://opensecurityarchitecture.org/frameworks/soc2-tsc), a secondary source.
- 28 of them are also in Prowler 5.49.0 (`prowler/compliance/*/soc2_*.json`, PyPI wheel).
- **Not checked against the AICPA document.** A reviewer with an authorized copy confirms the identifiers and the fit of each guide.

## Wording check (2026-12-24)

Each English title and guide was compared with the AICPA wording that Prowler 5.49.0 carries for 28 criteria. No title is identical, and the longest run of equal words is four ("to infrastructure data software"). The other 33 criteria and the Spanish text were not compared.

## Candidate mappings

- 133 mappings to common controls, chosen by subject. Every criterion keeps a documentary control.
- Every `reviewed_by` is null. A mapping is a preparation aid, not an equivalence, and a scan on one date does not show operation over a period.
