"""Which engine reads a provider, and what it must answer (connector-definitions spec, Results).

Prowler reads the clouds, against the lists committed for its version. Grulla's own engine reads a
connector definition, whose checks are the list.
"""

from pathlib import Path

from atesta_api.modules.scanning.expected import ENGINE_VERSION, exclusions, expected_checks
from atesta_api.modules.scanning.runners import CONNECTOR_FILE, OCSF_FILE
from atesta_api.platform.connectors import CONSENTED, definition_of

PROWLER, ATESTA = "prowler", "atesta"


class UnknownProviderError(ValueError):
    """Neither engine reads it: its definition no longer ships."""


def engine_of(provider: str) -> tuple[str, str]:
    """(engine, version) of a scan queued now. One whose definition no longer ships is blocked
    when it starts."""
    if provider in CONSENTED:
        return PROWLER, ENGINE_VERSION
    definition = definition_of(provider)
    return ATESTA, "gone" if definition is None else definition.version


def output_file(engine: str) -> str:
    return CONNECTOR_FILE if engine == ATESTA else OCSF_FILE


def listed_checks(root: Path, provider: str, engine: str) -> list[str]:
    if engine != ATESTA:
        return expected_checks(root, provider)
    definition = definition_of(provider)
    if definition is None:
        raise UnknownProviderError(provider)
    return definition.check_ids


def excluded_checks(root: Path, provider: str, engine: str) -> dict[str, str]:
    return {} if engine == ATESTA else exclusions(root, provider)
