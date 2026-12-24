"""Official forms (official-forms spec) on an invented form."""

import csv
import io
import json
import zipfile
from datetime import UTC, date, datetime

from atesta_core.filing import Package, build
from atesta_core.forms import (
    Column,
    Condition,
    Finding,
    Listing,
    Pattern,
    Register,
    Row,
    Table,
    malformed,
)


def column(code: str, type_: str = "text", **extra: object) -> Column:
    return Column(code, code, code, type_, **extra)  # type: ignore[arg-type]


OWNER = Table(
    "T_01",
    "Titular",
    "Owner",
    "r1",
    (
        column("c1", key=True, essential=True, patterns=(Pattern("[A-Z]{3}"),)),
        column("c2", "choice", options="country", required=True),
    ),
    single=True,
    at_least_one=True,
)
PROVIDER = Table(
    "T_02",
    "Proveedor",
    "Provider",
    "r1",
    (
        column("c1", key=True),
        column("c2", "reference", table="T_02", field="c1", required=True),
        column("c3", "money"),
        column("c4", "text", required_when=(Condition("c3", (), negated=True),)),
    ),
)
CHAIN = Table(
    "T_03",
    "Cadena",
    "Chain",
    "r1",
    (
        column("c1", "reference", table="T_02", field="c1", key=True),
        column("c2", "integer", key=True),
        column(
            "c3",
            "reference",
            table="T_02",
            field="c1",
            key=True,
            required_when=(Condition("c2", ("1",), negated=True),),
            same_as="c1",
        ),
        column("c4", "money", via="c1", field="c3"),
        column(
            "c5",
            "reference",
            table="T_01",
            field="c1",
            key=True,
            required_when=(Condition("c1", ("10",), field="c3"),),
            default="Not Applicable",
        ),
        column("c6", "date"),
    ),
    listed_in=(Listing("T_02", {"c1": "c1"}),),
    constants={"c9": "true"},
)
TABLES = (OWNER, PROVIDER, CHAIN)
OPTIONS = {"country": frozenset({"x_GA:ES"})}


def register(*rows: Row) -> Register:
    return Register(TABLES, rows)


FULL = (
    Row("o", "T_01", {"c1": "ABC", "c2": "x_GA:ES"}),
    Row("p", "T_02", {"c1": "P, S.L.", "c2": "self", "c3": "10", "c4": "EUR"}),
    Row("q", "T_02", {"c1": "Q", "c2": "p"}),
    Row("k", "T_03", {"c1": "p", "c2": "1", "c3": "q", "c5": "o"}),
    Row("l", "T_03", {"c1": "q", "c2": "2", "c3": "p"}),
)


def test_only_text_of_the_columns_type_is_stored() -> None:
    good = {"c1": "p", "c2": "3", "c6": "2026-02-28"}
    assert malformed(CHAIN, good, OPTIONS) == []
    bad = {"c1": "", "c2": "-1", "c4": "5", "c6": "2026-02-30", "c8": "x"}
    assert malformed(CHAIN, bad, OPTIONS) == ["c1", "c2", "c4", "c6", "c8"]
    assert malformed(OWNER, {"c1": "a\nb", "c2": "x_GA:XX"}, OPTIONS) == ["c1", "c2"]
    assert malformed(PROVIDER, {"c3": "10.50"}, OPTIONS) == []
    assert malformed(PROVIDER, {"c3": "1e3"}, OPTIONS) == ["c3"]


def test_a_reference_reads_the_row_it_points_to() -> None:
    header, body = register(*FULL).cells("T_03")
    assert header == ["c1", "c2", "c3", "c4", "c5", "c6", "c9"]
    # At rank 1 the recipient repeats the provider, whatever was left in the column.
    assert body == [
        ["P, S.L.", "1", "P, S.L.", "10", "ABC", "", "true"],
        ["Q", "2", "P, S.L.", "", "Not Applicable", "", "true"],
    ]
    assert register(*FULL).cells("T_02")[1][0][:2] == ["P, S.L."] * 2
    assert register(*FULL).findings() == []


