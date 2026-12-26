"""staging.py with stand-ins for tofu and ssh (eu-hosting spec). The servers' own scripts were run
for real by it on two Debian 13 machines: docs/runbooks/deploy-ovh.md."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
INFRA = ROOT / "infra" / "ovh"
RUNBOOK = (ROOT / "docs" / "runbooks" / "deploy-ovh.md").read_text()
HOSTS = "ATESTA_WEB_HOST=app.staging.example\nATESTA_ADMIN_HOST=admin.staging.example\n"
HOSTS += "ATESTA_SITE_HOST=site.staging.example\n"
SECRETS = ("s3-secret", "aws-secret", "registry-secret")
TOFU = """#!/bin/sh
echo "$@ aws=$AWS_ACCESS_KEY_ID/$AWS_PROFILE data=$TF_DATA_DIR" >>{root}/tofu.log
case "$*" in
  *identity*output*) cat {root}/identity.json ;;
  *output*) cat {root}/ovh.json ;;
esac
"""
# The last argument is what the server runs; what it reads is kept by server and turn.
SSH = """#!/bin/sh
for last; do :; done
for host; do case "$host" in debian@*) break ;; esac; done
echo "$host $last" >>{root}/ssh.log
case "$last" in *"cat /etc/atesta/database-"*) echo made-on-app ;;
  *"cat /etc/atesta/connector-keys/public"*) echo made-on-jobs ;;
  *"/etc/atesta/*.env"*) cat {root}/before 2>/dev/null ;; true) exit 0 ;; esac
case "$last" in
  *stdin*) echo "$host $last" >>{root}/read; cat >>{root}/read ;;
  *) cat >/dev/null ;;
esac
"""
PYTHON = """
import runpy, socket, sys, time
time.sleep = lambda seconds: None
socket.getaddrinfo = lambda host, port: [(0, 0, 0, "", ("203.0.113.1", port))]
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def value(found: object) -> dict[str, object]:
    return {"value": found}


class Staging:
    def __init__(self, root: Path) -> None:
        self.root = root
        for name, text in {"tofu": TOFU, "ssh": SSH}.items():
            path = root / "bin" / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text.format(root=root))
            path.chmod(0o755)
        self.environment = "staging"
        pair = {"id": "id", "secret": "s3-secret"}
        self.cloud = {
            "addresses": value({"app": "203.0.113.1", "jobs": "203.0.113.2"}),
            "buckets": value(
                {
                    "evidence": {"name": "files", "endpoint": "e", "region": "gra"},
                    "evidence_copy": {"name": "copy", "endpoint": "c", "region": "de"},
                    "connector_keys": {"name": "keys", "endpoint": "e", "region": "gra"},
                }
            ),
            "s3_keys": value(dict.fromkeys(("api", "worker", "erasure", "backup"), pair)),
        }
        named = re.findall(
            r"^    (ATESTA_\w+) +=", (INFRA / "identity" / "main.tf").read_text(), re.M
        )
        settings = {name: name.lower() for name in named} | {"ATESTA_ALERT_TOPIC": None}
        aws = {"id": "id", "secret": "aws-secret"}
        self.identity = {
            "settings": value(settings),
            "keys": value(dict.fromkeys(("worker", "erasure", "operator"), aws)),
        }
        for role in ("app", "jobs"):
            (root / f"{role}.env").write_text(HOSTS if role == "app" else "ATESTA_WORKER_IMAGE=x\n")

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        own = value(self.environment)
        (self.root / "ovh.json").write_text(json.dumps(self.cloud | {"environment": own}))
        (self.root / "identity.json").write_text(json.dumps(self.identity | {"environment": own}))
        needed = {
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "ATESTA_STAGING": str(self.root),
            "ATESTA_STAGING_AWS_PROFILE": "staging",
            "AWS_ACCESS_KEY_ID": "bucket-user",
            "TF_VAR_state_passphrase": "p",
            "ATESTA_REGISTRY": "registry.example",
            "ATESTA_REGISTRY_USER": "reader",
            "ATESTA_REGISTRY_TOKEN": "registry-secret",
        }
        return subprocess.run(  # noqa: S603 - the repository's own script, with stand-ins
            [sys.executable, "-c", PYTHON, str(INFRA / "staging.py"), *args],
            capture_output=True,
            text=True,
            check=False,
            env=needed | env,
        )

    def up(self) -> subprocess.CompletedProcess[str]:
        return self.run("up", str(self.root / "app.env"), str(self.root / "jobs.env"))

    def log(self, name: str) -> str:
        path = self.root / name
        return path.read_text() if path.exists() else ""

    def files(self) -> dict[tuple[str, str], dict[str, str]]:
        """What each server was given to write under /etc/atesta."""
        found: dict[tuple[str, str], dict[str, str]] = {}
        blocks = re.split(r"^debian@203\.0\.113\.(\d) ", self.log("read"), flags=re.M)[1:]
        for server, block in zip(blocks[::2], blocks[1::2], strict=True):
            command, _, text = block.partition("\n")
            if name := re.search(r"/etc/atesta/(\S+\.env)", command):
                pairs = [line.split("=", 1) for line in text.splitlines() if "=" in line]
                role = {"1": "app", "2": "jobs"}[server]
                found[role, name[1].rstrip("'")] = dict(pairs)
        return found


