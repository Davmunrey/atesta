"""The scan egress allowlist (scanner-connectors spec, AWS runner; issues 454 and 743).

Static checks of infra/egress/envoy.yaml: each allowed host tunnels only to itself on 443, and
everything else is refused. CI also builds the image, runs `envoy --mode validate` and checks a
200 CONNECT for an allowed host and a 403 for any other (ci.yml, images job).
"""

import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location("egress_build", ROOT / "infra/egress/build.py")
assert _SPEC is not None and _SPEC.loader is not None
build = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(build)
CONFIG: dict[str, Any] = yaml.safe_load((ROOT / "infra/egress/envoy.yaml").read_text())
RESOURCES = CONFIG["static_resources"]
(LISTENER,) = RESOURCES["listeners"]
(CHAIN,) = LISTENER["filter_chains"]
(HCM,) = CHAIN["filters"]
MANAGER = HCM["typed_config"]
HOSTS_BY_VHOST = {
    v["name"]: v for v in MANAGER["route_config"]["virtual_hosts"] if v["name"] != "rest"
}
CLUSTERS = {c["name"]: c for c in RESOURCES["clusters"]}

# What the definitions name, plus Microsoft 365 and Google Workspace.
HOSTS: list[str] = build.allowed()
ALLOWED = {host for host in HOSTS if "*" not in host}
FAMILIES = [host for host in HOSTS if "*" in host]
(REST,) = [v for v in MANAGER["route_config"]["virtual_hosts"] if v["name"] == "rest"]
FORBIDDEN_DENY = {"status": 403}


def _cluster_address(name: str) -> tuple[str, int]:
    cluster = CLUSTERS[name]
    ((endpoint,),) = [e["lb_endpoints"] for e in cluster["load_assignment"]["endpoints"]]
    socket = endpoint["endpoint"]["address"]["socket_address"]
    return socket["address"], socket["port_value"]


def test_the_files_are_what_the_definitions_ask_for() -> None:
    """A definition cannot ship without its hosts, nor leave them behind when it goes."""
    remedy = "run: uv run python infra/egress/build.py"
    assert (ROOT / "infra/egress/envoy.yaml").read_text() == build.envoy(HOSTS), remedy
    short = (ROOT / "infra/egress/consented.yaml").read_text()
    assert short == build.envoy(sorted(build.CONSENTED)), remedy
    folder = ROOT / "infra/egress/connectors"
    own = {path.stem: path.read_text() for path in folder.iterdir()}
    assert own == {key: build.envoy(hosts) for key, hosts in build.by_connector().items()}, remedy
    names = json.loads((ROOT / "infra/egress/dns.json").read_text())
    assert names == build.dns_names(HOSTS), remedy


def test_the_proxy_of_one_connector_knows_its_hosts_only() -> None:
    config = yaml.safe_load((ROOT / "infra/egress/connectors/github.yaml").read_text())
    clusters = {c["name"] for c in config["static_resources"]["clusters"]}
    assert clusters == {"family", "api_github_com"}
    [listener] = config["static_resources"]["listeners"]
    manager = listener["filter_chains"][0]["filters"][0]["typed_config"]
    *named, rest = manager["route_config"]["virtual_hosts"]
    assert [host["domains"] for host in named] == [["api.github.com:443"]]
    assert all(route.get("direct_response") == {"status": 403} for route in rest["routes"])


def test_one_connect_listener_and_no_admin_interface() -> None:
    assert set(CONFIG) == {"static_resources"}  # no admin, no dynamic resources
    # The task's own interface; the proxy security group admits scan tasks only.
    assert LISTENER["address"]["socket_address"] == {"address": "0.0.0.0", "port_value": 3128}  # noqa: S104
    assert HCM["name"] == "envoy.filters.network.http_connection_manager"
    filters = [f["name"] for f in MANAGER["http_filters"]]
    assert filters == ["envoy.filters.http.dynamic_forward_proxy", "envoy.filters.http.router"]


def test_each_allowed_host_tunnels_only_to_itself_on_443() -> None:
    hosts = set()
    for name, vhost in HOSTS_BY_VHOST.items():
        (domain,) = vhost["domains"]
        host, port = domain.rsplit(":", 1)
        assert port == "443", name
        hosts.add(host)
        tunnel, refuse = vhost["routes"]
        assert tunnel["match"] == {"connect_matcher": {}}, name
        route = tunnel["route"]
        assert route["upgrade_configs"] == [{"upgrade_type": "CONNECT", "connect_config": {}}]
        assert _cluster_address(route["cluster"]) == (host, 443), name
        assert refuse == {"match": {"prefix": "/"}, "direct_response": FORBIDDEN_DENY}, name
    assert hosts == ALLOWED