def test_what_the_authority_would_reject_blocks_the_file() -> None:
    rows = (
        Row("p", "T_02", {"c2": "self"}),
        Row("q", "T_02", {"c1": "Q", "c2": "gone"}),
        Row("r", "T_02", {"c1": "Q", "c2": "q"}),
        Row("k", "T_03", {"c2": "2"}),
    )
    assert register(*rows).findings() == [
        Finding("T_01", "missing_row", True),
        Finding("T_02", "missing", True, "p", "c1"),
        Finding("T_02", "broken_reference", True, "q", "c2"),
        Finding("T_02", "duplicate", True, "q"),
        Finding("T_02", "duplicate", True, "r"),
        Finding("T_03", "missing", True, "k", "c1"),
        Finding("T_03", "missing", True, "k", "c3"),
    ]
    two = register(FULL[0], Row("o2", "T_01", {"c1": "XYZ", "c2": "x_GA:ES"}))
    assert two.findings() == [Finding("T_01", "too_many_rows", True)]


def test_a_blank_mandatory_column_and_an_odd_code_are_reported_and_do_not_block() -> None:
    rows = (Row("o", "T_01", {"c1": "abc"}), Row("p", "T_02", {"c1": "P", "c3": "10"}))
    assert register(*rows).findings() == [
        Finding("T_01", "format", True, "o", "c1"),  # the file is named after it
        Finding("T_01", "missing", False, "o", "c2"),
        Finding("T_02", "missing", False, "p", "c2"),
        Finding("T_02", "missing", False, "p", "c4"),
    ]


def test_a_row_must_be_in_the_table_that_lists_it() -> None:
    used = Table(
        "T_04",
        "Uso",
        "Use",
        "r1",
        (column("c1", key=True),),
        listed_in=(Listing("T_02", {"c1": "c1"}),),
    )
    rows = (Row("p", "T_02", {"c1": "P", "c2": "self"}), Row("u", "T_04", {"c1": "Z"}))
    assert Register((PROVIDER, used), rows).findings() == [
        Finding("T_04", "not_listed", True, "u", "c1")
    ]


def test_the_package_has_the_name_and_files_of_the_filing_rules() -> None:
    package = Package(
        "http://example.test/mod/x.json", "XX010100", "XX", "T_01", "c1", "c2", {"decimals": "0"}
    )
    created = datetime(2027, 1, 31, 10, 5, 6, 7000, tzinfo=UTC)
    name, content = build(
        register(*FULL),
        package,
        level="consolidated",
        reference=date(2026, 12, 31),
        created=created,
    )
    assert name == "ABC.CON_ES_XX010100_XX_2026-12-31_20270131100506007.zip"
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        files = {n.removeprefix(name[:-4] + "/"): archive.read(n) for n in archive.namelist()}
    assert set(files) == {
        "META-INF/reportPackage.json",
        "reports/report.json",
        "reports/parameters.csv",
        "reports/FilingIndicators.csv",
        "reports/t_01.csv",
        "reports/t_02.csv",
        "reports/t_03.csv",
    }
    assert json.loads(files["reports/report.json"])["documentInfo"]["extends"] == [
        "http://example.test/mod/x.json"
    ]
    assert files["reports/parameters.csv"].decode() == (
        "name,value\r\nentityID,rs:ABC.CON\r\nrefPeriod,2026-12-31\r\ndecimals,0\r\n"
    )
    assert files["reports/FilingIndicators.csv"].decode() == (
        "templateID,reported\r\nT_01,true\r\nT_02,true\r\nT_03,true\r\n"
    )
    assert b'"P, S.L."' in files["reports/t_02.csv"]
    assert next(csv.reader(io.StringIO(files["reports/t_01.csv"].decode()))) == ["c1", "c2"]