@pytest.fixture
def staging(tmp_path: Path) -> Staging:
    return Staging(tmp_path)


def test_up_makes_the_servers_fills_them_and_puts_the_version_in_service(staging: Staging) -> None:
    done = staging.up()
    assert done.returncode == 0, done.stderr
    calls = staging.log("ssh.log").splitlines()
    order = [
        f"203.0.113.{n} {'deploy' if 'deploy.sh' in c else 'setup'}"
        for c in calls
        for n in (c[len("debian@203.0.113.")],)
        if "deploy.sh" in c or "setup.sh" in c
    ]
    assert order == [f"203.0.113.{n} {step}" for step in ("setup", "deploy") for n in (1, 2)]
    for name in ("app", "owner"):  # carried over: they are not settings
        assert staging.files()["jobs", f"database-{name}.env"] == {}
    assert "made-on-app" in staging.log("read")
    for name in ("app", "admin", "site", "www.site"):
        assert f"{name}.staging.example" in done.stdout


def test_every_container_finds_its_files_and_the_runbook_names_every_setting(
    staging: Staging,
) -> None:
    assert staging.up().returncode == 0
    given = staging.files()
    for role in ("app", "jobs"):
        services = yaml.safe_load((INFRA / "files" / role / "compose.yaml").read_text())["services"]
        needed = {
            Path(f["path"] if isinstance(f, dict) else f).name
            for s in services.values()
            for f in s.get("env_file", [])
        }
        database = {f"database-{name}.env" for name in ("app", "owner", "operator")}  # setup.sh
        needed -= database
        assert {name for r, name in given if r == role} - database == needed
    for (_, file), values in given.items():
        for name in values:
            family = re.sub(r"^(ATESTA_COGNITO_|ATESTA_STAFF_COGNITO_).*", r"\1*", name)
            assert f"`{name}`" in RUNBOOK or f"`{name}=" in RUNBOOK or f"`{family}`" in RUNBOOK, (
                file
            )
        assert "None" not in values.values()


def test_the_connectors_seal_for_the_key_that_jobs_made(staging: Staging) -> None:
    assert staging.up().returncode == 0
    given = staging.files()
    assert given["app", "connectors.env"] == given["jobs", "connectors.env"]
    assert given["app", "connectors.env"] == {
        "ATESTA_CREDENTIAL_STORE": "sealed",
        "ATESTA_CREDENTIAL_BUCKET": "keys",
        "ATESTA_CREDENTIAL_PUBLIC_KEY": "made-on-jobs",
    }


