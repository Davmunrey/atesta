import os

import pytest


def pytest_configure(config: pytest.Config) -> None:
    """DB isolation tests may skip locally, never in CI (tenant-data-layer spec)."""
    if os.environ.get("CI") == "true" and not os.environ.get("ATESTA_TEST_DATABASE_URL"):
        raise pytest.UsageError("CI requires ATESTA_TEST_DATABASE_URL; DB tests must not skip")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """A role belongs to the whole Postgres server, so changing one beside other workers breaks
    their tests at random (#769)."""
    workers = int(os.environ.get("PYTEST_XDIST_WORKER_COUNT", "1"))
    if workers > 1 and item.get_closest_marker("cluster_roles"):
        pytest.fail(
            "This test changes a role of the whole server, so it runs alone. Run the suite with "
            '-m "not cluster_roles", then without -n and with -m cluster_roles (CONTRIBUTING.md).',
            pytrace=False,
        )
