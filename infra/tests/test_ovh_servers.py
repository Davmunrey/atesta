"""What the servers on OVHcloud run and who may reach it (infra/ovh/files, eu-hosting spec).

It reads the files; docs/runbooks/deploy-ovh.md says what was tried on a real Debian 13."""

import ipaddress
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

FILES = Path(__file__).parents[1] / "ovh" / "files"
ROOT = FILES.parents[2]
SETUP = (FILES / "setup.sh").read_text()
ROLES = ("app", "jobs")


def compose(role: str) -> dict[str, Any]:
    return dict(yaml.safe_load((FILES / role / "compose.yaml").read_text()))


SERVICES = [
    pytest.param(role, name, service, id=f"{role}-{name}")
    for role in ROLES
    for name, service in compose(role)["services"].items()
]


def env_files(service: dict[str, Any]) -> dict[str, bool]:
    """Each file by its name, and whether the container needs it to start."""
    listed = [f if isinstance(f, dict) else {"path": f} for f in service.get("env_file", [])]
    return {Path(f["path"]).name: f.get("required", True) for f in listed}


def sources(service: dict[str, Any]) -> list[str]:
    volumes = service.get("volumes", [])
    return [v["source"] if isinstance(v, dict) else v.split(":")[0] for v in volumes]


@pytest.mark.parametrize(("role", "name", "service"), SERVICES)
def test_every_container_is_locked_down(role: str, name: str, service: dict[str, Any]) -> None:
    assert service["read_only"] is True
    assert service["cap_drop"] == ["ALL"]
    assert service.get("cap_add", []) == (["NET_BIND_SERVICE"] if name == "web" else [])
    assert service["security_opt"] == ["no-new-privileges:true"]
    assert not service.keys() & {"privileged", "pid", "network_mode", "devices", "user"}
    assert service["restart"] == ("no" if "once" in service.get("profiles", []) else "always")
    image = "API" if name in ("migrate", "catalog", "erasure", "evidence-copy") else name.upper()
    assert service["image"] == f"${{ATESTA_{image}_IMAGE:?}}"  # from the digest-pinned file


@pytest.mark.parametrize(("role", "name", "service"), SERVICES)
def test_no_container_reaches_docker_or_the_connectors_credentials(
    role: str, name: str, service: dict[str, Any]
) -> None:
    for source in sources(service):
        assert "docker" not in source and "scan-credentials" not in source
        assert source in {
            "/etc/atesta/db-ca.pem",
            "/run/atesta-scan",
            "/run/atesta-antivirus",
            "certificates",
            "caddy",
            "kept",
        }


def test_only_the_web_is_open_to_the_internet() -> None:
    open_ports = {
        name: service["ports"]
        for role in ROLES
        for name, service in compose(role)["services"].items()
        if "ports" in service
    }
    assert open_ports == {"web": ["80:80", "443:443"]}


def test_each_process_has_its_own_database_login_and_storage_key() -> None:
    def files(role: str, name: str) -> set[str]:
        return env_files(compose(role)["services"][name]).keys() - {"shared.env"}

    assert files("app", "web") == files("jobs", "egress") == set()
    assert files("app", "api") == {"database-app.env", "api.env", "connectors.env"}
    assert files("app", "operator") == {"database-operator.env", "operator.env"}
    assert files("app", "migrate") == files("app", "catalog") == {"database-owner.env"}
    # Not on the server that is open to the internet.
    assert files("jobs", "erasure") == {"database-owner.env", "erasure.env", "connectors.env"}
    assert files("jobs", "evidence-copy") == {"erasure.env"}
    assert files("jobs", "worker") == {"database-app.env", "worker.env", "connectors.env"}


def test_the_connectors_that_need_a_key_are_off_until_their_file_is_there() -> None:
    for role, _, service in (p.values for p in SERVICES):
        optional = {name for name, needed in env_files(service).items() if not needed}  # type: ignore[arg-type]
        assert optional <= {"connectors.env"}, role
        assert "connectors.env" not in env_files(service).keys() - optional  # type: ignore[arg-type]


