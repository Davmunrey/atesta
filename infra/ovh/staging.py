#!/usr/bin/env python3
"""Makes staging, puts a version in it and deletes it (docs/runbooks/deploy-ovh.md).

    staging.py up <app-images.env> <jobs-images.env>
    staging.py down

Staging is production's own code with made-up data: its own Public Cloud project, state,
passphrase, sign-in and keys. It costs by the hour while its servers exist, so `down` deletes them
and what is in them. Its secrets are made here and kept nowhere else: they go over SSH to the
server that needs them, on standard input. Python's standard library, `tofu` and `ssh`.
"""

# ruff: noqa: S603, S607 - fixed programs, no shell here; what goes to the server is quoted

import base64
import json
import os
import secrets
import shlex
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

INFRA = Path(__file__).resolve().parent
ROOT = INFRA.parents[1]
REGISTRY = ("ATESTA_REGISTRY", "ATESTA_REGISTRY_USER", "ATESTA_REGISTRY_TOKEN")
NEEDED = ("ATESTA_STAGING", "ATESTA_STAGING_AWS_PROFILE", "TF_VAR_state_passphrase", *REGISTRY)
OURS = ("ATESTA_SESSION_KEY", "ATESTA_OPERATOR_SESSION_KEY", "ATESTA_NOTIFICATIONS_KEY")
SHIPPED = (
    (ROOT, "apps/api/migrations/bootstrap.sql"),
    (ROOT, "infra/scan-launcher/launcher.py"),
)


def settings(images: Path) -> dict[str, str]:
    lines = [line for line in images.read_text().splitlines() if line and not line.startswith("#")]
    return dict(line.split("=", 1) for line in lines)


class Tofu:
    """One OpenTofu folder in staging's own state, never in the one a person may have open there.

    Its state and settings are `<name>.backend` and `<name>.tfvars` in the folder ATESTA_STAGING.
    """

    def __init__(self, name: str, folder: Path) -> None:
        if loaded := [*folder.glob("terraform.tfvars*"), *folder.glob("*.auto.tfvars*")]:
            sys.exit(f"{loaded[0]} would be read here too: nothing was changed")
        own = Path(os.environ["ATESTA_STAGING"]).resolve()
        self._settings = [f"-var-file={own / name}.tfvars", "-var=environment=staging"]
        self._run = ["tofu", f"-chdir={folder}"]
        self._env = {**os.environ, "TF_DATA_DIR": str(folder / ".terraform" / "staging")}
        if name == "identity":  # AWS itself; for the other folder AWS_* opens OVHcloud's bucket
            for variable in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
                self._env.pop(variable, None)
            self._env["AWS_PROFILE"] = os.environ["ATESTA_STAGING_AWS_PROFILE"]
        backend = f"{own / name}.backend"
        self._call("init", "-input=false", "-reconfigure", f"-backend-config={backend}")
        found = self.outputs()
        if found and found.get("environment") != "staging":
            sys.exit(f"the state that {backend} names is not staging's: nothing was changed")

    def _call(self, *args: str) -> None:
        subprocess.run([*self._run, *args], env=self._env, check=True)

    def apply(self, **variables: object) -> None:
        given = [f"-var={name}={json.dumps(value)}" for name, value in variables.items()]
        self._call("apply", *self._settings, *given)  # it shows the plan and asks

    def outputs(self) -> dict[str, Any]:
        done = subprocess.run(
            [*self._run, "output", "-json"], env=self._env, check=True, stdout=subprocess.PIPE
        )
        return {name: output["value"] for name, output in json.loads(done.stdout).items()}


class Server:
    def __init__(self, address: str, known: Path) -> None:
        self._ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
        # A new server has a new key: the first one it shows is the one it keeps for this run.
        self._ssh += ["-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={known}"]
        self._ssh.append(f"debian@{address}")

    def run(self, command: str, data: bytes = b"") -> bytes:
        """As root. Nothing secret goes in the command: it would show in the list of processes."""
        remote = f"sudo bash -euo pipefail -c {shlex.quote(command)}"
        return subprocess.run(
            [*self._ssh, remote], input=data, check=True, stdout=subprocess.PIPE
        ).stdout

    def answers(self) -> bool:
        return (
            subprocess.run([*self._ssh, "true"], check=False, capture_output=True).returncode == 0
        )

    def kept(self) -> dict[str, str]:
        """The keys of ours that a version before this one already uses: a new session or
        notifications key would sign everyone out, as no update of production does."""
        found = self.run("cat /etc/atesta/*.env 2>/dev/null || true").decode().splitlines()
        pairs = dict(line.split("=", 1) for line in found if "=" in line)
        return {name: pairs[name] for name in OURS if name in pairs}

    def write(self, name: str, values: Mapping[str, object]) -> None:
        text = "".join(f"{key}={value}\n" for key, value in values.items() if value is not None)
        self.run(f"install -D -m 600 /dev/stdin /etc/atesta/{name}", text.encode())


