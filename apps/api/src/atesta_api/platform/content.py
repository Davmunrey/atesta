"""Where the versioned catalog content lives: the repository, or the image's copy of it."""

import os
from pathlib import Path

_REPO = Path(__file__).resolve().parents[5]


def catalog_dir() -> Path:
    return Path(os.environ.get("ATESTA_CATALOG_DIR", _REPO / "catalog"))
