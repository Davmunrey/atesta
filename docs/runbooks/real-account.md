# Runbook: run a connector against a real account

No connector has been run against a real account yet (`docs/specs/connector-definitions.md`,
Limits). This is how the first run is done, on the owner's own computer (issue #770). The first
connector is GitHub, because it costs nothing. GitHub's pages were read on 2026-12-25; what nobody
has tried is marked **candidate**.

## Rules

- **The key never leaves the owner's computer.** It is not pasted in a chat, an issue, a note or the
  repository, and no agent opens the file. The command reads it and passes it to the container on
  stdin.
- **A test organization, not the owner's own code.** The app needs `Contents: read`, which would
  also allow reading the code of every repository it is installed on.
- **Read-only.** Every permission says `Read-only`. The run refuses the key otherwise and reads
  nothing more.
- **Revoke at the end.** GitHub keeps an app's last private key until another exists, so the way to
  revoke it is to delete the app.

## GitHub: what the owner does in the browser

1. Create a free organization for the test (GitHub, Settings, Organizations, New organization).
2. In it, create one **public** repository with a README. On GitHub Free only public repositories
   can protect a branch, so in a private one those checks cannot pass.
3. In the organization: Settings, Developer settings, GitHub Apps, New GitHub App.
   - Name: any that is free. Homepage URL: the organization's own address on GitHub.
   - Under Webhook, untick Active.
   - Repository permissions, all Read-only: Administration, Contents, Dependabot alerts, Metadata.
   - Organization permissions, both Read-only: Administration, Members.
   - Where can this app be installed: Only on this account.
4. Note the App ID. Generate a private key: the browser downloads a `.pem` file. Leave it there.
5. Install App, on the test organization, All repositories.

## The run

It needs Docker, `uv` and a checkout of the branch. An agent may run it on the owner's computer once
the owner has said so for this run; it types the path of the file and never its content.

```bash
docker build -f scanner/Dockerfile -t atesta-scanner .
uv run python scanner/tools/try_connector.py github \
  --account organization=<name> --account app_id=<App ID> \
  --secret private_key=<path to the .pem file>
```

It cannot run in a Claude Code cloud session: GitHub's API is reachable there only for the
repositories the session holds.

It prints the verdict and how many resources passed and failed each check, and deletes the rest.

## What to look at

| Step | Expected |
|---|---|
| First run | `verdict: ok`, and each check says how many passed and failed, or `no result` |
| Change one setting (require two-factor authentication, protect the main branch) and run again | That check, and only it, changes |
| Set Issues to Read and write in the app, accept it in the installation, run again | `verdict: over_privileged`, `extra: issues:write`, and no check is read |
| Compare each result with GitHub's own screen | They agree (**candidate** for every check) |

Then write in the issue the date, the checks that agreed and those that did not. Only when all of
them have been compared does `catalog/connectors/github.yaml` get `tested: <date>`, which removes
the console's notice.

## Afterwards

1. Delete the GitHub App (its settings, Advanced, Delete GitHub App). The key stops working.
2. Delete the `.pem` file, and the test organization if it has no other use.

## Sources

- <https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app>
- <https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/managing-private-keys-for-github-apps>
- <https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches>
