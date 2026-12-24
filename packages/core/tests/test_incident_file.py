from datetime import UTC, datetime
from xml.etree import ElementTree

from atesta_core.incident_file import IncidentRow, detected_year, incident_file

OPEN = IncidentRow(
    recorded_at=datetime(2026, 7, 1, 10, 0, 5, tzinfo=UTC),
    detected_at=datetime(2026, 1, 15, 8, 30, tzinfo=UTC),
    resolved_at=None,
    incident_class="Código dañino",
    impact="I4 - Muy Alto",
)
CLOSED = IncidentRow(
    recorded_at=datetime(2026, 7, 1, 10, 0, 5, tzinfo=UTC),
    detected_at=datetime(2026, 1, 15, 8, 30, tzinfo=UTC),
    resolved_at=datetime(2026, 7, 2, tzinfo=UTC),
    incident_class="Otros",
    impact="I0 – Irrelevante",
)


def test_the_file_is_the_one_ccn_stic_844_annex_iii_describes() -> None:
    assert incident_file("Ayuntamiento de Ejemplo", 2026, [OPEN]) == (
        '<LUCIA constituency="Ayuntamiento de Ejemplo" date_start="2026-01-01 01:00:00">\n'
        "<TICKET>\n"
        "<date_created>2026-07-01 12:00:05</date_created>\n"
        "<date_starts>2026-01-15 09:30:00</date_starts>\n"
        "<date_resolved>1970-01-01 01:00:00</date_resolved>\n"
        "<status>abierto</status>\n"
        "<cyber_incident_classification>Código dañino</cyber_incident_classification>\n"
        "<impact>I4 - Muy Alto</impact>\n"
        "</TICKET>\n"
        "</LUCIA>\n"
    )


def test_a_closed_incident_is_resolved_with_its_time() -> None:
    root = ElementTree.fromstring(incident_file("X", 2026, [CLOSED]))  # noqa: S314 - our own output
    ticket = root.find("TICKET")
    assert ticket is not None
    assert ticket.findtext("status") == "resuelto"
    assert ticket.findtext("date_resolved") == "2026-07-02 02:00:00"


def test_an_organization_name_cannot_break_the_file() -> None:
    name = 'Gómez & "Hijos" <S.L.>'
    root = ElementTree.fromstring(incident_file(name, 2026, []))  # noqa: S314 - our own output
    assert root.get("constituency") == name
    assert list(root) == []


def test_an_incident_belongs_to_the_year_it_was_detected_in_spain() -> None:
    assert detected_year(datetime(2026, 12, 31, 23, 30, tzinfo=UTC)) == 2027
