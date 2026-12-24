"""The yearly incident file of CCN-STIC 844, Annex III (status-report-exchange spec). Pure, no I/O.

Its element names, date format and default date are the annex's. The classes and impact levels are
framework-pack content (rule 9) and reach this module as strings. Titles and notes never do.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from xml.sax.saxutils import escape, quoteattr
from zoneinfo import ZoneInfo

# The annex gives no zone. Its "unknown" date is the Unix epoch as read in this one.
ZONE = ZoneInfo("Europe/Madrid")
UNKNOWN = "1970-01-01 01:00:00"


@dataclass(frozen=True, slots=True)
class IncidentRow:
    recorded_at: datetime
    detected_at: datetime
    resolved_at: datetime | None
    incident_class: str
    impact: str


def detected_year(at: datetime) -> int:
    return at.astimezone(ZONE).year


def _time(at: datetime | None) -> str:
    return UNKNOWN if at is None else at.astimezone(ZONE).strftime("%Y-%m-%d %H:%M:%S")


def incident_file(organization: str, year: int, rows: Iterable[IncidentRow]) -> str:
    lines = [f'<LUCIA constituency={quoteattr(organization)} date_start="{year}-01-01 01:00:00">']
    for row in rows:
        fields = {
            "date_created": _time(row.recorded_at),
            "date_starts": _time(row.detected_at),
            "date_resolved": _time(row.resolved_at),
            "status": "abierto" if row.resolved_at is None else "resuelto",
            "cyber_incident_classification": row.incident_class,
            "impact": row.impact,
        }
        lines.append("<TICKET>")
        lines += [f"<{name}>{escape(value)}</{name}>" for name, value in fields.items()]
        lines.append("</TICKET>")
    return "\n".join([*lines, "</LUCIA>", ""])
