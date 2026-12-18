"""Convert and compare times and days for the Mumbai timetable."""

import re
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

DayKind = Literal["weekday", "saturday", "sunday_or_holiday"]

MINUTES_PER_DAY = 1440
_SATURDAY = 5
_SUNDAY = 6
_USER_TIME = re.compile(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", re.IGNORECASE)

# Each service pattern in the timetable maps to the day kinds it runs on.
_RUNNING_KINDS: dict[str, frozenset[DayKind]] = {
    "all": frozenset(["weekday", "saturday", "sunday_or_holiday"]),
    "not_sunday": frozenset(["weekday", "saturday"]),
    "weekdays": frozenset(["weekday"]),
    "sunday_only": frozenset(["sunday_or_holiday"]),
}


def now_ist() -> datetime:
    """Return the current date and time in India."""
    return datetime.now(IST)


def parse_user_time(s: str) -> int:
    """Return the minutes since midnight for a time that a user typed.

    Raises:
        ValueError: The text is not a valid 24-hour or am/pm time.
    """
    error = ValueError(f"Couldn't read time '{s}'. Use a time such as 6:05 pm.")
    match = _USER_TIME.fullmatch(s.strip())
    if match is None:
        raise error
    hour, minute, meridiem = int(match[1]), int(match[2] or 0), match[3]
    # A bare hour such as "6" is not clear: it can mean 6 am or 6 pm.
    if minute > 59 or (match[2] is None and meridiem is None):
        raise error
    if meridiem is None:
        if hour > 23:
            raise error
        return hour * 60 + minute
    if not 1 <= hour <= 12:
        raise error
    hour = hour % 12 + (12 if meridiem.lower() == "pm" else 0)
    return hour * 60 + minute


def hhmm_to_min(s: str) -> int:
    """Return the minutes since midnight for a timetable "HH:MM" text.

    The hour can be 24 or more for trains that run after midnight.
    """
    hour, minute = s.split(":")
    return int(hour) * 60 + int(minute)


def fmt_min(m: int) -> str:
    """Return the 12-hour text for a minute count, such as "6:05 pm". Wrap past midnight."""
    hour, minute = divmod(m % MINUTES_PER_DAY, 60)
    return f"{hour % 12 or 12}:{minute:02d} {'am' if hour < 12 else 'pm'}"


def day_kind(d: date, holidays: set[date]) -> DayKind:
    """Return the timetable day kind for a date. A holiday counts as a Sunday."""
    if d in holidays or d.weekday() == _SUNDAY:
        return "sunday_or_holiday"
    if d.weekday() == _SATURDAY:
        return "saturday"
    return "weekday"


def is_weekend(d: date) -> bool:
    """Return true when a date is a Saturday or a Sunday. A holiday does not count."""
    return d.weekday() >= _SATURDAY


def runs_on(days: str, kind: DayKind) -> bool:
    """Return true when a service pattern runs on a day kind."""
    return kind in _RUNNING_KINDS[days]
