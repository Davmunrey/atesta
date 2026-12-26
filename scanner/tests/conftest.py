import pytest


@pytest.fixture(autouse=True)
def _no_proxy_of_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """The wrapper hands the proxy to Prowler: a developer's own must not reach a test."""
    monkeypatch.delenv("HTTPS_PROXY", raising=False)
