# NIST Cybersecurity Framework 2.0 source and mapping review record

Status: draft. Prepared on 2026-12-25; qualified review is pending. This pack cannot be scored.

## Source boundary

- **Framework:** The NIST Cybersecurity Framework (CSF) 2.0, NIST CSWP 29, 26 February 2024, https://doi.org/10.6028/NIST.CSWP.29.
- **Captured** on 2026-12-25:
  - **English:** NIST's OSCAL catalog of the CSF 2.0 (`usnistgov/oscal-content`, OSCAL 1.2.1), SHA-256 `0ac12904a4bcd877ec91be8e7ddc27278c88b0088c7db77d60ee24918e2563e2`.
  - **Spanish:** NIST CSWP 29 spa, the translation NIST publishes, SHA-256 `0a111752da5e1a78fb54d3a3b5b5d2137a0a76a2a330c5431da756e35e6ec4df`. Its text was taken from the PDF, so line breaks were joined.
- **Imported:** the 106 subcategories of the six functions, paired by identifier in both languages.
- **Order:** by function, and inside each one by code; the publication orders some categories otherwise (GV.RM before GV.OV, for example).
- **Excluded:** the Tiers, the profiles, the implementation examples and the informative references (`coverage.yaml`).
- **Hashes:** the hash per requirement follows the NIS2 rule (`catalog/frameworks/nis2/SOURCES.md`).
- **Reuse:** NIST publications are not subject to copyright in the United States. Republished courtesy of the National Institute of Standards and Technology, which does not endorse Grulla.

## Limits

- It is a voluntary framework with no official certificate.
- The Spanish came out of a PDF: a reviewer reads it once against the publication.

## Candidate mappings

201 mappings to common controls, chosen by subject. Each requirement keeps a documentary control. Every `reviewed_by` is null.