def _families() -> list[str]:
    """The expressions of the routes whose name Envoy resolves, all before the refusals."""
    *routes, refuse_connect, refuse = REST["routes"]
    assert refuse_connect == {"match": {"connect_matcher": {}}, "direct_response": FORBIDDEN_DENY}
    assert refuse == {"match": {"prefix": "/"}, "direct_response": FORBIDDEN_DENY}
    found = []
    for route in routes:
        (authority,) = route["match"]["headers"]
        assert route["match"]["connect_matcher"] == {} and authority["name"] == ":authority"
        assert route["route"]["cluster"] == "family"
        found.append(authority["string_match"]["safe_regex"]["regex"])
    return found


def test_every_other_request_is_refused() -> None:
    assert REST["domains"] == ["*"]
    assert len(_families()) == len(FAMILIES)


@pytest.mark.parametrize(
    ("authority", "passes"),
    [
        ("acme.eu.auth0.com:443", True),
        ("ec2.eu-south-2.amazonaws.com:443", True),
        ("my-bucket.s3.eu-west-1.amazonaws.com:443", True),
        ("acme.vault.azure.net:443", True),
        ("acme.eu.auth0.com:8443", False),
        ("acme.eu.auth0.com", False),
        ("a.b.eu.auth0.com:443", False),  # one label, never more
        (".eu.auth0.com:443", False),
        ("acme.eu.auth0.com.evil.example:443", False),
        ("evil.example/acme.eu.auth0.com:443", False),
        ("acmeXeuXauth0Xcom:443", False),
        ("secretsmanager.eu-south-2.amazonaws.com:443", False),  # no definition reads secrets
        ("lambda.eu-west-1.amazonaws.com:443", False),
        ("169.254.169.254:443", False),
        ("example.com:443", False),
    ],
)
def test_a_family_admits_its_own_names_only(authority: str, passes: bool) -> None:
    """Envoy's safe_regex matches the whole value, as fullmatch does."""
    assert any(re.fullmatch(p, authority) for p in _families()) is passes


def test_clusters_are_fixed_names_but_the_one_for_families() -> None:
    assert len(CLUSTERS) == len(ALLOWED) + 1
    for name, cluster in CLUSTERS.items():
        if name == "family":
            assert cluster["cluster_type"]["name"] == "envoy.clusters.dynamic_forward_proxy"
            continue
        assert cluster["type"] == "LOGICAL_DNS", name  # not ORIGINAL_DST nor dynamic
        assert "cluster_type" not in cluster, name
        assert _cluster_address(name)[0] in ALLOWED, name


def test_the_access_log_records_the_authority_and_outcome_never_a_path() -> None:
    (log,) = MANAGER["access_log"]
    fields = log["typed_config"]["log_format"]["json_format"]
    assert fields["authority"] == "%REQ(:AUTHORITY)%"
    assert fields["code"] == "%RESPONSE_CODE%"
    assert not [v for v in fields.values() if "PATH" in str(v) or "BODY" in str(v)]


def test_the_dns_firewall_lets_every_family_through() -> None:
    names = build.dns_names(HOSTS)
    for family in FAMILIES:
        example = family.replace("*", "label")
        assert any(n.startswith("*.") and example.endswith(n[1:]) for n in names), family
    assert "*.eu.auth0.com" not in names  # `*.auth0.com` already covers it


def test_the_spec_lists_the_hosts_that_no_definition_names() -> None:
    spec = (ROOT / "docs/specs/scanner-connectors.md").read_text()
    (network,) = [line for line in spec.splitlines() if line.startswith("| Network |")]
    for host in build.CONSENTED:
        assert host in network, host
    assert "infra/egress/build.py" in network


def test_the_image_pins_envoy_by_digest_and_runs_unprivileged() -> None:
    dockerfile = (ROOT / "infra/egress/Dockerfile").read_text().splitlines()
    (base,) = [line for line in dockerfile if line.startswith("FROM ")]
    assert base.startswith("FROM envoyproxy/envoy:distroless-v")
    assert "@sha256:" in base and len(base.rsplit("@sha256:", 1)[1]) == 64
    assert "USER 10001" in dockerfile
