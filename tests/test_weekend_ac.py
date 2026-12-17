from datetime import date, datetime, time

from mumbai_local_mcp.timeutil import IST
from mumbai_local_mcp.trains import next_trains

MONDAY = date(2026, 12, 21)
SATURDAY = date(2026, 12, 19)
HOLIDAY_FRIDAY = date(2026, 12, 25)


def _weekend_ac_train(conn, day: date, **filters):
    when = datetime.combine(day, time(11, 0), tzinfo=IST)
    options, _ = next_trains(conn, "csmt", "thane", when=when, **filters)
    return [option for option in options if option.number == "90009"]


def test_weekend_ac_train_is_ac_on_a_weekday(conn):
    (option,) = _weekend_ac_train(conn, MONDAY)
    assert option.ac is True


def test_weekend_ac_train_is_non_ac_on_saturday_and_excluded_by_ac_filter(conn):
    (option,) = _weekend_ac_train(conn, SATURDAY)
    assert option.ac is False
    assert _weekend_ac_train(conn, SATURDAY, ac="yes") == []


def test_weekend_ac_train_stays_ac_on_a_weekday_public_holiday(conn):
    (option,) = _weekend_ac_train(conn, HOLIDAY_FRIDAY)
    assert option.ac is True
