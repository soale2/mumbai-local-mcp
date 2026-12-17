import sqlite3
from datetime import datetime

import pytest

from mumbai_local_mcp.db import open_db
from mumbai_local_mcp.timeutil import IST
from mumbai_local_mcp.trains import next_trains

MONDAY_EVENING = datetime(2026, 12, 21, 18, 0, tzinfo=IST)


def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST)


def test_next_trains_returns_trains_in_departure_order_after_the_time(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING)
    assert [(o.number, o.service_date, o.departs) for o in options] == [
        ("90006", "2026-12-21", "23:50"),
        ("90001", "2026-12-22", "05:00"),
        ("90002", "2026-12-22", "05:10"),
        ("90004", "2026-12-22", "06:40"),
        ("90006", "2026-12-22", "23:50"),
    ]


def test_next_trains_fast_filter_returns_only_fast_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 4), type="fast")
    assert options
    assert all(o.kind == "fast" for o in options)


def test_next_trains_slow_filter_excludes_fast_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 4), type="slow")
    assert {o.number for o in options} == {"90001", "90004"}


def test_trip_kind_depends_on_skipped_stations_between_the_two_stations(conn):
    options, _ = next_trains(conn, "thane", "dombivli", when=at(2026, 12, 21, 5))
    kinds = {o.number: o.kind for o in options}
    assert (kinds["90002"], kinds["90001"]) == ("fast", "slow")


def test_next_trains_direction_never_returns_down_trains(conn):
    options, _ = next_trains(conn, "kalyan", "csmt", when=at(2026, 12, 21, 5))
    assert options
    assert {o.number for o in options} == {"90003"}


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (at(2026, 12, 20, 6, 55), True),
        (at(2026, 12, 25, 6, 55), True),
        (at(2026, 12, 21, 6, 55), False),
    ],
    ids=["sunday", "holiday", "monday"],
)
def test_next_trains_sunday_only_train_runs_on_sundays_and_holidays(conn, when, expected):
    options, _ = next_trains(conn, "csmt", "kalyan", when=when)
    assert ("90005" in {o.number for o in options}) is expected


def test_next_trains_late_train_arrives_after_midnight_on_same_service_date(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 23, 45))
    first = options[0]
    assert (first.number, first.arrives, first.service_date) == ("90006", "01:20", "2026-12-21")


def test_next_trains_after_midnight_finds_previous_service_day_train_mid_route(conn):
    options, _ = next_trains(conn, "thane", "kalyan", when=at(2026, 12, 22, 0, 30))
    first = options[0]
    assert (first.number, first.departs, first.service_date) == ("90006", "00:35", "2026-12-21")


def test_next_trains_night_gap_rolls_over_to_morning_of_same_calendar_day(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 22, 2), limit=3)
    assert [(o.number, o.service_date) for o in options] == [
        ("90001", "2026-12-22"),
        ("90002", "2026-12-22"),
        ("90004", "2026-12-22"),
    ]


def test_next_trains_reports_duration_and_train_details(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 22, 4, 55), limit=1)
    first = options[0]
    assert (first.duration_min, first.ac, first.cars, first.origin, first.destination) == (
        75,
        False,
        12,
        "CSMT",
        "Kalyan",
    )


def test_next_trains_ac_filter_excludes_non_ac_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING, ac="yes")
    assert options == []


def test_next_trains_cross_branch_hint_names_the_junction(conn):
    result = next_trains(conn, "titwala", "badlapur", when=MONDAY_EVENING)
    assert result == ([], ["No direct train between Titwala and Badlapur. Change at Kalyan."])


def test_next_trains_without_warnings_for_current_data(conn):
    _, warnings = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING)
    assert warnings == []


def test_stale_warning_when_data_is_older_than_30_days(conn):
    _, warnings = next_trains(conn, "csmt", "kalyan", when=at(2027, 1, 24, 18))
    assert any("may have changed" in w for w in warnings)


def test_valid_until_warning_when_timetable_has_expired(fixture_db_path, tmp_path):
    expired_path = tmp_path / "expired.sqlite"
    expired_path.write_bytes(fixture_db_path.read_bytes())
    with sqlite3.connect(expired_path) as writable:
        writable.execute("UPDATE meta SET value = '2026-12-31' WHERE key = 'timetable_valid_until'")
    conn = open_db(expired_path)
    _, warnings = next_trains(conn, "csmt", "kalyan", when=at(2027, 1, 2, 18))
    conn.close()
    assert warnings == ["The timetable is valid until 2026-12-31. Train times may have changed."]
