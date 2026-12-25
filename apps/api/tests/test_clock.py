"""One definition of the day, in Spain (#676)."""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from atesta_api.modules.identity.activity import chart_days
from atesta_api.platform import clock
from atesta_core.dates import local_day

ROOT = Path(__file__).parents[3]
SOURCES = ("apps/api/src", "apps/worker/src", "packages/core/src")
# Each of these says which day it is on its own: the server's, the UTC one, or a second copy.
OWN_DAY = re.compile(
    r"date\.today\(\)|\butcnow\(|now\([^)]*\)(\.astimezone\([^)]*\))?\.date\(\)"
    r"|\.astimezone\([^)]*\)\.date\(\)|\"Europe/Madrid\""
)
ALLOWED = {
    "packages/core/src/atesta_core/dates.py",  # the definition
    # An auditor's access is stored as the last instant of its last day in UTC: an hour or two more
    # than in Spain, never less.
    "apps/api/src/atesta_api/modules/identity/access.py",
}


@pytest.mark.parametrize(
    ("moment", "day"),
    [
        (datetime(2026, 12, 24, 22, 59, tzinfo=UTC), date(2026, 12, 24)),
        (datetime(2026, 12, 24, 23, 30, tzinfo=UTC), date(2026, 12, 25)),  # 00:30 in winter
        (datetime(2026, 7, 1, 21, 59, tzinfo=UTC), date(2026, 7, 1)),
        (datetime(2026, 7, 1, 22, 30, tzinfo=UTC), date(2026, 7, 2)),  # 00:30 in summer
    ],
)
def test_the_day_changes_at_midnight_in_spain(
    moment: datetime, day: date, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Now(datetime):
        @classmethod
        def now(cls, tz: object = None) -> datetime:  # type: ignore[override]
            return moment

    monkeypatch.setattr(clock, "datetime", Now)
    assert clock.local_today() == local_day(moment) == day


def test_the_activity_chart_ends_today_across_a_clock_change() -> None:
    spring = datetime(2027, 4, 9, 22, 30, tzinfo=UTC)  # 00:30 on the 10th in Spain
    autumn = datetime(2027, 11, 9, 22, 30, tzinfo=UTC)  # 23:30 on the 9th
    for now, today in ((spring, date(2027, 4, 10)), (autumn, date(2027, 11, 9))):
        assert chart_days(now - timedelta(days=30), now)[-1] == today


def test_no_file_works_out_the_day_on_its_own() -> None:
    found = {
        f"{path.relative_to(ROOT)}:{number}"
        for source in SOURCES
        for path in (ROOT / source).rglob("*.py")
        if str(path.relative_to(ROOT)) not in ALLOWED
        for number, line in enumerate(path.read_text().splitlines(), 1)
        if OWN_DAY.search(line)
    }
    assert found == set(), "use local_today() or local_day()"
