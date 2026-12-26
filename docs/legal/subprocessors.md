# Sub-processors (draft for the DPA)

- **Status:** draft, updated on 2026-12-25. Nothing runs in production yet. Legal
  review and the owner's sign-off are required before this list is published or attached to a DPA
  (ROADMAP, "Only a human can do").
- **Source of truth:** ADR-022, ADR-007 and its amendments 1 (EU residency) and 2 (CloudFront), and the infrastructure in
  `infra/`. Any change to either must update this file in the same pull request.

## Sub-processors that will process customer personal data

| Sub-processor | Service | Region | Customer personal data | Purpose |
| --- | --- | --- | --- | --- |
| OVHcloud (entity to confirm) | Public Cloud: servers, block storage and object storage | France, Germany or Poland; the exact regions are fixed when the account exists | Members' names and email addresses, the organization's records (assessments, evidence statements and files, registers, reviews, audit events), conversations with the Grulla team, billing details, connection metadata, the name, email, status, opening date and roles of each account in the connected systems (docs/specs/account-reading.md), database copies | Hosting, storage, encryption, malware scanning of uploaded files and copies of the service |
| Amazon Web Services (entity to confirm) | Amazon Cognito | eu-south-2 (Spain) | Members' email addresses and sign-in credentials | Sign-in and multi-factor authentication |
| Amazon Web Services (entity to confirm) | Amazon SES, used by Cognito for its emails | eu-west-3 (Paris) | Members' email addresses, verification and reset codes | Account emails; the eu-south-2 user pool cannot use SES in its own region (ADR-007 amendment 1) |
| Amazon Web Services (entity to confirm) | Amazon SES, notification email | eu-south-2 (Spain) | Email addresses of members, invited people and former owners (certificate of erasure); the inviter's name or address; the organization's name, the figures of its monthly report, and the titles and dates of due items, incidents and connections | Notices, invitations, daily digest, weekly summary and monthly report (docs/specs/notifications.md, docs/specs/customer-experience.md) |

The alarms also leave from AWS (CloudWatch, SNS and Route 53). They carry counts and ages and check
the public address: no customer personal data (ADR-022).

An environment built from `infra/envs`, for a customer that needs data in Spain, uses AWS for
everything: RDS, ECS, S3, KMS, Secrets Manager and CloudWatch in eu-south-2, and CloudFront's global
edge locations in transit only (ADR-007 amendment 2). Its customers get that list instead.

OVHcloud's contracting entity and its data processing agreement must be confirmed when the account
exists. The contracting AWS entity and its transfer terms must be confirmed against the AWS customer
agreement and the AWS GDPR DPA when the account exists.

## Not sub-processors

- **Customers' own Microsoft 365 and Google Workspace tenants.** Grulla reads them with read-only
  consent granted by the customer. They are sources the customer controls, not services Grulla
  engages.
- **Microsoft and Google as a member's own sign-in** (issue #583, off by default). The member's
  company already uses that account; Grulla receives its identifier and email address and sends
  nothing about the member.
- **GitHub.** It hosts source code and CI. No customer data is stored there (CLAUDE.md rule 2,
  ADR-015).
- **Slack, Microsoft Teams and webhook addresses.** Off until an administrator connects one. Grulla sends
  notices to a destination the customer chooses. The legal review decides how the DPA describes them.
- **AI services.** None is in use. Drafts by AI (`docs/specs/ai-drafts.md`) are built and off: no account, key or
  provider is configured. The provider chosen is OVHcloud (ADR-007 amendment 3).
  Before any customer data reaches an AI service, that service must be added here and to ADR-007
  as an EU-only exception.
