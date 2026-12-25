"""What day it is. Everything that compares or proposes a date asks here (#676)."""

from datetime import UTC, date, datetime

from atesta_core.dates import local_day


def local_today() -> date:
    """Today in Spain, whatever the server's time zone."""
    return local_day(datetime.now(UTC))
