"""Load the framework catalog of this image into its database (issue 799; deploy runbooks).

    python -m atesta_api.ops.catalog           validate, and say what a load would change
    python -m atesta_api.ops.catalog --load    validate, and load it

Run it after the migrations of each version. Every pack is validated before anything is written, and
one transaction holds the whole load. It never releases a framework, and refuses to change a
released one: it exits 2 and nothing changes.
"""

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from atesta_api.modules.compliance.api import load_catalog, read_catalog
from atesta_api.modules.scanning.api import ENGINE_VERSION, expected_checks
from atesta_api.ops import owner_engine


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--load", action="store_true", help="write it; without it, only say")
    args = parser.parse_args(argv)
    scanner = Path(os.environ["ATESTA_SCANNER_EXPECTED"])
    checks = {c for p in ("m365", "google_workspace") for c in expected_checks(scanner, p)}
    try:
        catalog = read_catalog(
            Path(os.environ["ATESTA_CATALOG_DIR"]),
            expected_checks=checks,
            engine_version=ENGINE_VERSION,
        )
    except ValueError as invalid:
        print(f"the catalog is not valid, nothing was changed: {invalid}", file=sys.stderr)
        sys.exit(2)
    engine = owner_engine()
    try:
        with engine.connect() as conn, conn.begin() as transaction:
            conn.exec_driver_sql("SET LOCAL ROLE atesta_owner")
            changes = load_catalog(conn, catalog)
            if not args.load:
                transaction.rollback()
    except ValueError as refused:
        print(f"refused, nothing was changed: {refused}", file=sys.stderr)
        sys.exit(2)
    finally:
        engine.dispose()
    versions = {p.metadata.id: p.metadata.version for p in catalog.packs}
    for framework, change in changes.items():
        line = {"framework": framework, "version": versions.get(framework), "change": change}
        print(json.dumps({"event": "catalog.load", **line, "written": args.load}))


if __name__ == "__main__":
    main()
