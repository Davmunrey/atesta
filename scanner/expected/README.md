# Expected check lists

`<version>/<provider>.json` is the unmodified output of `prowler <provider> --list-checks-json`
for the pinned engine (scanner-connectors spec, Image). Ingest reads it as the expected set; the
image build (PR 5) fails if the image prints anything else.

| File | Checks | sha256 |
|---|---|---|
| `5.52.0/m365.json` | 149 | `29ce7728f3c31aa1e16cada80d906fa5199b865c4a564708b5d5454951ffb3f7` |
| `5.52.0/googleworkspace.json` | 65 | `b245453bf8a86a4c220a552631d29c7eb2e0253ebd2524f1609f408d4e94e168` |
| `5.52.0/aws.json` | 683 | `2d8f9daef8a629d56c14fa88ae06efe980c15e393424ec86e3a3fdcc8e1a97f7` |
| `5.52.0/azure.json` | 207 | `db12c632344b7cf89398798d0069abb6b048b28552e96d2c7de495b8482d6ce3` |
| `5.52.0/github.json` | 28 | `78e65ce9411162c2be94998a83202765a1d61615327753bd230cb8aa9b3cab8b` |
| `5.52.0/gcp.json` | 118 | `c52b6d1bdcff8c83fd3114fd4e8c8d60fbcb025346271c42189e5c299ff8f2fd` |
| `5.52.0/okta.json` | 29 | `90f9c6604a601955687cc1d8337784d21e69a5f8429463c287da26b7b92433a9` |

Generated offline, with no credentials, from the wheel `prowler-5.52.0-py3-none-any.whl`
(sha256 `b9134bdbf4899cbb2ef36e1bb1432d97b2af19a155d7f9861086f780a3ca0a96`, as in the spec),
installed from `scanner/requirements.txt` with `--require-hashes` in a throwaway virtual
environment. The three files are byte-identical to the 5.49.0 lists they replace (same sha256):
5.50.0 to 5.52.0 add and remove no M365 or Google Workspace check.

```bash
prowler m365 --list-checks-json > m365.json
prowler googleworkspace --list-checks-json > googleworkspace.json
```

The AWS, Azure and GitHub lists were read from the check ids in the same wheel's
`*.metadata.json`, in the command's format; that method reproduces the two lists above byte for
byte. The Google Cloud and Okta lists are the command's own output. `scanner/golden.sh`
compares all seven with the command's own output in the built image. Only
the checks named in `catalog/connectors/{aws,azure,gcp,github,okta}.yaml` run.

`5.52.0/m365-powershell.json` (54 checks; sha256
`b985df5e0982fa768b606fbf4d139b212070236d5a4f0f6a16a8cbb5644c7105`) lists the M365 checks that
read PowerShell data, excluded as `not_granted` until PR 10 (D1). It is the output of
`scanner/tools/powershell_checks.py` over the same wheel's `prowler/providers/m365/services`:
a check counts when it reads, through `<service>_client`, an attribute its service fills only
inside `if self.powershell:`. Per service: Exchange 17, Defender 17, Teams 16, Admin center 3,
Purview 1, as the spec states; no Entra check (Entra prefers Graph `accountEnabled`).

```bash
python -I scanner/tools/powershell_checks.py \
  <venv>/lib/python3.13/site-packages/prowler/providers/m365/services \
  scanner/expected/5.52.0/m365.json > m365-powershell.json
```

Exclusions with their reasons (D1 and D3 `not_granted`, D6 `excluded`) are composed by
`atesta_core.exclusions`.
