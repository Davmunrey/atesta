"""The plain-CSV reporting package of the European Banking Authority (official-forms spec).

"Preparing .csv and .zip files for reporting" and filing rules, framework 4.0: one CSV file per
table, every table declared, and the reporting entity in both the file name and the parameters.
"""

import csv
import io
import json
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from atesta_core.forms import Register

type Level = Literal["individual", "consolidated"]

_SUFFIX: Mapping[Level, str] = {"individual": "IND", "consolidated": "CON"}


@dataclass(frozen=True, slots=True)
class Package:
    entry_point: str  # the taxonomy module the report declares
    framework: str
    module: str
    entity_table: str  # the table whose only row is the entity that reports
    entity_code: str
    entity_country: str
    parameters: Mapping[str, str] = field(default_factory=dict)


def _csv(rows: list[list[str]]) -> str:
    out = io.StringIO()
    csv.writer(out, lineterminator="\r\n").writerows(rows)
    return out.getvalue()


def build(
    register: Register, package: Package, *, level: Level, reference: date, created: datetime
) -> tuple[str, bytes]:
    """File name and content. The caller has checked that nothing blocks the file."""
    (entity,) = register.of(package.entity_table)
    subject = f"{register.value(entity, package.entity_code)}.{_SUFFIX[level]}"
    country = (register.value(entity, package.entity_country) or "").rpartition(":")[2]
    stamp = f"{created:%Y%m%d%H%M%S}{created.microsecond // 1000:03}"
    name = "_".join(
        (subject, country, package.framework, package.module, reference.isoformat(), stamp)
    )
    report = {
        "documentInfo": {
            "documentType": "https://xbrl.org/2021/xbrl-csv",
            "extends": [package.entry_point],
        }
    }
    parameters = [
        ["name", "value"],
        ["entityID", f"rs:{subject}"],
        ["refPeriod", reference.isoformat()],
        *([k, v] for k, v in package.parameters.items()),
    ]
    files = {
        "META-INF/reportPackage.json": json.dumps(
            {"documentInfo": {"documentType": "https://xbrl.org/report-package/2023"}}, indent=2
        ),
        "reports/report.json": json.dumps(report, indent=2),
        "reports/parameters.csv": _csv(parameters),
        "reports/FilingIndicators.csv": _csv(
            [["templateID", "reported"], *([code, "true"] for code in register.tables)]
        ),
    }
    for code in register.tables:
        header, body = register.cells(code)
        files[f"reports/{code.lower()}.csv"] = _csv([header, *body])
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            entry = zipfile.ZipInfo(f"{name}/{path}", created.timetuple()[:6])
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, text.encode())
    return f"{name}.zip", content.getvalue()
