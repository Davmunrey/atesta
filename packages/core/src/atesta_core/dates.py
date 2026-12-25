"""Calendar arithmetic for review periods (recorded-routines spec), and the one definition of a day.

Pure, no I/O and no clock.
"""

import calendar
from datetime import date, datetime
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")


def local_day(moment: datetime) -> date:
    """The day in Spain at that moment: the UTC day is still yesterday until 01:00 or 02:00."""
    return moment.astimezone(MADRID).date()


def add_months(day: date, months: int) -> date:
    """The same day `months` later, clamped to the month's last day (31 Jan + 1 = 28/29 Feb)."""
    index = day.year * 12 + (day.month - 1) + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))