def test_the_key_that_opens_the_others_stays_on_jobs() -> None:
    unit = (FILES / "jobs" / "atesta-launcher.service").read_text()
    [folder] = re.findall(r"ATESTA_CONNECTOR_KEYS_DIR=(\S+)", unit)
    before, _, after = SETUP.partition("\njobs() {")
    assert f"install -d -m 700 {folder}\n" in after
    assert folder not in before
    assert not any(source.startswith(folder) for p in SERVICES for source in sources(p.values[2]))  # type: ignore[arg-type]


def test_a_scan_can_only_go_out_through_the_proxy() -> None:
    jobs = compose("jobs")
    scan = jobs["networks"]["scan"]
    assert scan["name"] == "atesta-scan"  # infra/scan-launcher/launcher.py joins it by this name
    assert scan["internal"] is True
    isolated = {"com.docker.network.bridge.gateway_mode_ipv4": "isolated"}
    assert scan["driver_opts"] == isolated
    on_it = [name for name, s in jobs["services"].items() if "scan" in s["networks"]]
    assert on_it == ["egress"]
    launcher = (ROOT / "infra/scan-launcher/launcher.py").read_text()
    assert f'outside: str = "{jobs["networks"]["out"]["name"]}"' in launcher


def test_the_shared_proxy_reaches_microsoft_and_google_and_nobody_else() -> None:
    """A connector's scan has a proxy of its own (infra/tests/test_scan_launcher.py)."""
    command = compose("jobs")["services"]["egress"]["command"]
    assert command[:2] == ["-c", "/etc/envoy/consented.yaml"]
    assert "infra/egress/consented.yaml" in (ROOT / "infra/egress/Dockerfile").read_text()
    config = yaml.safe_load((ROOT / "infra/egress/consented.yaml").read_text())["static_resources"]
    [listener] = config["listeners"]
    manager = listener["filter_chains"][0]["filters"][0]["typed_config"]
    *named, rest = manager["route_config"]["virtual_hosts"]
    allowed = {domain.removesuffix(":443") for host in named for domain in host["domains"]}
    owners = {".".join(host.split(".")[-2:]) for host in allowed}
    assert owners == {"microsoftonline.com", "microsoft.com", "azure.com", "googleapis.com"}
    assert len(allowed) == len(named) == 6
    assert all(route.get("direct_response") == {"status": 403} for route in rest["routes"])


def test_the_database_lets_in_each_role_from_its_own_place_only() -> None:
    lines = (FILES / "app" / "pg_hba.conf").read_text().splitlines()
    rules = [line.split() for line in lines if line and not line.startswith("#")]
    assert [r for r in rules if r[0] == "local"] == [["local", "all", "postgres", "peer"]]
    remote = {r[3]: (r[0], r[1], r[2], r[4]) for r in rules if r[0] != "local"}
    containers = compose("app")["networks"]["public"]["ipam"]["config"][0]["subnet"]
    assert remote == {
        containers: (
            "hostssl",
            "atesta",
            "atesta_owner,atesta_app,atesta_operator",
            "scram-sha-256",
        ),
        "10.20.0.20/32": ("hostssl", "atesta", "atesta_owner,atesta_app", "scram-sha-256"),
    }
    servers = (FILES.parent / "servers.tf").read_text() + (
        FILES.parent / "variables.tf"
    ).read_text()
    for address in ("10.20.0.10", "10.20.0.20"):
        assert f'"{address}"' in servers
        assert ipaddress.ip_address(address) not in ipaddress.ip_network(containers)


