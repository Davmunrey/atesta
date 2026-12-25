# ADR-022: Production on OVHcloud, inside the EU

- Status: accepted by the owner (2026-12-25), who chose the provider ("OVHcloud, en la UE") and then
  "Aceptarla" when asked "¿Aceptas la norma que pone producción en OVHcloud?". It approves no
  account, spending or deployment: each needs the owner's own instruction.
- Spec: `docs/specs/eu-hosting.md`. It changes where ADR-007 puts data and compute, and how ADR-004
  starts a scan. Its number is the next free one when it lands.

## Context

Atesta sells across the EU, and the first buyers answer to the ENS. ENS measure op.nub.1 asks that
third-party cloud services conform to the ENS and, from category media up, that they are certified
(RD 311/2022, annex II, 4.5.1). OVHcloud's ENS certificate B0282, category alta, covers Hosted
Private Cloud, Public Cloud and Bare Metal in data centres in France, Germany, the United Kingdom
and Poland, until 3 November 2027
([CCN register](https://gobernanza.ccn-cert.cni.es/amparo/API/public/certificaciones/793704ee-c850-4f97-88a7-f8a0adcd089f/download),
read 2026-12-25). The certificate names no product inside Public Cloud: that object storage and
block storage are covered is to be confirmed with OVHcloud in writing.

## Decision

- **Region.** Every store and all compute are in France, Germany or Poland. The code refuses any
  other region, also those of the provider that the certificate leaves out, such as Milan.
- **Two servers, containers, no orchestrator.** `app`: web, API, operator portal and PostgreSQL.
  `jobs`: worker, scans, antivirus and the erasure task; nothing reaches it from the internet.
- **PostgreSQL is ours to run**, on an encrypted volume, with continuous copies to another region
  that the server itself cannot delete.
- **Evidence** stays under Object Lock in governance mode, 365 days (#263). The provider's regions
  have no bucket policy, so each process has its own user and policy, and only the erasure user may
  lift the lock (#690).
- **A scan** is started by a small service on `jobs` that accepts only ids, and hands the credential
  to the container itself. The worker holds neither the credentials nor control of the containers.
- **Sign-in and email stay on AWS** (Cognito and SES) in an EU region: names, addresses and sign-in
  data only, never an organization's content. Password hashes cannot be exported from Cognito, so
  leaving it later means every member sets a new password. The alarms' messages leave from there too:
  counts and ages, and a health check of the public address, whose result AWS publishes in us-east-1.
- **OpenTofu, with the state and plan encrypted** before they leave the machine that runs it.
- **The AWS code stays** in `infra/envs`, for a customer that needs data in Spain.

## Consequences

- Less is managed for us: patching, database recovery and monitoring become our work. The runbook
  says who does each and how often.
- One server of each kind. If one is lost there is an outage until it is rebuilt. The recovery time
  must be measured before it is promised to anyone.
- Traffic no longer passes through CloudFront, so ADR-007 amendment 2's exception ends here.
- `docs/legal/subprocessors.md` names OVHcloud, and what stays with AWS.

- **ClamAV** is the antivirus: ADR-006 amendment 2 (owner, 2026-12-25).