def wait(what: str, ready: Callable[[], bool], minutes: int) -> None:
    print(f"waiting for {what}", flush=True)
    for _ in range(minutes * 6):
        if ready():
            return
        time.sleep(10)
    sys.exit(f"{what}: not after {minutes} minutes. `down` deletes the servers")


def resolves(host: str, address: str) -> bool:
    try:
        return {found[4][0] for found in socket.getaddrinfo(host, 443)} == {address}
    except socket.gaierror:
        return False


def files(
    hosts: Mapping[str, str],
    buckets: Any,
    storage: Any,
    sign_in: Mapping[str, str],
    keys: Any,
    kept: Mapping[str, str],
) -> dict[str, dict[str, dict[str, object]]]:
    """Each server's settings, as the runbook's table of files says."""
    ours = {name: base64.b64encode(secrets.token_bytes(32)).decode() for name in OURS} | dict(kept)
    microsoft = Path(os.environ["ATESTA_STAGING"], "api.env")
    evidence, copy = buckets["evidence"], buckets["evidence_copy"]

    def s3(name: str) -> dict[str, object]:
        pair = storage[name]
        return {
            "ATESTA_S3_ACCESS_KEY_ID": pair["id"],
            "ATESTA_S3_SECRET_ACCESS_KEY": pair["secret"],
        }

    def aws(name: str) -> dict[str, object]:
        return {
            "AWS_DEFAULT_REGION": sign_in["ATESTA_COGNITO_REGION"],
            "AWS_ACCESS_KEY_ID": keys[name]["id"],
            "AWS_SECRET_ACCESS_KEY": keys[name]["secret"],
        }

    web = f"https://{hosts['ATESTA_WEB_HOST']}"
    staff = {k: v for k, v in sign_in.items() if k.startswith("ATESTA_STAFF_")}
    shared: dict[str, object] = {
        "ATESTA_ENV": "staging",
        **{k: v for k, v in sign_in.items() if k not in staff and k != "ATESTA_ALERT_TOPIC"},
        "ATESTA_WEB_ORIGIN": web,
        "ATESTA_WEB_BASE_URL": web,
        "ATESTA_EVIDENCE_STORE": "s3",
        "ATESTA_EVIDENCE_SCANNER": "clamd",
        "ATESTA_EVIDENCE_BUCKET": evidence["name"],
        "ATESTA_SCAN_BUCKET": evidence["name"],
        "ATESTA_S3_ENDPOINT": evidence["endpoint"],
        "ATESTA_S3_REGION": evidence["region"],
        "ATESTA_NOTIFICATIONS_KEY": ours["ATESTA_NOTIFICATIONS_KEY"],
        "AWS_DEFAULT_REGION": sign_in["ATESTA_COGNITO_REGION"],
    }
    customers = ("ATESTA_COGNITO_USER_POOL_ID", "ATESTA_COGNITO_APP_CLIENT_ID")
    return {
        "app": {
            "shared.env": shared,
            "api.env": {
                **(settings(microsoft) if microsoft.exists() else {}),
                "ATESTA_SESSION_KEY": ours["ATESTA_SESSION_KEY"],
                **s3("api"),
            },
            "operator.env": {
                "ATESTA_ENV": "staging",
                "ATESTA_OPERATOR_SESSION_KEY": ours["ATESTA_OPERATOR_SESSION_KEY"],
                "ATESTA_OPERATOR_WEB_ORIGIN": f"https://{hosts['ATESTA_ADMIN_HOST']}",
                **staff,
                **{name: sign_in[name] for name in customers},
                **aws("operator"),
            },
        },
        "jobs": {
            "shared.env": shared,
            "worker.env": {**s3("worker"), **aws("worker")},
            "erasure.env": {
                **s3("erasure"),
                **aws("erasure"),
                "ATESTA_EVIDENCE_COPY_BUCKET": copy["name"],
                "ATESTA_EVIDENCE_COPY_ENDPOINT": copy["endpoint"],
                "ATESTA_EVIDENCE_COPY_REGION": copy["region"],
            },
        },
    }


def connectors(buckets: Any, public: str) -> dict[str, object]:
    """What turns on the connectors that need a key, on both servers. The key is made on `jobs`."""
    return {
        "ATESTA_CREDENTIAL_STORE": "sealed",
        "ATESTA_CREDENTIAL_BUCKET": buckets["connector_keys"]["name"],
        "ATESTA_CREDENTIAL_PUBLIC_KEY": public,
    }


