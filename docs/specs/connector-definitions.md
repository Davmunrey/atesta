# Spec: connector definitions

- Requirement ids: MF-02, FR-02 (docs/prd.md)
- Status: draft
- Issues: #740 (format, engine, first applications), #741 (connecting one from the console)
- Decision record: `docs/adr/0022-connector-definitions.md`

## Problem

A customer's risk is not only in Microsoft 365 and Google Workspace. It is in the code host, the
cloud console, the monitoring tool and the network. Each connector Atesta has today is code: a
sign-in, a verifier, columns and a screen. At that cost the other applications never get checked,
and their controls rest on evidence uploaded by hand.

## Acceptance criteria

Format and engine (#740):

- [x] One YAML file in `catalog/connectors/` is a whole connector. Adding one needs no code,
      migration or screen.
- [x] The scanner sends `GET` only, except the token exchange at a path fixed in the file.
- [x] The host is fixed by the file, or is one label or one choice the file limits. Redirects are
      refused, and a next page is followed only under the same base.
- [x] The credential travels in headers only, and never appears in a log, an error or an output.
- [x] A credential that holds more than the file allows is `over_privileged` and reads nothing.
- [x] A field the vendor did not send leaves the check not evaluated, never passed.
- [x] Every definition names its sources. `scanner/tools/check_definitions.py` compares it with the
      vendor's published description.

Connecting one (#741):

- [x] An owner or administrator finds an application in a searchable list, reads the steps, pastes
      the credential and verifies it.
- [x] The credential goes to the credential store, and no API or worker process can read it back.
      It never reaches the database, a log, an audit event or an answer.
- [x] It can be replaced, and disconnecting deletes it.
- [x] The connection shows what the verification found, what it could not check, and that the
      connector has not been run against a real account while that is so.
- [x] Results reach common controls, so every framework reads them.
- [x] The database refuses a reference to another organization's credential.

## Out of scope

- Any write to a customer's system (rule 1). A product whose credential can always write has no
  definition, however much it is asked for.
- Sign-in with a vendor's own consent screen (OAuth with a registered Atesta application).
- Running commands, parsing HTML or reading documents. Definitions read JSON settings.

## Design notes

### The file

`atesta_core.connectors.definition` loads it and refuses anything it does not know.

| Part | What it says |
|---|---|
| `key`, `name`, `category`, `version` | Who it is. The version changes when what it asks for or reads changes |
| `sources`, `openapi` | Vendor pages it was written from; the vendor's published description, if any |
| `setup_es`, `setup_en` | The steps to create the read-only credential |
| `account`, `credential` | What the customer types. `account` is stored; `credential` is a secret |
| `base_url`, `auth` | Where the API is and which headers sign in |
| `read_only` | What proves the credential only reads (below) |
| `pin` | The account's own id, so a scan never lands on another account |
| `requests` | Paths, their rows and their pages |
| `checks` | Which rows count, what passes, the severity, the control and the resource |
| `tested` | The date it was run against a real account. Absent: never |

### Proof that a credential only reads

| `proof` | When | What happens |
|---|---|---|
| `scopes` | The vendor answers what the credential holds | Anything outside `required` and `allowed` is refused |
| `role` | The vendor answers its role | Any role but the listed ones is refused |
| `key_type` | The vendor sells a read-only kind but does not answer which one this is | It is accepted, and the connection says so: `credential_kind_not_readable` |

### The credential

The console sends it once, over TLS, in the request that connects or replaces. The API writes it to
the credential store and forgets it: in AWS, Secrets Manager with a role that may create, put and
delete under `atesta/<environment>/connector/`, and may not read. The scanner's role of that
organization reads only `…/connector/<organization>/`. The connection keeps the reference, and a
database check ties the reference to the connection's own organization and id. In development, the
store is a folder outside the repository with files of mode 0600.

Disconnecting deletes the credential first; if the store does not answer, nothing changes and the
person is told. Closing an organization deletes every credential it has left with its data.

### Results

A run writes `atesta.ocsf.json` with the fields `atesta_core.ocsf` reads, engine `atesta` and the
definition's version. Each check names one common control, so the control catalog gains the checks
without a list to maintain by hand. The control rules do not change: any failure fails it, and a
check without an answer leaves it without a result.

## Limits

- **Nothing of this runs in AWS yet** (#743): the egress proxy and the roles do not admit it.
- **No definition has been run against a real account.** They were written from the vendors'
  documentation and compared with their published descriptions. The console says so on each one.
- A `key_type` connector depends on the customer creating the right kind of key.
- A list longer than the page limit ends the attempt instead of scoring half of it.

## Test plan

- Unit: every definition loads, passes with a good answer, fails with a bad one, and stays not
  evaluated without the field; every refusal of the loader; retries, pages, redirects, hosts.
- Database: the reference checks, row security, the first verification and the ingest.
- HTTP: roles, unknown application, malformed values, the credential absent from every answer.
- Web: search, steps, form, limits and the not-tested notice, in both languages.
- By hand: `check_definitions` when a definition changes.
