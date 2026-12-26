"""The guides Grulla ships (manual-evidence-guides spec, #766)."""

from urllib.parse import urlsplit

import yaml
from atesta_api.modules.evidence.by_hand import services
from atesta_api.platform.connectors import definitions
from atesta_api.platform.content import catalog_dir

VENDOR_HOSTS = {
    "bitbucket": "support.atlassian.com",
    "hcpterraform": "developer.hashicorp.com",
    "netlify": "docs.netlify.com",
    "pagerduty": "docs.pagerduty.com",
    "scaleway": "www.scaleway.com",
    "vercel": "vercel.com",
    "vultr": "docs.vultr.com",
    "zendesk": "support.zendesk.com",
}


def test_every_step_comes_from_the_vendors_own_documentation() -> None:
    found = {
        key: {urlsplit(d.documentation).hostname for d in service.documents}
        for key, service in services().items()
    }
    assert found == {key: {host} for key, host in VENDOR_HOSTS.items()}


def test_every_control_is_one_that_a_person_decides() -> None:
    """A control that a scan decides cannot take a person's word (ADR-005)."""
    for service in services().values():
        for document in service.documents:
            name = document.control.removeprefix("ctl.")
            control = yaml.safe_load((catalog_dir() / "controls" / f"{name}.yaml").read_text())
            assert control["id"] == document.control
            assert control["manual"] is True, document.control


def test_no_guide_is_also_a_connector() -> None:
    names = {definition.name.casefold() for definition in definitions().values()}
    assert not set(services()) & set(definitions())
    assert not {s.name.casefold() for s in services().values()} & names