def test_no_secret_is_in_a_command_or_on_the_screen(staging: Staging) -> None:
    done = staging.up()
    made = {v for f in staging.files().values() for k, v in f.items() if k.endswith("_KEY")}
    assert len(made) >= 5
    for secret in {*SECRETS, *made}:
        for place in (staging.log("ssh.log"), staging.log("tofu.log"), done.stdout, done.stderr):
            assert secret not in place


def test_down_deletes_the_servers_only(staging: Staging) -> None:
    assert staging.run("down").returncode == 0
    [apply] = [line for line in staging.log("tofu.log").splitlines() if " apply " in line]
    assert "-var=environment=staging" in apply and "-var=servers=false" in apply
    assert "-auto-approve" not in apply  # a person reads the plan


def test_it_never_touches_production(staging: Staging) -> None:
    staging.environment = "prod"
    for args in (("down",), ("up", str(staging.root / "app.env"), str(staging.root / "jobs.env"))):
        done = staging.run(*args)
        assert done.returncode != 0 and "not staging's" in done.stderr
    assert " apply " not in staging.log("tofu.log")
    assert staging.log("ssh.log") == ""
    assert all(
        "/staging" in line.split("data=")[1] for line in staging.log("tofu.log").splitlines()
    )


def test_each_folder_opens_with_its_own_credentials(staging: Staging) -> None:
    assert staging.up().returncode == 0
    for line in staging.log("tofu.log").splitlines():
        assert ("aws=/staging " if "/identity " in line else "aws=bucket-user/ ") in line


def test_a_second_version_keeps_the_keys_the_first_one_used(staging: Staging) -> None:
    (staging.root / "before").write_text("ATESTA_SESSION_KEY=old==\nATESTA_ENV=staging\n")
    assert staging.up().returncode == 0
    given = staging.files()
    assert given["app", "api.env"]["ATESTA_SESSION_KEY"] == "old=="
    shared = {given[role, "shared.env"]["ATESTA_NOTIFICATIONS_KEY"] for role in ("app", "jobs")}
    assert len(shared) == 1 and "old==" not in shared


def test_microsoft_365_is_connected_when_its_files_are_there(staging: Staging) -> None:
    assert "cannot scan Microsoft 365" in staging.up().stdout
    (staging.root / "api.env").write_text("ATESTA_M365_SIGNIN_CLIENT_ID=m365\n")
    (staging.root / "m365-scanner.json").write_text('{"certificate": "scanner-secret"}')
    (staging.root / "read").unlink()
    done = staging.up()
    assert "cannot scan" not in done.stdout and "scanner-secret" not in staging.log("ssh.log")
    assert staging.files()["app", "api.env"]["ATESTA_M365_SIGNIN_CLIENT_ID"] == "m365"
    assert "scanner-secret" in staging.log("read")


def test_a_failed_step_says_that_the_servers_still_cost_money(staging: Staging) -> None:
    (staging.root / "bin" / "ssh").write_text(
        '#!/bin/sh\ncase "$*" in *setup.sh*) exit 1 ;; esac\ncat >/dev/null\n'
    )
    done = staging.up()
    assert done.returncode == 1
    assert "until `down`" in done.stderr and "Traceback" not in done.stderr


def test_it_says_what_is_missing(staging: Staging) -> None:
    done = staging.run("down", ATESTA_STAGING="")
    assert done.returncode != 0 and "ATESTA_STAGING" in done.stderr
    assert staging.log("tofu.log") == ""


def test_a_missing_name_stops_it_before_anything_is_made(staging: Staging) -> None:
    (staging.root / "app.env").write_text("ATESTA_WEB_HOST=app.staging.example\n")
    done = staging.up()
    assert done.returncode != 0 and "Traceback" not in done.stderr
    assert "ATESTA_ADMIN_HOST, ATESTA_SITE_HOST" in done.stderr
    assert "apply" not in staging.log("tofu.log")
