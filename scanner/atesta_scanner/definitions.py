"""The connector definitions the image ships (catalog/connectors, connector-definitions spec)."""

from pathlib import Path

import yaml
from atesta_core.connectors.definition import Definition, index_definitions

ROOT = Path("/opt/atesta/connectors")


def read_definitions(root: Path = ROOT) -> dict[str, Definition]:
    """{key: definition}. A folder that is not there has none; a wrong file stops the run."""
    paths = sorted(root.glob("*.yaml"))
    return index_definitions((path.stem, yaml.safe_load(path.read_text())) for path in paths)