def test_the_groups_of_the_two_sockets_match_everywhere() -> None:
    made = dict(re.findall(r"groupadd --gid (\d+) (atesta-[a-z]+)", SETUP))
    assert compose("jobs")["services"]["worker"]["group_add"] == list(made)
    launcher = (FILES / "jobs" / "atesta-launcher.service").read_text()
    [group] = re.findall(r"ATESTA_SCAN_SOCKET_GROUP=(\d+)", launcher)
    assert made[group] == "atesta-scan"


def test_setup_installs_every_file_there_is() -> None:
    for path in sorted(p for p in FILES.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        relative = str(path.relative_to(FILES))
        by_name = relative in SETUP or relative.replace(path.parts[-2] + "/", "$ROLE/") in SETUP
        by_hand = relative in ("setup.sh", "app/restore.sh")
        by_kind = f"{path.parts[-2]}/*{path.suffix}" in SETUP
        assert by_name or by_hand or by_kind, f"{relative} reaches no server"


def test_the_watch_knows_every_service() -> None:
    watch = (FILES / "both" / "watch.py").read_text()
    for role in ROLES:
        [names] = re.findall(rf'CONTAINERS = .*"{role}": \(([^)]*)\)', watch)
        always = {
            name
            for name, s in compose(role)["services"].items()
            if "once" not in s.get("profiles", [])
        }
        assert set(re.findall(r'"([a-z]+)"', names)) == always


def test_the_scans_outputs_have_a_memory_of_their_own_size() -> None:
    mount = (FILES / "jobs" / "run-atesta\\x2dspool.mount").read_text()
    launcher = (FILES / "jobs" / "atesta-launcher.service").read_text()
    [where] = re.findall(r"ATESTA_SCAN_SPOOL_DIR=(\S+)", launcher)
    assert f"Where={where}\n" in mount and f"RequiresMountsFor={where}\n" in launcher
    [size] = re.findall(r"size=(\d+)m", mount)
    code = (FILES.parents[1] / "scan-launcher" / "launcher.py").read_text()
    [most] = re.findall(r"MAX_OUTPUT = (\d+) \* 1024 \* 1024", code)
    assert int(most) < int(size) < 512


def test_the_copies_are_encrypted_before_they_leave_and_kept_35_days() -> None:
    conf = (FILES / "app" / "pgbackrest.conf").read_text()
    assert "repo1-cipher-type=aes-256-cbc" in conf
    assert "repo1-retention-full=5" in conf  # one a week
    assert "key" not in "".join(line for line in conf.splitlines() if not line.startswith("#"))


def test_what_customers_read_about_the_copies_is_never_shorter_than_they_last() -> None:
    """An erased organization stays in the copies until they go (#877)."""
    conf = (FILES / "app" / "pgbackrest.conf").read_text()
    [weekly_copies] = re.findall(r"^repo1-retention-full=(\d+)$", conf, re.M)
    full = (FILES / "app" / "atesta-backup-full.timer").read_text()
    assert "OnCalendar=Sun " in full  # one a week
    storage = (FILES.parent / "storage.tf").read_text()
    [hidden_days] = re.findall(r"noncurrent_days = (\d+)", storage)
    aws = (ROOT / "infra/envs/prod/main.tf").read_text()
    [aws_days] = re.findall(r"backup_retention_days = (\d+)", aws)
    # A deleted copy is hidden first. One missed weekly copy holds everything back for a week.
    longest = max((int(weekly_copies) + 1) * 7 + int(hidden_days), int(aws_days))

    email = json.loads((ROOT / "apps/api/src/atesta_api/messages/en.json").read_text())
    app = json.loads((ROOT / "apps/web/messages/en.json").read_text())
    texts = (
        email["notifications"]["certificate"]["backups"],
        app["settings"]["closeCopies"],
        (ROOT / "docs/data-model.md").read_text(),
    )
    for said in texts:
        [weeks] = re.findall(r"copies.*?within (\d+) weeks", said, re.S)
        assert longest < int(weeks) * 7 <= longest + 7
