from datetime import date

import pytest

from mumbai_local_mcp.timeutil import (
    IST,
    DayKind,
    day_kind,
    fmt_min,
    hhmm_to_min,
    is_weekend,
    now_ist,
    parse_user_time,
    runs_on,
)

ALL_KINDS: list[DayKind] = ["weekday", "saturday", "sunday_or_holiday"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("18:00", 1080),
        ("6 pm", 1080),
        ("6:05pm", 1085),
        ("6:05 PM", 1085),
        ("12 am", 0),
        ("12:30 pm", 750),
        ("00:30", 30),
    ],
)
def test_parse_user_time_reads_valid_text(text, expected):
    assert parse_user_time(text) == expected


@pytest.mark.parametrize("text", ["25:00", "6.05", "soon", "6", "18"])
def test_parse_user_time_rejects_invalid_text(text):
    with pytest.raises(ValueError, match="Couldn't read time"):
        parse_user_time(text)


def test_parse_user_time_error_message_names_input():
    with pytest.raises(ValueError) as error:
        parse_user_time("soon")
    assert str(error.value) == "Couldn't read time 'soon'. Use a time such as 6:05 pm."


def test_hhmm_to_min_allows_hours_past_midnight():
    assert hhmm_to_min("24:10") == 1450


def test_fmt_min_wraps_past_midnight():
    assert fmt_min(1450) == "12:10 am"


def test_fmt_min_formats_evening_time():
    assert fmt_min(1085) == "6:05 pm"


def test_fmt_min_formats_noon_and_midnight():
    assert (fmt_min(720), fmt_min(0)) == ("12:00 pm", "12:00 am")


def test_now_ist_uses_ist_zone():
    assert now_ist().tzinfo is IST


def test_day_kind_saturday():
    assert day_kind(date(2026, 12, 19), set()) == "saturday"


def test_day_kind_sunday():
    assert day_kind(date(2026, 12, 20), set()) == "sunday_or_holiday"


def test_day_kind_weekday():
    assert day_kind(date(2026, 12, 21), set()) == "weekday"


def test_day_kind_holiday_counts_as_sunday():
    monday = date(2026, 12, 21)
    assert day_kind(monday, {monday}) == "sunday_or_holiday"


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_runs_on_all_runs_every_day(kind):
    assert runs_on("all", kind)


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("weekday", True), ("saturday", True), ("sunday_or_holiday", False)],
)
def test_runs_on_not_sunday(kind, expected):
    assert runs_on("not_sunday", kind) is expected


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("weekday", True), ("saturday", False), ("sunday_or_holiday", False)],
)
def test_runs_on_weekdays(kind, expected):
    assert runs_on("weekdays", kind) is expected


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("weekday", False), ("saturday", False), ("sunday_or_holiday", True)],
)
def test_runs_on_sunday_only(kind, expected):
    assert runs_on("sunday_only", kind) is expected


@pytest.mark.parametrize(
    ("day", "expected"),
    [(date(2026, 12, 18), False), (date(2026, 12, 19), True), (date(2026, 12, 20), True)],
)
def test_is_weekend(day, expected):
    assert is_weekend(day) is expected
