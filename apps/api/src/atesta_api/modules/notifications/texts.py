"""Words and dates of a notification."""

from datetime import date, datetime

from atesta_core.dates import MADRID

from atesta_api.platform.i18n import Language, words

_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
PROVIDERS = {"m365": "Microsoft 365", "google_workspace": "Google Workspace"}


def when(moment: datetime) -> str:
    """A date and time in Madrid: "25 November 2026, 13:00"."""
    local = moment.astimezone(MADRID)
    return f"{day(local.date())}, {local.hour:02d}:{local.minute:02d}"


def day(value: date) -> str:
    """A date alone: "23 December 2026". The month in words reads the same everywhere."""
    return f"{value.day} {month_name(value)}"


def month_name(value: date) -> str:
    """ "December 2026"."""
    return f"{_MONTHS[value.month - 1]} {value.year}"


def text(key: str, **values: str) -> str:
    return text_in("en", key, **values)


def text_in(language: Language, key: str, **values: str) -> str:
    """For what an employee gets, in the organization's language (english-only spec)."""
    return words(language, f"notifications.{key}").format(**values)


def provider(name: object) -> str:
    return PROVIDERS.get(str(name), str(name))