def package() -> bytes:
    pack = ["tar", "-cz", "--exclude=__pycache__", "-C", str(INFRA / "files"), "."]
    for folder, name in SHIPPED:
        pack += ["-C", str((folder / name).parent), Path(name).name]
    return subprocess.run(pack, check=True, stdout=subprocess.PIPE).stdout


def up(app_images: Path, jobs_images: Path) -> None:
    images = {"app": app_images, "jobs": jobs_images}
    hosts = settings(app_images)
    # Before anything is made: later, a missing name would stop it with the servers already paid.
    if missing := {f"ATESTA_{name}_HOST" for name in ("WEB", "SITE", "ADMIN")} - hosts.keys():
        sys.exit(f"{app_images} has no {', '.join(sorted(missing))}")
    cloud = Tofu("ovh", INFRA)
    cloud.apply(servers=True)
    made = cloud.outputs()
    identity = Tofu("identity", INFRA / "identity")
    identity.apply(server_addresses=made["addresses"])
    known = identity.outputs()
    address = made["addresses"]["app"]
    site = hosts["ATESTA_SITE_HOST"]
    names = (hosts["ATESTA_WEB_HOST"], hosts["ATESTA_ADMIN_HOST"], site, f"www.{site}")
    print(f"point {', '.join(names)} at {address}", flush=True)
    with tempfile.TemporaryDirectory() as folder:
        servers = {
            role: Server(where, Path(folder, "known")) for role, where in made["addresses"].items()
        }
        for role, server in servers.items():
            wait(f"the server {role}", server.answers, 10)
        kept = servers["app"].kept()
        written = files(
            hosts, made["buckets"], made["s3_keys"], known["settings"], known["keys"], kept
        )
        shipped = package()
        for role, server in servers.items():
            for name, values in written[role].items():
                server.write(name, values)
            server.run("mkdir -p /root/atesta && tar -xz -C /root/atesta", shipped)
            # The database's volume is the one disk with nothing on it.
            empty = (
                "$(lsblk -dnpo NAME,TYPE | awk '$2 == \"disk\" { print $1 }' | while read -r d; do"
            )
            empty += ' [ -n "$(lsblk -nro NAME,FSTYPE,MOUNTPOINT "$d" | tail -n +2)" ]'
            empty += ' || blkid "$d" >/dev/null || echo "$d"; done)'
            device = f"DATABASE_DEVICE={empty} " if role == "app" else ""
            server.run(f"cd /root/atesta && {device}./setup.sh {role} >&2")
        public = servers["jobs"].run("cat /etc/atesta/connector-keys/public").decode().strip()
        for server in servers.values():
            server.write("connectors.env", connectors(made["buckets"], public))
        scanner = Path(os.environ["ATESTA_STAGING"], "m365-scanner.json")
        if scanner.exists():
            credential = "/etc/atesta/scan-credentials/m365-scanner.json"
            servers["jobs"].run(f"install -m 600 /dev/stdin {credential}", scanner.read_bytes())
        else:
            print(f"no {scanner.name}: staging cannot scan Microsoft 365", flush=True)
        for name in ("database-app.env", "database-owner.env", "db-ca.pem"):
            copy = servers["app"].run(f"cat /etc/atesta/{name}")
            mode = "644" if name.endswith(".pem") else "600"
            servers["jobs"].run(f"install -m {mode} /dev/stdin /etc/atesta/{name}", copy)
        wait("the names to resolve", lambda: all(resolves(n, address) for n in names), 60)
        registry, user, token = (os.environ[name] for name in REGISTRY)
        for role, server in servers.items():
            sign_in = (
                f"docker login -u {shlex.quote(user)} --password-stdin {shlex.quote(registry)}"
            )
            server.run(f"{sign_in} >&2", token.encode())
            server.run("cat > /root/images.env", images[role].read_bytes())
            server.run("/opt/atesta/deploy.sh /root/images.env >&2")
    print(f"staging is at https://{names[0]}. It costs money until `staging.py down`")


def down() -> None:
    Tofu("ovh", INFRA).apply(servers=False)
    print("the servers of staging and everything in them are deleted")


def main() -> None:
    if missing := [name for name in NEEDED if not os.environ.get(name)]:
        sys.exit(f"set {', '.join(missing)} (docs/runbooks/deploy-ovh.md)")
    match sys.argv[1:]:
        case ["up", app, jobs]:
            try:
                up(Path(app), Path(jobs))
            except subprocess.CalledProcessError as failed:  # its own output is already on screen
                sys.exit(f"{failed.cmd[0]} failed. What was made costs money until `down`")
        case ["down"]:
            down()
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
