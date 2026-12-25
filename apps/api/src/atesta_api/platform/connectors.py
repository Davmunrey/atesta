"""The applications a customer can connect with a key (connector-definitions spec).

Read once from `catalog/connectors`. Microsoft 365 and Google Workspace are not here: they are
connected by their own consent, not by a key.
"""

import os
from functools import lru_cache

import yaml
from atesta_core.connectors.definition import Definition, index_definitions

from atesta_api.platform.content import catalog_dir

CONSENTED = {"m365": "Microsoft 365", "google_workspace": "Google Workspace"}


@lru_cache(maxsize=4)
def _read(folder: str) -> dict[str, Definition]:
    names = sorted(name for name in os.listdir(folder) if name.endswith(".yaml"))
    files = []
    for name in names:
        with open(os.path.join(folder, name), encoding="utf-8") as handle:
            files.append((name.removesuffix(".yaml"), yaml.safe_load(handle)))
    return index_definitions(files)


def definitions() -> dict[str, Definition]:
    return _read(str(catalog_dir() / "connectors"))


def definition_of(provider: str) -> Definition | None:
    """None for the providers with their own consent, and for one no longer shipped."""
    return definitions().get(provider)


def provider_name(provider: str) -> str:
    """The product's own name, the same in every language."""
    if provider in CONSENTED:
        return CONSENTED[provider]
    found = definition_of(provider)
    return provider if found is None else found.name
