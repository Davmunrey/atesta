"""A validated pack as rows of the catalog tables, for the development preview and for the load of a
hosted database (control-model-schema spec, "Catalog tables")."""

from collections.abc import Iterator
from typing import Any

from atesta_api.modules.compliance.catalog import Catalog
from atesta_api.modules.compliance.catalog_schema import Pack
from atesta_api.modules.compliance.models import (
    Check,
    Control,
    ControlCheck,
    Framework,
    Mapping,
    Requirement,
)
from atesta_api.platform.db import Base


def pack_rows(catalog: Catalog, pack: Pack) -> Iterator[tuple[type[Base], list[dict[str, Any]]]]:
    """Each table's rows, in an order that satisfies the foreign keys."""
    metadata = pack.metadata
    fingerprint = catalog.fingerprint(pack)
    yield (
        Framework,
        [
            {
                "key": metadata.id,
                **metadata.model_dump(exclude={"id", "attributes"}),
                "attributes": {
                    **metadata.attributes.stored(),
                    "coverage": pack.coverage.model_dump(mode="json") if pack.coverage else None,
                    **(
                        {"transposition": pack.transposition.model_dump(mode="json")}
                        if pack.transposition
                        else {}
                    ),
                    **(
                        {"crosswalks": [c.model_dump(mode="json") for c in pack.crosswalks]}
                        if pack.crosswalks
                        else {}
                    ),
                    **({"form": pack.form.model_dump(mode="json")} if pack.form else {}),
                    **({"reports": pack.reports.model_dump(mode="json")} if pack.reports else {}),
                    "preview_fingerprint": fingerprint,
                },
                "catalog_version": fingerprint,
            }
        ],
    )
    controls = catalog.used_controls(pack)
    yield (
        Control,
        [
            {
                "key": c.id,
                **c.model_dump(exclude={"id", "prowler_checks", "atesta_checks"}),
            }
            for c in controls
        ],
    )
    checks = sorted({check for c in controls for check in c.prowler_checks})
    yield (
        Check,
        [
            {
                "engine": "prowler",
                "check_id": check,
                "engine_version": catalog.engine_version,
            }
            for check in checks
        ]
        + [
            {
                "engine": "atesta",
                "check_id": check,
                "engine_version": catalog.connector_checks[check],
            }
            for check in sorted({c for control in controls for c in control.atesta_checks})
        ],
    )
    yield (
        ControlCheck,
        [
            {"control_key": c.id, "engine": "prowler", "check_id": check}
            for c in controls
            for check in c.prowler_checks
        ]
        + [
            {"control_key": c.id, "engine": "atesta", "check_id": check}
            for c in controls
            for check in c.atesta_checks
        ],
    )
    yield (
        Requirement,
        [
            {
                "framework_key": metadata.id,
                "code": r.id,
                # JSON mode: attributes is JSONB and may hold dates (signed reviewed_on),
                # and the conflict check compares with what Postgres returns.
                **r.model_dump(mode="json", exclude={"id"}),
            }
            for r in pack.requirements
        ],
    )
    yield (
        Mapping,
        [
            {
                "framework_key": metadata.id,
                "requirement_code": m.requirement_id,
                "control_key": m.control_id,
                **m.model_dump(exclude={"requirement_id", "control_id", "reviewed_on"}),
            }
            for m in pack.mappings
        ],
    )
